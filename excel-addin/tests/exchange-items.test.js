import { test } from "node:test";
import assert from "node:assert/strict";
import { layoutOf } from "../core/packs/exchange/layout.js";
import { itemTree, directTotal, checkRows, itemRowsOf, checkedItems, NEW_ACTIVITY, OUTSIDE_ITEM } from "../core/packs/exchange/items.js";
import { flattenTree, summarizeChecks } from "../core/adapter.js";
import { loadBook, columnsOf } from "./helpers/book.js";

const book = loadBook();
const layout = layoutOf(JSON.parse(book.cells["exchange.stamp"]));
const copy = (o) => JSON.parse(JSON.stringify(o));
const cost = () => copy(columnsOf(book, "Cost Report"));
const checks = () => copy(columnsOf(book, "Checks"));
const bid = () => copy(columnsOf(book, "Bid Form"));

/** Splice rows ({letter: value}) into a readColumns result so the first lands on row `at`. */
function insertRows(sheet, at, rows) {
  for (const letter of Object.keys(sheet.columns)) {
    sheet.columns[letter].splice(at - 1, 0, ...rows.map((r) => r[letter] ?? ""));
  }
  sheet.last += rows.length;
  return sheet;
}
const act = (extra = {}) => ({ W: "ACTIVITY", X: "", Z: "", B: "New", R: 5, ...extra });
const shape = (rows) => flattenTree(rows).map(({ row, depth }) => [row.key, depth, row.no, row.label]);

test("items: ITEM roots, ACTIVITY nested by its parent tag, a child under its parent activity", () => {
  assert.deepEqual(shape(itemTree(layout, cost(), new Map())), [
    ["item:5", 0, "12", "Concrete"], ["act:7", 1, "", "Excavate"], ["act:11", 1, "", "Walls"], ["act:16", 2, "", "Ties"],
    ["act:20", 1, "", "Prep"], ["act:27", 1, "", "Pour"],
    ["item:31", 0, "A1", "A1"], ["act:32", 1, "", "Fence"],
    ["item:36", 0, "B3", "B3"], ["act:38", 1, "", "Finish"],
    ["item:41", 0, "M1", "M1"],
    ["item:42", 0, "X1", "X1"], ["act:43", 1, "", "Extra"],
  ]);
});

test("items: each row selects A:<total> of its Cost Report row and carries the total column's cost", () => {
  const [concrete] = itemTree(layout, cost(), new Map());
  assert.deepEqual(concrete.jump, { sheet: "Cost Report", row: 5, cols: "A:R" });
  assert.deepEqual(concrete.children[1].children[0].jump, { sheet: "Cost Report", row: 16, cols: "A:R" });
  assert.deepEqual([concrete.cost, concrete.children[0].cost, concrete.children[0].no], [14657.4, 10401, ""]);
});

test("items: every column letter comes from the layout", () => {
  const moved = copy(layout);
  moved.items.total = "Q";
  moved.sheets.cost.tags.kind = "S";
  const sheet = cost();
  sheet.columns.Q = sheet.columns.R.map((v) => (typeof v === "number" ? v + 1 : v));
  sheet.columns.S = sheet.columns.W;
  sheet.columns.W = sheet.columns.W.map(() => "");
  const [first] = itemTree(moved, sheet, new Map());
  assert.deepEqual([first.jump.cols, first.cost], ["A:Q", 14658.4]);
});

test("items: a status only on items a check names, with the failing count", () => {
  const items = itemTree(layout, cost(), new Map([["12", 1], ["X1", 0]]));
  assert.deepEqual(items.map((r) => [r.no, r.status]), [["12", { fails: 1 }], ["A1", null], ["B3", null], ["M1", null], ["X1", { fails: 0 }]]);
  assert.ok(flattenTree(items).filter(({ depth }) => depth > 0).every(({ row }) => row.status === null));
});

test("items: an inserted activity (blank id) is a root of its item, with the new-activity note", () => {
  const children = itemTree(layout, insertRows(cost(), 11, [act({ B: "Haul" })]), new Map())[0].children;
  assert.deepEqual(children.map((r) => [r.label, r.note]), [
    ["Excavate", undefined], ["Haul", NEW_ACTIVITY], ["Walls", undefined], ["Prep", undefined], ["Pour", undefined]]);
  assert.equal(NEW_ACTIVITY, "new — not in the item total until applied");
  assert.deepEqual(children[2].children.map((r) => r.label), ["Ties"]);
});

test("items: a blank-id copy of a child activity is a root too, as read-back reads it", () => {
  const rows = insertRows(cost(), 20, [act({ B: "Ties again", Z: 2 })]);
  const concrete = itemTree(layout, rows, new Map())[0].children;
  assert.deepEqual(concrete.map((r) => r.label), ["Excavate", "Walls", "Ties again", "Prep", "Pour"]);
  assert.equal(concrete[2].note, NEW_ACTIVITY);
});

test("items: GROUP is a heading; quantities, steps, resources and markers are never listed", () => {
  const rows = insertRows(cost(), 47, [{ W: "GROUP", B: "Unassigned elements" }, { W: "ELEMENT_QTY", X: 9, A: "rebar_lb", B: "Wall C -- Rebar" }]);
  const items = itemTree(layout, rows, new Map());
  assert.deepEqual(items.at(-1), { key: "group:47", no: "", label: "Unassigned elements", cost: null, status: null,
                                   jump: { sheet: "Cost Report", row: 47, cols: "A:R" }, children: [] });
  assert.deepEqual([...new Set(flattenTree(items).map(({ row }) => row.key.split(":")[0]))], ["item", "act", "group"]);
});

test("items: an activity above every bid item is listed on its own, with read-back's objection", () => {
  const [first] = itemTree(layout, insertRows(cost(), 5, [act({ X: 99, B: "Stray" })]), new Map());
  assert.deepEqual([first.key, first.label, first.note], ["act:5", "Stray", OUTSIDE_ITEM]);
  assert.equal(OUTSIDE_ITEM, "outside any bid item — read-back will refuse it");
});

test("items: a truncated Cost Report says so on the total row", () => {
  const whole = itemTree(layout, cost(), new Map());
  assert.ok(!whole.some((r) => r.total));
  const sheet = cost();
  sheet.truncated = true;
  const rows = itemTree(layout, sheet, new Map());
  const total = rows.at(-1);
  assert.equal(total.total, true);
  assert.match(total.note, /46 rows/);
  assert.match(total.note, /not listed|cut off|past/);
  assert.equal(rows.length, whole.length + 1);
});

test("items: a missing Cost Report reads as no items", () => {
  assert.deepEqual(itemTree(layout, null, new Map()), []);
});

test("directTotal: the Bid Form row named direct_cost, wherever it sits", () => {
  assert.deepEqual(directTotal(layout, bid()), { row: 7, value: 18095 });
  assert.equal(directTotal(layout, { columns: { T: ["markup_percentage"], C: [10] } }), null);
  assert.equal(directTotal(layout, null), null);
});

test("itemRowsOf: item number to its ITEM row", () => {
  assert.deepEqual([...itemRowsOf(layout, cost())], [["12", 5], ["A1", 31], ["B3", 36], ["M1", 41], ["X1", 42]]);
});

const rowsOf = (sheet) => checkRows(layout, sheet, itemRowsOf(layout, cost()));
const byRow = (rows) => (n) => rows.find((c) => c.ref === `Checks row ${n}`);

test("checks: the fixture's rows map to pass, with figures, jumps and the item they name", () => {
  const rows = rowsOf(checks());
  assert.equal(rows.length, 57);
  const at = byRow(rows);
  assert.deepEqual(at(32), { status: "pass", item: "Item 12", rule: "Item cost", ref: "Checks row 32",
    text: "Excel 14,657.4 · BidSheet.ai 14,657.4 · difference 0", jump: { sheet: "Cost Report", row: 5, cols: "A:R" }, named: "12" });
  assert.deepEqual(at(47).jump, { sheet: "Cost Report", row: 5, cols: "A:R" });
  assert.equal(at(47).named, "12");
  assert.equal(at(47).rule, "Bid item bid total");
  assert.deepEqual([at(5).item, at(5).rule, at(5).named, at(5).jump], ["Excavate", "Activity cost", null, { sheet: "Checks", row: 5, cols: "A:I" }]);
  assert.deepEqual(at(60).jump, { sheet: "Checks", row: 60, cols: "A:I" });
  assert.equal(at(60).item, "concrete_cy Wall A -- Concrete");
  assert.equal(at(44).text, "Excel 1.1138159713 · BidSheet.ai 1.1138159713 · difference 0");
});

test("checks: an info row shows only the BidSheet.ai figure and is not counted", () => {
  const rows = rowsOf(checks());
  const info = byRow(rows)(39);
  assert.deepEqual([info.status, info.item, info.text, info.jump], ["info", "Item X1", "BidSheet.ai 100", { sheet: "Cost Report", row: 42, cols: "A:R" }]);
  const s = summarizeChecks(rows);
  assert.deepEqual([s.pass, s.fail, s.info.length], [55, 0, 2]);
});

test("checks: the declaration's fail words fail, including a multi-word status, and an Excel error fails", () => {
  const sheet = checks();
  sheet.columns.I[31] = "DIFF";
  sheet.columns.I[59] = "CHANGED -- re-export to reweight";
  sheet.columns.I[30] = "#REF!";
  sheet.columns.G[30] = "#REF!";
  const rows = rowsOf(sheet);
  const at = byRow(rows);
  assert.deepEqual([at(32).status, at(60).status, at(31).status], ["fail", "fail", "fail"]);
  assert.equal(at(31).text, "Excel 1,465.74 · BidSheet.ai 1,465.74 · difference #REF!");
  assert.deepEqual([...checkedItems(rows)], [["12", 2], ["A1", 0], ["B3", 0], ["M1", 0], ["X1", 0]]);
  assert.deepEqual(summarizeChecks(rows).failing.map((c) => c.ref), ["Checks row 31", "Checks row 32", "Checks row 60"]);
});

test("checks: an item check whose item has no ITEM row jumps to its Checks row", () => {
  const rows = checkRows(layout, checks(), new Map());
  assert.deepEqual(byRow(rows)(32).jump, { sheet: "Checks", row: 32, cols: "A:I" });
  assert.equal(byRow(rows)(32).named, "12");
});

test("checks: only items a pass or fail check names are counted; info never is", () => {
  const sheet = checks();
  for (let i = 0; i < sheet.last; i += 1) if (sheet.columns.B[i] === "X1") sheet.columns.I[i] = "export";
  assert.equal(checkedItems(rowsOf(sheet)).has("X1"), false);
});

test("checks: no checks sheet, no columns or no rows is an empty list, never a throw", () => {
  assert.deepEqual(checkRows(layout, null, new Map()), []);
  const bare = copy(layout);
  delete bare.checks;
  assert.deepEqual(checkRows(bare, checks(), new Map()), []);
  bare.checks = { name: "x" };
  assert.deepEqual(checkRows(bare, checks(), new Map()), []);
  assert.deepEqual(checkRows({ ...copy(layout), sheets: { ...layout.sheets, checks: null } }, checks(), new Map()), []);
});

test("checks: a book stamped with the old four-key checks columns still reads descriptions and figures", () => {
  const stamp = JSON.parse(book.cells["exchange.stamp"]);
  stamp.declaration.navigator.tables.checks.columns = { kind: "A", code: "B", measure: "D", status: "I" };
  const old = layoutOf(stamp);
  const items = itemRowsOf(old, cost());
  assert.deepEqual(checkRows(old, checks(), items), checkRows(layout, checks(), items));
  assert.match(checkRows(old, checks(), items).find((r) => r.text).text, /^Excel .* · BidSheet\.ai .* · difference /);
});

test("checks: a status's guidance after the word is appended to the row's text; a plain word leaves it alone", () => {
  const sheet = checks();
  sheet.columns.I[59] = "CHANGED -- re-export to reweight";
  sheet.columns.I[31] = "DIFF";
  const at = byRow(rowsOf(sheet));
  assert.equal(at(60).status, "fail");
  assert.ok(at(60).text.endsWith(" · CHANGED -- re-export to reweight"), at(60).text);
  assert.ok(at(60).text.startsWith("Excel "));
  assert.doesNotMatch(at(32).text, /DIFF/);
  assert.doesNotMatch(rowsOf(checks()).map((r) => r.text).join("|"), /OK/);
});
