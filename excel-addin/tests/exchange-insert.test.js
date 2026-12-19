import { test } from "node:test";
import assert from "node:assert/strict";
import { layoutOf } from "../core/packs/exchange/layout.js";
import { insertKinds, planInsert, readCursor, INSERT_FOOTER } from "../core/packs/exchange/insert.js";
import { loadBook, fakeX } from "./helpers/book.js";

const book = loadBook();
const stamp = () => JSON.parse(book.cells["exchange.stamp"]);
const layout = layoutOf(stamp());
const copy = (o) => JSON.parse(JSON.stringify(o));

/** The ctx readCursor gives for the cursor on `sheet` row `row` of `fixture`. */
async function ctxAt(sheet, row, fixture = book, lay = layout) {
  const x = fakeX(fixture);
  x.active = { sheet, row };
  return readCursor(x, lay);
}
/** A fixture copy with rows ({letter: value}) spliced into `sheet` so the first lands on row `at`. */
function withRows(sheet, at, rows) {
  const f = copy(book);
  const s = f.sheets[sheet];
  for (const letter of Object.keys(s.columns)) s.columns[letter].splice(at - 1, 0, ...rows.map((r) => r[letter] ?? ""));
  s.last += rows.length;
  return f;
}
const cost = (row, f) => ctxAt("Cost Report", row, f);
const crews = (row, f) => ctxAt("Crews", row, f);
/** The row an insert lands on, or "refused". */
async function at(what, row, f, ctxOf = cost) {
  const p = planInsert(what, await ctxOf(row, f));
  return p.refused ? "refused" : p.at;
}
const all = (what, rows, f, ctxOf) => Promise.all(rows.map((r) => at(what, r, f, ctxOf)));

const IN_ACTIVITY = "Put the cursor inside an activity on the Cost Report sheet: from its ACTIVITY row down to its END row.";
const IN_CREW = "Put the cursor inside a crew on the Crews sheet: from its crew row down to its end row.";

test("insertKinds: one per template the declaration names, in order, with the button texts", () => {
  assert.deepEqual(insertKinds(layout).map((k) => [k.what, k.label]), [
    ["activity", "New activity"], ["stepped", "New stepped activity"], ["resource", "New resource line"],
    ["step", "New step"], ["member", "New crew member"]]);
  assert.ok(insertKinds(layout).every((k) => k.sub.length > 0));
  assert.match(INSERT_FOOTER, /copy an existing one instead/);
});

test("insertKinds: only the templates the declaration names", () => {
  const s = stamp();
  delete s.declaration.navigator.templates.step;
  assert.deepEqual(insertKinds(layoutOf(s)).map((k) => k.what), ["activity", "stepped", "resource", "member"]);
  assert.deepEqual(insertKinds({ templates: {} }), []);
});

test("readCursor: the active sheet and row with that sheet's kind, id and parent columns, named by the declaration", async () => {
  const c = await cost(9);
  assert.equal(c.sheet, "Cost Report");
  assert.equal(c.row, 9);
  assert.equal(c.kinds[8], "RESOURCE");
  assert.equal(c.ids[8], "1");
  assert.equal(c.parents[8], "1");
  const k = await crews(11);
  assert.equal(k.kinds[10], "MEMBER");
  assert.equal(k.parents[10], "2");
  assert.deepEqual((await ctxAt("Bid Form", 3)).kinds, []);
});

test("each plan names the template the declaration names", async () => {
  assert.deepEqual(planInsert("resource", await cost(9)), { sheet: "Cost Report", at: 9, template: "hc.tpl.resource" });
  const names = await Promise.all(["activity", "stepped", "step"].map(async (w) => planInsert(w, await cost(22)).template));
  assert.deepEqual(names, ["hc.tpl.activity", "hc.tpl.stepped", "hc.tpl.step"]);
  assert.equal(planInsert("member", await crews(6)).template, "hc.tpl.member");
  const s = stamp();
  s.declaration.navigator.templates.resource = "my.tpl.res";
  assert.equal(planInsert("resource", await ctxAt("Cost Report", 9, book, layoutOf(s))).template, "my.tpl.res");
});

test("New resource line: at the cursor below START, else right after START; never below END", async () => {
  // Excavate: 7 ACTIVITY, 8 START, 9 RESOURCE, 10 END. Prep: 20 ACTIVITY, 21 STEPS, 22 STEP, 23 START, 24-25 RESOURCE, 26 END.
  assert.deepEqual(await all("resource", [7, 8, 9, 10]), [9, 9, 9, 10]);
  assert.deepEqual(await all("resource", [20, 21, 22, 23, 24, 25, 26]), [24, 24, 24, 24, 24, 25, 26]);
  assert.equal(await at("resource", 16), 18); // Ties, the child: its own block
});

test("New resource line: refused off any activity, naming where to put the cursor", async () => {
  for (const r of [1, 4, 5, 6, 31, 41, 47]) assert.equal(planInsert("resource", await cost(r)).refused, IN_ACTIVITY, `row ${r}`);
});

test("New step: between STEPS and START in a stepped activity; refused in one without steps", async () => {
  assert.deepEqual(await all("step", [20, 21, 22, 23, 24, 26]), [22, 22, 22, 23, 22, 22]);
  const refused = planInsert("step", await cost(9)).refused;
  assert.match(refused, /^This activity has no steps: add the activity's first step in BidSheet\.ai, then rebuild\. Or insert a New stepped activity/);
});

test("New activity: after the item's quantities, or after the END of the activity tree the cursor is in", async () => {
  assert.deepEqual(await all("activity", [5, 6]), [7, 7]); // item 12 and its quantity
  assert.deepEqual(await all("activity", [7, 8, 10]), [11, 11, 11]); // Excavate
  assert.deepEqual(await all("activity", [11, 15, 16, 19]), [20, 20, 20, 20]); // Walls and its child Ties
  assert.deepEqual(await all("stepped", [31, 41, 42, 46]), [32, 42, 43, 47]);
  for (const r of [1, 4]) assert.equal(planInsert("activity", await cost(r)).refused, "Put the cursor on a bid item or one of its activities.");
});

test("New activity: refused in the GROUP section", async () => {
  const f = withRows("Cost Report", 47, [{ W: "GROUP" }, { W: "ELEMENT_QTY", X: 9 }]);
  assert.deepEqual(await all("activity", [47, 48], f), ["refused", "refused"]);
});

test("New activity next to an inserted one: a blank-id activity is a root, whatever its Z holds", async () => {
  const block = [{ W: "ACTIVITY" }, { W: "START" }, { W: "RESOURCE" }, { W: "END" }];
  assert.deepEqual(await all("activity", [11, 14], withRows("Cost Report", 11, block)), [15, 15]);
  const copied = withRows("Cost Report", 20, [{ W: "ACTIVITY", Z: 2 }, { W: "START", Z: 2 }, { W: "END", Z: 2 }]);
  assert.deepEqual(await all("activity", [11, 20], copied), [20, 23]);
});

test("every Cost Report row, every kind: a plan lands inside the zone its rows belong to", async () => {
  const kinds = book.sheets["Cost Report"].columns.W;
  for (let row = 1; row <= 47; row += 1) {
    const res = planInsert("resource", await cost(row));
    const step = planInsert("step", await cost(row));
    const act = planInsert("activity", await cost(row));
    if (!res.refused) {
      let head = row;
      while (kinds[head - 1] !== "ACTIVITY") head -= 1;
      let end = row;
      while (kinds[end - 1] !== "END") end += 1;
      assert.ok(res.at > head && res.at <= end, `resource ${row}`);
      assert.ok(["RESOURCE", "END", "START"].includes(kinds[res.at - 1]) || kinds[res.at - 2] === "START" || kinds[res.at - 2] === "RESOURCE", `resource ${row}`);
    }
    if (!step.refused) assert.ok(["STEP", "START"].includes(kinds[step.at - 1]), `step ${row}`);
    if (!act.refused) {
      assert.ok(["ACTIVITY", "ITEM", undefined].includes(kinds[act.at - 1]), `activity ${row}`);
      assert.ok(["END", "ITEM", "ELEMENT_QTY"].includes(kinds[act.at - 2]), `activity ${row}`);
    }
  }
});

test("New crew member: inside the crew, below a library crew's NOTE; a library crew asks first", async () => {
  assert.deepEqual(await all("member", [5, 6, 7, 8], book, crews), [6, 6, 7, 8]);
  assert.deepEqual(await all("member", [9, 10, 11, 12], book, crews), [11, 11, 11, 12]);
  assert.equal(planInsert("member", await crews(6)).confirm, undefined);
  assert.match(planInsert("member", await crews(9)).confirm, /library crew: adding a member edits it, so read-back copies the crew into this estimate\.$/);
  for (const r of [1, 4, 13]) assert.equal(planInsert("member", await crews(r)).refused, IN_CREW);
});

test("the marker names come from the declaration, not constants", async () => {
  const s = stamp();
  const rename = (o) => JSON.parse(JSON.stringify(o).replaceAll("START", "OPEN").replaceAll("CREW_END", "CREW_STOP"));
  s.declaration = rename(s.declaration);
  const f = copy(book);
  f.sheets["Cost Report"].columns.W = f.sheets["Cost Report"].columns.W.map((k) => (k === "START" ? "OPEN" : k));
  f.sheets.Crews.columns.K = f.sheets.Crews.columns.K.map((k) => (k === "CREW_END" ? "CREW_STOP" : k));
  const lay = layoutOf(s);
  assert.equal(planInsert("resource", await ctxAt("Cost Report", 8, f, lay)).at, 9);
  assert.equal(planInsert("step", await ctxAt("Cost Report", 20, f, lay)).at, 22);
  assert.equal(planInsert("member", await ctxAt("Crews", 6, f, lay)).at, 6);
  // the old marker names are no longer markers
  assert.equal(planInsert("resource", await ctxAt("Cost Report", 8, book, lay)).refused, IN_ACTIVITY);
});

test("each kind refuses the other sheets, naming where to put the cursor", async () => {
  assert.match(planInsert("member", await cost(9)).refused, /inside a crew on the Crews sheet/);
  assert.match(planInsert("resource", await crews(6)).refused, /inside an activity on the Cost Report sheet/);
  assert.equal(planInsert("activity", await ctxAt("Bid Form", 6)).refused,
    "Put the cursor on a bid item or one of its activities on the Cost Report sheet.");
  assert.throws(() => planInsert("crew", { sheet: "Cost Report", row: 9, layout }), /unknown insert kind crew/);
});

test("a kind the declaration has no template for is refused, not planned", async () => {
  const s = stamp();
  delete s.declaration.navigator.templates.step;
  const lay = layoutOf(s);
  assert.match(planInsert("step", await ctxAt("Cost Report", 22, book, lay)).refused, /no prototype for New step/);
});

test("New activity: the note names the bid item it belongs to, and says items come from BidSheet.ai", async () => {
  const kinds = book.sheets["Cost Report"].columns.W;
  for (let row = 1; row <= 47; row += 1) {
    const act = planInsert("activity", await cost(row));
    if (act.refused) continue;
    let item = act.at - 1;
    while (kinds[item - 1] !== "ITEM") item -= 1;
    assert.match(act.fill, new RegExp(`^It is an activity of the bid item on row ${item}\\. `), `activity ${row}`);
    assert.match(act.fill, /add it in BidSheet\.ai, then rebuild the book\.$/);
  }
  assert.match(insertKinds(layout).find((k) => k.what === "activity").sub, /Bid items are not inserted here/);
});
