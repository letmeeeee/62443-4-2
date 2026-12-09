/*
 * goose_sec_proto.c —— GOOSE 认证加密原型（纯软件 OpenSSL，含损耗测量）
 *
 * 目的
 * ----
 * 在不改动现有 libiec61850 业务代码的前提下，验证"GOOSE 也能像 TLS 那样做
 * 双向认证 + 加密"的可行性，并**用实测数据量化它的代价**（这正是认证材料
 * 需要的证据）。
 *
 * 架构
 * ----
 *   发布端                             订阅端
 *   ------                             ------
 *   libiec61850 编码 GOOSE 帧         自己开的 AF_PACKET 收帧
 *        ↓                                  ↓
 *   GooseSecSeal() 加密数据集         校验尾部 SEC 区块
 *        ↓                                  ↓
 *   追加 23 字节 SEC 区块               GooseSecOpen() 解密
 *        ↓                                  ↓
 *   自己 sendto() 发出去              （可交给 GooseReceiver_handleMessage）
 *
 * 关键点：**订阅端在 libiec61850 解析之前就完成解密**，这是能守住"验签失败
 * 绝不执行控制动作"（fail-closed）的前提。
 *
 * 线格式（相对真实的 181 字节 GOOSE 帧）
 * --------------------------------------
 *   [0..13]  以太网头（含 VLAN 4 字节：81 00 80 00）
 *   [16..17] EtherType 0x88B8
 *   [18..19] APPID
 *   [20..21] length（已 +23，覆盖追加的 SEC 区块）
 *   [22..25] reserved x2
 *   [26.. ]  GOOSE PDU（libiec61850 编码，allData 放**占位 0**）
 *   末尾 23 字节 SEC 区块：
 *       ver(1) | keyId(2) | ct(4) | tag(16)
 *
 * 为什么 allData 放占位 0 而不是就地放密文
 * ----------------------------------------
 * 若把密文直接写进 allData，**未升级的旧接收方会把密文当成控制值解析**，
 * 可能得到一个看似合法、实则随机的功率设定 —— 这是危险的。
 * 把 allData 固定为 0、真实值只走认证加密的 SEC 区块，旧接收方看到的是安全的
 * 0（fail-safe），而不是随机数。这也避开了 BER INTEGER 最短编码导致的长度不定问题。
 *
 * 用法
 * ----
 *   # 生成身份（两端各做一次）
 *   goose_sec_proto keygen /home/root/gsec A
 *
 *   # 订阅端（板卡 .10）
 *   goose_sec_proto sub -i eth1 --key /home/root/gsec/A.key --cert ... --peer-cert ...
 *
 *   # 发布端（板卡 .216）
 *   goose_sec_proto pub -i eth1 -d 192.168.2.10 --peer-cert ... [--no-sec]
 */
#define _GNU_SOURCE
/* goose_sec_proto_v2: derived from tests/goose_sec_proto.c (2026-09-15) for the certificate test with captures.
 * Adds --v2 (product per-frame format), --tamper N, --dup N. Legacy behaviour is unchanged when --v2 is not given. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include <errno.h>
#include <unistd.h>
#include <signal.h>
#include <time.h>
#include <sys/socket.h>
#include <sys/ioctl.h>
#include <net/if.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <sched.h>
#include <sys/mman.h>
#include <linux/if_packet.h>
#include <linux/if_ether.h>

#include "goose_publisher.h"
#include "mms_value.h"
#include "linked_list.h"
#include "hal_thread.h"
#include "hal_time.h"
#include "goose_sec.h"

/* ---- GOOSE 参数 ----
 * 注意：APPID 刻意用 0x1234 而**不是**现场的 1。
 * 因为 TS2500 上运行业务正在订阅 APPID=1，本原型每帧都把 allData 置为
 * 占位 0，若用 APPID=1 会把 0 写进 MS 板 addr 3004，污染在跑的控制回路。
 * 用独立 APPID 可以让原型与业务完全隔离、互不干扰。 */
#define GOOSE_ETHERTYPE   0x88B8
#define LOCAL_APPID       0x1234
#define LOCAL_MAC_0       0x01
#define LOCAL_MAC_1       0x0c
#define LOCAL_MAC_2       0xcd
#define LOCAL_MAC_3       0x01
#define LOCAL_MAC_4       0x10
#define LOCAL_MAC_5       0x02

#define GOCB_REF   "LC400/PIGO$GO$gocb1_PCS_PActivePower"
#define DATSET_REF "LC400/PIGO$dsGOOSE1_PCS_PActivePower"

/* APPID 与 GOCB 可用环境变量覆盖（仅用于现场实测）：
 *   GOOSE_APPID=1                     用业务的 APPID，让业务订阅端能收下
 *   GOOSE_GOCB=LC400/.../gocb1_TEST   用测试专用 GOCB，避免触发业务动作
 *
 * ⚠⚠ 这两个开关有安全含义，不要随手打开：
 *   本原型每帧把 allData 置为**占位 0**。若同时用 APPID=1 **且用业务的 GOCB**，
 *   业务订阅端会把 0 写进 MS 板 addr 3004 —— **污染正在运行的控制回路**。
 *
 *   正确用法是「APPID=1 + 测试专用 GOCB」：
 *   安全链路真的跑通（握手、逐帧验签解密、无丢弃），
 *   但 libiec61850 按 gocbRef 匹配不到订阅者，**不会触发任何业务动作**。 */
static uint16_t localAppId(void)
{
    const char *v = getenv("GOOSE_APPID");
    return (v && v[0]) ? (uint16_t)strtoul(v, NULL, 0) : (uint16_t)LOCAL_APPID;
}

static const char *localGocbRef(void)
{
    const char *v = getenv("GOOSE_GOCB");
    return (v && v[0]) ? v : GOCB_REF;
}

/* 帧头偏移（见文件头线格式说明）
 *
 * 注意：**不能写死**。libiec61850 在有 VLAN 支持的网口上会插 4 字节 VLAN 标签
 * （现场 eth1 就是这样，帧头 18 字节）；而不支持 VLAN 的网口（如 lo）不插，
 * 帧头就是 14 字节。因此必须运行时判断 0x8100 来决定偏移，否则解析全错。 */
#define ETH_HDR_BASE 14
#define ETH_HDR_VLAN 18

static size_t goose_base(const uint8_t *f, size_t n)
{
    if (n >= ETH_HDR_VLAN && f[12] == 0x81 && f[13] == 0x00)
        return ETH_HDR_VLAN;   /* 带 VLAN：EtherType@16, APPID@18, PDU@26 */
    return ETH_HDR_BASE;       /* 无 VLAN：EtherType@12, APPID@14, PDU@22 */
}

/* SEC 区块：ver(1) + keyId(2) + tag(16) + ct(4)  = 23 字节
 *
 * ★ 前 19 字节就是 GooseSecPackSecField() 生成的 standard 安全字段
 *   （ver|keyId|tag），密文紧跟在后面。这样
 *   GooseSecUnpackSecField() 能在偏移 3 正确取出 tag。
 * 踩过的坑：发布端曾错写成 ver|keyId|ct|tag，导致订阅端取出的 tag 错位、
 *           每帧验签都失败（而看起来又没什么报错）。
 */
#define SEC_CT_LEN   4
#define SEC_OFF_CT   GOOSE_SEC_SECFIELD_LEN                  /* 密文在安全字段之后 = 19 */
#define SEC_TOTAL    (GOOSE_SEC_SECFIELD_LEN + SEC_CT_LEN)   /* 19 + 4 = 23 */

/* ---- v2: the product's per-frame format (goose_sec_link.c GooseSecLinkPublish) ---- */
#define SEC_TLV_TAG   0x9C                                 /* security[12] */
#define SEC_TLV_LEN   (GOOSE_SEC_SECFIELD_LEN + 2)          /* TLV header + 19 */
#define GSL_MAX_DATA  1024
#define GSL_SEC_KEYID 1
static size_t g_lastAvAbs = 0, g_lastAvLen = 0;              /* for --tamper */

#define HS_PORT 30001
#define MAX_FRAME 2048

static volatile int g_stop = 0;
static void on_signal(int s) { (void)s; g_stop = 1; }

/* -------------------------------------------------------------------------
 * 实时化：把抖动压下去
 *
 * 实测发现逐帧密码学本身只需 20~65us（p99<=131us），但 45000 帧里会出现
 * 20 多个 1~5ms 的离群点。两条主张：它们来自操作系统而非密码学：
 *   1) 最大值是中位数的 ~130 倍，AES-GCM 不会这样跳
 *   2) p99 在三次不同样本量(300/2000/45000)的测试中完全一致(131.07us)
 *
 * 针对性地做两件事：
 *   - mlockall()          消除**缺页中断** —— 多毫秒级抖动最常见的来源
 *   - SCHED_FIFO          消除**被普通任务抢占**
 *
 * 所需权限（与业务进程现有能力集对应）：
 *   mlockall            -> CAP_IPC_LOCK
 *   sched_setscheduler  -> CAP_SYS_NICE   ← 业务进程 CapEff 0x803400 已含此位
 *
 * ⚠ 不要用过高优先级：本进程虽然是短时突发（占 CPU ~0.16%），但一旦因故自旋，
 *   会饿死 arm_daemon（喂狗线程），40~50 秒后整机硬复位。故默认用中等优先级。
 * ------------------------------------------------------------------------- */
static int setup_rt(int prio)
{
    int allOk = 1;

    if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0)
    {
        printf("  ⚠ mlockall 失败: %s（需 CAP_IPC_LOCK）\n", strerror(errno));
        allOk = 0;
    }
    else
    {
        printf("  ✓ 内存已锁定 mlockall(MCL_CURRENT|MCL_FUTURE)\n");
    }

    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = prio;
    if (sched_setscheduler(0, SCHED_FIFO, &sp) != 0)
    {
        printf("  ⚠ sched_setscheduler(SCHED_FIFO,%d) 失败: %s（需 CAP_SYS_NICE）\n",
               prio, strerror(errno));
        allOk = 0;
    }
    else
    {
        struct sched_param gp;
        memset(&gp, 0, sizeof(gp));
        sched_getparam(0, &gp);
        int pol = sched_getscheduler(0);
        printf("  ✓ 调度策略=%s 优先级=%d\n",
               pol == SCHED_FIFO ? "SCHED_FIFO" :
               (pol == SCHED_RR ? "SCHED_RR" : "非实时"),
               gp.sched_priority);
    }
    return allOk;
}

/* ------------------------------------------------------------------------- */
/* AF_PACKET 原始套接字                                                       */
/* ------------------------------------------------------------------------- */

static int raw_socket_open(const char *ifname, int *outIfIndex)
{
    int fd = socket(AF_PACKET, SOCK_RAW, htons(GOOSE_ETHERTYPE));
    if (fd < 0)
    {
        fprintf(stderr, "socket(AF_PACKET) 失败: %s\n", strerror(errno));
        fprintf(stderr, "提示：需要 CAP_NET_RAW（原型的降权运行时由守护进程授予）\n");
        return -1;
    }

    struct ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    snprintf(ifr.ifr_name, sizeof(ifr.ifr_name), "%s", ifname);
    if (ioctl(fd, SIOCGIFINDEX, &ifr) < 0)
    {
        fprintf(stderr, "SIOCGIFINDEX(%s) 失败: %s\n", ifname, strerror(errno));
        close(fd);
        return -1;
    }
    *outIfIndex = ifr.ifr_ifindex;
    return fd;
}

/* 让网卡进入混杂模式：GOOSE 是组播，且原型要能看到同网段的全部帧 */
static int raw_set_promisc(const char *ifname)
{
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0)
        return -1;
    struct ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    snprintf(ifr.ifr_name, sizeof(ifr.ifr_name), "%s", ifname);
    if (ioctl(fd, SIOCGIFFLAGS, &ifr) < 0)
    {
        close(fd);
        return -1;
    }
    ifr.ifr_flags |= IFF_PROMISC;
    int rc = ioctl(fd, SIOCSIFFLAGS, &ifr);
    close(fd);
    /* 注意：这里需要 CAP_NET_ADMIN —— 正是业务进程必须具备该能力的真实原因 */
    return rc;
}

static int raw_send(int fd, int ifIndex, const uint8_t *frame, size_t len)
{
    struct sockaddr_ll sa;
    memset(&sa, 0, sizeof(sa));
    sa.sll_family   = AF_PACKET;
    sa.sll_ifindex  = ifIndex;
    sa.sll_halen    = 6;
    sa.sll_addr[0]  = LOCAL_MAC_0;
    sa.sll_addr[1]  = LOCAL_MAC_1;
    sa.sll_addr[2]  = LOCAL_MAC_2;
    sa.sll_addr[3]  = LOCAL_MAC_3;
    sa.sll_addr[4]  = LOCAL_MAC_4;
    sa.sll_addr[5]  = LOCAL_MAC_5;
    return sendto(fd, frame, len, 0, (struct sockaddr *)&sa, sizeof(sa)) < 0 ? -1 : 0;
}

/* ------------------------------------------------------------------------- */
/* 极简 BER：只需在 GOOSE PDU 里按上下文标签找 stNum / sqNum                  */
/* ------------------------------------------------------------------------- */

/* 读一个 BER 长度，返回长度值，*consumed 写入长度字段占的字节数 */
static size_t ber_len(const uint8_t *p, size_t avail, size_t *consumed)
{
    if (avail < 1)
    {
        *consumed = 0;
        return 0;
    }
    if ((p[0] & 0x80) == 0)
    {
        *consumed = 1;
        return p[0];
    }
    int n = p[0] & 0x7F;
    if (n < 1 || n > 4 || avail < (size_t)(1 + n))
    {
        *consumed = 0;
        return 0;
    }
    size_t v = 0;
    for (int i = 0; i < n; i++)
        v = (v << 8) | p[1 + i];
    *consumed = 1 + n;
    return v;
}

/* 在 GOOSE PDU（SEQUENCE 内容）里找第一个 context tag == want 的字段。
 * 成功返回其值指针，*vlen 写入值长度。 */
static const uint8_t *goose_find_field(const uint8_t *pdu, size_t pduLen, uint8_t want, size_t *vlen)
{
    if (pduLen < 3 || pdu[0] != 0x61)
        return NULL;

    size_t lc = 0;
    size_t body = ber_len(pdu + 1, pduLen - 1, &lc);
    const uint8_t *p   = pdu + 1 + lc;
    const uint8_t *end = p + body;
    if (end > pdu + pduLen)
        end = pdu + pduLen;

    while (p < end)
    {
        uint8_t tag = *p++;
        size_t  c   = 0;
        size_t  l   = ber_len(p, (size_t)(end - p), &c);
        if (c == 0)
            return NULL;
        p += c;
        if (p + l > end)
            return NULL;
        if (tag == want)
        {
            *vlen = l;
            return p;
        }
        p += l;
    }
    return NULL;
}

/* BER INTEGER（大端，有符号最小编码）-> uint64 */
static uint64_t ber_int_to_u64(const uint8_t *p, size_t len)
{
    uint64_t v = 0;
    for (size_t i = 0; i < len; i++)
        v = (v << 8) | p[i];
    return v;
}

/* ---- v2 helpers (copied verbatim from goose_sec_link.c) ---- */
static int goose_find_tlv(const uint8_t *pdu, size_t pduLen, uint8_t want,
                          size_t *tlvOff, size_t *valOff, size_t *valLen)
{
    size_t i = 0;

    while (i + 2 <= pduLen)
    {
        uint8_t tag  = pdu[i];
        size_t  used = 0;
        size_t  l    = ber_len(pdu + i + 1, pduLen - i - 1, &used);

        if (used == 0 || i + 1 + used + l > pduLen)
            return -1;

        if (tag == want)
        {
            if (tlvOff) *tlvOff = i;
            if (valOff) *valOff = i + 1 + used;
            if (valLen) *valLen = l;
            return 0;
        }
        i += 1 + used + l;
    }
    return -1;
}

static int ber_set_len(uint8_t *lenField, size_t used, size_t newLen)
{
    if (used == 1)
    {
        if (newLen >= 0x80)
            return -1;
        lenField[0] = (uint8_t)newLen;
        return 0;
    }
    if (used == 2)
    {
        if (newLen > 0xFF)
            return -1;
        lenField[1] = (uint8_t)newLen;
        return 0;
    }
    if (used == 3)
    {
        if (newLen > 0xFFFF)
            return -1;
        lenField[1] = (uint8_t)(newLen >> 8);
        lenField[2] = (uint8_t)newLen;
        return 0;
    }
    return -1;
}

/* v2 per-frame protection = goose_sec_link.c GooseSecLinkPublish(), without the socket send.
 * allData value -> ciphertext in place (same length); security field [12] inserted after allData;
 * AAD = every body byte before the allData value; PDU length and GOOSE length += SEC_TLV_LEN. */
static int protect_v2(GooseSecSession *sess, uint8_t *frame, size_t *pLen)
{
    size_t n    = *pLen;
    size_t base = goose_base(frame, n);
    size_t pduStart = base + 8;

    if (pduStart + 2 > n)
        return -4;

    size_t used = 0;
    size_t pduLen = ber_len(frame + pduStart + 1, n - pduStart - 1, &used);
    size_t bodyStart = pduStart + 1 + used;
    if (used == 0 || bodyStart + pduLen > n)
        return -4;

    /* libiec61850 encodes the PDU length in the shortest form; after adding SEC_TLV_LEN the length may no
     * longer fit (the product's own publisher always emits the long form, so GooseSecLinkPublish does not need
     * this). Grow the length field in place; AAD is taken below from the frame as it will be sent. */
    size_t grow = 0;
    size_t newLen = pduLen + SEC_TLV_LEN;
    size_t need = (newLen < 0x80) ? 1 : (newLen <= 0xFF) ? 2 : 3;
    if (need > used)
    {
        grow = need - used;
        if (n + grow + SEC_TLV_LEN > MAX_FRAME)
            return -3;
        memmove(frame + pduStart + 1 + used + grow, frame + pduStart + 1 + used, n - pduStart - 1 - used);
        n += grow;
        frame[pduStart + 1] = (uint8_t)((need == 2) ? 0x81 : 0x82);
        used = need;
        bodyStart = pduStart + 1 + used;
    }

    size_t tlvOff = 0, avOff = 0, alen = 0;
    if (goose_find_tlv(frame + bodyStart, pduLen, 0xAB, &tlvOff, &avOff, &alen) != 0)
        return -4;
    if (alen == 0 || alen > GSL_MAX_DATA)
        return -5;

    size_t sl = 0, ql = 0;
    /* goose_find_field() expects the PDU itself (0x61 tag first), not the body */
    const uint8_t *st = goose_find_field(frame + pduStart, n - pduStart, 0x85, &sl);
    const uint8_t *sq = goose_find_field(frame + pduStart, n - pduStart, 0x86, &ql);
    if (!st || !sq)
        return -4;
    uint64_t stNum = ber_int_to_u64(st, sl);
    uint32_t sqNum = (uint32_t)ber_int_to_u64(sq, ql);

    if (n + SEC_TLV_LEN > MAX_FRAME)
        return -3;

    size_t aadLen = avOff;
    uint8_t tag[GOOSE_SEC_TAG_LEN];
    uint8_t ct[GSL_MAX_DATA];
    uint8_t plain[GSL_MAX_DATA];

    memcpy(plain, frame + bodyStart + avOff, alen);
    if (GooseSecSealEx(sess, stNum, sqNum, frame + bodyStart, aadLen,
                       plain, alen, ct, tag) != 0)
        return -5;
    memcpy(frame + bodyStart + avOff, ct, alen);

    size_t allDataEnd = bodyStart + avOff + alen;
    memmove(frame + allDataEnd + SEC_TLV_LEN, frame + allDataEnd, n - allDataEnd);
    frame[allDataEnd]     = SEC_TLV_TAG;
    frame[allDataEnd + 1] = (uint8_t)GOOSE_SEC_SECFIELD_LEN;
    GooseSecPackSecField(tag, GSL_SEC_KEYID, frame + allDataEnd + 2);

    if (ber_set_len(frame + pduStart + 1, used, pduLen + SEC_TLV_LEN) != 0)
        return -6;

    uint16_t l = (uint16_t)((frame[base + 2] << 8) | frame[base + 3]);
    l = (uint16_t)(l + SEC_TLV_LEN + grow);
    frame[base + 2] = (uint8_t)(l >> 8);
    frame[base + 3] = (uint8_t)l;

    g_lastAvAbs = bodyStart + avOff;
    g_lastAvLen  = alen;
    *pLen = n + SEC_TLV_LEN;
    return 0;
}

/* ------------------------------------------------------------------------- */
/* 握手（UDP）                                                                */
/* ------------------------------------------------------------------------- */

static int udp_open(uint16_t port)
{
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0)
        return -1;
    int on = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family      = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    a.sin_port        = htons(port);
    if (bind(fd, (struct sockaddr *)&a, sizeof(a)) < 0)
    {
        fprintf(stderr, "bind udp:%u 失败: %s\n", port, strerror(errno));
        close(fd);
        return -1;
    }
    return fd;
}

static long ms_now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000L + ts.tv_nsec / 1000000L;
}

/* ------------------------------------------------------------------------- */
/* 发布端                                                                     */
/* ------------------------------------------------------------------------- */

static int run_pub(const char *ifname, const char *peerIp,
                   const char *keyPath, const char *certPath, const char *pass,
                   const char *peerCertPath,
                   int totalFrames, int periodMs, int useSec,
                   int fmtV2, int tamperFrame, int dupFrame)
{
    int ret = 1;
    int rawFd = -1, ifIndex = -1, udpFd = -1;
    GoosePublisher pub = NULL;
    LinkedList list = NULL;
    GooseSecSession *sess = NULL;
    /* 握手报文含 DER 证书（数百字节），缓冲区必须留足 */
    uint8_t secBuf[2048];
    size_t  secLen = 0;

    if (!useSec)
        printf("*** --no-sec：不加密，仅走同一条代码路径用于 A/B 对比 ***\n");

    if (useSec)
    {
        sess = GooseSecSessionCreate(keyPath, certPath, pass, peerCertPath);
        if (!sess)
            return 1;
        uint8_t fp[32];
        GooseSecLocalFingerprint(sess, fp);
        printf("本端证书指纹 SHA256=");
        for (int i = 0; i < 32; i++)
            printf("%02x", fp[i]);
        printf("\n");

        /* 主动发起握手：发 HELLO，等 ACK */
        udpFd = udp_open(0);   /* 任意端口 */
        if (udpFd < 0)
            goto done;

        struct sockaddr_in peer;
        memset(&peer, 0, sizeof(peer));
        peer.sin_family = AF_INET;
        peer.sin_port   = htons(HS_PORT);
        if (inet_pton(AF_INET, peerIp, &peer.sin_addr) != 1)
        {
            fprintf(stderr, "对端地址非法: %s\n", peerIp);
            goto done;
        }

        long hsStart = ms_now();
        int  gotAck  = 0;
        for (int attempt = 0; attempt < 10 && !g_stop; attempt++)
        {
            if (GooseSecBuildHello(sess, GOOSE_SEC_MSG_HELLO, secBuf, sizeof(secBuf), &secLen) != 0)
                goto done;
            if (sendto(udpFd, secBuf, secLen, 0, (struct sockaddr *)&peer, sizeof(peer)) < 0)
            {
                fprintf(stderr, "发送 HELLO 失败: %s\n", strerror(errno));
                goto done;
            }
            printf("[握手] 已发送 HELLO（%zu 字节），等待 ACK…\n", secLen);

            for (int w = 0; w < 10; w++)
            {
                fd_set rf;
                FD_ZERO(&rf);
                FD_SET(udpFd, &rf);
                struct timeval tv = {.tv_sec = 0, .tv_usec = 200000};
                if (select(udpFd + 1, &rf, NULL, NULL, &tv) > 0)
                {
                    uint8_t in[1024];
                    ssize_t n = recv(udpFd, in, sizeof(in), 0);
                    if (n > 0 && GooseSecProcessHello(sess, GOOSE_SEC_MSG_ACK, in, (size_t)n) == 0)
                    {
                        gotAck = 1;
                        break;
                    }
                    printf("[握手] 收到报文但校验未通过，继续等待\n");
                }
            }
            if (gotAck)
                break;
        }
        if (!gotAck)
        {
            fprintf(stderr, "❌ 握手失败：未收到有效 ACK\n");
            goto done;
        }
        printf("[握手] ✅ 完成，用时 %ld ms\n", ms_now() - hsStart);
        GooseSecPrintKeyFingerprint(sess, "发布端");
    }

    rawFd = raw_socket_open(ifname, &ifIndex);
    if (rawFd < 0)
        goto done;

    CommParameters comm;
    memset(&comm, 0, sizeof(comm));
    comm.vlanId = 0;
    comm.vlanPriority = 4;
    comm.appId = localAppId();
    comm.dstAddress[0] = LOCAL_MAC_0;
    comm.dstAddress[1] = LOCAL_MAC_1;
    comm.dstAddress[2] = LOCAL_MAC_2;
    comm.dstAddress[3] = LOCAL_MAC_3;
    comm.dstAddress[4] = LOCAL_MAC_4;
    comm.dstAddress[5] = LOCAL_MAC_5;

    /* 重要：libiec61850 的 publishAndDump() 是"发送 + 拷贝缓冲区"
     * （文档原文：Publish a GOOSE message **and** store the sent message）。
     * 它内部会自己把**未加 SEC 的明文帧**发出去，与我们要发的加密帧重复。
     *
     * 处理办法：把库实例建在 lo 上，让它那次重复发送落在回环口，
     * **不污染真实网口**；我们自己的加密帧再按 -i 指定的网口发出。
     *
     * 注意这意味着编码出来的是**不带 VLAN** 的帧（lo 不支持 VLAN）。
     * 对"测量密码学损耗"无影响；生产接入时需要把 SEC 内容改放进 GOOSE PDU
     * 标准的 security[12] 字段，而 libiec61850 1.5.0 没有"只编码不发送"的
     * 接口，那条路需要自行编码 BER 或给库打补丁（详见 README）。 */
    pub = GoosePublisher_createEx(&comm, "lo", false);
    if (!pub)
    {
        fprintf(stderr, "GoosePublisher_createEx 失败\n");
        goto done;
    }
    GoosePublisher_setGoCbRef(pub, (char *)localGocbRef());
    GoosePublisher_setDataSetRef(pub, (char *)DATSET_REF);
    GoosePublisher_setConfRev(pub, 1);
    GoosePublisher_setTimeAllowedToLive(pub, 500);

    list = LinkedList_create();
    if (!list)
        goto done;

    static uint8_t frame[MAX_FRAME];
    int32_t value = 515;
    int sent = 0;

    printf("开始发布（周期 %d ms%s%s）…\n", periodMs, useSec ? (fmtV2 ? "，已加密（v2：数据集密文 + 报文头认证）" : "，已加密（旧格式）") : "",
           (tamperFrame > 0 || dupFrame > 0) ? "，含篡改/重放测试帧" : "");
    long tStart = ms_now();

    while (!g_stop && (totalFrames <= 0 || sent < totalFrames))
    {
        /* v2: allData carries the real value (it is encrypted below); legacy: placeholder 0 */
        int32_t placeholder = fmtV2 ? value : 0;
        LinkedList list2 = LinkedList_create();
        LinkedList_add(list2, MmsValue_newIntegerFromInt32(placeholder));
        int thisValue = placeholder;

        int32_t msgLen = 0;
        if (GoosePublisher_publishAndDump(pub, list2, (char *)frame, &msgLen, MAX_FRAME) != 0)
        {
            LinkedList_destroyDeep(list2, (LinkedListValueDeleteFunction)MmsValue_delete);
            fprintf(stderr, "publishAndDump 失败\n");
            break;
        }
        LinkedList_destroyDeep(list2, (LinkedListValueDeleteFunction)MmsValue_delete);

        /* 值按现场逻辑推进：515 起步、+5、超过 1000 回绕 */
        value += 5;
        if (value > 1000)
            value = 515;

        if (useSec)
        {
            /* ★ 关键：nonce 必须用**帧里真实携带的** stNum/sqNum。
             * 它们的值由 libiec61850 内部维护（每次 publish 自增），
             * 与我们自己另计的计数器并不一致（实测差 1 且持续偏移）。
             * 若用自维护计数，订阅端从帧里重算出的 nonce 就不同，
             * GCM 解密必然失败。因此这里先从编好的帧里把真实值读出来。 */
            size_t fbase = goose_base(frame, (size_t)msgLen);
            size_t fpdu  = fbase + 8;
            size_t sl = 0, ql = 0;
            const uint8_t *stp = goose_find_field(frame + fpdu, (size_t)msgLen - fpdu, 0x85, &sl);
            const uint8_t *sqp = goose_find_field(frame + fpdu, (size_t)msgLen - fpdu, 0x86, &ql);
            if (!stp || !sqp)
            {
                fprintf(stderr, "发布端：无法从帧中读出 stNum/sqNum\n");
                break;
            }
            uint64_t realStNum = ber_int_to_u64(stp, sl);
            uint32_t realSqNum = (uint32_t)ber_int_to_u64(sqp, ql);

            if (fmtV2)
            {
                size_t len = (size_t)msgLen;
                int prc = protect_v2(sess, frame, &len);
                if (prc != 0)
                {
                    fprintf(stderr, "protect_v2 failed rc=%d (frame %d, len %d)\n", prc, sent + 1, msgLen);
                    break;
                }
                msgLen = (int32_t)len;
                if (sent == 0)
                    printf("[v2] frame 1: %d bytes, allData ciphertext %zu bytes at offset %zu\n",
                           (int)len, g_lastAvLen, g_lastAvAbs);
                if (tamperFrame > 0 && sent + 1 == tamperFrame && g_lastAvLen > 1)
                {
                    frame[g_lastAvAbs + 1] ^= 0xFF;
                    printf("[tamper] frame %d: one allData ciphertext byte flipped (value %d)\n", sent + 1, thisValue);
                }
            }
            else
            {
            /* 把真实值编码成 4 字节大端，加密，再把 ct+tag 追加到帧尾 */
            uint8_t plain[SEC_CT_LEN];
            plain[0] = (uint8_t)((value >> 24) & 0xFF);
            plain[1] = (uint8_t)((value >> 16) & 0xFF);
            plain[2] = (uint8_t)((value >> 8) & 0xFF);
            plain[3] = (uint8_t)(value & 0xFF);

            uint8_t ct[SEC_CT_LEN];
            uint8_t tag[GOOSE_SEC_TAG_LEN];
            if (GooseSecSeal(sess, realStNum, realSqNum, plain, SEC_CT_LEN, ct, tag) != 0)
                break;

            uint8_t sf[GOOSE_SEC_SECFIELD_LEN];
            GooseSecPackSecField(tag, 1, sf);

            size_t base = (size_t)msgLen;
            if (base + SEC_TOTAL > MAX_FRAME)
                break;
            /* 写入 SEC：前 19 字节是 ver|keyId|tag，随后紧跟 4 字节密文 */
            memcpy(frame + base, sf, GOOSE_SEC_SECFIELD_LEN);
            memcpy(frame + base + SEC_OFF_CT, ct, SEC_CT_LEN);

            /* 更新 length 字段：覆盖 APPID..帧尾，即原值 + SEC_TOTAL
             * （偏移必须动态算，见 goose_base） */
            size_t lb = goose_base(frame, (size_t)msgLen) + 2;
            uint16_t l = ((uint16_t)frame[lb] << 8) | frame[lb + 1];
            l = (uint16_t)(l + SEC_TOTAL);
            frame[lb]     = (uint8_t)(l >> 8);
            frame[lb + 1] = (uint8_t)(l & 0xFF);

            msgLen = (int32_t)(base + SEC_TOTAL);
            }
        }
        if (dupFrame > 0 && sent + 1 == dupFrame)
        {
            /* replay: the same protected frame is sent twice back-to-back */
            if (raw_send(rawFd, ifIndex, frame, (size_t)msgLen) == 0)
                printf("[dup] frame %d sent twice (value %d)\n", sent + 1, thisValue);
        }

        if (raw_send(rawFd, ifIndex, frame, (size_t)msgLen) != 0)
        {
            fprintf(stderr, "发送失败: %s\n", strerror(errno));
            break;
        }

        sent++;
        if ((sent % 200) == 0)
            printf("  已发送 %d 帧，最新值 %d\n", sent, value);

        /* 简单节拍 */
        long next = ms_now();
        (void)next;
        Thread_sleep(periodMs);
    }

    printf("\n共发送 %d 帧，耗时 %ld ms\n", sent, ms_now() - tStart);
    if (useSec)
        GooseSecReportAll(sess, "发布端");
    ret = 0;

done:
    if (list)
        LinkedList_destroy(list);
    if (pub)
        GoosePublisher_destroy(pub);
    if (rawFd >= 0)
        close(rawFd);
    if (udpFd >= 0)
        close(udpFd);
    if (sess)
        GooseSecSessionDestroy(sess);
    return ret;
}

/* ------------------------------------------------------------------------- */
/* 订阅端                                                                     */
/* ------------------------------------------------------------------------- */

static int run_sub(const char *ifname, const char *keyPath, const char *certPath,
                   const char *pass, const char *peerCertPath,
                   int totalFrames, int useSec, int verbose)
{
    int ret = 1;
    int rawFd = -1, ifIndex = -1, udpFd = -1;
    GooseSecSession *sess = NULL;

    if (raw_set_promisc(ifname) != 0)
        printf("⚠ 未能设置混杂模式（需要 CAP_NET_ADMIN），继续尝试\n");

    udpFd = udp_open(HS_PORT);
    if (udpFd < 0)
        return 1;

    if (useSec)
    {
        sess = GooseSecSessionCreate(keyPath, certPath, pass, peerCertPath);
        if (!sess)
            return 1;

        printf("等待发布端握手（HELLO）…\n");
        long hsStart = ms_now();
        int  ok = 0;
        while (!g_stop && !ok)
        {
            uint8_t in[1024];
            struct sockaddr_in from;
            socklen_t          fl = sizeof(from);
            ssize_t n = recvfrom(udpFd, in, sizeof(in), 0, (struct sockaddr *)&from, &fl);
            if (n <= 0)
                continue;

            if (GooseSecProcessHello(sess, GOOSE_SEC_MSG_HELLO, in, (size_t)n) == 0)
            {
                uint8_t out[1024];
                size_t  outLen = 0;
                if (GooseSecBuildHello(sess, GOOSE_SEC_MSG_ACK, out, sizeof(out), &outLen) != 0)
                    continue;
                /* 回 ACK 到报文来源地址（不能用未初始化的地址） */
                if (sendto(udpFd, out, outLen, 0, (struct sockaddr *)&from, fl) < 0)
                {
                    fprintf(stderr, "回 ACK 失败: %s\n", strerror(errno));
                    continue;
                }
                ok = 1;
            }
            else
            {
                printf("[握手] HELLO 校验未通过，继续等待\n");
            }
        }
        if (!ok)
            goto done;
        printf("[握手] ✅ 完成，用时 %ld ms\n", ms_now() - hsStart);
        GooseSecPrintKeyFingerprint(sess, "订阅端");
    }

    rawFd = raw_socket_open(ifname, &ifIndex);
    if (rawFd < 0)
        goto done;

    static uint8_t frame[MAX_FRAME];
    int      rx = 0, badTag = 0, replay = 0, nonGoose = 0;
    int      totalRx = 0, wrongEth = 0, wrongApp = 0, noStSq = 0, tooShort = 0;
    int32_t  lastValue = -1;
    long     tStart = ms_now();

    printf("开始接收%s…\n", useSec ? "（解密+验签）" : "");

    while (!g_stop && (totalFrames <= 0 || rx < totalFrames))
    {
        ssize_t n = recv(rawFd, frame, sizeof(frame), 0);
        if (n < 0)
        {
            if (errno == EINTR)
                continue;
            fprintf(stderr, "recv 失败: %s\n", strerror(errno));
            break;
        }

        /* 只认 GOOSE */
        totalRx++;
        if (verbose && totalRx <= 3)
        {
            printf("  [调试] 收到 %zd 字节: ", n);
            for (int i = 0; i < (n < 48 ? (int)n : 48); i++)
                printf("%02x ", frame[i]);
            printf("\n");
        }

        size_t base = goose_base(frame, (size_t)n);
        if ((size_t)n < base + 8 + 3)
        {
            tooShort++;
            continue;
        }
        if ((((uint16_t)frame[base - 2] << 8) | frame[base - 1]) != GOOSE_ETHERTYPE)
        {
            wrongEth++;
            continue;
        }
        uint16_t appid = ((uint16_t)frame[base] << 8) | frame[base + 1];
        if (appid != localAppId())
        {
            wrongApp++;
            continue;
        }
        const size_t pduOff = base + 8;   /* APPID(2)+len(2)+reserved(4) */

        size_t pduEnd = (size_t)n;
        uint8_t ct[SEC_CT_LEN];
        uint8_t tag[GOOSE_SEC_TAG_LEN];
        int32_t value = 0;

        if (useSec)
        {
            if ((size_t)n < pduOff + SEC_TOTAL)
            {
                nonGoose++;
                continue;
            }
            const uint8_t *sec = frame + (size_t)n - SEC_TOTAL;

            uint16_t keyId = 0;
            if (GooseSecUnpackSecField(sec, SEC_TOTAL, tag, &keyId) != 0)
            {
                /* 没有有效 SEC 区块的帧（例如库自己重复发出的明文帧）直接忽略。
                 * 不逐帧打日志，否则会把日志涞没。 */
                nonGoose++;
                continue;
            }
            memcpy(ct, sec + SEC_OFF_CT, SEC_CT_LEN);
            pduEnd = (size_t)n - SEC_TOTAL;

            /* 从 GOOSE 头部取 stNum/sqNum 构造 nonce */
            size_t sl = 0, ql = 0;
            const uint8_t *st = goose_find_field(frame + pduOff, pduEnd - pduOff, 0x85, &sl);
            const uint8_t *sq = goose_find_field(frame + pduOff, pduEnd - pduOff, 0x86, &ql);
            if (!st || !sq)
            {
                noStSq++;
                if (verbose && noStSq <= 2)
                    printf("  [调试] 未找到 stNum(0x85)/sqNum(0x86)：st=%p sq=%p "
                           "PDU 长度=%zu PDU前几字节=%02x %02x %02x\n",
                           (void *)st, (void *)sq, pduEnd - pduOff,
                           frame[pduOff], frame[pduOff + 1], frame[pduOff + 2]);
                nonGoose++;
                continue;
            }
            uint64_t stNum = ber_int_to_u64(st, sl);
            uint32_t sqNum = (uint32_t)ber_int_to_u64(sq, ql);

            uint8_t plain[SEC_CT_LEN];
            int rc = GooseSecOpen(sess, stNum, sqNum, ct, SEC_CT_LEN, tag, plain);
            if (rc == -2)
            {
                replay++;
                continue;
            }
            if (rc != 0)
            {
                badTag++;
                continue;   /* fail-closed：验签失败绝不使用该值 */
            }

            value = (int32_t)(((uint32_t)plain[0] << 24) | ((uint32_t)plain[1] << 16) |
                              ((uint32_t)plain[2] << 8) | (uint32_t)plain[3]);
        }
        else
        {
            size_t vl = 0;
            const uint8_t *ad = goose_find_field(frame + pduOff, pduEnd - pduOff, 0xAB, &vl);
            (void)ad;   /* 未加密模式不做解密，仅计数 */
        }

        rx++;
        lastValue = value;
        if (verbose && (rx % 200) == 0)
            printf("  已接收 %d 帧，最新值 %d\n", rx, value);
    }

    printf("\n共接收 %d 帧，耗时 %ld ms\n", rx, ms_now() - tStart);
    printf("  本次循环收到报文总数: %d\n", totalRx);
    printf("  被丢弃: 以太网类型不符 %d, APPID 不符 %d, 帧太短 %d, 找不到 stNum/sqNum %d\n",
           wrongEth, wrongApp, tooShort, noStSq);
    printf("  验签失败丢弃: %d   重放丢弃: %d   其他非本协议帧: %d\n", badTag, replay, nonGoose);
    if (rx > 0)
        printf("  最后一帧值: %d\n", lastValue);

    if (useSec)
        GooseSecReportAll(sess, "订阅端");
    ret = 0;

done:
    if (rawFd >= 0)
        close(rawFd);
    if (udpFd >= 0)
        close(udpFd);
    if (sess)
        GooseSecSessionDestroy(sess);
    return ret;
}

/* ------------------------------------------------------------------------- */

static void usage(const char *argv0)
{
    printf("用法:\n");
    printf("  %s keygen <前缀> <CN>            生成身份（<前缀>.key / <前缀>.crt）\n", argv0);
    printf("  %s sub -i <网口> --key K --cert C [--peer-cert P] [-n 帧数] [-v] [--no-sec]\n", argv0);
    printf("  %s pub -i <网口> -d <对端IP> --key K --cert C [--peer-cert P] [-n 帧数] [-p 周期ms] [--no-sec]\n", argv0);
    printf("\n");
    printf("  --no-sec   不加密，用于测量密码学的净损耗（A/B 对比）\n");
    printf("  --rt N     以 SCHED_FIFO 优先级 N 运行并锁定内存（接收端建议 60~80）\n");
    printf("  --pass S   私钥口令（可省略，改用环境变量 GOOSE_KEY_PASS）\n");
    printf("\n");
    printf("私有口令优先取 --pass，缺失时回退到环境变量 GOOSE_KEY_PASS。\n");
    printf("推荐用环境变量：命令行口令会出现在 ps 输出里。\n");
    printf("私钥不以明文落盘（GSKEY1 信封 = PBKDF2-HMAC-SHA256 + AES-256-GCM）。\n");
}

int main(int argc, char **argv)
{
    /* 输出改为行缓冲：否则重定向到文件时 printf 会被块缓冲，
     * 进程还在运行就看不到任何日志（排查时极易误判）。 */
    setvbuf(stdout, NULL, _IOLBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);

    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    if (argc < 2)
    {
        usage(argv[0]);
        return 2;
    }

    if (strcmp(argv[1], "keygen") == 0)
    {
        if (argc < 4)
        {
            usage(argv[0]);
            return 2;
        }
        char keyPath[256], crtPath[256];
        snprintf(keyPath, sizeof(keyPath), "%s.key", argv[2]);
        snprintf(crtPath, sizeof(crtPath), "%s.crt", argv[2]);
        /* 与 SSH 一致：私钥必须口令加密落盘，不允许明文 */
        const char *kgPass = getenv("GOOSE_KEY_PASS");
        if (!kgPass || !kgPass[0])
        {
            fprintf(stderr, "请设置环境变量 GOOSE_KEY_PASS 作为私钥口令\n");
            fprintf(stderr, "（与 SSH 一致：私钥不以明文落盘）\n");
            return 2;
        }
        if (GooseSecGenerateIdentity(keyPath, crtPath, argv[3], kgPass) != 0)
        {
            fprintf(stderr, "生成身份失败\n");
            return 1;
        }
        printf("已生成身份（私钥已口令加密）：\n  私钥 %s (0600, 加密)\n  证书 %s\n", keyPath, crtPath);
        return 0;
    }

    const char *mode = argv[1];
    if (strcmp(mode, "pub") != 0 && strcmp(mode, "sub") != 0)
    {
        usage(argv[0]);
        return 2;
    }

    const char *ifname = "eth1";
    const char *peerIp = NULL;
    const char *keyPath = NULL, *certPath = NULL, *peerCert = NULL, *pass = NULL;
    int frames = 0, period = 20, verbose = 0, useSec = 1, rtPrio = 0;
    int fmtV2 = 0, tamperFrame = 0, dupFrame = 0;

    /* 与 keygen 保持一致：缺失 --pass 时回退到环境变量。
     * 环境变量方式可以避免口令出现在 ps 的命令行里（同 SSH 的做法）。 */
    pass = getenv("GOOSE_KEY_PASS");

    for (int i = 2; i < argc; i++)
    {
        if (!strcmp(argv[i], "-i") && i + 1 < argc)
            ifname = argv[++i];
        else if (!strcmp(argv[i], "-d") && i + 1 < argc)
            peerIp = argv[++i];
        else if (!strcmp(argv[i], "--key") && i + 1 < argc)
            keyPath = argv[++i];
        else if (!strcmp(argv[i], "--cert") && i + 1 < argc)
            certPath = argv[++i];
        else if (!strcmp(argv[i], "--peer-cert") && i + 1 < argc)
            peerCert = argv[++i];
        else if (!strcmp(argv[i], "--pass") && i + 1 < argc)
            pass = argv[++i];
        else if (!strcmp(argv[i], "-n") && i + 1 < argc)
            frames = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-p") && i + 1 < argc)
            period = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-v"))
            verbose = 1;
        else if (!strcmp(argv[i], "--no-sec"))
            useSec = 0;
        else if (!strcmp(argv[i], "--rt") && i + 1 < argc)
            rtPrio = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--v2"))
            fmtV2 = 1;
        else if (!strcmp(argv[i], "--tamper") && i + 1 < argc)
            tamperFrame = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--dup") && i + 1 < argc)
            dupFrame = atoi(argv[++i]);
        else
        {
            fprintf(stderr, "未知参数: %s\n", argv[i]);
            usage(argv[0]);
            return 2;
        }
    }

    if (useSec && (!keyPath || !certPath))
    {
        fprintf(stderr, "启用安全时必须提供 --key 与 --cert\n");
        return 2;
    }
    if (useSec && (!pass || !pass[0]))
    {
        /* 与 SSH 一样：私钥必须以口令保护，不允许明文私钥 */
        fprintf(stderr, "启用安全时必须提供私钥口令："
                        "--pass <口令> 或环境变量 GOOSE_KEY_PASS\n");
        return 2;
    }

    if (rtPrio > 0)
    {
        printf("实时化设置（优先级 %d）：\n", rtPrio);
        if (!setup_rt(rtPrio))
            printf("  （部分设置未生效，继续运行，但抖动可能偏大）\n");
    }

    if (strcmp(mode, "pub") == 0)
    {
        if (!peerIp)
        {
            fprintf(stderr, "发布端需要 -d <对端IP> 用于握手\n");
            return 2;
        }
        return run_pub(ifname, peerIp, keyPath, certPath, pass, peerCert, frames, period, useSec, fmtV2, tamperFrame, dupFrame);
    }
    return run_sub(ifname, keyPath, certPath, pass, peerCert, frames, useSec, verbose);
}
