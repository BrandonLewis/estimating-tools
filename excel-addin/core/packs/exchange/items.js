/**
 * The Items tree, the direct total and the check rows of an exchange book,
 * read from the columns the declaration names (core/packs/exchange/layout.js).
 * Pure: no Office.js, and nothing here throws on a sheet that is missing or short.
 *
 * Every `columns` argument is an `x.readColumns` result: `columns[letter][i]`
 * is row i+1.
 */

export const NEW_ACTIVITY = "new — not in the item total until applied";
export const OUTSIDE_ITEM = "outside any bid item — read-back will refuse it";

/** Checks rows whose kind names a bid item; their `code` column holds the item's number. */
const ITEM_KINDS = new Set(["item", "bid item"]);

const text = (v) => (v === null || v === undefined ? "" : String(v).trim());
const number = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const isError = (v) => typeof v === "string" && /^#[A-Z0-9/!?]+$/i.test(v.trim());
const capital = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** A reader of one sheet's cell: at(letter, row). */
const reader = (sheet) => (letter, row) => sheet?.columns?.[letter]?.[row - 1];

/**
 * The Items tree from the Cost Report's columns. `checked` maps an item number
 * to its failing-check count: only those items get a status. A row whose id
 * tag is blank was inserted by the estimator: an inserted ACTIVITY is a root
 * of the item above it, whatever its parent cell holds, as read-back reads it.
 * When the sheet ran past the read cap, a closing total row says so.
 */
export function itemTree(layout, cost, checked = new Map()) {
  const sheet = layout?.sheets?.cost;
  if (!sheet || !cost?.columns) return [];
  const { code, description, total } = layout.items;
  const { kind: kindCol, id: idCol, parent: parentCol } = sheet.tags;
  const at = reader(cost);
  const cols = `${code}:${total}`;
  const out = [];
  let item = null;
  let seen = new Map();
  for (let r = sheet.first; r <= cost.last; r += 1) {
    const kind = text(at(kindCol, r));
    const jump = { sheet: sheet.tab, row: r, cols };
    if (kind === "ITEM") {
      const no = text(at(code, r));
      item = { key: `item:${r}`, no, label: text(at(description, r)), cost: number(at(total, r)),
               status: checked.has(no) ? { fails: checked.get(no) } : null, jump, children: [] };
      out.push(item);
      seen = new Map();
    } else if (kind === "GROUP") {
      out.push({ key: `group:${r}`, no: "", label: text(at(description, r)), cost: null, status: null, jump, children: [] });
      item = null;
      seen = new Map();
    } else if (kind === "ACTIVITY") {
      const id = text(at(idCol, r));
      const parent = text(at(parentCol, r));
      const row = { key: `act:${r}`, no: "", label: text(at(description, r)), cost: number(at(total, r)), status: null, jump, children: [] };
      if (!id) row.note = NEW_ACTIVITY;
      const under = id && parent ? seen.get(parent) : undefined;
      if (id) seen.set(id, row);
      if (under) under.children.push(row);
      else if (item) item.children.push(row);
      else { row.note = OUTSIDE_ITEM; out.push(row); }
    }
  }
  if (cost.truncated) {
    out.push({ key: "total:truncated", no: "", label: "Total", cost: null, status: null, total: true, jump: null, children: [],
               note: `Only the first ${cost.last} rows of ${sheet.tab} are read; the rest are not listed` });
  }
  return out;
}

/** The Bid Form's direct_cost row: {row, value}, found by its name; null when the sheet or the row is absent. */
export function directTotal(layout, bid) {
  const named = layout?.sheets?.bid?.named;
  if (!named || !bid?.columns) return null;
  const names = bid.columns[named.name] || [];
  const i = names.findIndex((v) => text(v) === "direct_cost");
  if (i < 0) return null;
  return { row: i + 1, value: number(bid.columns[named.value]?.[i]) };
}

/** Item number -> its ITEM row on the Cost Report (the first, if a number repeats). */
export function itemRowsOf(layout, cost) {
  const m = new Map();
  const sheet = layout?.sheets?.cost;
  if (!sheet || !cost?.columns) return m;
  const at = reader(cost);
  for (let r = sheet.first; r <= cost.last; r += 1) {
    if (text(at(sheet.tags.kind, r)) !== "ITEM") continue;
    const no = text(at(layout.items.code, r));
    if (no && !m.has(no)) m.set(no, r);
  }
  return m;
}

function figure(v, measure) {
  if (typeof v !== "number") return text(v);
  const digits = measure === "factor" ? 10 : 2;
  const rounded = Number(v.toFixed(digits));
  return (Object.is(rounded, -0) ? 0 : rounded).toLocaleString("en-US", { maximumFractionDigits: digits });
}

/** "pass", "fail" or "info" for a status cell by the declaration's words (first word, any case); an Excel error fails; else null. */
function statusOf(raw, statuses) {
  if (isError(raw)) return "fail";
  const word = text(raw).split(/\s+/)[0].toUpperCase();
  if (!word) return null;
  for (const kind of ["fail", "pass", "info"]) {
    if ((statuses?.[kind] || []).some((w) => String(w).toUpperCase() === word)) return kind;
  }
  return null;
}

/**
 * Check rows from the Checks sheet's columns, each with `named`: the item
 * number it names, or null. A row of kind "item" or "bid item" names the item
 * in its code column and jumps to that item's ITEM row on the Cost Report
 * (`itemRowOf`); any other row jumps to its own Checks row. A row with no
 * status the declaration knows (the warnings under the table) is not a check.
 */
export function checkRows(layout, checks, itemRowOf = new Map()) {
  const sheet = layout?.sheets?.checks;
  const c = layout?.checks?.columns;
  if (!sheet || !c || !checks?.columns) return [];
  const at = reader(checks);
  const cost = layout.sheets.cost;
  const out = [];
  for (let r = sheet.first; r <= checks.last; r += 1) {
    const raw = at(c.status, r);
    const status = statusOf(raw, layout.statuses);
    if (!status) continue;
    const kind = text(at(c.kind, r));
    const code = text(at(c.code, r));
    const measure = text(at(c.measure, r));
    const named = ITEM_KINDS.has(kind.toLowerCase()) && code ? code : null;
    const excel = at(c.excel, r), server = at(c.server, r), difference = at(c.difference, r);
    const parts = [];
    if (status !== "info" && text(excel) !== "") parts.push(`Excel ${figure(excel, measure)}`);
    if (text(server) !== "") parts.push(`BidSheet.ai ${figure(server, measure)}`);
    if (status !== "info" && text(difference) !== "") parts.push(`difference ${figure(difference, measure)}`);
    const guidance = text(raw);
    if (guidance && guidance.toUpperCase() !== guidance.split(/\s+/)[0].toUpperCase() && !isError(raw)) parts.push(guidance);
    const itemRow = named ? itemRowOf.get(named) : undefined;
    out.push({
      status,
      item: named ? `Item ${named}` : [code, text(at(c.description, r))].filter(Boolean).join(" ") || capital(kind),
      rule: [capital(kind), measure].filter(Boolean).join(" "),
      ref: `Checks row ${r}`,
      text: parts.join(" · "),
      jump: itemRow ? { sheet: cost.tab, row: itemRow, cols: `${layout.items.code}:${layout.items.total}` }
                    : { sheet: sheet.tab, row: r, cols: `${c.kind}:${c.status}` },
      named,
    });
  }
  return out;
}

/** Item number -> failing check count, for every item a pass or fail check names (an info row never names one). */
export function checkedItems(checks) {
  const m = new Map();
  for (const row of checks) {
    if (!row.named || row.status === "info") continue;
    m.set(row.named, (m.get(row.named) || 0) + (row.status === "fail" ? 1 : 0));
  }
  return m;
}
