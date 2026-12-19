/**
 * The exchange adapter: books an exchange pack (HeavyBook today) stamps with
 * `exchange.stamp`. The stamp's declaration says where everything is
 * (layout.js); the modules beside this one read the sheets, plan inserts and
 * check read-back. This file puts them behind the adapter interface
 * (core/adapter.js).
 */
import { STAMP, FORMAT, STALE, readStamp, layoutOf, detect, damage } from "./layout.js";
import { itemTree, directTotal, itemRowsOf, checkRows, checkedItems } from "./items.js";
import { insertKinds, readCursor, planInsert, INSERT_FOOTER } from "./insert.js";
import { scan, readiness, readbackCommand } from "./readback.js";

const LEGACY = "hc.layout";
const NO_CELL = "Select a cell on the Cost Report.";
const HINT = "Click an item to open its row on the Cost Report; double-click, Enter or Space selects the whole row. The total row opens the Bid Form's direct cost.";

const capital = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const PACK_NAMES = { heavybook: "HeavyBook" };
const letters = (...xs) => [...new Set(xs.filter((c) => typeof c === "string" && c))];
const hasChecks = (layout) => !!layout?.checks?.columns && !!layout.sheets?.checks;

/** The columns of the Cost Report the Items tree reads. */
const costColumns = (layout) => letters(layout.items.code, layout.items.description, layout.items.total,
  layout.sheets.cost.tags.kind, layout.sheets.cost.tags.id, layout.sheets.cost.tags.parent);

/** The direct-total row: the truncated one itemTree ended with, filled in; else appended. Nothing without a Bid Form row. */
function withTotal(layout, items, bid) {
  const direct = directTotal(layout, bid);
  if (!direct) return items;
  const jump = { sheet: layout.sheets.bid.tab, row: direct.row, cols: `A:${layout.sheets.bid.named.value}` };
  const last = items[items.length - 1];
  if (last?.total) {
    last.cost = direct.value;
    last.jump = jump;
    return items;
  }
  return [...items, { key: "total", no: "", label: "Direct total", cost: direct.value, status: null, total: true, jump, children: [] }];
}

export const exchange = Object.freeze({
  id: "exchange",
  props: [FORMAT, STALE],
  cells: [STAMP, LEGACY],
  noCell: NO_CELL,

  detect,
  damage,
  async load(x, facts) {
    return layoutOf(readStamp(facts)?.stamp);
  },
  tabs(layout) {
    return ["items", ...(hasChecks(layout) ? ["checks"] : []),
            ...(Object.keys(layout.templates || {}).length ? ["insert"] : []), "readback"];
  },
  source(layout) {
    return `${PACK_NAMES[layout.pack] ?? capital(layout.pack)} ${layout.version} · estimate ${layout.estimateId}`;
  },
  itemsHint() {
    return HINT;
  },
  async read(x, layout, facts) {
    const { cost: costSheet, checks: checksSheet, bid: bidSheet } = layout.sheets;
    const cost = await x.readColumns(costSheet.tab, costColumns(layout));
    const checksRead = hasChecks(layout)
      ? await x.readColumns(checksSheet.tab, letters(...Object.values(layout.checks.columns))) : null;
    const bid = bidSheet?.named ? await x.readColumns(bidSheet.tab, letters(bidSheet.named.name, bidSheet.named.value)) : null;
    const checks = checksRead ? checkRows(layout, checksRead, itemRowsOf(layout, cost)) : null;
    const items = withTotal(layout, itemTree(layout, cost, checks ? checkedItems(checks) : new Map()), bid);
    return { items, checks, codes: [] };
  },
  readCursor,
  insertKinds,
  insertFooter() {
    return INSERT_FOOTER;
  },
  planInsert,
  scan: (x) => scan(x),
  readiness,
  readbackCommand,
});
