// The schedule page's downloads: an Excel workbook and a 17x11 PDF, written
// byte by byte with no library, plus their file names. No DOM calls, so node
// tests it directly; the page inlines it as ScheduleExport.
//
// doc, as the page builds it from the edited view at the time of the click:
//   {title, subtitle, exportedAt: "YYYY-MM-DD HH:MM", axis: "dates" | "days",
//    rows: [{group: true, level: "wbs" | "item", label, colour?}
//         | {key, wbs, item, activity, duration, start, finish, end?, float,
//            preds, edited, crit, colour}],
//    changes: [changeList rows {name, change, server, edited, start, finish}],
//    summary: [[label, value]]   value: string | number | {date: ISO},
//    windows?, stages?, nights?}  the drawing extras, in the page's shape.
// start/finish/end are ISO dates when axis is "dates", working-day offsets
// when "days". The text shows finish, the inclusive last working day (what
// BidSheet.ai's finish_date, P6 and MS Project call Finish). The bars run to
// end, the engine's exclusive end (start + duration, the day an FS-0
// successor starts), so a bar is drawn [start, end); without an end the bar
// runs to finish. On the "days" axis finish and end are the same offset.
// float is total float in working days (null when it can't be computed); a
// negative float stays negative.

const DAY_MS = 86400000;
const dayNum = (iso) => { const [y, m, d] = String(iso).split("-").map(Number); return Date.UTC(y, m - 1, d) / DAY_MS; };
const ISO_RE = /^\d{4}-\d{2}-\d{2}$/;
const isIso = (v) => typeof v === "string" && ISO_RE.test(v);
const num = (n) => String(Math.round(Number(n) * 100) / 100);
const isNum = (v) => typeof v === "number" && Number.isFinite(v);

// ---- text ---------------------------------------------------------------------

const ASCII_MAP = [
  [/[‐-―−]/g, "-"],
  [/[‘’‚‛′]/g, "'"],
  [/[“”„‟″]/g, '"'],
  [/[·•]/g, "-"],
  [/…/g, "..."],
  [/→/g, "->"],
  [/←/g, "<-"],
  [/×/g, "x"],
  [/ß/g, "ss"],
  [/æ/g, "ae"], [/Æ/g, "AE"],
  [/œ/g, "oe"], [/Œ/g, "OE"],
  [/ø/g, "o"], [/Ø/g, "O"],
  [/ł/g, "l"], [/Ł/g, "L"],
  [/đ/g, "d"], [/Đ/g, "D"],
  [/[\s ]/g, " "],
];

// Text for the PDF's base-14 fonts: dashes, quotes and accents map to their
// ASCII look-alikes; anything else becomes "?".
export function toAscii(s) {
  let t = s === null || s === undefined ? "" : String(s);
  for (const [re, to] of ASCII_MAP) t = t.replace(re, to);
  t = t.normalize("NFKD").replace(/[̀-ͯ]/g, "");
  return t.replace(/[^\x20-\x7E]/gu, "?");
}

const cleanPart = (s) => toAscii(s).replace(/\?/g, " ")
  .replace(/[^A-Za-z0-9._-]+/g, "-").replace(/-{2,}/g, "-").replace(/^[-.]+|[-.]+$/g, "");

// <Name>-Schedule-YYYY-MM-DD.<ext>: the name limited to [A-Za-z0-9._-], runs
// of anything else collapsed to "-", at most 80 characters; Estimate-<id>
// when nothing of the name survives.
export function safeFilename(name, ext, date, id) {
  let base = cleanPart(name).slice(0, 80).replace(/[-.]+$/, "");
  if (!base) {
    const tag = id === null || id === undefined ? "" : cleanPart(id);
    base = tag ? `Estimate-${tag}` : "Estimate";
  }
  const when = cleanPart(date) || "undated";
  const suffix = String(ext || "").toLowerCase().replace(/[^a-z0-9]/g, "") || "bin";
  return `${base}-Schedule-${when}.${suffix}`;
}

// ---- the zip (STORED: no compression) -----------------------------------------

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(bytes) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 255] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

function concat(parts) {
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

// files: [[name, text]] -> the zip's bytes. Names and text are UTF-8 (flag 0x0800).
export function zipStored(files) {
  const enc = new TextEncoder(), parts = [], cen = [];
  let off = 0;
  for (const [name, text] of files) {
    const nb = enc.encode(name), db = typeof text === "string" ? enc.encode(text) : text, crc = crc32(db);
    const h = new DataView(new ArrayBuffer(30));
    h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true);
    h.setUint16(10, 0, true); h.setUint16(12, 0x21, true); h.setUint32(14, crc, true); h.setUint32(18, db.length, true);
    h.setUint32(22, db.length, true); h.setUint16(26, nb.length, true); h.setUint16(28, 0, true);
    parts.push(new Uint8Array(h.buffer), nb, db);
    const c = new DataView(new ArrayBuffer(46));
    c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true);
    c.setUint16(10, 0, true); c.setUint16(12, 0, true); c.setUint16(14, 0x21, true); c.setUint32(16, crc, true);
    c.setUint32(20, db.length, true); c.setUint32(24, db.length, true); c.setUint16(28, nb.length, true);
    c.setUint32(42, off, true);
    cen.push(new Uint8Array(c.buffer), nb);
    off += 30 + nb.length + db.length;
  }
  const csz = cen.reduce((s, x) => s + x.length, 0), e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true);
  e.setUint32(12, csz, true); e.setUint32(16, off, true);
  return concat([...parts, ...cen, new Uint8Array(e.buffer)]);
}

// ---- the workbook (inline strings, values only) -------------------------------

const xe = (s) => String(s).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]))
  .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g, "");
const colL = (n) => { let s = ""; n++; while (n) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); } return s; };
// Excel's day number for an ISO date (1900 date system).
export const excelSerial = (iso) => dayNum(iso) - Date.UTC(1899, 11, 30) / DAY_MS;

// Cell styles (cellXfs): 0 plain, 1 date, 2 header, 3 bid-item group,
// 4 edited, 5 edited date, 6 WBS group.
const ST = { plain: 0, date: 1, head: 2, item: 3, edited: 4, editedDate: 5, wbs: 6 };

// rows: [[cells], style]; a cell is a string, a number or {date: ISO}.
function sheet(rows, widths, freeze) {
  const out = rows.map(([cells, st], ri) => `<row r="${ri + 1}">` + cells.map((v, ci) => {
    const ref = colL(ci) + (ri + 1);
    if (v === null || v === undefined || v === "") return st ? `<c r="${ref}" s="${st}"/>` : "";
    if (typeof v === "object" && isIso(v.date)) return `<c r="${ref}" s="${st === ST.edited ? ST.editedDate : ST.date}"><v>${excelSerial(v.date)}</v></c>`;
    if (isNum(v)) return `<c r="${ref}"${st ? ` s="${st}"` : ""}><v>${v}</v></c>`;
    return `<c r="${ref}" t="inlineStr"${st ? ` s="${st}"` : ""}><is><t xml:space="preserve">${xe(v)}</t></is></c>`;
  }).join("") + "</row>").join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
    `<sheetViews><sheetView workbookViewId="0">${freeze ? '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' : ""}</sheetView></sheetViews>` +
    `<cols>${widths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols><sheetData>${out}</sheetData></worksheet>`;
}

const STYLES = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
  `<numFmts count="1"><numFmt numFmtId="164" formatCode="mm/dd/yyyy"/></numFmts>` +
  `<fonts count="3"><font><sz val="10"/><name val="Arial"/></font><font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Arial"/></font><font><b/><sz val="10"/><color rgb="FF1F3864"/><name val="Arial"/></font></fonts>` +
  `<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>` +
  `<fill><patternFill patternType="solid"><fgColor rgb="FF1F3864"/><bgColor indexed="64"/></patternFill></fill>` +
  `<fill><patternFill patternType="solid"><fgColor rgb="FFEBF0F7"/><bgColor indexed="64"/></patternFill></fill>` +
  `<fill><patternFill patternType="solid"><fgColor rgb="FFFCE4D6"/><bgColor indexed="64"/></patternFill></fill></fills>` +
  `<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>` +
  `<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="7">` +
  `<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>` +
  `<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>` +
  `<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>` +
  `<xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>` +
  `<xf numFmtId="0" fontId="0" fillId="4" borderId="0" xfId="0" applyFill="1"/>` +
  `<xf numFmtId="164" fontId="0" fillId="4" borderId="0" xfId="0" applyNumberFormat="1" applyFill="1"/>` +
  `<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>` +
  `</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;

// A start or finish as a cell: a date serial on a date axis, "day N" on a working-day one.
function whenCell(v, axis) {
  if (v === null || v === undefined || v === "") return "";
  if (axis === "dates") return isIso(v) ? { date: v } : String(v);
  return isNum(v) ? `day ${num(v)}` : String(v);
}
// A change-list start or finish (already text): ISO dates become serials.
const textWhen = (v) => (isIso(v) ? { date: v } : v === null || v === undefined ? "" : String(v));

export const SCHEDULE_COLUMNS = ["WBS", "Bid item", "Activity", "Duration (WD)", "Start", "Finish",
  "Total float (WD), computed in this page", "Predecessors", "Edited"];

export function xlsxBytes(doc) {
  const d = doc || {};
  const axis = d.axis === "days" ? "days" : "dates";
  const rows = [[SCHEDULE_COLUMNS, ST.head]];
  const blank = SCHEDULE_COLUMNS.map(() => "");
  for (const r of d.rows || []) {
    if (r.group) {
      const cells = [...blank]; cells[0] = String(r.label || "");
      rows.push([cells, r.level === "wbs" ? ST.wbs : ST.item]);
      continue;
    }
    rows.push([[
      r.wbs || "", r.item === null || r.item === undefined ? "" : String(r.item), r.activity || "",
      isNum(r.duration) ? Math.round(r.duration * 100) / 100 : "",
      whenCell(r.start, axis), whenCell(r.finish, axis),
      isNum(r.float) ? Math.round(r.float * 100) / 100 : "",
      r.preds || "", r.edited ? "yes" : "",
    ], r.edited ? ST.edited : ST.plain]);
  }
  const ch = d.changes || [];
  const crow = [[["Activity", "Change", "BidSheet.ai", "Edited", "Start", "Finish"], ST.head],
    ...ch.map((c) => [[c.name || c.key || "", c.change || "", c.server ?? "", c.edited ?? "", textWhen(c.start), textWhen(c.finish)], ST.plain])];
  if (!ch.length) crow.push([["No changes from BidSheet.ai's schedule", "", "", "", "", ""], ST.plain]);
  const srows = [[["Item", "Value"], ST.head], ...(d.summary || []).map(([k, v]) => [[String(k), v ?? ""], ST.plain])];
  const names = ["Schedule", "Changes", "Summary"];
  return zipStored([
    ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>` +
      names.map((n, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("") + `</Types>`],
    ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>` +
      names.map((n, i) => `<sheet name="${n}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("") + `</sheets></workbook>`],
    ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
      names.map((n, i) => `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("") +
      `<Relationship Id="rId${names.length + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`],
    ["xl/styles.xml", STYLES],
    ["xl/worksheets/sheet1.xml", sheet(rows, [18, 10, 60, 12, 11, 11, 16, 50, 7], true)],
    ["xl/worksheets/sheet2.xml", sheet(crow, [50, 18, 24, 24, 11, 11], true)],
    ["xl/worksheets/sheet3.xml", sheet(srows, [34, 70], false)],
  ]);
}

// ---- the PDF (1.4, 17x11 landscape, base-14 Helvetica, vector bars) ------------

// Helvetica advance widths for 0x20..0x7E, in 1/1000 em.
const HW = [278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584];
const twid = (s, sz, b) => { let w = 0; for (const ch of s) w += HW[ch.charCodeAt(0) - 32] || 556; return w * sz / 1000 * (b ? 1.06 : 1); };
const fit = (s, sz, max, b) => {
  s = toAscii(s);
  if (twid(s, sz, b) <= max) return s;
  while (s.length && twid(s + "...", sz, b) > max) s = s.slice(0, -1);
  return s + "...";
};
const pesc = (s) => s.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
const rgb = (h) => {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(h || ""));
  const hex = m ? m[1] : "5d6662";
  return [0, 2, 4].map((i) => (parseInt(hex.substr(i, 2), 16) / 255).toFixed(3)).join(" ");
};
const f2 = (v) => (+v).toFixed(2);
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const usDate = (iso) => { const [y, m, d] = String(iso).split("-"); return `${m}/${d}/${y.slice(2)}`; };

const INK = "#1F3864", CRIT = "#C00000", EDIT = "#ED7D31", BAND = "#DCE9F5";

// Pack stages into lanes so overlapping ones stack.
function stageLanes(stages, at) {
  const lanes = [], out = [];
  for (const st of [...stages].sort((a, b) => at(a.from) - at(b.from))) {
    let i = lanes.findIndex((end) => end <= at(st.from));
    if (i < 0) { i = lanes.length; lanes.push(0); }
    lanes[i] = at(st.to);
    out.push({ ...st, lane: i });
  }
  return { bands: out, lanes: Math.max(1, lanes.length) };
}

export function pdfBytes(doc) {
  const d = doc || {};
  const dates = d.axis !== "days";
  const W = 1224, H = 792, M = 24, RH = 9.6, FS = 6.3, LBL = 330, TX = M + LBL, TWp = W - M - TX;
  const rows = d.rows || [];
  const acts = rows.filter((r) => !r.group);
  // The axis value of a start or finish: a UTC day number, or working days.
  const at = (v) => (dates ? (isIso(v) ? dayNum(v) : NaN) : Number(v));
  const has = (v) => v !== null && v !== undefined && v !== "" && Number.isFinite(at(v));
  let lo = Infinity, hi = -Infinity;
  for (const r of acts) {
    if (has(r.start)) lo = Math.min(lo, at(r.start));
    const stop = has(r.end) ? r.end : r.finish;
    if (has(stop)) hi = Math.max(hi, at(stop));
    else if (has(r.start)) hi = Math.max(hi, at(r.start));
  }
  if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
  if (dates) { lo -= 2; hi += Math.max(5, Math.ceil((hi - lo) * 0.02)); }
  else { lo = Math.min(0, Math.floor(lo)); hi = Math.ceil(hi) + 1; }
  if (hi <= lo) hi = lo + 1;
  const ppd = TWp / (hi - lo);
  const xd = (v) => TX + (v - lo) * ppd;
  const clampX = (x) => Math.max(TX, Math.min(W - M, x));

  let c;
  const rect = (x, y, w, h, col) => c.push(`${rgb(col)} rg ${f2(x)} ${f2(H - y - h)} ${f2(w)} ${f2(h)} re f`);
  const box = (x, y, w, h, col, lw) => c.push(`${rgb(col)} RG ${lw} w [] 0 d ${f2(x)} ${f2(H - y - h)} ${f2(w)} ${f2(h)} re S`);
  const line = (x1, y1, x2, y2, col, lw) => c.push(`${rgb(col)} RG ${lw} w [] 0 d ${f2(x1)} ${f2(H - y1)} m ${f2(x2)} ${f2(H - y2)} l S`);
  const text = (x, y, s, sz, b, col, al) => {
    s = toAscii(s);
    if (al === "r") x -= twid(s, sz, b);
    if (al === "c") x -= twid(s, sz, b) / 2;
    c.push(`BT /${b ? "F2" : "F1"} ${sz} Tf ${rgb(col || "#333333")} rg ${f2(x)} ${f2(H - y)} Td (${pesc(s)}) Tj ET`);
  };
  const diamond = (cx, cy, r, col) => {
    const Y = H - cy;
    c.push(`${rgb(col)} rg ${f2(cx)} ${f2(Y + r)} m ${f2(cx + r)} ${f2(Y)} l ${f2(cx)} ${f2(Y - r)} l ${f2(cx - r)} ${f2(Y)} l h f`);
  };

  const stages = Array.isArray(d.stages) ? d.stages.filter((s) => has(s.from) && has(s.to)) : [];
  const windows = Array.isArray(d.windows) ? d.windows.filter((w) => has(w.from) && has(w.to)) : [];
  const nights = dates && d.nights && typeof d.nights === "object" ? d.nights : null;
  const SL = stageLanes(stages, at);
  const LX = (SL.lanes - 1) * 11, TITLE = 62, HEAD = 34 + LX, FOOT = 16;
  const cap1 = Math.floor((H - 2 * M - TITLE - HEAD - FOOT) / RH), capN = Math.floor((H - 2 * M - HEAD - FOOT) / RH);
  const chunks = [];
  for (let i = 0; i < rows.length;) { const n = chunks.length ? capN : cap1; chunks.push(rows.slice(i, i + n)); i += n; }
  if (!chunks.length) chunks.push([]);
  // Stripes restart under each group heading.
  const stripe = new Map();
  { let n = 0; for (const r of rows) { if (r.group) n = 0; else stripe.set(r, n++ % 2); } }

  // The axis: months (and years) on a date axis, working-day ticks otherwise.
  const ticks = [];
  if (dates) {
    const d0 = new Date(lo * DAY_MS);
    for (let y = d0.getUTCFullYear(), m = d0.getUTCMonth(); ; m++) {
      if (m > 11) { m = 0; y++; }
      const i = Date.UTC(y, m, 1) / DAY_MS;
      if (i > hi) break;
      ticks.push({ i, j: Date.UTC(y, m + 1, 1) / DAY_MS, m, y });
    }
  } else {
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((s) => s * ppd >= 24) || 5000;
    for (let i = Math.ceil(lo / step) * step; i <= hi; i += step) ticks.push({ i, major: i % (step * 5) === 0 });
  }

  const title = d.title || "Schedule";
  const pages = [];
  chunks.forEach((chunk, pi) => {
    c = []; pages.push(c);
    let y = M;
    if (pi === 0) {
      text(M, y + 13, fit(title, 15, W - 2 * M, true), 15, true, INK);
      if (d.subtitle) text(M, y + 25, fit(d.subtitle, 7.5, W - 2 * M, false), 7.5, false);
      let lx = M;
      const ly = y + 41;
      const leg = (draw, label) => { draw(lx); text(lx + 15, ly + 5.5, label, 6.5, false); lx += twid(toAscii(label), 6.5) + 26; };
      leg((x) => { rect(x, ly, 12, 6, "#8C8C8C"); box(x, ly, 12, 6, CRIT, 0.8); }, "Critical: total float 0 or less (computed in this page)");
      leg((x) => rect(x + 5, ly - 0.5, 1.8, 7, EDIT), "Edited in this page");
      leg((x) => diamond(x + 6, ly + 3, 3.2, INK), "Milestone (0 WD)");
      leg((x) => { rect(x, ly, 4, 6, "#3b7dd8"); rect(x + 4, ly, 4, 6, "#2a9d8f"); rect(x + 8, ly, 4, 6, "#c47f2c"); }, "Bar colour: bid item");
      if (windows.length) leg((x) => rect(x, ly, 12, 6, BAND), "Window");
      if (nights) leg((x) => rect(x + 5, ly - 0.5, 1.8, 7, CRIT), "Night work");
      y += TITLE;
    }
    // Stage bands above the axis.
    for (const st of SL.bands) {
      const a = clampX(xd(at(st.from))), b = clampX(xd(at(st.to))), w = Math.max(b - a, 18), yy = y + st.lane * 11;
      rect(a, yy, w, 10, "#EBF0F7"); box(a, yy, w, 10, INK, 0.4);
      text(a + 2, yy + 7.4, fit(st.label || "", 6, w - 3, true), 6, true, INK);
    }
    y += LX;
    if (dates) {
      ticks.forEach(({ i, j, m, y: yr }, n) => {
        const a = xd(Math.max(i, lo)), b = xd(Math.min(j, hi)), w = b - a;
        if ((m === 0 || n === 0) && w >= 14) text(a + 1.5, y + 19, String(yr), 6.5, true, INK);
        if (w >= 16) text((a + b) / 2, y + 28, MON[m], 5.5, false, "#555555", "c");
        else if (w >= 5) text((a + b) / 2, y + 28, MON[m][0], 5.5, false, "#555555", "c");
      });
    } else {
      text(TX + 2, y + 19, "Working days from the start", 6.5, true, INK);
      for (const t of ticks) text(xd(t.i), y + 28, t.i === 0 ? "day 0" : String(t.i), 5.5, false, "#555555", "c");
    }
    text(M + 2, y + 28, "Activity", 6.5, true, INK); text(M + 238, y + 28, "WD", 6.5, true, INK, "r");
    text(M + 274, y + 28, "Start", 6.5, true, INK, "r"); text(M + 310, y + 28, "Finish", 6.5, true, INK, "r");
    text(M + LBL - 3, y + 28, "Float", 6.5, true, INK, "r");
    line(M, y + HEAD - LX - 2, W - M, y + HEAD - LX - 2, "#888888", 0.6);
    y += HEAD - LX;
    const ys = y, ye = y + chunk.length * RH;
    // Backgrounds: stripes, windows, grid lines, group bands.
    chunk.forEach((r, n) => { if (!r.group && stripe.get(r)) rect(M, ys + n * RH, W - 2 * M, RH, "#F2F2F2"); });
    for (const w of windows) {
      const a = clampX(xd(at(w.from))), b = clampX(xd(at(w.to)));
      if (b > a) rect(a, ys, b - a, ye - ys, BAND);
    }
    for (const t of ticks) {
      if (t.i < lo) continue;
      const major = dates ? t.m === 0 : t.major;
      line(xd(t.i), ys, xd(t.i), ye, major ? "#888888" : "#DDDDDD", major ? 0.7 : 0.4);
    }
    chunk.forEach((r, n) => {
      if (!r.group) return;
      rect(M, ys + n * RH, W - 2 * M, RH, r.level === "wbs" ? INK : "#E4E9EE");
    });
    line(TX, ys - 2, TX, ye, "#888888", 0.6);
    // The rows.
    chunk.forEach((r, n) => {
      const yt = ys + n * RH, yb = yt + RH - 2.6;
      if (r.group) {
        if (r.level === "wbs") { text(M + 3, yb, fit(r.label || "", 6.6, W - 2 * M - 10, true), 6.6, true, "#FFFFFF"); return; }
        if (r.colour) rect(M + 3, yt + 2.3, 5, 5, r.colour);
        text(M + (r.colour ? 11 : 3), yb, fit(r.label || "", 6.6, LBL - 14, true), 6.6, true, INK);
        return;
      }
      if (r.edited) rect(M, yt, 1.8, RH, EDIT);
      text(M + 4, yb, fit(r.activity || "", FS, 200, false), FS, false);
      text(M + 238, yb, isNum(r.duration) ? num(r.duration) : "", FS, false, null, "r");
      const when = (v) => (!has(v) ? "-" : dates ? usDate(v) : `day ${num(v)}`);
      text(M + 274, yb, when(r.start), FS, false, null, "r");
      text(M + 310, yb, when(r.finish), FS, false, null, "r");
      const fl = isNum(r.float) ? (r.float < -1e-9 ? `-${num(-r.float)}` : num(Math.abs(r.float) < 1e-9 ? 0 : r.float)) : "-";
      text(M + LBL - 3, yb, fl, FS, isNum(r.float) && r.float < -1e-9, isNum(r.float) && r.float < -1e-9 ? CRIT : null, "r");
      if (!has(r.start)) return;
      const s = at(r.start), e = has(r.end) ? at(r.end) : has(r.finish) ? at(r.finish) : s;
      if (isNum(r.duration) && r.duration <= 1e-9) {
        const cx = xd(s);
        diamond(cx, yt + RH / 2, 3, r.crit ? CRIT : INK);
        if (dates) text(cx + 5, yb, usDate(r.start), 5.5, false, INK);
      } else {
        const x = xd(s), w = Math.max(xd(e) - x, 1.2);
        rect(x, yt + 2, w, RH - 4, r.colour || "#5d6662");
        if (r.crit) box(x, yt + 2, w, RH - 4, CRIT, 0.7);
      }
      const list = nights && r.key !== undefined ? nights[r.key] : null;
      for (const iso of Array.isArray(list) ? list : []) if (isIso(iso)) rect(xd(dayNum(iso)) - 0.5, yt + 1, 1.8, RH - 2, CRIT);
    });
    const foot = `${title}. Finish is the last working day; bars run to where the next activity can start (working days); total float and the critical path are computed in this page.` +
      (d.exportedAt ? ` Exported ${d.exportedAt}.` : "");
    text(M, H - M + 4, fit(foot, 6, W - 2 * M - 70, false), 6, false, "#666666");
    text(W - M, H - M + 4, `Page ${pi + 1} of ${chunks.length}`, 6.5, true, INK, "r");
  });

  const objs = ["<< /Type /Catalog /Pages 2 0 R >>", null,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    `<< /Title (${pesc(toAscii(title))}) /Producer (BidSheet.ai schedule page) >>`];
  const kids = [];
  for (const p of pages) {
    const s = p.join("\n");
    objs.push(`<< /Length ${s.length} >>\nstream\n${s}\nendstream`);
    const cn = objs.length;
    objs.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${cn} 0 R >>`);
    kids.push(`${objs.length} 0 R`);
  }
  objs[1] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${kids.length} >>`;
  let out = "%PDF-1.4\n";
  const offs = [];
  objs.forEach((o, i) => { offs.push(out.length); out += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = out.length;
  out += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n` + offs.map((o) => String(o).padStart(10, "0") + " 00000 n \n").join("");
  out += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R /Info 5 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  // Every character is ASCII by now (toAscii on all text); one byte each.
  const bytes = new Uint8Array(out.length);
  for (let i = 0; i < out.length; i++) { const k = out.charCodeAt(i); bytes[i] = k < 128 ? k : 63; }
  return bytes;
}
