import { test } from "node:test";
import assert from "node:assert/strict";
import { assertAdapter, pick, flattenTree } from "../core/adapter.js";
import { fieldbook } from "../core/packs/fieldbook.js";
import { exchange } from "../core/packs/exchange/index.js";
import { STAMP, FORMAT, STALE, layoutOf } from "../core/packs/exchange/layout.js";
import { loadBook, factsOf, fakeX } from "./helpers/book.js";

const book = loadBook();
const facts = factsOf(book);
const layout = layoutOf(JSON.parse(book.cells[STAMP]));
const copy = (o) => JSON.parse(JSON.stringify(o));
const totals = (items) => flattenTree(items).filter(({ row }) => row.total).map(({ row }) => row);

test("the exchange adapter implements the whole interface", () => {
  assert.equal(assertAdapter(exchange), exchange);
  assert.ok(Object.isFrozen(exchange));
  assert.deepEqual([exchange.id, exchange.props, exchange.cells], ["exchange", [FORMAT, STALE], [STAMP, "hc.layout"]]);
});

test("pick: exchange owns the fixture book", () => {
  assert.equal(pick([fieldbook, exchange], facts).adapter, exchange);
  assert.equal(pick([fieldbook, exchange], facts).verdict, "yes");
});

test("pick: a fieldbook book that also carries exchange.stamp stays fieldbook's", () => {
  const fb = { props: { estimate_layout: "1" }, cells: { "est.layout": JSON.stringify({
    pack: "fieldbook", layout_version: 1, tables: ["index"], tags: { kind: "Q", code_chain: "R" },
    blocks: { item: "ITEM", head: "TASK", body: ["NOTE", "CREW", "LINE"], end: "END", sub: "SUBTOTAL", code_col: "A" } }),
    [STAMP]: book.cells[STAMP] }, sheetNames: ["Cost Summary"], activeSheet: "Cost Summary" };
  assert.equal(pick([fieldbook, exchange], fb).adapter, fieldbook);
});

test("load returns the layout from the stamp already in Facts", async () => {
  assert.deepEqual(await exchange.load(null, facts), layout);
});

test("source and tabs for the fixture", () => {
  assert.equal(exchange.source(layout), "HeavyBook 2 · estimate 1");
  assert.equal(exchange.source({ ...layout, pack: "other" }), "Other 2 · estimate 1");
  assert.deepEqual(exchange.tabs(layout), ["items", "checks", "insert", "readback"]);
  assert.deepEqual(exchange.tabs({ ...layout, checks: null }), ["items", "insert", "readback"]);
  assert.deepEqual(exchange.tabs({ ...layout, checks: { name: "x", columns: undefined } }), ["items", "insert", "readback"]);
  assert.deepEqual(exchange.tabs({ ...layout, templates: {} }), ["items", "checks", "readback"]);
  assert.equal(typeof exchange.itemsHint(layout), "string");
});

test("read: the fixture renders items, checks and exactly one direct total", async () => {
  const calls = [];
  const x = fakeX(book);
  const rc = x.readColumns;
  x.readColumns = async (sheet, cols) => { calls.push([sheet, [...cols].sort().join("")]); return rc(sheet, cols); };
  const data = await exchange.read(x, layout, facts);
  assert.deepEqual(data.codes, []);
  assert.ok(data.checks.length > 0);
  assert.equal(data.items[0].no, "12");
  assert.ok(data.items[0].status !== undefined);
  const t = totals(data.items);
  assert.equal(t.length, 1);
  assert.equal(data.items.at(-1), t[0]);
  assert.equal(typeof t[0].cost, "number");
  assert.deepEqual(t[0].jump, { sheet: "Bid Form", row: t[0].jump.row, cols: "A:C" });
  assert.ok(t[0].jump.row > 0);
  // only the declared letters are asked for
  const asked = Object.fromEntries(calls);
  assert.deepEqual(Object.keys(asked).sort(), ["Bid Form", "Checks", "Cost Report"]);
  assert.equal(asked["Bid Form"], "CT");
  assert.equal(asked["Checks"], "ABCDEFGI");
  assert.equal(asked["Cost Report"], ["A", "B", "R", "W", "X", "Z"].sort().join(""));
});

test("read: a truncated cost sheet still has one total, carrying the note and the cost", async () => {
  const b = copy(book);
  b.sheets["Cost Report"].truncated = true;
  const data = await exchange.read(fakeX(b), layout, facts);
  const t = totals(data.items);
  assert.equal(t.length, 1);
  assert.match(t[0].note, /Only the first/);
  assert.equal(typeof t[0].cost, "number");
  assert.equal(t[0].jump.sheet, "Bid Form");
});

test("read: checks is null without a checks table", async () => {
  const data = await exchange.read(fakeX(book), { ...layout, checks: null, sheets: { ...layout.sheets, checks: null } }, facts);
  assert.equal(data.checks, null);
  assert.ok(data.items.length > 0);
});

test("read: no Bid Form row means no total row", async () => {
  const b = copy(book);
  b.sheets["Bid Form"].columns.T = b.sheets["Bid Form"].columns.T.map(() => "");
  const data = await exchange.read(fakeX(b), layout, facts);
  assert.equal(totals(data.items).length, 0);
});
