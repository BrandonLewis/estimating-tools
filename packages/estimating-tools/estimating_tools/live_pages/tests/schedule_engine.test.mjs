// The schedule engine against cases ported from BidSheet.ai (BidManager's
// Projects/tests/test_schedule_network.py, test_schedule_overlay*.py and
// test_working_calendar.py). Each fixture case names the test it came from.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  addWorkingDays,
  backward,
  datesOf,
  forward,
  lastWorkingDay,
  nextWorkingDay,
  parity,
  pinOffsets,
  roundHalfUp,
  workingDaysBetween,
} from "../schedule_engine.js";

const fixture = (name) =>
  JSON.parse(readFileSync(new URL(`./fixtures/schedule/${name}.json`, import.meta.url), "utf8"));

const EPS = 1e-9;
const near = (actual, expected, what) =>
  assert.ok(
    typeof actual === "number" && Math.abs(actual - expected) < EPS,
    `${what}: expected ${expected}, got ${actual}`,
  );

// A model as the page builds it: pins from the stored start dates, as
// _pin_offsets computes them.
const withPins = (model) =>
  model.pinDates && !model.pins
    ? { ...model, pins: pinOffsets(model.pinDates, model.anchor ?? null, model.calendar ?? null) }
    : model;

function checkCase(c) {
  const model = withPins(c.model);
  const fwd = forward(model);
  const e = c.expect;
  if ("pins" in e) assert.deepEqual(model.pins, e.pins, "pins");
  if ("cycle" in e) assert.equal(fwd.cycle, e.cycle, "cycle");
  for (const field of ["start", "end"]) {
    if (!(field in e)) continue;
    if (Object.keys(e[field]).length === 0) assert.deepEqual(fwd[field], {}, field);
    for (const [k, v] of Object.entries(e[field])) near(fwd[field][k], v, `${field} ${k}`);
  }
  if ("drv" in e) for (const [k, v] of Object.entries(e.drv)) assert.equal(fwd.drv[k], v, `drv ${k}`);
  if ("dates" in e) {
    const dates = datesOf(model, fwd);
    if (e.dates === null) assert.equal(dates, null);
    // The fixtures pin start and the exclusive end; finish (inclusive) is tested below.
    else for (const [k, v] of Object.entries(e.dates)) assert.deepEqual({ start: dates[k].start, end: dates[k].end }, v, `dates ${k}`);
  }
  if ("float" in e || "lateStart" in e || "lateEnd" in e) {
    const bwd = backward(model, fwd);
    for (const field of ["float", "lateStart", "lateEnd"]) {
      if (!(field in e)) continue;
      for (const [k, v] of Object.entries(e[field])) near(bwd[field][k], v, `${field} ${k}`);
    }
  }
}

for (const name of ["network", "pins", "cycle", "dates", "float", "baseline", "always_network"]) {
  for (const c of fixture(name).cases) {
    test(`${name}: ${c.name} [${c.source}]`, () => checkCase(c));
  }
}

// ---- #1992: the network always runs (contract 1.9) ----

const lane3 = () => ({
  lanes: [{ item_id: 201, segments: [{ key: "a1", duration: 5 }, { key: "a2", duration: 1 }, { key: "a3", duration: 3 }] }],
  edges: [],
  pins: {},
  anchor: "2026-03-02",
  calendar: null,
});

test("#1992: an unrelated edge changes nothing", () => {
  const a = lane3();
  const b = { ...lane3(), lanes: [...lane3().lanes, { item_id: 202, segments: [{ key: "x", duration: 1 }, { key: "y", duration: 1 }] }] };
  const c = { ...b, edges: [{ succ: [202, "y"], pred: [202, "x"], type: "SS", lag: 0 }] };
  const fb = forward(b), fc = forward(c);
  for (const k of ["201|a1", "201|a2", "201|a3"]) {
    near(fc.start[k], fb.start[k], `start ${k}`);
    near(fc.end[k], fb.end[k], `end ${k}`);
    near(fb.start[k], forward(a).start[k], `start ${k} vs no other lane`);
  }
  assert.deepEqual(datesOf(c, fc)["201|a3"], datesOf(b, fb)["201|a3"]);
});

test("#1992: a pin moves its successors with no edges", () => {
  const m = { ...lane3(), pins: { "201|a2": 7 } };
  const f = forward(m);
  near(f.start["201|a2"], 7, "pinned");
  near(f.start["201|a3"], 8, "successor");
});

test("a cycle gives no dates and no float", () => {
  const c = fixture("cycle").cases[0];
  const model = { ...c.model, anchor: "2026-09-01" };
  const fwd = forward(model);
  assert.equal(fwd.cycle, true);
  assert.deepEqual(fwd.drv, {});
  assert.equal(datesOf(model, fwd), null);
  assert.deepEqual(backward(model, fwd), { lateStart: {}, lateEnd: {}, float: {} });
});

test("ROUND_HALF_UP as Decimal.quantize does it: halves go away from zero", () => {
  assert.equal(roundHalfUp(2.5), 3);
  assert.equal(roundHalfUp(-2.5), -3);
  assert.equal(roundHalfUp(0.5), 1);
  assert.equal(roundHalfUp(-0.5), -1);
  assert.equal(roundHalfUp(2.4), 2);
  assert.equal(roundHalfUp(-2.4), -2);
  assert.equal(roundHalfUp(2.6), 3);
  assert.ok(Object.is(roundHalfUp(-0.4), 0), "no negative zero");
  // Binary noise from summed decimals must not move a half off its boundary.
  assert.equal(roundHalfUp(0.1 + 0.2 + 2.2), 3);
  assert.equal(roundHalfUp(1.15 + 1.35), 3);
});

// test_working_calendar.py, WorkingCalendarTests and WorkingDaysBetweenTests.
const MON_FRI = { weekdays: [0, 1, 2, 3, 4], holidays: [] };
test("calendar: next_working_day snaps forward [test_next_working_day_snaps_forward]", () => {
  assert.equal(nextWorkingDay(MON_FRI, "2026-09-05"), "2026-09-07");
});
test("calendar: next_working_day is identity on a working day [test_next_working_day_is_identity_on_working_day]", () => {
  assert.equal(nextWorkingDay(MON_FRI, "2026-09-04"), "2026-09-04");
});
test("calendar: a holiday is not a working day [test_is_working_day_skips_holiday]", () => {
  assert.equal(nextWorkingDay({ weekdays: [0, 1, 2, 3, 4], holidays: ["2026-09-04"] }, "2026-09-04"), "2026-09-07");
});
test("calendar: add_working_days skips the weekend [test_add_working_days_skips_weekend]", () => {
  assert.equal(addWorkingDays(MON_FRI, "2026-09-03", 2), "2026-09-07");
});
test("calendar: add_working_days of zero is identity [test_add_working_days_zero_is_identity]", () => {
  assert.equal(addWorkingDays(MON_FRI, "2026-09-03", 0), "2026-09-03");
});
test("calendar: add_working_days skips a holiday mid-span [test_add_working_days_skips_holiday_midspan]", () => {
  assert.equal(addWorkingDays({ weekdays: [0, 1, 2, 3, 4], holidays: ["2026-09-04"] }, "2026-09-03", 1), "2026-09-07");
});
test("calendar: a six-day week [test_six_day_week]", () => {
  assert.equal(addWorkingDays({ weekdays: [0, 1, 2, 3, 4, 5], holidays: [] }, "2026-09-04", 2), "2026-09-07");
});
test("calendar: working_days_between [WorkingDaysBetweenTests]", () => {
  assert.equal(workingDaysBetween(MON_FRI, "2026-01-05", "2026-01-05"), 0);
  assert.equal(workingDaysBetween(MON_FRI, "2026-01-05", "2026-01-12"), 5);
  assert.equal(workingDaysBetween({ weekdays: [0, 1, 2, 3, 4], holidays: ["2026-01-07"] }, "2026-01-05", "2026-01-09"), 3);
  assert.equal(workingDaysBetween(MON_FRI, "2026-01-05", addWorkingDays(MON_FRI, "2026-01-05", 7)), 7);
  assert.equal(workingDaysBetween(MON_FRI, "2026-01-12", "2026-01-05"), 0);
});
test("calendar: day maths ignores the local time zone (UTC day numbers)", () => {
  // Across the US DST change (2026-03-08) and a leap day.
  assert.equal(addWorkingDays({ weekdays: [0, 1, 2, 3, 4, 5, 6], holidays: [] }, "2026-03-07", 2), "2026-03-09");
  assert.equal(addWorkingDays({ weekdays: [0, 1, 2, 3, 4, 5, 6], holidays: [] }, "2028-02-28", 2), "2028-03-01");
});

// estimate_model._finish: the inclusive last working day of [start, end).
test("lastWorkingDay: the day before the exclusive end", () => {
  assert.equal(lastWorkingDay(MON_FRI, "2026-03-16", "2026-03-19"), "2026-03-18");
  assert.equal(lastWorkingDay(null, "2026-03-16", "2026-03-19"), "2026-03-18");
});
test("lastWorkingDay: steps back over a weekend or a holiday just before the end", () => {
  assert.equal(lastWorkingDay(MON_FRI, "2026-03-02", "2026-03-09"), "2026-03-06"); // end Mon: Fri
  assert.equal(lastWorkingDay({ weekdays: [0, 1, 2, 3, 4], holidays: ["2026-03-06"] }, "2026-03-02", "2026-03-09"), "2026-03-05");
  // Without a calendar every day works: the Sunday stands.
  assert.equal(lastWorkingDay(null, "2026-03-02", "2026-03-09"), "2026-03-08");
});
test("lastWorkingDay: a 0-WD milestone, and never before the start", () => {
  assert.equal(lastWorkingDay(MON_FRI, "2026-03-11", "2026-03-11"), "2026-03-11");
  // A stored start on a weekend, one day long: the step back stops at the start.
  assert.equal(lastWorkingDay(MON_FRI, "2026-03-07", "2026-03-09"), "2026-03-07");
  assert.equal(lastWorkingDay(MON_FRI, null, "2026-03-09"), null);
  assert.equal(lastWorkingDay(MON_FRI, "2026-03-02", null), null);
});
test("datesOf carries each activity's finish: the last working day, beside the exclusive end", () => {
  const model = { lanes: [{ item_id: 1, segments: [{ key: "a", duration: 5 }, { key: "m", duration: 0 }] }], edges: [], pins: {},
    anchor: "2026-03-02", calendar: MON_FRI };
  const d = datesOf(model, forward(model));
  assert.deepEqual(d["1|a"], { start: "2026-03-02", end: "2026-03-09", finish: "2026-03-06" });
  assert.deepEqual(d["1|m"], { start: "2026-03-09", end: "2026-03-09", finish: "2026-03-09" });
});

test("parity: the page agrees with a matching server payload", () => {
  const { model, server } = fixture("parity");
  assert.deepEqual(parity(model, server), []);
});

test("parity: every drifted field is named with both values", () => {
  const { model, server, drift } = fixture("parity");
  const bad = structuredClone(server);
  for (const d of drift) bad.lanes[d.lane].segments[d.segment][d.field] = d.value;
  assert.deepEqual(parity(model, bad), [
    { key: "102|a3", field: "start_offset", page: 4.5, server: 4 },
    { key: "102|a3", field: "end_date", page: "2026-03-10", server: "2026-03-11" },
  ]);
});

test("parity: a cycle on one side only is reported", () => {
  const { model, server } = fixture("parity");
  const res = parity(model, { ...server, cycle_detected: true });
  assert.deepEqual(res, [{ key: null, field: "cycle_detected", page: false, server: true }]);
});

test("parity: an activity the page does not know is reported", () => {
  const { model, server } = fixture("parity");
  const bad = structuredClone(server);
  bad.lanes[1].segments.push({ activity_key: "a9", start_offset: "0", end_offset: "1", start_date: null, end_date: null });
  assert.deepEqual(parity(model, bad), [{ key: "102|a9", field: "missing", page: null, server: "102|a9" }]);
});

// A synthetic estimate: `lanes` lanes of `per` activities, each lane after the
// first tied to the lane before by a mix of edge types.
function bigModel(lanes, per) {
  const types = ["FS", "SS", "FF", "SF"];
  const model = { lanes: [], edges: [], pins: {}, calendar: MON_FRI, anchor: "2026-01-05" };
  for (let i = 0; i < lanes; i++) {
    const segments = [];
    for (let j = 0; j < per; j++) segments.push({ key: `a${j}`, duration: 1 + ((i * 7 + j * 3) % 9) / 2 });
    model.lanes.push({ item_id: 1000 + i, segments });
    if (i > 0) {
      for (let j = 0; j < per; j += 3) {
        model.edges.push({ succ: [1000 + i, `a${j}`], pred: [999 + i, `a${(j + 1) % per}`], type: types[(i + j) % 4], lag: (j % 5) - 2 });
      }
    }
  }
  return model;
}

// The page targets tens of milliseconds here; the bound is loose so a loaded
// CI runner never fails a release on timing. It still catches an accidental
// quadratic (or day-by-day) blow-up.
test("500 activities compute in well under a second", () => {
  const model = bigModel(50, 10);
  forward(model); // warm the JIT
  const t0 = performance.now();
  const fwd = forward(model);
  const bwd = backward(model, fwd);
  const dates = datesOf(model, fwd);
  const ms = performance.now() - t0;
  assert.equal(fwd.cycle, false);
  assert.equal(Object.keys(fwd.start).length, 500);
  assert.equal(Object.keys(dates).length, 500);
  assert.ok(ms < 1000, `took ${ms.toFixed(1)} ms`);
  // With no pins every float is non-negative and something is critical.
  const floats = Object.values(bwd.float);
  assert.ok(floats.every((f) => f > -EPS), "no negative float");
  assert.ok(floats.some((f) => Math.abs(f) < EPS), "a critical path exists");
});
