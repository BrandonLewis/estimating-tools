// schedule_model.js: the one adapter from BidSheet.ai's read (contract 1.9's
// workbook schedule section) to the engine's model, on synthetic payloads
// (fixtures/schedule/modelfrom_workbook.json).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import * as Engine from "../schedule_engine.js";
import {
  axisOf,
  barSpan,
  finishLabel,
  startLabel,
  extrasOf,
  floatText,
  hasSchedule,
  laneColour,
  mismatches,
  modelFrom,
  parityInputs,
} from "../schedule_model.js";

const fixture = (name) =>
  JSON.parse(readFileSync(new URL(`./fixtures/schedule/${name}.json`, import.meta.url), "utf8"));
const WB = fixture("modelfrom_workbook");

const pageParity = (built) => {
  const { model, server } = parityInputs(built);
  return mismatches(Engine.parity(model, server), built);
};

test("workbook: lanes, durations and all the server's edges, a dangling one too", () => {
  const b = modelFrom("workbook", WB.network, Engine);
  assert.deepEqual(b.model.lanes, [
    { item_id: 301, segments: [{ key: "a1", duration: 3 }, { key: "a2", duration: 2 }] },
    { item_id: 302, segments: [{ key: "b1", duration: 3 }, { key: "b2", duration: 0 }] },
  ]);
  assert.equal(b.model.edges.length, 2);
  assert.deepEqual(b.model.edges[0], { succ: [302, "b1"], pred: [301, "a2"], type: "FS", lag: 1 });
  assert.deepEqual(b.model.calendar, { weekdays: [0, 1, 2, 3, 4], holidays: ["2026-03-09"] });
});

test("workbook: a null working_weekdays is no calendar (7-day maths)", () => {
  const p = structuredClone(WB.network);
  p.schedule.calendar.working_weekdays = null;
  assert.equal(modelFrom("workbook", p, Engine).model.calendar, null);
});

test("workbook: no anchor means offsets only, and parity leaves the dates out", () => {
  const b = modelFrom("workbook", WB.network, Engine);
  assert.equal(b.model.anchor, null);
  assert.equal(b.server.hasDates, false);
  assert.deepEqual(pageParity(b), []);
});

test("workbook: a disagreement on a plain activity counts once per activity", () => {
  const p = structuredClone(WB.network);
  Object.assign(p.schedule.activities[2], { start_offset: "7", end_offset: "10" });
  assert.deepEqual(pageParity(modelFrom("workbook", p, Engine)), ["302|b1"]);
});

test("negative float is shown, never clamped", () => {
  assert.equal(floatText(-3), "−3 WD (overlaps the next activity)");
  assert.equal(floatText(0), "0 WD");
  assert.equal(floatText(2.5), "2.5 WD");
  assert.equal(floatText(undefined), "–");
});

test("workbook: a cycle is flagged; the engine agrees and gives no dates", () => {
  const b = modelFrom("workbook", WB.cycle, Engine);
  assert.equal(b.server.cycle, true);
  const fwd = Engine.forward(b.model);
  assert.equal(fwd.cycle, true);
  assert.equal(Engine.datesOf({ ...b.model, anchor: "2026-03-02" }, fwd), null);
  assert.deepEqual(pageParity(b), []);
});

test("workbook: a cycle only one side sees is a mismatch", () => {
  const p = structuredClone(WB.cycle);
  p.schedule.cycle_detected = false;
  assert.deepEqual(pageParity(modelFrom("workbook", p, Engine)), ["cycle"]);
});

test("workbook: D1's schedule section, pins through the engine's pinOffsets", () => {
  const b = modelFrom("workbook", WB.payload, Engine);
  assert.equal(b.canPin, true);
  assert.equal(b.server.source, "workbook");
  assert.equal(b.model.anchor, "2026-03-02");
  assert.deepEqual(b.model.calendar, { weekdays: [0, 1, 2, 3, 4], holidays: [] });
  assert.deepEqual(b.model.pinDates, { "602|a21": "2026-03-16" });
  assert.deepEqual(b.model.pins, { "602|a21": 10 });
  assert.deepEqual(b.model.lanes, [
    { item_id: 601, segments: [{ key: "a11", duration: 4 }, { key: "a12", duration: 2 }] },
    { item_id: 602, segments: [{ key: "a21", duration: 3 }] },
  ]);
  // lag_days is a decimal string on the read, a number in the model.
  assert.deepEqual(b.model.edges, [{ succ: [602, "a21"], pred: [601, "a12"], type: "FS", lag: 0 }]);
  assert.equal(b.server.calendarV, "ca1e000000000003");
  assert.equal(b.server.maxDays, 13);
  assert.equal(b.server.finishDate, "2026-03-18");
  assert.equal(b.server.cycle, false);
});

test("workbook: lanes group activities on item_id in read order, joined to the items", () => {
  const b = modelFrom("workbook", WB.payload, Engine);
  assert.deepEqual(b.server.lanes.map((l) => [l.item_id, l.item_number, l.wbs, l.description]), [
    [601, "10", "", "Excavation"],
    [602, "20", "2 Walls", "Wall"],
  ]);
  const p = structuredClone(WB.payload);
  // An activity of an item the page of items left out still gets a lane, named by its id.
  p.schedule.activities.unshift({ ...p.schedule.activities[0], item_id: 699, activity_key: "a91" });
  const lanes = modelFrom("workbook", p, Engine).server.lanes;
  assert.deepEqual(lanes.map((l) => [l.item_id, l.item_number]), [[699, "699"], [601, "10"], [602, "20"]]);
});

test("workbook: each row keeps its v, its pin and its typed duration", () => {
  const b = modelFrom("workbook", WB.payload, Engine);
  const [e1, e2] = b.server.lanes[0].segments;
  const [b1] = b.server.lanes[1].segments;
  assert.deepEqual([e1.k, e1.v, e1.durOverride, e1.pinned, e1.overridden], ["601|a11", "5c00000000000001", null, null, false]);
  assert.deepEqual([e2.durOverride, e2.duration, e2.overridden], [2, 2, true]);
  assert.deepEqual([b1.pinned, b1.overridden, b1.start, b1.end, b1.start_date, b1.end_date],
    ["2026-03-16", true, 10, 13, "2026-03-16", "2026-03-19"]);
  // The finish people read: the last working day, as BidSheet.ai's finish_date has it.
  assert.equal(b1.finish_date, "2026-03-18");
  assert.equal(e1.finish_date, "2026-03-05");
  assert.equal(modelFrom("workbook", WB.payload).server.lanes[1].segments[0].finish_date, null); // no engine
  assert.equal(b.server.edges[0].id, 71);
  assert.equal(b.server.edges[0].v, "de00000000000071");
});

test("workbook: full parity on the default engine, pinned activities included", () => {
  const b = modelFrom("workbook", WB.payload, Engine);
  assert.equal(b.model.anchor, "2026-03-02");
  assert.deepEqual(pageParity(b), []);
  const p = structuredClone(WB.payload);
  p.schedule.activities[2].start_date = "2026-03-17";
  assert.deepEqual(pageParity(modelFrom("workbook", p, Engine)), ["602|a21"]);
});

test("workbook: with no edges a typed duration reflows its lane, and parity agrees (#1992)", () => {
  const p = structuredClone(WB.payload);
  p.schedule.edges = [];
  const [e1, e2] = p.schedule.activities;
  Object.assign(e1, { duration_days: "5", duration_override: "5", end_offset: "5", end_date: "2026-03-09" });
  Object.assign(e2, { start_offset: "5", end_offset: "7", start_date: "2026-03-09", end_date: "2026-03-11" });
  const b = modelFrom("workbook", p, Engine);
  assert.deepEqual(pageParity(b), []);
});

test("workbook: a pin with no anchor fixes only its own dates", () => {
  const p = structuredClone(WB.payload);
  p.schedule.anchor = null;
  const b = modelFrom("workbook", p, Engine);
  assert.deepEqual(b.model.pins, {});
  assert.deepEqual(b.model.pinDates, { "602|a21": "2026-03-16" });
  assert.equal(b.server.hasDates, true);
});

test("workbook: without an engine there are no pins, the dates stay", () => {
  const b = modelFrom("workbook", WB.payload);
  assert.deepEqual(b.model.pins, {});
  assert.deepEqual(b.model.pinDates, { "602|a21": "2026-03-16" });
});

test("hasSchedule: only a read with 1.9's schedule section", () => {
  assert.equal(hasSchedule(WB.payload), true);
  const { schedule, ...without } = WB.payload;
  assert.equal(hasSchedule(without), false);
  assert.equal(hasSchedule({ ...WB.payload, contract_version: "1.8", schedule: undefined }), false);
  assert.equal(hasSchedule({ schedule: { activities: [] } }), false);
  assert.equal(hasSchedule(null), false);
  assert.equal(hasSchedule({ error: "include: unknown section(s) schedule" }), false);
});

test("an unknown source is refused", () => {
  assert.throws(() => modelFrom("csv", {}), /source/);
});

test("extras render only when their key is present; today's server has none", () => {
  for (const b of [modelFrom("workbook", WB.network, Engine), modelFrom("workbook", WB.payload, Engine)]) {
    assert.deepEqual(extrasOf(b.model), []);
  }
  assert.deepEqual(extrasOf({ extras: { stages: [], nights: {} } }), ["stages", "nights"]);
  assert.deepEqual(extrasOf({ extras: { windows: [], scenario: "x" } }), ["windows", "scenario"]);
  assert.deepEqual(extrasOf({}), []);
});

test("extras are carried from the payload into model.extras", () => {
  const p = structuredClone(WB.network);
  Object.assign(p.schedule, { windows: [{ from: "2026-03-02", to: "2026-03-09" }], scenario: "Option B" });
  const b = modelFrom("workbook", p, Engine);
  assert.deepEqual(b.model.extras, { windows: [{ from: "2026-03-02", to: "2026-03-09" }], scenario: "Option B" });
  assert.deepEqual(extrasOf(b.model), ["windows", "scenario"]);
  const w = structuredClone(WB.payload);
  w.schedule.stages = [{ label: "Stage 1", from: "2026-03-02", to: "2026-03-06" }];
  w.nights = { "601|a11": ["2026-03-03"] }; // outside the schedule block: ignored
  assert.deepEqual(extrasOf(modelFrom("workbook", w, Engine).model), ["stages"]);
});

test("axis: dates with an anchor, working days without one", () => {
  assert.equal(axisOf(modelFrom("workbook", WB.payload, Engine)), "date");
  assert.equal(axisOf(modelFrom("workbook", WB.network, Engine)), "workday");
});

test("lane colours are keyed on the bid item, so they survive a refetch", () => {
  assert.match(laneColour(301), /^#[0-9a-f]{6}$/);
  assert.equal(laneColour(301), laneColour(301));
  assert.equal(laneColour(301), laneColour("301"));
  const seen = new Set([301, 302, 303, 304, 305, 306, 307, 308].map(laneColour));
  assert.ok(seen.size >= 4, `only ${seen.size} colours for 8 items`);
});

// ---- a pin with no anchor (contract 1.9 accepts it: dates for that bar only) ----

const noAnchorPin = () => {
  const p = structuredClone(WB.network);
  Object.assign(p.schedule.activities[0], { pinned_start: "2026-03-03", start_date: "2026-03-03", end_date: "2026-03-06" });
  return p;
};

test("no anchor, one pinned bar: a working-day axis, and every bar has a span", () => {
  const b = modelFrom("workbook", noAnchorPin(), Engine);
  assert.equal(b.server.hasDates, true);
  assert.equal(axisOf(b), "workday");
  for (const lane of b.server.lanes) {
    for (const seg of lane.segments) assert.ok(barSpan(axisOf(b), seg), `${seg.k} draws nothing`);
  }
  assert.deepEqual(barSpan("workday", b.server.lanes[1].segments[0]), [6, 9]);
  // With the anchor, the same read is dated.
  const p = noAnchorPin();
  p.schedule.anchor = "2026-03-02";
  assert.equal(axisOf(modelFrom("workbook", p, Engine)), "date");
});

test("barSpan: dates on a date axis, offsets on a working-day axis, the fallback when the row has none", () => {
  const v = { start: 2, end: 5, start_date: "2026-03-04", end_date: "2026-03-09" };
  const dn = (iso) => Date.UTC(...iso.split("-").map((x, i) => Number(x) - (i === 1 ? 1 : 0))) / 86400000;
  assert.deepEqual(barSpan("date", v), [dn("2026-03-04"), dn("2026-03-09")]);
  assert.equal(barSpan("date", { ...v, start_date: null }), null);
  assert.deepEqual(barSpan("workday", v), [2, 5]);
  assert.deepEqual(barSpan("workday", { start: null, end: null }, { start: 1, end: 4 }), [1, 4]);
  assert.equal(barSpan("workday", { start: null, end: null }), null);
});

test("start and finish text: a pinned bar keeps its dates on a working-day axis", () => {
  const b = modelFrom("workbook", noAnchorPin(), Engine);
  const [a1, a2] = b.server.lanes[0].segments;
  const fmt = (iso) => `<${iso}>`;
  assert.equal(startLabel("workday", a1, fmt), "<2026-03-03>");
  assert.equal(finishLabel("workday", a1, fmt), "<2026-03-05>");
  assert.equal(startLabel("workday", a2, fmt), "day 3");
  assert.equal(finishLabel("workday", a2, fmt), "day 5");
  assert.equal(startLabel("date", a2, fmt), "–");
  assert.equal(startLabel("workday", { start: null }, fmt), "–");
});

test("workbook: a lane's WBS comes from its activities' wbs (BidSheet.ai #1995), else from the item, else blank", () => {
  const p = structuredClone(WB.network);
  const first = p.schedule.activities[0];
  const lane = (b) => b.server.lanes.find((l) => l.item_id === Number(first.item_id));
  for (const a of p.schedule.activities) if (a.item_id === first.item_id) a.wbs = "9.9 From activities";
  assert.equal(lane(modelFrom("workbook", p, Engine)).wbs, "9.9 From activities");
  for (const it of p.items || []) delete it.wbs;
  for (const a of p.schedule.activities) delete a.wbs;
  assert.equal(lane(modelFrom("workbook", p, Engine)).wbs, "");
});
