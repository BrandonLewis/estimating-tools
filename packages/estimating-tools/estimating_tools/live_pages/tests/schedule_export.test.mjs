// schedule_export.js: the Excel workbook (a STORED zip of hand-written OOXML)
// and the 17x11 PDF the schedule page downloads, and their file names. The
// checks here read the bytes back with code written independently of the
// writers: a bitwise CRC-32, a zip walker and a PDF xref walker.
import { test } from "node:test";
import assert from "node:assert/strict";

import { pdfBytes, safeFilename, toAscii, xlsxBytes } from "../schedule_export.js";

// ---- independent readers -------------------------------------------------------

// CRC-32 (IEEE), bit by bit: no table, so it shares nothing with the writer's.
function crcBitwise(bytes) {
  let c = ~0 >>> 0;
  for (const b of bytes) {
    c ^= b;
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xEDB88320 & -(c & 1));
  }
  return (~c) >>> 0;
}

// Every entry of a STORED zip, checked against its local header, its central
// directory record and the end record.
function readZip(bytes) {
  assert.ok(bytes instanceof Uint8Array, "the workbook is a Uint8Array");
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const dec = new TextDecoder();
  const entries = new Map();
  const local = [];
  let p = 0;
  while (dv.getUint32(p, true) === 0x04034b50) {
    const method = dv.getUint16(p + 8, true);
    const crc = dv.getUint32(p + 14, true);
    const csize = dv.getUint32(p + 18, true);
    const usize = dv.getUint32(p + 22, true);
    const nlen = dv.getUint16(p + 26, true);
    const xlen = dv.getUint16(p + 28, true);
    const name = dec.decode(bytes.subarray(p + 30, p + 30 + nlen));
    const data = bytes.subarray(p + 30 + nlen + xlen, p + 30 + nlen + xlen + csize);
    assert.equal(method, 0, `${name}: STORED`);
    assert.equal(csize, usize, `${name}: stored sizes agree`);
    assert.equal(crc, crcBitwise(data), `${name}: CRC-32 of the entry bytes`);
    entries.set(name, dec.decode(data));
    local.push({ name, offset: p, crc, size: usize });
    p += 30 + nlen + xlen + csize;
  }
  // The central directory, then the end record.
  const cdStart = p;
  let i = 0;
  while (dv.getUint32(p, true) === 0x02014b50) {
    const crc = dv.getUint32(p + 16, true);
    const size = dv.getUint32(p + 24, true);
    const nlen = dv.getUint16(p + 28, true);
    const xlen = dv.getUint16(p + 30, true);
    const clen = dv.getUint16(p + 32, true);
    const off = dv.getUint32(p + 42, true);
    const name = dec.decode(bytes.subarray(p + 46, p + 46 + nlen));
    assert.deepEqual({ name, offset: off, crc, size }, local[i], `central record ${i} matches its local header`);
    p += 46 + nlen + xlen + clen;
    i += 1;
  }
  assert.equal(i, local.length, "one central record per entry");
  assert.equal(dv.getUint32(p, true), 0x06054b50, "end of central directory");
  assert.equal(dv.getUint16(p + 8, true), local.length);
  assert.equal(dv.getUint16(p + 10, true), local.length);
  assert.equal(dv.getUint32(p + 12, true), p - cdStart, "central directory size");
  assert.equal(dv.getUint32(p + 16, true), cdStart, "central directory offset");
  assert.equal(p + 22, bytes.length, "nothing after the end record");
  return entries;
}

const latin1 = (bytes) => { let s = ""; for (const b of bytes) s += String.fromCharCode(b); return s; };

// The PDF's objects, through its xref table: every offset lands on "N 0 obj".
function readPdf(bytes) {
  assert.ok(bytes instanceof Uint8Array, "the PDF is a Uint8Array");
  for (const b of bytes) assert.ok(b < 128, "the PDF is plain ASCII");
  const s = latin1(bytes);
  assert.ok(s.startsWith("%PDF-1.4\n"), "starts %PDF-1.4");
  assert.ok(/%%EOF\s*$/.test(s), "ends %%EOF");
  const sx = /startxref\n(\d+)\n%%EOF\s*$/.exec(s);
  assert.ok(sx, "startxref");
  const xref = Number(sx[1]);
  assert.equal(s.slice(xref, xref + 5), "xref\n", "startxref points at the xref table");
  const head = /^xref\n0 (\d+)\n/.exec(s.slice(xref));
  const n = Number(head[1]);
  const lines = s.slice(xref + head[0].length).split("\n").slice(0, n);
  assert.equal(lines[0], "0000000000 65535 f ");
  const objs = new Map();
  for (let i = 1; i < n; i++) {
    const m = /^(\d{10}) 00000 n $/.exec(lines[i]);
    assert.ok(m, `xref entry ${i}`);
    const off = Number(m[1]);
    assert.equal(s.slice(off, off + `${i} 0 obj`.length), `${i} 0 obj`, `xref ${i} points at its object`);
    const end = s.indexOf("\nendobj\n", off);
    objs.set(i, s.slice(off, end));
  }
  // Each content stream's /Length is its byte count.
  for (const [i, o] of objs) {
    const m = /<< \/Length (\d+) >>\nstream\n/.exec(o);
    if (!m) continue;
    const body = o.slice(m.index + m[0].length);
    assert.equal(body.indexOf("\nendstream"), Number(m[1]), `object ${i}: /Length`);
  }
  const trailer = /trailer\n<< \/Size (\d+) \/Root (\d+) 0 R \/Info (\d+) 0 R >>/.exec(s);
  assert.ok(trailer, "trailer");
  assert.equal(Number(trailer[1]), n);
  const pages = [...objs.values()].find((o) => o.includes("/Type /Pages"));
  const count = Number(/\/Count (\d+)/.exec(pages)[1]);
  const kids = /\/Kids \[([^\]]*)\]/.exec(pages)[1].trim().split(/\s+0 R\s*/).filter(Boolean).map(Number);
  assert.equal(kids.length, count, "one kid per page");
  for (const k of kids) assert.ok(objs.get(k).includes("/Type /Page "), `kid ${k} is a page`);
  return { text: s, count, info: objs.get(Number(trailer[3])) };
}

// ---- a document as the page builds it ------------------------------------------

// Finishes are the engine's: end = start + duration, exclusive. A 5 WD
// activity from Mon 2027-03-01 ends 2027-03-08, the day its FS-0 successor starts.
const act = (over) => ({
  key: "1|a", wbs: "01 Site", item: "10", activity: "Clear and grub", duration: 5,
  start: "2027-03-01", finish: "2027-03-08", float: 0, preds: "", edited: false, crit: true, colour: "#3b7dd8",
  ...over,
});

function doc(over) {
  return {
    title: "Riverside Pump Station",
    subtitle: "BidSheet.ai estimate 42, read live. 3 activities.",
    exportedAt: "2027-01-04 09:30",
    axis: "dates",
    rows: [
      { group: true, level: "wbs", label: "01 Site" },
      { group: true, level: "item", label: "Item 10 · Clearing", colour: "#3b7dd8" },
      act(),
      act({ key: "1|b", activity: "Excavate – north pad", duration: 3, start: "2027-03-08", finish: "2027-03-11", float: -2, preds: "Clear and grub", edited: true, crit: true }),
      act({ key: "1|c", activity: "Ready", duration: 0, start: "2027-03-11", finish: "2027-03-11", float: 4, crit: false }),
    ],
    changes: [{ key: "1|b", name: "Excavate – north pad", change: "duration (WD)", server: "2", edited: "3", start: "2027-03-08", finish: "2027-03-11" }],
    summary: [["Estimate", "Riverside Pump Station"], ["Computed finish", { date: "2027-03-11" }], ["Edits", 1]],
    ...over,
  };
}

function manyRows(n) {
  const rows = [{ group: true, level: "item", label: "Item 1 · Long", colour: "#2a9d8f" }];
  for (let i = 0; i < n; i++) {
    rows.push(act({ key: `1|${i}`, activity: `Step ${i}`, start: "2027-03-01", finish: "2027-04-01", crit: i % 3 === 0 }));
  }
  return doc({ rows });
}

// ---- the workbook ---------------------------------------------------------------

const ENTRIES = [
  "[Content_Types].xml", "_rels/.rels", "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/styles.xml",
  "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/worksheets/sheet3.xml",
];

test("the xlsx is a valid STORED zip with the workbook's parts", () => {
  const z = readZip(xlsxBytes(doc()));
  assert.deepEqual([...z.keys()], ENTRIES);
  const wb = z.get("xl/workbook.xml");
  for (const name of ["Schedule", "Changes", "Summary"]) assert.ok(wb.includes(`<sheet name="${name}"`), name);
  for (const part of ["/xl/worksheets/sheet1.xml", "/xl/styles.xml", "/xl/workbook.xml"]) {
    assert.ok(z.get("[Content_Types].xml").includes(`PartName="${part}"`), part);
  }
});

// The cell XML of row r (1-based) of a sheet.
const rowXml = (xml, r) => new RegExp(`<row r="${r}">(.*?)</row>`).exec(xml)[1];
const SERIAL_2027_03_01 = 46447; // Excel's day number for 2027-03-01

test("the Schedule sheet holds a header, group rows, date serials, edited fill and negative float", () => {
  const z = readZip(xlsxBytes(doc()));
  const sh = z.get("xl/worksheets/sheet1.xml");
  const head = rowXml(sh, 1);
  for (const h of ["WBS", "Bid item", "Activity", "Duration (WD)", "Start", "Finish", "Predecessors", "Edited"]) assert.ok(head.includes(`>${h}<`), h);
  assert.ok(/Total float \(WD\)[^<]*computed in this page/.test(head), "float is labelled as computed in this page");
  assert.ok(sh.includes('state="frozen"'), "header row frozen");
  // Group rows: the WBS heading, then the bid item, each in a group style.
  assert.match(rowXml(sh, 2), /s="6"[^>]*><is><t xml:space="preserve">01 Site</);
  assert.match(rowXml(sh, 3), /s="3"[^>]*><is><t xml:space="preserve">Item 10 · Clearing</);
  // A known date as an Excel serial in the mm/dd/yyyy style.
  const r4 = rowXml(sh, 4);
  assert.ok(r4.includes(`<c r="E4" s="1"><v>${SERIAL_2027_03_01}</v></c>`), r4);
  assert.ok(r4.includes('<c r="D4"><v>5</v></c>'), "duration is a number");
  // The edited row: every cell carries the fill (4, or 5 for its dates), and Edited says yes.
  const r5 = rowXml(sh, 5);
  assert.ok(r5.includes(`<c r="E5" s="5"><v>${SERIAL_2027_03_01 + 7}</v></c>`), r5);
  assert.ok(r5.includes('<c r="G5" s="4"><v>-2</v></c>'), "negative float stays negative");
  assert.ok(/<c r="I5" t="inlineStr" s="4"><is><t xml:space="preserve">yes</.test(r5));
  assert.ok(r5.includes("Excavate – north pad"), "the workbook keeps Unicode");
  assert.ok(!sh.includes("<f>"), "values only, no formulas");
  const styles = z.get("xl/styles.xml");
  assert.ok(styles.includes('formatCode="mm/dd/yyyy"'));
  assert.equal((/<cellXfs count="(\d+)"/.exec(styles) || [])[1], "7");
});

test("on a working-day axis Start and Finish are 'day N' text", () => {
  const d = doc({ axis: "days", rows: [act({ start: 0, finish: 5 }), act({ key: "x", start: 5, finish: 7.5, edited: true })] });
  const sh = readZip(xlsxBytes(d)).get("xl/worksheets/sheet1.xml");
  assert.ok(sh.includes('<c r="E2" t="inlineStr"><is><t xml:space="preserve">day 0</t></is></c>'));
  assert.ok(sh.includes('<c r="F3" t="inlineStr" s="4"><is><t xml:space="preserve">day 7.5</t></is></c>'));
});

test("the Changes and Summary sheets", () => {
  const z = readZip(xlsxBytes(doc()));
  const ch = z.get("xl/worksheets/sheet2.xml");
  for (const h of ["Activity", "Change", "BidSheet.ai", "Edited", "Start", "Finish"]) assert.ok(rowXml(ch, 1).includes(`>${h}<`), h);
  assert.ok(rowXml(ch, 2).includes(">duration (WD)<") && rowXml(ch, 2).includes(">3<"));
  const sm = z.get("xl/worksheets/sheet3.xml");
  assert.ok(sm.includes(">Riverside Pump Station<"));
  assert.ok(sm.includes(`<v>${SERIAL_2027_03_01 + 10}</v>`), "a summary date is a serial");
  assert.ok(sm.includes("<v>1</v>"), "a summary number is a number");
  const none = readZip(xlsxBytes(doc({ changes: [] }))).get("xl/worksheets/sheet2.xml");
  assert.ok(none.includes("No changes from BidSheet.ai&apos;s schedule") || none.includes("No changes from BidSheet.ai's schedule"));
});

test("XML text is escaped and control characters dropped", () => {
  const d = doc({ rows: [act({ activity: 'A <b> & "c"\u0001' })] });
  const sh = readZip(xlsxBytes(d)).get("xl/worksheets/sheet1.xml");
  assert.ok(sh.includes("A &lt;b&gt; &amp; &quot;c&quot;</t>"));
});

// ---- the PDF ---------------------------------------------------------------------

test("a short schedule is a one-page 17x11 PDF with a valid xref and /Title", () => {
  const { text, count, info } = readPdf(pdfBytes(doc()));
  assert.equal(count, 1);
  assert.ok(text.includes("/MediaBox [0 0 1224 792]"));
  assert.ok(info.includes("/Title (Riverside Pump Station)"));
  assert.ok(info.includes("/Producer (BidSheet.ai schedule page)"));
  assert.ok(text.includes("/BaseFont /Helvetica ") && text.includes("/BaseFont /Helvetica-Bold "));
  assert.ok(text.includes("(Riverside Pump Station) Tj"), "the title is drawn");
  assert.ok(text.includes("(Excavate - north pad) Tj"), "non-ASCII mapped for the PDF");
  assert.ok(text.includes("(Page 1 of 1) Tj"));
  assert.ok(text.includes("Finish is the last working day; bars run to where the next activity can start \\(working days\\);"), "footer");
  for (const t of ["Critical", "Edited in this page", "computed in this page"]) assert.ok(text.includes(t), t);
  // The bid item's colour (#3b7dd8) fills its bars.
  assert.ok(text.includes("0.231 0.490 0.847 rg"));
  // Months on a date axis.
  assert.ok(text.includes("(Mar) Tj") || text.includes("(M) Tj"));
});

// The filled bars of one colour on a page, top row first: [x, width].
function barsOf(text, hex) {
  const col = [1, 3, 5].map((i) => (parseInt(hex.substr(i, 2), 16) / 255).toFixed(3)).join(" ");
  const re = new RegExp(`${col} rg ([\\d.]+) ([\\d.]+) ([\\d.]+) 5\\.60 re f`, "g");
  return [...text.matchAll(re)].map((m) => ({ x: Number(m[1]), y: Number(m[2]), w: Number(m[3]) })).sort((a, b) => b.y - a.y);
}

test("on a date axis a bar ends where its FS-0 successor starts", () => {
  const { text } = readPdf(pdfBytes(doc()));
  const [a, b] = barsOf(text, "#3b7dd8");
  assert.ok(a && b, "two bars");
  assert.ok(Math.abs(a.x + a.w - b.x) <= 0.011, `${a.x}+${a.w} vs ${b.x}`);
  // Same on the working-day axis.
  const days = readPdf(pdfBytes(doc({ axis: "days", rows: [act({ start: 0, finish: 5 }), act({ key: "x", duration: 3, start: 5, finish: 8 })] }))).text;
  const [c, d] = barsOf(days, "#3b7dd8");
  assert.ok(Math.abs(c.x + c.w - d.x) <= 0.011, `${c.x}+${c.w} vs ${d.x}`);
});

test("text shows the last working day; the bar runs to the exclusive end", () => {
  // Mon 2027-03-01, 5 WD: finish (shown) Fri 03-05, end (drawn) Mon 03-08, where b starts.
  const d = doc();
  d.rows[2] = { ...d.rows[2], finish: "2027-03-05", end: "2027-03-08" };
  const { text } = readPdf(pdfBytes(d));
  assert.ok(text.includes("(03/05/27) Tj"), "the Finish column shows the last working day");
  const [a, b] = barsOf(text, "#3b7dd8");
  assert.ok(Math.abs(a.x + a.w - b.x) <= 0.011, `bar still ends where b starts: ${a.x}+${a.w} vs ${b.x}`);
});

test("a long schedule paginates", () => {
  const { text, count } = readPdf(pdfBytes(manyRows(150)));
  assert.ok(count >= 3, `pages: ${count}`);
  assert.ok(text.includes(`(Page ${count} of ${count}) Tj`));
  const again = readPdf(pdfBytes(manyRows(40)));
  assert.equal(again.count, 1);
});

test("a working-day axis draws day ticks instead of months", () => {
  const d = doc({ axis: "days", rows: [act({ start: 0, finish: 5 }), act({ key: "x", start: 5, finish: 30 })] });
  const { text } = readPdf(pdfBytes(d));
  assert.ok(text.includes("(Working days from the start) Tj"));
  assert.ok(!text.includes("(Mar) Tj"));
});

test("extras are drawn only when the document carries them", () => {
  const plain = readPdf(pdfBytes(doc())).text;
  const withX = readPdf(pdfBytes(doc({
    stages: [{ label: "Stage one", from: "2027-03-01", to: "2027-03-08" }],
    windows: [{ from: "2027-03-02", to: "2027-03-04", label: "Window" }],
    nights: { "1|a": ["2027-03-03"] },
  }))).text;
  assert.ok(!plain.includes("(Stage one) Tj"));
  assert.ok(withX.includes("(Stage one) Tj"));
  assert.ok(withX.length > plain.length);
});

test("the PDF /Title escapes parentheses and maps non-ASCII", () => {
  const { info } = readPdf(pdfBytes(doc({ title: "Café (phase 2) – east" })));
  assert.ok(info.includes("/Title (Cafe \\(phase 2\\) - east)"), info);
});

// ---- ASCII and file names --------------------------------------------------------

test("toAscii maps punctuation and accents, and falls back to ?", () => {
  assert.equal(toAscii("a – b — c"), "a - b - c");
  assert.equal(toAscii("‘x’ “y”"), "'x' \"y\"");
  assert.equal(toAscii("Item 1 · Pipe"), "Item 1 - Pipe");
  assert.equal(toAscii("−2 WD"), "-2 WD");
  assert.equal(toAscii("Café Ñandú"), "Cafe Nandu");
  assert.equal(toAscii("a → b…"), "a -> b...");
  assert.equal(toAscii("水 ok"), "? ok");
  assert.equal(toAscii("tab\there"), "tab here");
  assert.equal(toAscii(null), "");
});

test("safeFilename", () => {
  assert.equal(safeFilename("Riverside Pump Station", "xlsx", "2027-01-04"), "Riverside-Pump-Station-Schedule-2027-01-04.xlsx");
  assert.equal(safeFilename("  A/B:C*?  (rev 2) ", "pdf", "2027-01-04"), "A-B-C-rev-2-Schedule-2027-01-04.pdf");
  assert.equal(safeFilename("Café–Bar", "pdf", "2027-01-04"), "Cafe-Bar-Schedule-2027-01-04.pdf");
  assert.equal(safeFilename("v1.2_final-cut", "xlsx", "2027-01-04"), "v1.2_final-cut-Schedule-2027-01-04.xlsx");
  assert.equal(safeFilename("../../etc/passwd", "pdf", "2027-01-04"), "etc-passwd-Schedule-2027-01-04.pdf");
  assert.equal(safeFilename("", "xlsx", "2027-01-04", 42), "Estimate-42-Schedule-2027-01-04.xlsx");
  assert.equal(safeFilename("水水", "xlsx", "2027-01-04", 7), "Estimate-7-Schedule-2027-01-04.xlsx");
  assert.equal(safeFilename(null, "pdf", "2027-01-04"), "Estimate-Schedule-2027-01-04.pdf");
  const long = safeFilename("x".repeat(200), "pdf", "2027-01-04");
  assert.equal(long, `${"x".repeat(80)}-Schedule-2027-01-04.pdf`);
  const cut = safeFilename(`${"a".repeat(79)} b`, "pdf", "2027-01-04");
  assert.equal(cut, `${"a".repeat(79)}-Schedule-2027-01-04.pdf`, "no dash left dangling at the cut");
  assert.ok(/^[A-Za-z0-9._-]+$/.test(safeFilename("\u0000<>|\"", "xlsx", "2027-01-04", 1)));
});
