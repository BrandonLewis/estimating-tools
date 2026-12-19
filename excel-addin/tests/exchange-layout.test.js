import { test } from "node:test";
import assert from "node:assert/strict";
import { STAMP, FORMAT, readStamp, detect, damage, layoutOf, PACK_DEFAULTS } from "../core/packs/exchange/layout.js";
import { loadBook, factsOf, columnsOf, fakeX } from "./helpers/book.js";

const book = loadBook();
const stampOf = () => JSON.parse(book.cells[STAMP]);
const withStamp = (s) => factsOf(book, { cells: { [STAMP]: typeof s === "string" ? s : JSON.stringify(s) } });

test("detect: the fixture book is yes", () => {
  assert.equal(detect(factsOf(book)), "yes");
  assert.equal(readStamp(factsOf(book)).stamp.pack.name, "heavybook");
});

test("detect: no stamp and no format is no", () => {
  assert.equal(detect(factsOf(book, { props: {}, cells: {} })), "no");
  assert.equal(readStamp(factsOf(book, { props: {}, cells: {} })), null);
});

test("detect: a fieldbook-format book is no", () => {
  const f = factsOf(book, { props: { estimate_format: "fieldbook 1" }, cells: {} });
  assert.equal(detect(f), "no");
  assert.equal(readStamp(f), null);
  assert.equal(detect(factsOf(book, { props: { estimate_layout: "1" }, cells: { "est.layout": "{}" } })), "no");
});

test("detect: only an exchange format word claims a book with no stamp", () => {
  assert.equal(detect(factsOf(book, { props: { estimate_format: "heavybook 2" }, cells: {} })), "bad");
  assert.equal(detect(factsOf(book, { props: { estimate_format: "heavycivil 1" }, cells: {} })), "bad");
  assert.equal(detect(factsOf(book, { props: { estimate_format: "mystery 3" }, cells: {} })), "no");
  // a present stamp decides, whatever the format says
  assert.equal(detect(factsOf(book, { props: { estimate_format: "fieldbook 1" } })), "yes");
});

test("detect: hc.layout claims a stamp-less book only when its format is absent or an exchange word", () => {
  const legacy = { "hc.layout": "{}" };
  assert.equal(detect(factsOf(book, { props: { estimate_format: "fieldbook 1" }, cells: legacy })), "no");
  assert.equal(detect(factsOf(book, { props: { estimate_format: "heavycivil 1" }, cells: legacy })), "bad");
});

test("detect: a contract \"2\" stamp or a schema 2 declaration is newer", () => {
  assert.equal(detect(withStamp({ ...stampOf(), contract: "2" })), "newer");
  const s = stampOf();
  s.declaration.schema = 2;
  assert.equal(detect(withStamp(s)), "newer");
  assert.equal(detect(withStamp({ ...stampOf(), schema: 2 })), "newer");
});

test("detect: unparsable or partial stamps are bad", () => {
  const text = JSON.stringify({ ...stampOf(), extra: { pad: "x".repeat(40000) } });
  const cut = text.slice(0, 32767);
  assert.equal(detect(withStamp(cut)), "bad");
  assert.equal(detect(withStamp({ ...stampOf(), declaration: "pack: heavybook" })), "bad");
  const { pack, ...noPack } = stampOf();
  assert.equal(detect(withStamp(noPack)), "bad");
  assert.equal(detect(withStamp("[1]")), "bad");
  assert.equal(detect(factsOf(book, { cells: {} })), "bad");            // the format says heavybook; the stamp is gone
  assert.match(damage(withStamp(cut)), /exchange\.stamp/);
});

test("detect: an hc.layout-only book is bad, and damage says rebuild with est-estimate build --pack heavybook", () => {
  const f = factsOf(book, { props: {}, cells: { "hc.layout": "{}" } });
  assert.equal(detect(f), "bad");
  assert.match(damage(f), /est-estimate build --pack heavybook/);
});

test("damage: a pre-stamp HeavyBook book (its format word and hc.layout, no stamp) is named as the older layout", () => {
  // Books built before the exchange stamp carried both estimate_format "heavybook N" and the hc.layout name.
  const f = factsOf(book, { props: { estimate_format: "heavybook 2" }, cells: { "hc.layout": "{}" } });
  assert.equal(detect(f), "bad");
  assert.match(damage(f), /^This book has an older hc\.layout layout and no exchange\.stamp\./);
  // without hc.layout, the stamp is simply missing
  assert.match(damage(factsOf(book, { props: { estimate_format: "heavybook 2" }, cells: {} })), /^exchange\.stamp is missing/);
});

test("layout: tabs, tags and first rows come from the declaration", () => {
  const L = layoutOf(stampOf());
  assert.deepEqual([L.pack, L.version, L.estimateId, L.host], ["heavybook", "2", 1, "www.bidsheet.ai"]);
  assert.equal(L.sheets.cost.tab, "Cost Report");
  assert.equal(L.sheets.cost.key, "cost_report");
  assert.deepEqual([L.sheets.cost.first, L.sheets.cost.header], [5, 4]);
  assert.equal(L.sheets.cost.tags.kind, "W");
  assert.equal(L.sheets.cost.tags.id, "X");
  assert.equal(L.sheets.cost.tags.parent, "Z");
  assert.equal(L.sheets.crews.tab, "Crews");
  assert.equal(L.sheets.crews.tags.kind, "K");
  assert.equal(L.sheets.checks.tab, "Checks");
  assert.equal(L.sheets.bid.tab, "Bid Form");
  assert.deepEqual(L.sheets.bid.named, { name: "T", value: "C" });
  assert.deepEqual(L.items, { code: "A", description: "B", total: "R" });
  assert.equal(L.checks.name, "hc.checks");
  assert.equal(L.checks.columns.status, "I");
  assert.equal(L.templates.activity, "hc.tpl.activity");
  assert.deepEqual(L.statuses.pass, ["OK"]);
  assert.equal(L.cells.bid_totals, "hc.bid_totals");
  assert.equal(L.blocks.cost.blocks.activity.kind, "ACTIVITY");
  assert.ok(L.blocks.cost.markers.END);
  assert.equal(L.blocks.crews.blocks.crew.kind, "CREW");
});

test("layout: a heavybook stamp without navigator.items uses the pack default", () => {
  const whole = layoutOf(stampOf());
  const s = stampOf();
  delete s.declaration.navigator.items;
  delete s.declaration.navigator.tables.checks.columns;
  assert.deepEqual(layoutOf(s), whole);
  assert.deepEqual(whole.items, { code: PACK_DEFAULTS.heavybook.items.code, description: "B", total: "R" });
});

test("layout: an unknown pack without navigator.items cannot be navigated", () => {
  const s = stampOf();
  s.pack.name = "mystery";
  delete s.declaration.navigator.items;
  assert.equal(detect(withStamp(s)), "bad");
  assert.match(damage(withStamp(s)), /mystery/);
  assert.equal(layoutOf(s), null);
});

test("the book helpers answer from the fixture", async () => {
  assert.equal(FORMAT, "estimate_format");
  assert.equal(columnsOf(book, "Nope"), null);
  const x = fakeX(book, { dirty: true });
  const got = await x.readColumns("Cost Report", ["A"]);
  assert.deepEqual(Object.keys(got.columns), ["A"]);
  assert.equal(await x.readColumns("Nope", ["A"]), null);
  x.active = { sheet: "Crews", row: 7 };
  assert.deepEqual(await x.readDirty(), true);
  assert.deepEqual([(await x.readActiveColumns(["A"])).sheet, (await x.readActiveColumns(["A"])).row], ["Crews", 7]);
});

test("layout: a stamp whose checks columns are the old four-key shape is merged with the defaults", () => {
  const s = stampOf();
  s.declaration.navigator.tables.checks.columns = { kind: "A", code: "B", measure: "D", status: "I" };
  assert.deepEqual(layoutOf(s).checks.columns, layoutOf(stampOf()).checks.columns);
});

test("detect: a stamp with no contract, or a non-string one, is bad; a different contract is newer", () => {
  const noContract = stampOf();
  delete noContract.contract;
  assert.equal(detect(withStamp(noContract)), "bad");
  assert.equal(detect(withStamp({ ...stampOf(), contract: 1 })), "bad");
  assert.equal(detect(withStamp({ ...stampOf(), contract: "2" })), "newer");
});
