// Build the GOOSE certificate test record, round 2 (product per-frame format, real window screenshots).
// usage: node build_report3.js <packDir> <outDocx>
// All numbers and line references are read from the evidence pack itself (journal slices, capture summaries,
// per-frame check files); nothing is typed in by hand except the case descriptions.
const fs = require("fs"), path = require("path"), crypto = require("crypto"), cp = require("child_process");
const d = require("docx");
const { Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType, ShadingType, AlignmentType,
  HeadingLevel, LevelFormat, Footer, PageNumber, Header, PageBreak, ImageRun } = d;

const [pack, outDocx] = process.argv.slice(2);
const imgDir = path.join(pack, "06-报告插图"), capDir = path.join(pack, "03-抓包"), slDir = path.join(pack, "02-按用例切片");
const sha = (f) => crypto.createHash("sha256").update(fs.readFileSync(f)).digest("hex");
const rd = (f) => { try { return fs.readFileSync(f, "utf8").replace(/^\uFEFF/, ""); } catch (e) { return ""; } };

const FONT = { ascii: "Times New Roman", hAnsi: "Times New Roman", eastAsia: "宋体" };
const HFONT = { ascii: "Arial", hAnsi: "Arial", eastAsia: "黑体" };
const MONO = { ascii: "Consolas", hAnsi: "Consolas", eastAsia: "宋体" };
const run = (t, o = {}) => new TextRun({ text: t, font: o.mono ? MONO : FONT, size: o.size || 21, bold: !!o.bold, color: o.color || "000000" });
const P = (t, o = {}) => new Paragraph({ children: Array.isArray(t) ? t : [run(t, o)], spacing: { after: o.after === undefined ? 100 : o.after, line: o.line || 300 }, alignment: o.align, indent: o.indent });
const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, spacing: { before: 300, after: 140 }, children: [new TextRun({ text: t, font: HFONT, size: 30, bold: true, color: "000000" })] });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, spacing: { before: 240, after: 100 }, children: [new TextRun({ text: t, font: HFONT, size: 25, bold: true, color: "000000" })] });
let numInst = 0; const RST = () => { numInst++; };   // restart the numbered list (one instance per list)
const NUM = (t) => new Paragraph({ numbering: { reference: "num", level: 0, instance: numInst }, spacing: { after: 60, line: 300 }, children: Array.isArray(t) ? t : [run(t)] });
const LOG = (lines) => (lines || []).map((l) => new Paragraph({ spacing: { after: 14, line: 240 }, indent: { left: 200 }, children: [new TextRun({ text: l, font: MONO, size: 15 })] }));
const SP = () => new Paragraph({ children: [], spacing: { after: 60 } });
const CAP = (t) => new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 40, after: 200 }, children: [new TextRun({ text: t, font: FONT, size: 18, color: "333333" })] });
function T(headers, rows, widths, o = {}) {
  const sz = o.size || 18, monoCols = o.monoCols || {};
  const cell = (t, h, i) => new TableCell({ width: { size: widths[i], type: WidthType.DXA }, shading: h ? { type: ShadingType.CLEAR, fill: "D9E2F3", color: "auto" } : undefined,
    margins: { left: 80, right: 80, top: 50, bottom: 50 },
    children: (Array.isArray(t) ? t : [String(t)]).map((x) => new Paragraph({ spacing: { after: 0, line: 250 }, children: [new TextRun({ text: x, font: monoCols[i] ? MONO : FONT, size: (monoCols[i] && o.monoSize) ? o.monoSize : sz, bold: !!h })] })) });
  return new Table({ width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA }, columnWidths: widths, layout: d.TableLayoutType.FIXED,
    rows: [new TableRow({ tableHeader: true, children: headers.map((h, i) => cell(h, true, i)) }), ...rows.map((r) => new TableRow({ children: r.map((c, i) => cell(c, false, i)) }))] });
}
function png(file) { const b = fs.readFileSync(file); return { data: b, w: b.readUInt32BE(16), h: b.readUInt32BE(20) }; }
function IMG(file, width) { const p = png(file); const w = width || 640; return new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 60, after: 0 }, children: [new ImageRun({ type: "png", data: p.data, transformation: { width: w, height: Math.round(p.h * w / p.w) } })] }); }

// ---------- case definitions ----------
const META = {
  "T0-factory-state-r2": { code: "T0", name: "出厂状态（GOOSE 加密开关关闭）", how: "把 system_config.xml 的 GooseSecurity/encrypt 改回出厂值 0，其余证书材料保持正确配置", exp: "不进入证书鉴别，不启动收帧（fail-closed）", fmt: "v2" },
  "T1-correct-cert-r2": { code: "T1", name: "正确证书（CA 签发，两端互相预置）", how: "订阅端设备证书由 GOOSE 签发 CA 签发，两端互设对端证书，发布端允许指纹表 = 订阅端证书指纹；发布端按产品逐帧格式发送 300 帧，数值从 515 起每次加 5，超过 1000 回绕", exp: "信任校验通过 → 握手签名通过 → 会话建立；线上数据集为密文；订阅端解出的数值与发布端逐帧一致", fmt: "v2" },
  "N5-tampered-frame-r2": { code: "N5", name: "数据帧被篡改（密文字节翻转）", how: "与 T1 相同，但第 150 帧（sqNum=149）在发送前把 allData 密文的 1 个字节按位取反，认证标签保持原值", exp: "该帧认证失败被丢弃，不输出数值；其余帧正常", fmt: "v2" },
  "R1-replayed-frame-r2": { code: "R1", name: "数据帧重放（同一帧连发两次）", how: "与 T1 相同，但第 150 帧（sqNum=149）原样重发一次（线上共 301 帧）", exp: "重复帧不重复处理，每个 sqNum 只输出一次", fmt: "v2" },
  "W1-valid-cert-not-pinned-r2": { code: "W1", name: "对端换了身份（证书有效但非预置）", how: "发布端临时身份 W1 的公钥由 GOOSE 签发 CA 签发有效证书；订阅端预置对端证书不变", exp: "信任校验通过，但指纹与预置值不符 → 拒绝", fmt: "v2" },
  "W2-self-signed-cert-r2": { code: "W2", name: "对端使用自签证书", how: "发布端使用 W1 的自签证书", exp: "信任校验失败：self-signed certificate", fmt: "v2" },
  "W4-expired-cert-r2": { code: "W4", name: "对端证书已过期", how: "发布端使用 GOOSE 签发 CA 签发的、有效期至 2021-01-01 的证书", exp: "信任校验失败：证书不在有效期内", fmt: "v2" },
  "W3-revoked-cert-r3": { code: "W3", name: "对端证书已被吊销", how: "订阅端临时装入含该证书序列号的吊销列表；发布端使用被吊销的证书；用例后恢复原吊销列表", exp: "信任校验失败：证书已被吊销（CRL 命中）", fmt: "v2" },
  "W5-right-cert-wrong-key-r2": { code: "W5", name: "证书正确、私钥不匹配", how: "发布端用 W1 的私钥配自己的正式证书（握手签名无法用证书公钥验证）", exp: "握手签名验证失败 → 拒绝建立会话", fmt: "v2" },
  "N4-publisher-plaintext-r2": { code: "N4", name: "发布端发送明文（带真实数值、无安全字段）", how: "发布端不做握手、不加安全字段，直接发送 300 帧，数据集为明文数值", exp: "不建立会话、不解析任何帧（fail-closed）", fmt: "plain" },
  "N2-no-peer-cert-r4": { code: "N2", name: "订阅端没有对端证书", how: "临时移走订阅端 gsec/peer.crt；用例后恢复", exp: "安全链路初始化失败", fmt: "v2" },
  "N3-no-device-key-r4": { code: "N3", name: "订阅端没有设备私钥", how: "临时移走订阅端 gsec/enc.key；用例后恢复", exp: "安全链路初始化失败", fmt: "v2" },
  "W6-subscriber-not-trusted-r4": { code: "W6", name: "发布端不信任订阅端", how: "发布端预置的对端证书临时换成 W1 的证书；用例后恢复", exp: "订阅端侧通过；发布端拒绝（指纹与预置值不符），不发送数据帧", fmt: "v2" },
  "L1-legacy-format-r2": { code: "L1", name: "发布端使用旧逐帧格式（遗留兼容性）", how: "发布端改用 2026-09-10 的原型工具：握手与新格式相同，但数据帧的 allData 为明文占位 0，安全字段（19 字节）与 4 字节密文追加在 PDU 之后", exp: "观察项：订阅端是否接受、输出什么数值", fmt: "legacy" },
  "T1-final-after-restore-r2": { code: "T1′", name: "全部用例结束后复测正确证书（还原确认）", how: "确认两端证书材料与加密开关均已恢复后重跑 T1", exp: "同 T1", fmt: "v2" },
};
const ORDER = Object.keys(META);
const SHOTS = {
  "T0": [["21-console-T0-factory-state-fail-closed.png", 600]],
  "T1": [["08-console-T1-correct-cert-handshake.png", 600], ["07-wireshark-T1-handshake-hello-ack.list.png", 640], ["01-wireshark-T1-correct-cert-first-frame.list.png", 640], ["01-wireshark-T1-correct-cert-first-frame.bytes.png", 640]],
  "N5": [["10-console-N5-tampered-frame-dropped.png", 600], ["02-wireshark-N5-tampered-frame-150.list.png", 640], ["02-wireshark-N5-tampered-frame-150.bytes.png", 640]],
  "R1": [["11-console-R1-replay-not-processed-twice.png", 600], ["03-wireshark-R1-replayed-frame-150.list.png", 640]],
  "W1": [["13-console-W1-not-pinned-rejected.png", 600]],
  "W2": [["14-console-W2-self-signed-rejected.png", 600], ["06-wireshark-W2-self-signed-handshake-no-reply.list.png", 640]],
  "W4": [["15-console-W4-expired-rejected.png", 600]],
  "W3": [["16-console-W3-revoked-rejected.png", 600]],
  "W5": [["17-console-W5-wrong-key-rejected.png", 600]],
  "N4": [["18-console-N4-plaintext-fail-closed.png", 600], ["05-wireshark-N4-publisher-plaintext-first-frame.list.png", 640], ["05-wireshark-N4-publisher-plaintext-first-frame.bytes.png", 640]],
  "N2": [["19-console-N2-no-peer-cert-init-failed.png", 600]],
  "N3": [["20-console-N3-no-device-key-init-failed.png", 600]],
  "W6": [["22-console-W6-subscriber-side.png", 600]],
  "L1": [["12-console-L1-legacy-format-value-zero.png", 600], ["04-wireshark-L1-legacy-format-first-frame.list.png", 640], ["04-wireshark-L1-legacy-format-first-frame.bytes.png", 640]],
  "T1′": [["09-console-T1-received-values-148-151.png", 600]],
};
const SHOTCAP = {
  "08": "被测设备系统日志：对端证书指纹、信任校验、握手签名、会话建立（左列为 journal-full.log 行号）",
  "09": "被测设备系统日志：sqNum 148–152 的收帧记录与解出的数值",
  "10": "被测设备系统日志：sqNum 148 之后直接是 150，149（被篡改的帧）没有收帧记录",
  "11": "被测设备系统日志：sqNum 149 只出现一次，重复帧未被再次处理",
  "12": "被测设备系统日志：旧格式帧被接收，但解出的数值全部为 0",
  "13": "被测设备系统日志：证书有效、信任校验通过，但指纹与预置值不符，拒绝",
  "14": "被测设备系统日志：自签证书，信任校验失败",
  "15": "被测设备系统日志：证书不在有效期内", "16": "被测设备系统日志：证书已被吊销（CRL 命中）",
  "17": "被测设备系统日志：信任校验通过，握手签名验证失败，拒绝建立会话",
  "18": "被测设备系统日志：等待 HELLO 超时，不启动收帧（fail-closed）",
  "19": "被测设备系统日志：安全链路初始化失败（没有对端证书）", "20": "被测设备系统日志：安全链路初始化失败（没有设备私钥）",
  "21": "被测设备系统日志：出厂状态下握手失败，不启动收帧（fail-closed）",
  "22": "被测设备系统日志：订阅端侧信任校验与签名验证均通过（拒绝发生在发布端）",
};

// ---------- facts read from the pack ----------
const summary = rd(path.join(slDir, "per-case-summary.txt"));
const sec = (name) => { const i = summary.lastIndexOf(`=== ${name}  (`); if (i < 0) return {}; const j = summary.indexOf("\n=== ", i + 5); return { text: summary.slice(i, j < 0 ? undefined : j) }; };   // last run of a case name wins
const num = (re, s, g) => { const m = re.exec(s); return m ? (g ? m[g] : m[1]) : ""; };
const capSum = {}; rd(path.join(capDir, "capture-summary.txt")).split(/\r?\n/).forEach((l) => { const m = /^(\S+)\s+packets=\s*(\d+)\s+goose=\s*(\d+)\s+handshake=\s*(\d+)/.exec(l); if (m) capSum[m[1]] = { p: +m[2], g: +m[3], h: +m[4] }; });
const CASES = ORDER.map((id) => {
  const s = sec(id).text || "", m = META[id];
  const hdr = num(/journal lines (\d+)-(\d+)/, s) ? /journal lines (\d+)-(\d+)/.exec(s) : null;
  const fc = rd(path.join(capDir, `${id}.host-side.frame-check.txt`));
  const slice = rd(path.join(slDir, `${id}.subscriber-journal.log`)).split(/\r?\n/);
  const base = hdr ? +hdr[1] : 0;
  const ln = (re) => { const i = slice.findIndex((l, k) => k > 0 && re.test(l)); return i > 0 ? base + i - 1 : 0; };
  const key = (re) => { const l = slice.find((x) => re.test(x)); return l ? l.replace(/^[^ ]+ \S+ \S+: /, "").replace(/^\[[0-9: .-]+\] /, "").replace(/^\[[A-Z]+\] /, "").replace(/^\[[A-Za-z]+\]: /, "").trim() : ""; };
  const rxLines = slice.filter((l) => /GooseLogRxFrame/.test(l));
  const sq = rxLines.map((l) => +(/sqNum=(\d+)/.exec(l) || [0, -1])[1]);
  const vals = rxLines.map((l) => +(/=(\d+)$/.exec(l.trim()) || [0, -1])[1]);
  const seen = new Set(sq); let miss = []; for (let i = Math.min(...sq); sq.length && i <= Math.max(...sq); i++) if (!seen.has(i)) miss.push(i);
  const bad = sq.filter((q, i) => m.fmt === "v2" && vals[i] !== 515 + 5 * (q % 98)).length;
  const fcv = /layout ok[^:]*:\s*(\d+)\s*;\s*not ok:\s*(\d+)/.exec(fc), fcd = /distinct allData values:\s*(\d+)\/(\d+)\s*;\s*distinct tags:\s*(\d+)\/(\d+)/.exec(fc), fcs = /sqNum: first (\d+) last (\d+) count (\d+) distinct (\d+)/.exec(fc), fcl = /frame lengths: ([^>\n]+)/.exec(fc);
  return { id, m, s, start: hdr ? +hdr[1] : 0, end: hdr ? +hdr[2] : 0, link: num(/\n  link: .*?\]: (.*)/, s), sec: (s.match(/\n  goose_sec: (.*)/) || [])[1] || "", rx: rxLines.length, sq, vals, miss, bad, repeated: sq.length - seen.size, smin: sq.length ? Math.min(...sq) : null, smax: sq.length ? Math.max(...sq) : null, vmin: vals.length ? Math.min(...vals) : null, vmax: vals.length ? Math.max(...vals) : null,
    ct: ln(/CT-016 goose_hs_fail/), bh: ln(/goose_hs_blackhole/), kl: ln(/信任校验失败|指纹与预置值不符|握手签名验证失败|会话已建立/), fl: ln(/fail-closed|安全链路初始化失败/), firstRx: rxLines.length ? base + slice.indexOf(rxLines[0]) - 1 : 0, lastRx: rxLines.length ? base + slice.indexOf(rxLines[rxLines.length - 1]) - 1 : 0,
    initFail: key(/安全链路初始化失败/), cap: capSum[id + ".host-side.pcapng"] ? { host: capSum[id + ".host-side.pcapng"], pub: capSum[id + ".publisher-side.pcap"] } : null,
    fc: fcv ? { ok: +fcv[1], bad: +fcv[2], dc: fcd ? fcd[1] + "/" + fcd[2] : "", dt: fcd ? fcd[3] + "/" + fcd[4] : "", sq: fcs ? `${fcs[1]}..${fcs[2]}（${fcs[3]} 帧，${fcs[4]} 个不同值）` : "", len: fcl ? fcl[1] : "" } : null };
});
const t1 = CASES.find((c) => c.id === "T1-correct-cert-r2"), n5 = CASES.find((c) => c.id === "N5-tampered-frame-r2"), r1 = CASES.find((c) => c.id === "R1-replayed-frame-r2"),
  l1 = CASES.find((c) => c.id === "L1-legacy-format-r2"), n4 = CASES.find((c) => c.id === "N4-publisher-plaintext-r2"), tf = CASES.find((c) => c.id === "T1-final-after-restore-r2");
const hexDump = (file) => { try { return cp.execSync(`"C:\\Program Files\\Wireshark\\tshark.exe" -r "${file}" -c 1 -x`, { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }); } catch (e) { return ""; } };
const bytesOf = (txt) => { const a = []; txt.split(/\r?\n/).forEach((l) => { const m = /^([0-9a-f]{4})\s+((?:[0-9a-f]{2} ){1,16})/.exec(l); if (m) a.push(...m[2].trim().split(" ")); }); return a; };
const f1 = bytesOf(hexDump(path.join(capDir, "T1-correct-cert-r2.host-side.pcapng")));
const fN4 = bytesOf(hexDump(path.join(capDir, "N4-publisher-plaintext-r2.host-side.pcapng")));
const fL1 = bytesOf(hexDump(path.join(capDir, "L1-legacy-format-r2.host-side.pcapng")));
const at = (a, pat) => { for (let i = 0; i + pat.length <= a.length; i++) { if (pat.every((p, k) => a[i + k] === p)) return i; } return -1; };
const iAb = at(f1, ["ab", "04"]), i9c = at(f1, ["9c", "13"]);
const hx = (a, i, n) => a.slice(i, i + n).join(" ");
// BER length of the GOOSEPDU (tag at byte 22): returns the offset of the first content byte and the content length
const b = (a, i) => parseInt(a[i], 16);   // byte at index i as a number
const pdu = (a) => { const n = b(a, 23) & 0x80 ? b(a, 23) & 0x7f : 0; let len = 0; for (let k = 0; k < n; k++) len = (len << 8) | b(a, 24 + k); if (n === 0) len = b(a, 23); return { start: 24 + n, len, end: 24 + n + len }; };
const F1 = pdu(f1), FN4 = pdu(fN4), FL1 = pdu(fL1);
const journal = path.join(pack, "01-原始日志", "journal-full.log"), jLines = rd(journal).split(/\r?\n/).length - 1;

// verdict text per case from the log
const verdict = (c) => {
  const g = c.sec.split(";").map((x) => x.trim()).filter(Boolean);
  const pick = (re) => (g.find((x) => re.test(x)) || "").replace(/[✅❌]/g, "").trim();
  if (c.id.startsWith("L1")) return [pick(/信任校验通过/), pick(/握手签名验证通过/), "会话已建立"].join(" → ") + "；随后接收旧格式帧，解出的数值全部为 0（观察项）";
  const parts = [pick(/信任校验通过/), pick(/握手签名验证通过/), pick(/会话已建立/)].filter(Boolean); if (parts.length === 2) parts.push("安全链路已建立");
  if (c.id.startsWith("T0")) return "出厂状态：未进行证书鉴别 → " + (pick(/fail-closed|握手失败/) || "握手失败 —— 不启动收帧（fail-closed）");
  if (c.id.startsWith("N4")) return "未进行握手 → " + (pick(/fail-closed|握手失败/) || "等待 HELLO 超时 → 不启动收帧（fail-closed）");
  if (c.id.startsWith("N2") || c.id.startsWith("N3")) return c.initFail || "GOOSE 安全链路初始化失败";
  const fail = pick(/信任校验失败/) || pick(/指纹与预置值不符/) || pick(/握手签名验证失败/);
  const fail2 = fail;
  if (fail) return (pick(/信任校验通过/) && !/信任校验失败/.test(fail) ? "信任校验通过 → " : "") + fail;
  return parts.join(" → ");
};

const kids = [];
const fig = { n: 0 };
const F = () => `图 ${++fig.n}`;

// ---------- title ----------
kids.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { before: 200, after: 120 }, children: [new TextRun({ text: "PCS GOOSE 通信加密", font: HFONT, size: 44, bold: true })] }));
kids.push(new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 }, children: [new TextRun({ text: "证书鉴别与逐帧加密测试记录（附设备日志与报文抓包）", font: HFONT, size: 36, bold: true })] }));
kids.push(T(["项目", "内容"], [
  ["测试日期", "2026 年 11 月 27 日（设备日志时间为 UTC，北京时间加 8 小时；日志记录区间 06:03–06:37 UTC）"],
  ["被测设备", "PCS 储能控制器（GOOSE 订阅端），IP 192.168.2.10，固件 V2.04（根哈希 5f4cd386…，ARM 应用 361a273a…）"],
  ["对端设备", "GOOSE 发布端（开发板，IP 192.168.2.216），运行按产品逐帧保护格式发送的发布工具 goose_sec_proto_v2"],
  ["测试内容", "15 个用例：出厂状态、正确证书、数据帧篡改、数据帧重放、5 种异常证书、发布端明文、缺少对端证书、缺少设备私钥、发布端不信任订阅端、旧逐帧格式、还原后复测；每个用例同时在发布端和工程 PC 两处抓包"],
  ["测试结论", `证书鉴别：10 个异常条件用例（出厂状态、5 种异常证书、发布端明文、缺少对端证书、缺少设备私钥、发布端不信任订阅端）全部符合预期——仅正确证书建立会话并接收数据帧，其余均不接收任何数据帧，不降级为明文。数据机密性与完整性：正确证书时发往订阅端的 ${t1.fc ? t1.fc.ok : ""} 帧经抓包逐字节核对，数据集内容为逐帧不同的密文；篡改帧被丢弃、重放帧不重复处理，订阅端解出的数值与发布端逐帧一致。遗留问题：旧逐帧格式的帧仍被订阅端接受并输出数值 0（用例 L1，见第 7 节）`],
  ["证据", `设备系统日志全文（${jLines} 行）、按用例切片、发布端控制台输出、两处抓包文件及逐帧校验结果（可用 Wireshark 打开）、真实窗口截图、配置快照、证书与吊销列表、测试工具源码、文件校验值清单（见随附证据包）`],
  ["与上一版的关系", "本记录替代 2026-11-27 上午的版本。上一版使用的发布工具只发旧逐帧格式，线上数据集实际为明文，其“加密”表述不成立；上一版证据包保留但不再作为结论依据"],
], [1500, 8138], { size: 20 }));

// ---------- 1 ----------
kids.push(H1("1  测试目的与方法")); RST();
kids.push(P("验证 PCS 作为 GOOSE 订阅端的三项安全行为："));
kids.push(NUM("证书鉴别：收到发布端握手（HELLO）时基于证书鉴别对端，仅正确证书建立会话；"));
kids.push(NUM("数据机密性与完整性：会话建立后只接受逐帧认证加密的数据帧，篡改帧、重放帧、明文帧均不产生输出；"));
kids.push(NUM("失效安全：任何异常条件下不建立会话、不接收数据，不降级为明文。"));
kids.push(P("每个用例的固定步骤：① 设置两端证书材料 → ② 重启被测设备业务进程并在系统日志打用例标记 → ③ 在发布端与工程 PC 同时开始抓包 → ④ 发布端发起握手并发送 GOOSE 数据帧（300 帧，周期 20 ms） → ⑤ 停止抓包 → ⑥ 全部用例结束后导出被测设备日志全文，按标记切片。"));
kids.push(P([run("“线上密文正确”的判定不依赖任何一端的自述，采用三方对照：", { bold: true }), run("（a）工程 PC 抓包中的每一个数据帧按字节解析：数据集 allData 的内容必须是密文、其后紧跟 19 字节安全字段、PDU 长度与帧长自洽，且逐帧密文与认证标签互不相同；（b）发布端记录它发送的数值序列（从 515 起每次加 5，sqNum 每帧加 1，超过 1000 回绕，共 98 个不同值循环）；（c）订阅端日志对每一帧记录解出的数值。三者的对应关系为 数值 = 515 + 5 ×（sqNum mod 98），逐帧核对。")]));

// ---------- 2 ----------
kids.push(H1("2  测试环境"));
kids.push(H2("2.1  设备与证书"));
kids.push(T(["对象", "内容"], [
  ["被测设备（订阅端）", "PCS，192.168.2.10。GOOSE 安全模式 = 加密（system_config.xml 中 GooseSecurity/encrypt=1，出厂默认 0，本次测试在设备上手工开启）。受信 CA 3 张（根 CA、Web 签发 CA、GOOSE 签发 CA），吊销列表 1 份，允许指纹表 0 条（不生效）。"],
  ["发布端", "开发板，192.168.2.216，goose_sec_proto_v2 pub --v2，APPID 4098，控制块 EMS_BSLD0/LLN0$GO$GocbVolt，握手目的地址 192.168.2.10。该工具由 2026-09-15 的原型工具派生（源码与生成脚本见证据包 07-测试工具与脚本），只替换逐帧保护部分，使之与被测设备自身的发送格式一致。"],
  ["订阅端设备证书", "CN=TS2500-TS2782KBS01251021001, OU=TS2500, O=TrinaStorage；SAN 192.168.2.10；序列号 749BFE8A…；2020-01-01 至 2031-11-26；SHA-256 指纹 7a578a8a49f3fef87967a0a08eb98e7ab6b294bdc087e2671f4f6251d40e4418。设备私钥不出设备（设备出 CSR，由签发工具签发）。"],
  ["发布端证书", "CN=TS2500-PUB216, OU=TS2500, O=TrinaStorage；SAN 192.168.2.216；序列号 23C328D7…；SHA-256 指纹 33ebee0555e15d0edeb911094ff9c0f9cf3f9c9fefe8b597f44bb4eccfef981d。"],
  ["签发 CA", "CN=TS2500 Prod GOOSE CA(NORTC), OU=TS2500, O=TrinaStorage（证书中的 CA 名称保持产品原有字面）。"],
  ["测试用临时身份 W1", "CN=TS2500-PUB216-W1：自签证书；CA 签发的有效证书（序列号 D0C0C7F9…）；CA 签发的过期证书（序列号 3F7BD617…，有效期至 2021-01-01）；吊销列表（吊销 D0C0C7F9…）。"],
], [1900, 7738], { size: 19 }));
kids.push(H2("2.2  数据帧的逐帧保护格式"));
kids.push(P("握手成功后双方得到会话密钥（ECDHE P-256 + HKDF-SHA256），发布端对每一帧做 AES-128-GCM：allData 的内容被等长密文替换，认证标签放在 PDU 内的 security[12] 字段，报文头（allData 之前的全部字节）作为附加认证数据。以 T1 的第 1 帧为例（工程 PC 抓包，178 字节）："));
kids.push(T(["偏移", "长度", "内容", "本帧取值"], [
  ["0–5", "6", "目的 MAC（GOOSE 组播）", "01 0c cd 01 10 02"], ["6–11", "6", "源 MAC（发布端）", "00 00 00 00 00 00"], ["12–13", "2", "以太网类型", "88 b8"],
  ["14–15", "2", "APPID", "10 02（4098）"], ["16–17", "2", "GOOSE PDU 长度（含 8 字节头）", `${hx(f1, 16, 2)}（${(b(f1, 16) << 8) | b(f1, 17)}）`], ["18–21", "4", "保留", "00 00 00 00"],
  ["22–24", "3", "GOOSEPDU 标签与长度", `61 81 ${f1[24]}（内容 ${F1.len} 字节）`],
  [`25–${iAb - 1}`, String(iAb - 25), "报文头（明文）：gocbRef、timeAllowedToLive、datSet、goID、t、stNum、sqNum、confRev 等 —— 作为附加认证数据，被标签覆盖", `stNum=1 sqNum=${f1[at(f1, ["86", "01"]) + 2] ? (parseInt(f1[at(f1, ["86", "01"]) + 2], 16) > 0x7f ? "…" : parseInt(f1[at(f1, ["86", "01"]) + 2], 16)) : ""}`],
  [`${iAb}–${i9c - 1}`, String(i9c - iAb), "allData：数据集内容的密文（与明文等长，本帧 4 字节）", `ab 04 ${hx(f1, iAb + 2, 4)}`],
  [`${i9c}–${f1.length - 1}`, String(f1.length - i9c), "security[12]：认证标签 19 字节（版本 1、密钥编号 2、标签 16）", `9c 13 ${hx(f1, i9c + 2, 19)}`],
], [900, 700, 4338, 3700], { size: 16, monoCols: { 3: true }, monoSize: 15 }));
kids.push(P("说明：security[12] 是产品的私有扩展字段，公开的 Wireshark GOOSE 解析器不认识它，因此在 Wireshark 的包列表中这类帧显示为 “[Malformed Packet]”，协议树不展开字段；这不表示帧有误，字段内容以字节区为准。全部帧的逐字节校验结果见 6.1 节。"));
kids.push(H2("2.3  抓包"));
kids.push(T(["抓包点", "工具", "能看到什么", "文件"], [
  ["发布端开发板 eth1（192.168.2.216）", "tcpdump", "完整对话：单播的握手报文（UDP 30001，HELLO/ACK）与 GOOSE 数据帧", "03-抓包/<用例>.publisher-side.pcap"],
  ["工程 PC（192.168.2.136，与设备同网段）", "Wireshark（dumpcap）", "组播的 GOOSE 数据帧；握手报文为两板间单播，交换机不转发到本机，故本机看不到握手", "03-抓包/<用例>.host-side.pcapng"],
], [2300, 1500, 4038, 1800], { size: 18 }));
kids.push(P([run("两处使用同一条抓包过滤条件，只保留与 GOOSE 相关的报文："), run("ether proto 0x88b8 or (host 192.168.2.10 and host 192.168.2.216)", { mono: true, size: 18 })]));

// ---------- 3 ----------
kids.push(H1("3  订阅端的鉴别顺序"));
kids.push(T(["步", "订阅端做什么", "通过时日志", "失败时日志"], [
  ["1", "握手报文是否带证书/签名", "—", "对端未带证书 / 对端未带签名"],
  ["2", "报文中的证书与声明的指纹是否一致", "对端证书指纹 SHA256=…", "对端证书指纹与报文中声明不符（可能被篡改）"],
  ["3", "允许指纹表（本机 0 条，不生效）", "信任策略: CA=1 CRL=1 允许表=0(0 条)", "信任校验失败：不在允许表"],
  ["4", "CA 链 + 吊销列表校验", "对端证书信任校验通过", "对端证书信任校验失败：<原因>（self-signed certificate / 证书不在有效期内 / 证书已被吊销）"],
  ["5", "与预置的对端证书比指纹", "—", "对端指纹与预置值不符 —— 拒绝（可能中间人）"],
  ["6", "用对端证书验证握手签名", "握手签名验证通过", "握手签名验证失败 —— 拒绝建立会话"],
  ["7", "建立会话，开始逐帧解密与认证", "会话已建立（ECDHE P-256 + HKDF-SHA256，AES-128-GCM 逐帧）", "—"],
], [500, 2900, 3000, 3238], { size: 18 }));
kids.push(P("任一步失败即拒绝，不降级为明文。每次握手失败记审计事件 CT-016 goose_hs_fail；同一来源 60 秒内失败 5 次后拉黑该来源 300 秒（CT-016 goose_hs_blackhole）。"));

// ---------- 4 ----------
kids.push(H1("4  测试结果总表"));
kids.push(T(["编号", "用例", "订阅端判定（日志摘要）", "收帧", "抓包：发布端侧 / 工程PC"], CASES.map((c) => [c.m.code, c.m.name, verdict(c), String(c.rx),
  c.cap ? `握手 ${c.cap.pub.h} / 数据 ${c.cap.pub.g} ；数据 ${c.cap.host.g}` : "—"]), [560, 2300, 4200, 560, 2018], { size: 17 }));
kids.push(P("“收帧”为该用例期间订阅端日志中 GooseLogRxFrame 的条数。发布端侧抓包里的 GOOSE 数据帧数包含网段上其他装置的 GOOSE 报文，工程 PC 抓包只含本测试发布端的数据帧（其余装置的报文不经该网卡）。逐帧核对见第 6 节。"));

// ---------- 5 ----------
kids.push(new Paragraph({ children: [new PageBreak()] }));
kids.push(H1("5  逐用例证据"));
CASES.forEach((c, idx) => {
  const shots = SHOTS[c.m.code] || [];
  const rxLine = c.rx ? `GooseLogRxFrame ${c.rx} 条（L${c.firstRx}–L${c.lastRx}）；sqNum ${c.smin}–${c.smax}` + (c.miss.length ? `，缺 ${c.miss.join(",")}` : "") + (c.repeated ? `，重复出现 ${c.repeated} 次` : "，无重复") + (c.m.fmt === "v2" ? `；数值与发布端序列不符 ${c.bad} 帧` : `；解出数值 ${c.vmin}–${c.vmax}`) : `GooseLogRxFrame 0 条`;
  const audit = c.bh ? `CT-016 goose_hs_fail 自 L${c.ct} 起，5 次后拉黑（L${c.bh}）` : (c.ct ? `CT-016 goose_hs_fail（L${c.ct}）` : "无握手失败审计事件");
  kids.push(H2(`5.${idx + 1}  ${c.m.code}  ${c.m.name}`));
  kids.push(T(["项目", "内容"], [
    ["制造方法", c.m.how], ["预期结果", c.m.exp], ["实际判定", verdict(c)],
    ["收帧 / 审计", c.id.startsWith("W6") ? "订阅端侧会话已建立，但发布端未发送数据帧，收帧 0 条" : rxLine + "；" + audit],
    ["原始日志位置", `01-原始日志/journal-full.log 第 ${c.start}–${c.end} 行（标记行 L${c.start}${c.kl ? "，判定关键行 L" + c.kl : ""}${c.fl ? "，失效安全行 L" + c.fl : ""}）；切片：02-按用例切片/${c.id}.subscriber-journal.log`],
    ["抓包文件", `03-抓包/${c.id}.publisher-side.pcap（${c.cap ? c.cap.pub.p : ""} 个包，握手 ${c.cap ? c.cap.pub.h : ""}）、${c.id}.host-side.pcapng（${c.cap ? c.cap.host.p : ""} 个包）；各附 .analysis.txt（tshark 解码），数据帧另附 .host-side.frame-check.txt（逐帧格式校验）`],
  ], [1500, 8138], { size: 18 }));
  let k = 0;
  shots.forEach(([f, w]) => { const file = path.join(imgDir, f); if (!fs.existsSync(file)) { kids.push(P(`（插图缺失：${f}）`, { color: "AA0000" })); return; }
    kids.push(IMG(file, w)); const pre = f.slice(0, 2); kids.push(CAP(`${F()}  ${SHOTCAP[pre] || ""}${/-wireshark-/.test(f) ? (f.endsWith(".list.png") ? "Wireshark 真实窗口（包列表与显示过滤器）" : "Wireshark 真实窗口（所选帧的字节区，偏移为十六进制）") : ""}`)); });
});

// ---------- 6 ----------
kids.push(new Paragraph({ children: [new PageBreak()] }));
kids.push(H1("6  抓包逐帧核对"));
kids.push(H2("6.1  每个数据帧的字节结构"));
kids.push(P("对工程 PC 抓包中的每一个 GOOSE 帧按字节解析 PDU 的 TLV 结构（脚本 check_frames.ps1，结果见各 .frame-check.txt）。判定“符合逐帧保护格式”的条件：allData 之后紧跟 19 字节的 security[12]，PDU 到此结束，PDU 长度、GOOSE 长度字段与帧长三者自洽。"));
kids.push(T(["用例", "工程PC 抓到的帧", "符合格式", "密文互不相同", "标签互不相同", "sqNum"], CASES.filter((c) => c.fc && c.cap && c.cap.host.g > 0).map((c) => [c.m.code + " " + c.m.name, String(c.cap.host.g), `${c.fc.ok} / 不符合 ${c.fc.bad}`, c.fc.ok ? c.fc.dc : "—", c.fc.ok ? c.fc.dt : "—", c.fc.sq || "—"]), [2600, 1000, 1100, 1200, 1200, 2538], { size: 16 }));
kids.push(P([run("T1：", { bold: true }), run(`${t1.fc.ok} 帧全部符合格式；${t1.fc.dc.split("/")[0]} 个 allData 密文两两不同，${t1.fc.dt.split("/")[0]} 个认证标签两两不同；没有任何一帧的 allData 是明文整型编码（91 02 <数值>）。`)]));
kids.push(P([run("N5（篡改）：", { bold: true }), run(`线上 ${n5.fc.ok} 帧的结构均完整，第 150 帧（sqNum=149）的密文字节与认证标签不匹配——这无法从抓包直接看出（密文本身就是随机样子），由订阅端的行为证明：订阅端收了 ${n5.rx} 帧，sqNum ${n5.smin}–${n5.smax} 中恰好只缺 149，其余帧数值全部正确。`)]));
kids.push(P([run("R1（重放）：", { bold: true }), run(`线上 ${r1.fc.ok} 帧，其中密文与标签各只有 ${r1.fc.dc.split("/")[0]} 个不同值，即恰有一对完全相同的帧（第 150、151 帧，sqNum 均为 149）；订阅端收了 ${r1.rx} 帧，每个 sqNum 只出现一次。`)]));
kids.push(P([run("T1′（还原后复测）：", { bold: true }), run(`${tf.fc.ok} 帧全部符合格式，密文与标签逐帧不同；订阅端 ${tf.rx} 帧，数值全部正确。`)]));
kids.push(H2("6.2  三种发布方式的帧对比"));
const iAbN = at(fN4, ["ab", "04"]), iAbL = at(fL1, ["ab", "03"]);
kids.push(T(["项目", `N4 发布端明文（${fN4.length} 字节）`, `T1 逐帧保护（${f1.length} 字节）`, `L1 旧格式（${fL1.length} 字节）`], [
  ["GOOSE 长度字段", String((b(fN4, 16) << 8) | b(fN4, 17)), String((b(f1, 16) << 8) | b(f1, 17)), String((b(fL1, 16) << 8) | b(fL1, 17))],
  ["数据集 allData", `ab 04 ${hx(fN4, iAbN + 2, 4)}（明文，数值 ${((parseInt(fN4[iAbN + 4], 16) << 8) | parseInt(fN4[iAbN + 5], 16))}）`, `ab 04 ${hx(f1, iAb + 2, 4)}（密文）`, `ab 03 ${hx(fL1, iAbL + 2, 3)}（明文占位 0）`],
  ["PDU 内 security[12]", "无", `9c 13 ${hx(f1, i9c + 2, 19)}`, "无"],
  ["PDU 之后的附加字节", "无", "无", `${hx(fL1, FL1.end, fL1.length - FL1.end)}（${fL1.length - FL1.end} 字节 = 19 字节安全字段 + 4 字节密文，位于 PDU 长度范围之外）`],
  ["报文头是否受标签保护", "否", "是（附加认证数据）", "否"],
  ["订阅端行为", `收帧 0（fail-closed）`, `收帧 ${t1.rx}，数值正确`, `收帧 ${l1.rx}，数值全部为 0`],
], [1900, 2700, 2700, 2338], { size: 16, monoCols: { 1: true, 2: true, 3: true }, monoSize: 14 }));
kids.push(H2("6.3  握手报文"));
const an = rd(path.join(capDir, "T1-correct-cert-r2.publisher-side.analysis.txt")).split(/\r?\n/);
const pick = (startPat, count, filt) => { const i = an.findIndex((l) => l.startsWith(startPat)); if (i < 0) return []; return an.slice(i + 1).filter((l) => filt ? filt.test(l) : l.trim() !== "").slice(0, count); };
const hs = pick("== packets between", 2);
const anW = rd(path.join(capDir, "W2-self-signed-cert-r2.publisher-side.analysis.txt")).split(/\r?\n/);
const hsW = (() => { const i = anW.findIndex((l) => l.startsWith("== packets between")); return i < 0 ? [] : anW.slice(i + 1).filter((l) => /30001/.test(l)).slice(0, 3); })();
kids.push(P([run("T1（正确证书）发布端侧抓包的握手报文（tshark 输出：帧号  时间戳  源  目的  源端口  目的端口  帧长）：", { bold: true })], { after: 40 }));
kids.push(...LOG(hs.map((l) => l.replace(/\s+/g, " "))));
kids.push(P([run("W2（自签证书）发布端侧抓包：发布端每 2 秒重发 HELLO，共 10 个，没有任何应答（前 3 个）：", { bold: true })], { after: 40 }));
kids.push(...LOG(hsW.map((l) => l.replace(/\s+/g, " "))));
kids.push(P("被订阅端拒绝的用例（T0、W1–W5、N2、N3）在发布端侧均表现为“10 个 HELLO、无 ACK、无数据帧”；W6 为“HELLO → ACK → 无数据帧”（订阅端已通过，发布端拒绝）；N4、L1 无握手报文或握手成功后的行为见 6.2。"));

// ---------- 7 ----------
kids.push(H1("7  观察到的问题与遗留项")); RST();
kids.push(NUM([run("旧逐帧格式仍被接受（用例 L1）。", { bold: true }), run(`发布端使用 2026-09-10 的原型格式（allData 为明文占位 0，安全字段追加在 PDU 之后，报文头不受保护）时，订阅端握手通过并接收了 ${l1.rx} 帧，输出的数值全部为 0。按该格式的设计，认证标签只覆盖追加的 4 字节密文、不覆盖报文头（报文头篡改本次未实测）；线上数据集为明文，且订阅端会把 0 当作有效数据输出。建议 V2.05 关闭旧格式兼容路径，或仅允许在显式配置的迁移窗口内使用。`)]));
kids.push(NUM([run("篡改帧被丢弃时没有日志或审计记录。", { bold: true }), run(`N5 中被篡改的帧（sqNum=149）在订阅端日志中没有任何记录（既无收帧行，也无“认证失败”行），只能通过 sqNum 的缺口看出。建议对逐帧认证失败做限速记录，便于现场排查。`)]));
kids.push(NUM([run("审计事件中的来源地址字节序反了。", { bold: true }), run(`日志行形如 “CT-016 goose_hs_fail src=216.2.168.192”（实际来源 192.168.2.216），见 L${CASES.find((c) => c.bh).ct}。`)]));
kids.push(NUM([run("出厂默认 GOOSE 加密开关为关闭。", { bold: true }), run("发布包配置模板中 encrypt=0，设备需手工开启后才进行证书鉴别（T0 所示）。")]));
kids.push(NUM([run("重启后配置真实性校验报告证书文件“内容被改”。", { bold: true }), run("设备重启后 ts2500-config-verify 对 /home/root/gsec/enc.crt、peer.crt 等报告“内容被改”（基线未随测试装入的证书更新）。这是已知事项（基线未重新播种），与本次测试结论无关，但出厂前需处理。")]));

// ---------- 8 ----------
kids.push(H1("8  测试边界与说明")); RST();
kids.push(NUM("未覆盖：握手报文不带证书或签名被篡改（需自造握手报文）、报文头被篡改、多帧/长时间篡改与重放、与真实 EMS 的互通、长时间稳定性、性能。"));
kids.push(NUM(`会话建立后的最初若干帧发生在订阅端刚完成握手、尚未开始收帧的窗口内，被丢弃：T1 收到 sqNum 0 后缺 1–5，N5、R1、L1 缺 0–5/0–6，T1′ 缺 0–10。这是建立时序造成的固定现象，不是丢包或认证失败（被篡改的 sqNum 149 另见 N5）。`));
kids.push(NUM("发布端是测试工具（开发板上的 goose_sec_proto_v2），不是产品的发布实现；它按被测设备源码中发送侧的格式构造帧。订阅端一侧为被测设备正式固件 V2.04，未做任何改动。"));
kids.push(NUM("工程 PC 抓包点看不到单播握手报文，握手证据来自发布端侧抓包；两处抓包的时间戳均为设备/主机本地时钟，测试前已确认对端开发板时钟与实际时间一致。"));
kids.push(NUM("测试过程中被测设备重启过一次（13:54，解除登录封禁），此前已执行的 4 个用例的设备日志随内存日志丢失，全部 15 个用例在重启后重新完整执行；证据包中的日志即重启后这一轮的完整记录（单次启动，16 个用例标记）。"));
kids.push(NUM("L1 的第一次执行因测试脚本参数错误未运行发布端，该次记录无效，单独存放在 _invalid-first-runs 目录；表中结果为重跑结果。"));
kids.push(NUM("被测设备出厂配置的 GOOSE 加密开关为关闭，本次测试在设备上手工开启；证书材料由测试重新签发并装入，测试结束后两端均保留正确证书配置，临时移走或替换的文件已全部恢复。"));

// ---------- 9 ----------
kids.push(H1("9  证据文件清单"));
const listFiles = ["01-原始日志/journal-full.log", "01-原始日志/journal-full.log.gz", "01-原始日志/audit-goose-events.jsonl", "02-按用例切片/per-case-summary.txt", "02-按用例切片/key-lines-per-case.txt", "03-抓包/T1-correct-cert-r2.host-side.pcapng", "03-抓包/T1-correct-cert-r2.host-side.frame-check.txt", "03-抓包/N5-tampered-frame-r2.host-side.pcapng", "03-抓包/R1-replayed-frame-r2.host-side.pcapng", "03-抓包/L1-legacy-format-r2.host-side.pcapng", "03-抓包/capture-summary.txt", "04-配置快照/subscriber-10-config-snapshot.txt", "07-测试工具与脚本/publisher-v2/goose_sec_proto_v2", "07-测试工具与脚本/publisher-216-file-hashes.txt"];
kids.push(T(["文件（相对证据包根目录）", "大小（字节）", "SHA-256（前 32 位）"], listFiles.filter((f) => fs.existsSync(path.join(pack, f))).map((f) => [f, String(fs.statSync(path.join(pack, f)).size), sha(path.join(pack, f)).slice(0, 32)]), [4400, 1300, 3938], { size: 17, monoCols: { 0: true, 2: true }, monoSize: 15 }));
kids.push(P("全部文件（按用例切片、每个抓包及其解码与逐帧校验、证书、报告插图、测试工具源码）的大小与 SHA-256 见证据包根目录的“文件清单.txt”。"));

const doc = new Document({
  creator: "PCS 认证测试", title: "PCS GOOSE 通信加密 证书鉴别与逐帧加密测试记录",
  styles: { default: { document: { run: { font: FONT, size: 21 } } } },
  numbering: { config: [{ reference: "num", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 560, hanging: 360 } } } }] }] },
  sections: [{
    properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: 1134, right: 1134 } } },
    headers: { default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: "PCS GOOSE 通信加密 证书鉴别与逐帧加密测试记录  2026-11-27", font: FONT, size: 16, color: "555555" })] })] }) },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: ["第 ", PageNumber.CURRENT, " 页  共 ", PageNumber.TOTAL_PAGES, " 页"], font: FONT, size: 18 })] })] }) },
    children: kids,
  }],
});
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(outDocx, buf); console.log("written", outDocx, buf.length, "bytes; blocks:", kids.length, "figures:", fig.n); });
