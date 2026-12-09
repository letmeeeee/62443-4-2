#!/usr/bin/env python3
"""Derive goose_sec_proto_v2.c from the original prototype tool (unchanged on disk):
   --v2       new per-frame format = the product's own TX protection (allData ciphertext, header as AAD,
              security field [12] inside the PDU), real value carried in allData
   --tamper N flip one byte of the allData ciphertext in frame N
   --dup N    send frame N twice (replay)
usage: mk_v2.py <original goose_sec_proto.c> <out goose_sec_proto_v2.c>"""
import sys

src, dst = sys.argv[1], sys.argv[2]
t = open(src, encoding="utf-8").read()


def rep(old, new, count=1):
    global t
    assert t.count(old) == count, "expected %d match(es) for: %s" % (count, old[:60])
    t = t.replace(old, new)


# 1. constants
rep("#define SEC_TOTAL    (GOOSE_SEC_SECFIELD_LEN + SEC_CT_LEN)   /* 19 + 4 = 23 */\n",
    "#define SEC_TOTAL    (GOOSE_SEC_SECFIELD_LEN + SEC_CT_LEN)   /* 19 + 4 = 23 */\n"
    "\n"
    "/* ---- v2: the product's per-frame format (goose_sec_link.c GooseSecLinkPublish) ---- */\n"
    "#define SEC_TLV_TAG   0x9C                                 /* security[12] */\n"
    "#define SEC_TLV_LEN   (GOOSE_SEC_SECFIELD_LEN + 2)          /* TLV header + 19 */\n"
    "#define GSL_MAX_DATA  1024\n"
    "#define GSL_SEC_KEYID 1\n"
    "static size_t g_lastAvAbs = 0, g_lastAvLen = 0;              /* for --tamper */\n")

# 2. helpers after ber_int_to_u64
anchor = "static uint64_t ber_int_to_u64(const uint8_t *p, size_t len)\n{\n    uint64_t v = 0;\n    for (size_t i = 0; i < len; i++)\n        v = (v << 8) | p[i];\n    return v;\n}\n"
rep(anchor, anchor + r'''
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
''')

# 3. run_pub signature
rep("                   const char *peerCertPath,\n                   int totalFrames, int periodMs, int useSec)\n",
    "                   const char *peerCertPath,\n                   int totalFrames, int periodMs, int useSec,\n"
    "                   int fmtV2, int tamperFrame, int dupFrame)\n")

# 4. real value in allData under v2
rep("        /* allData 放占位 0 —— 旧接收方看到的是安全的 0 而非密文 */\n        int32_t placeholder = 0;\n",
    "        /* v2: allData carries the real value (it is encrypted below); legacy: placeholder 0 */\n"
    "        int32_t placeholder = fmtV2 ? value : 0;\n")
rep("        LinkedList_add(list2, MmsValue_newIntegerFromInt32(placeholder));\n",
    "        LinkedList_add(list2, MmsValue_newIntegerFromInt32(placeholder));\n"
    "        int thisValue = placeholder;\n")

# 5. v2 / legacy branch + tamper / dup
rep("            /* 把真实值编码成 4 字节大端，加密，再把 ct+tag 追加到帧尾 */\n            uint8_t plain[SEC_CT_LEN];\n",
    "            if (fmtV2)\n"
    "            {\n"
    "                size_t len = (size_t)msgLen;\n"
    "                int prc = protect_v2(sess, frame, &len);\n"
    "                if (prc != 0)\n"
    "                {\n"
    "                    fprintf(stderr, \"protect_v2 failed rc=%d (frame %d, len %d)\\n\", prc, sent + 1, msgLen);\n"
    "                    break;\n"
    "                }\n"
    "                msgLen = (int32_t)len;\n"
    "                if (sent == 0)\n"
    "                    printf(\"[v2] frame 1: %d bytes, allData ciphertext %zu bytes at offset %zu\\n\",\n"
    "                           (int)len, g_lastAvLen, g_lastAvAbs);\n"
    "                if (tamperFrame > 0 && sent + 1 == tamperFrame && g_lastAvLen > 1)\n"
    "                {\n"
    "                    frame[g_lastAvAbs + 1] ^= 0xFF;\n"
    "                    printf(\"[tamper] frame %d: one allData ciphertext byte flipped (value %d)\\n\", sent + 1, thisValue);\n"
    "                }\n"
    "            }\n"
    "            else\n"
    "            {\n"
    "            /* 把真实值编码成 4 字节大端，加密，再把 ct+tag 追加到帧尾 */\n"
    "            uint8_t plain[SEC_CT_LEN];\n")
rep("            msgLen = (int32_t)(base + SEC_TOTAL);\n        }\n",
    "            msgLen = (int32_t)(base + SEC_TOTAL);\n"
    "            }\n"
    "        }\n"
    "        if (dupFrame > 0 && sent + 1 == dupFrame)\n"
    "        {\n"
    "            /* replay: the same protected frame is sent twice back-to-back */\n"
    "            if (raw_send(rawFd, ifIndex, frame, (size_t)msgLen) == 0)\n"
    "                printf(\"[dup] frame %d sent twice (value %d)\\n\", sent + 1, thisValue);\n"
    "        }\n")
rep("    printf(\"开始发布（周期 %d ms%s）…\\n\", periodMs, useSec ? \"，已加密\" : \"\");\n",
    "    printf(\"开始发布（周期 %d ms%s%s）…\\n\", periodMs, useSec ? (fmtV2 ? \"，已加密（v2：数据集密文 + 报文头认证）\" : \"，已加密（旧格式）\") : \"\",\n"
    "           (tamperFrame > 0 || dupFrame > 0) ? \"，含篡改/重放测试帧\" : \"\");\n")

# 6. options
rep("    int frames = 0, period = 20, verbose = 0, useSec = 1, rtPrio = 0;\n",
    "    int frames = 0, period = 20, verbose = 0, useSec = 1, rtPrio = 0;\n"
    "    int fmtV2 = 0, tamperFrame = 0, dupFrame = 0;\n")
rep("        else if (!strcmp(argv[i], \"--rt\") && i + 1 < argc)\n            rtPrio = atoi(argv[++i]);\n",
    "        else if (!strcmp(argv[i], \"--rt\") && i + 1 < argc)\n            rtPrio = atoi(argv[++i]);\n"
    "        else if (!strcmp(argv[i], \"--v2\"))\n            fmtV2 = 1;\n"
    "        else if (!strcmp(argv[i], \"--tamper\") && i + 1 < argc)\n            tamperFrame = atoi(argv[++i]);\n"
    "        else if (!strcmp(argv[i], \"--dup\") && i + 1 < argc)\n            dupFrame = atoi(argv[++i]);\n")
rep("        return run_pub(ifname, peerIp, keyPath, certPath, pass, peerCert, frames, period, useSec);\n",
    "        return run_pub(ifname, peerIp, keyPath, certPath, pass, peerCert, frames, period, useSec, fmtV2, tamperFrame, dupFrame);\n")

# header note
first = t.index("#include <stdio.h>")
t = t[:first] + "/* goose_sec_proto_v2: derived from tests/goose_sec_proto.c (2026-09-15) for the certificate test with captures.\n" \
    " * Adds --v2 (product per-frame format), --tamper N, --dup N. Legacy behaviour is unchanged when --v2 is not given. */\n" + t[first:]
open(dst, "w", encoding="utf-8", newline="\n").write(t)
print("written", dst, len(t), "bytes")
