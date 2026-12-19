/**
 * Detection and layout for exchange-stamped books (HeavyBook today): the stamp
 * says which pack built the book, and its declaration (the pack's pack.yaml)
 * says where everything is. Pure: no Office.js, and nothing here throws.
 */

export const STAMP = "exchange.stamp";
export const FORMAT = "estimate_format";
export const STALE = "exchange_stale";
const LEGACY = "hc.layout";
const KNOWN_CONTRACT = "1";
const KNOWN_SCHEMA = 1;

/** What a pack's declaration may omit: the Items columns and the checks table's columns. */
export const PACK_DEFAULTS = Object.freeze({
  heavybook: {
    items: { sheet: "cost_report", code: "A", description: "B", total: "R" },
    checkColumns: { kind: "A", code: "B", description: "C", measure: "D", excel: "E", server: "F", difference: "G", status: "I" },
  },
});

/** The estimate_format words that own a book with no stamp: HeavyBook, and its legacy name (heavybook/__init__.py ACCEPTED_FORMATS). */
export const EXCHANGE_FORMATS = Object.freeze(["heavybook", "heavycivil"]);

const formatWord = (facts) => {
  const f = facts?.props?.[FORMAT];
  return typeof f === "string" ? f.trim().split(/\s+/)[0].toLowerCase() : null;
};
const ownsFormat = (facts) => EXCHANGE_FORMATS.includes(formatWord(facts));
/** No format at all, or an exchange pack's: a stamp-less book is then ours to call bad rather than someone else's. */
const formatFree = (facts) => facts?.props?.[FORMAT] == null || ownsFormat(facts);

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

/**
 * The stamp the book carries: {stamp} parsed, {error} when it is there but unreadable, null when the book
 * carries neither the stamp cell nor the format property.
 */
export function readStamp(facts) {
  const cell = facts?.cells?.[STAMP];
  if (cell == null || cell === "") return ownsFormat(facts) ? { error: `${STAMP} is missing` } : null;
  if (typeof cell !== "string") return { error: `${STAMP} is not text` };
  try {
    const stamp = JSON.parse(cell);
    return isObj(stamp) ? { stamp } : { error: `${STAMP} is not a JSON object` };
  } catch {
    return { error: `${STAMP} is not JSON (a stamp cut off at Excel's 32,767-character cell limit?)` };
  }
}

/** "newer" when the stamp or its declaration is a contract or schema this code does not know; else null. */
function newerThanKnown(stamp) {
  const schemas = [stamp.schema, stamp.declaration?.schema];
  return String(stamp.contract) !== KNOWN_CONTRACT || schemas.some((s) => typeof s === "number" && s > KNOWN_SCHEMA);
}

/** A tag is a column letter, or an object naming one ({column}). */
const tagColumn = (t) => (typeof t === "string" ? t : isObj(t) && typeof t.column === "string" ? t.column : null);

function tagsOf(raw) {
  const tags = {};
  for (const [k, v] of Object.entries(isObj(raw) ? raw : {})) {
    const col = tagColumn(v);
    if (col) tags[k] = col;
  }
  return tags;
}

function sheetOf(key, d) {
  if (!isObj(d) || typeof d.tab !== "string") return null;
  return { key, tab: d.tab, first: d.first_row, header: d.header_row, tags: tagsOf(d.tags) };
}

/** {layout} for a usable stamp, {error} naming what is wrong. */
function resolve(stamp) {
  const decl = stamp?.declaration;
  const pack = stamp?.pack;
  if (typeof stamp?.contract !== "string") return { error: `${STAMP} names no contract` };
  if (!isObj(pack) || typeof pack.name !== "string") return { error: `${STAMP} names no pack` };
  if (!isObj(decl) || !isObj(decl.sheets)) return { error: `${STAMP} carries no declaration` };
  const nav = isObj(decl.navigator) ? decl.navigator : {};
  const defaults = PACK_DEFAULTS[pack.name];
  const items = isObj(nav.items) ? { ...defaults?.items, ...nav.items } : defaults?.items;
  if (!items) return { error: `the ${pack.name} pack declares no navigator.items, and this add-in has no default for it` };

  const entries = Object.entries(decl.sheets);
  const find = (pred) => entries.find(([, d]) => isObj(d) && pred(d)) || [];
  const costKey = items.sheet, costDecl = decl.sheets[costKey];
  const cost = sheetOf(costKey, costDecl);
  if (!cost) return { error: `the ${pack.name} declaration has no ${items.sheet} sheet` };
  const [crewsKey, crewsDecl] = find((d) => d.role === "blocks" && d.tab !== cost.tab);
  const crews = crewsKey ? sheetOf(crewsKey, crewsDecl) : null;

  const table = isObj(nav.tables?.checks) ? nav.tables.checks : {};
  const [checksKey, checksDecl] = find((d) => d.tab === table.sheet);
  const checks = checksKey ? sheetOf(checksKey, checksDecl) : null;

  const [bidKey, bidDecl] = find((d) => d.role === "flat" && isObj(d.named_rows));
  const bid = bidKey ? sheetOf(bidKey, bidDecl) : null;
  if (bid) bid.named = { name: bidDecl.named_rows.name_column, value: bidDecl.named_rows.value_column };

  const blocksOf = (d) => (d ? { blocks: d.blocks ?? null, markers: d.markers ?? null } : null);
  return {
    layout: {
      pack: pack.name, version: pack.version, estimateId: stamp.estimate_id, host: stamp.host,
      sheets: { cost, crews, checks, bid },
      items: { code: items.code, description: items.description, total: items.total },
      checks: { name: table.name, columns: isObj(table.columns) ? { ...defaults?.checkColumns, ...table.columns } : defaults?.checkColumns },
      templates: nav.templates ?? {}, statuses: nav.statuses ?? {}, cells: nav.cells ?? {},
      blocks: { cost: blocksOf(costDecl), crews: blocksOf(crewsDecl) },
    },
  };
}

/** The Layout a stamp declares, or null when it cannot be navigated. */
export function layoutOf(stamp) {
  try { return resolve(stamp).layout ?? null; } catch { return null; }
}

/** @returns {import("../../adapter.js").Verdict} */
export function detect(facts) {
  try {
    const got = readStamp(facts);
    if (!got) return facts?.cells?.[LEGACY] != null && formatFree(facts) ? "bad" : "no";
    if (got.error) return "bad";
    if (typeof got.stamp.contract !== "string") return "bad";
    if (newerThanKnown(got.stamp)) return "newer";
    return resolve(got.stamp).layout ? "yes" : "bad";
  } catch {
    return "bad";
  }
}

/** The message for a "bad" verdict. */
export function damage(facts) {
  try {
    const got = readStamp(facts);
    // A pre-stamp HeavyBook book carries hc.layout, and usually its format word too: name the older layout first.
    const stampless = facts?.cells?.[STAMP] == null || facts.cells[STAMP] === "";
    if (!got || (stampless && facts?.cells?.[LEGACY] != null)) {
      return `This book has an older ${LEGACY} layout and no ${STAMP}. Rebuild it with est-estimate build --pack heavybook.`;
    }
    if (got.error) return `${got.error}. Rebuild the workbook with est-estimate build --pack heavybook.`;
    return `${resolve(got.stamp).error ?? "The stamp is damaged"}. Rebuild the workbook with est-estimate build --pack heavybook.`;
  } catch {
    return `The ${STAMP} could not be read. Rebuild the workbook with est-estimate build --pack heavybook.`;
  }
}
