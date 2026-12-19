// schedule_changes.js: the page's edit state applied to the server's model,
// recomputed through the engine, and turned into a change list, a contract 1.9
// change set and the Markdown that Copy changes puts on the clipboard.
// Payloads are the synthetic modelfrom_workbook.json fixture.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import * as Engine from "../schedule_engine.js";
import { modelFrom } from "../schedule_model.js";
import {
  CONTRACT_VERSION,
  FIELD,
  MAX_SPAN_WD,
  VALUE_LIMIT,
  durationProblem,
  lagProblem,
  spanWD,
  OP,
  applyEdits,
  changeList,
  changeSet,
  emptyEdits,
  finishLine,
  hasClearedDuration,
  planFinish,
  projectFinish,
  settleConflicts,
  isEmpty,
  linksOf,
  markdown,
  normalizeEdits,
  opTarget,
  refuseLinks,
  serverLinks,
} from "../schedule_changes.js";

const fixture = (name) =>
  JSON.parse(readFileSync(new URL(`./fixtures/schedule/${name}.json`, import.meta.url), "utf8"));
const WB = () => modelFrom("workbook", fixture("modelfrom_workbook").payload, Engine);
// No anchor: offsets only, a lag, and an edge from an activity no longer scheduled.
const NET = () => modelFrom("workbook", fixture("modelfrom_workbook").network, Engine);

const edits = (over) => ({ ...emptyEdits(), ...over });
const recompute = (built, e) => {
  const model = applyEdits(built, e, Engine);
  const fwd = Engine.forward(model);
  return { model, fwd, bwd: Engine.backward(model, fwd), dates: Engine.datesOf(model, fwd) };
};

// ---- edit -> recompute through the engine -----------------------------------

test("no edits: the model is the server's, untouched and copied", () => {
  const b = NET();
  const m = applyEdits(b, emptyEdits(), Engine);
  assert.deepEqual(m, b.model);
  assert.notEqual(m, b.model);
  assert.notEqual(m.lanes, b.model.lanes);
  assert.equal(isEmpty(emptyEdits()), true);
});

test("a duration edit moves its successors", () => {
  const b = NET();
  const before = recompute(b, emptyEdits()).fwd;
  assert.equal(before.start["302|b1"], 6);
  const after = recompute(b, edits({ dur: { "301|a2": 4 } })).fwd;
  assert.equal(after.end["301|a2"], 7);
  assert.equal(after.start["302|b1"], 8); // FS +1 off a2's new end
  assert.equal(after.start["302|b2"], 11); // and the lane chain carries it on
  assert.equal(after.start["301|a1"], 0);
});

test("a decimal duration recomputes in decimals", () => {
  const after = recompute(NET(), edits({ dur: { "301|a1": 2.5 } })).fwd;
  assert.equal(after.start["301|a2"], 2.5);
  assert.equal(after.start["302|b1"], 5.5);
});

test("an added SS link with lag binds, once the pin that held it is removed", () => {
  const b = WB();
  assert.equal(recompute(b, emptyEdits()).fwd.start["602|a21"], 10); // pinned
  const e = edits({
    pin: { "602|a21": null },
    links: { "602|a21": [["601|a12", "FS", 0], ["601|a11", "SS", 7.5]] },
  });
  const r = recompute(b, e);
  assert.equal(r.fwd.start["602|a21"], 7.5);
  assert.equal(r.fwd.drv["602|a21"], "601|a11");
  assert.equal(r.model.edges.length, 2);
  assert.equal(r.model.pinDates["602|a21"], undefined);
  // 7.5 WD rounds half up to 8 working days from the anchor (Mon 2026-03-02).
  assert.equal(r.dates["602|a21"].start, "2026-03-12");
});

test("a pin edit maps the date to an offset with the engine's pinOffsets", () => {
  const r = recompute(WB(), edits({ pin: { "602|a21": "2026-03-18" } }));
  assert.equal(r.model.pins["602|a21"], 12);
  assert.equal(r.fwd.start["602|a21"], 12);
  assert.equal(r.dates["602|a21"].start, "2026-03-18");
});

test("1.9: with no edges a pin moves its successors and an unpin lets the lane place it (#1992)", () => {
  const p = fixture("modelfrom_workbook").payload;
  const b = modelFrom("workbook", { ...p, schedule: { ...p.schedule, edges: [] } }, Engine);
  const set = recompute(b, edits({ pin: { "601|a11": "2026-03-04" } }));
  assert.equal(set.fwd.start["601|a11"], 2);
  assert.equal(set.fwd.start["601|a12"], 6); // its lane successor follows
  assert.equal(set.dates["601|a12"].start, "2026-03-10");
  assert.equal(set.fwd.start["602|a21"], 10); // still pinned
  const unpin = recompute(b, edits({ pin: { "602|a21": null } }));
  assert.equal(unpin.fwd.start["602|a21"], 0); // first in its lane, nothing before it
  assert.equal(unpin.dates["602|a21"].start, "2026-03-02");
});

test("a link edit replaces only that activity's explicit predecessors; the lane chain stays", () => {
  const b = NET();
  assert.deepEqual(serverLinks(b, "302|b1"), [["301|a2", "FS", 1], ["999|gone", "FS", 0]]);
  const e = edits({ links: { "302|b1": [] } });
  assert.deepEqual(linksOf(b, e, "302|b1"), []);
  const r = recompute(b, e);
  assert.equal(r.model.edges.length, 0);
  // 1.9: the lane chain alone places it, first in its lane.
  assert.equal(r.fwd.start["302|b1"], 0);
});

test("a loop, a self-link and a duplicate are refused; a good link is not", () => {
  const b = WB();
  const none = emptyEdits();
  assert.equal(refuseLinks(b, none, "601|a11", [["602|a21", "FS", 0]], Engine), "loop");
  assert.equal(refuseLinks(b, none, "601|a11", [["601|a11", "FS", 0]], Engine), "self");
  assert.equal(refuseLinks(b, none, "602|a21", [["601|a12", "FS", 0], ["601|a12", "SS", 1]], Engine), "duplicate");
  assert.equal(refuseLinks(b, none, "602|a21", [["601|a12", "FS", 0], ["601|a11", "SS", 2]], Engine), null);
  // The loop check runs the engine's own forward pass on the trial edits.
  const trial = applyEdits(b, edits({ links: { "601|a11": [["602|a21", "FS", 0]] } }), Engine);
  assert.equal(Engine.forward(trial).cycle, true);
});

test("when the server's schedule already loops, an edit is not refused for the old loop", () => {
  const b = modelFrom("workbook", fixture("modelfrom_workbook").cycle, Engine);
  assert.equal(Engine.forward(b.model).cycle, true);
  assert.equal(refuseLinks(b, emptyEdits(), "501|x1", [], Engine), null);
});

test("normalizeEdits drops edits equal to the server's and those of vanished activities", () => {
  const b = NET();
  const e = edits({
    dur: { "301|a1": 3, "301|a2": 4, "777|x": 2 },
    pin: { "777|x": "2026-03-04" },
    links: { "302|b1": [["301|a2", "FS", 1], ["999|gone", "FS", 0]], "302|b2": [["777|x", "FS", 0], ["301|a1", "SS", 0]], "777|x": [] },
  });
  const { edits: out, dropped, droppedLinks } = normalizeEdits(b, e);
  assert.deepEqual(out.dur, { "301|a2": 4 });
  assert.deepEqual(out.pin, {});
  assert.deepEqual(out.links, { "302|b2": [["301|a1", "SS", 0]] });
  assert.deepEqual(dropped, ["777|x"]);
  assert.deepEqual(droppedLinks, ["777|x"]);
});

test("normalizeEdits reports a vanished link source apart from vanished edited activities", () => {
  const { edits: out, dropped, droppedLinks } = normalizeEdits(NET(), edits({ links: { "302|b2": [["888|y", "FS", 0]] } }));
  assert.deepEqual(dropped, []);
  assert.deepEqual(droppedLinks, ["888|y"]);
  assert.deepEqual(out.links, {}); // nothing left that differs from the server
});

test("normalizeEdits drops a pin equal to the server's", () => {
  const b = WB();
  const { edits: out } = normalizeEdits(b, edits({ pin: { "602|a21": "2026-03-16", "601|a11": null } }));
  assert.deepEqual(out.pin, {});
});

// ---- the change list ----------------------------------------------------------

test("changeList: one row per change, with the recomputed start and finish", () => {
  const b = WB();
  const e = edits({
    dur: { "601|a11": 5 },
    pin: { "602|a21": "2026-03-18" },
    links: { "602|a21": [["601|a12", "SS", 1.5], ["601|a11", "FF", -2]] },
  });
  const r = recompute(b, e);
  const rows = changeList(b, e, r);
  assert.deepEqual(rows.map((x) => [x.key, x.change, x.server, x.edited]), [
    ["601|a11", "duration (WD)", "4", "5"],
    ["602|a21", "start pinned", "2026-03-16", "2026-03-18"],
    ["602|a21", "link changed", "Haul (item 10) FS", "Haul (item 10) SS +1.5"],
    ["602|a21", "link added", "–", "Dig (item 10) FF -2"],
  ]);
  assert.equal(rows[0].name, "Dig (item 10)");
  assert.equal(rows[0].start, "2026-03-02");
  assert.equal(rows[0].finish, "2026-03-06"); // the last working day; the end is Mon 2026-03-09
  assert.equal(rows[1].start, "2026-03-18");
});

test("changeList: unpin and a removed link", () => {
  const b = WB();
  const e = edits({ pin: { "602|a21": null }, links: { "602|a21": [] } });
  const rows = changeList(b, e, recompute(b, e));
  assert.deepEqual(rows.map((x) => [x.change, x.server, x.edited]), [
    ["start pinned", "2026-03-16", "unpinned"],
    ["link removed", "Haul (item 10) FS", "–"],
  ]);
});

test("changeList: working-day starts when there are no dates", () => {
  const b = NET();
  const e = edits({ dur: { "301|a2": 4 } });
  const r = recompute(b, e); // no anchor: datesOf is null
  assert.equal(r.dates, null);
  const [row] = changeList(b, e, r);
  assert.deepEqual([row.name, row.start, row.finish], ["Grub (item 10)", "day 3", "day 7"]);
});

// ---- the change set (contract 1.9 ops, D2) ----------------------------------------

test("D2's op and field names live in one block", () => {
  assert.equal(CONTRACT_VERSION, "1.9");
  assert.deepEqual(OP, {
    scheduleSet: "schedule.set",
    dependencyCreate: "dependency.create",
    dependencyUpdate: "dependency.update",
    dependencyDelete: "dependency.delete",
  });
  assert.deepEqual(Object.values(FIELD).sort(), [
    "activity_key", "dep_type", "duration_days", "lag_days", "predecessor_item_id", "predecessor_key",
    "start_date", "successor_item_id", "successor_key",
  ]);
});

test("schedule.set: ref is the item id, v the bar's, fields name the bar and only what changed", () => {
  const ops = changeSet(WB(), edits({ dur: { "601|a11": 5 }, pin: { "602|a21": "2026-03-18" } }));
  assert.deepEqual(ops, [
    { op: "schedule.set", ref: 601, v: "5c00000000000001", fields: { activity_key: "a11", duration_days: "5" } },
    { op: "schedule.set", ref: 602, v: "5c00000000000003", fields: { activity_key: "a21", start_date: "2026-03-18" } },
  ]);
  const text = JSON.stringify(ops);
  for (const word of ["offset", "end_date", "finish_date", "estimate.update", "calendar.set", "anchor"]) assert.ok(!text.includes(word), word);
});

test("schedule.set: a duration and a pin on one bar are one op; start_date null unpins", () => {
  const ops = changeSet(WB(), edits({ dur: { "602|a21": 2.5 }, pin: { "602|a21": null } }));
  assert.deepEqual(ops, [
    { op: "schedule.set", ref: 602, v: "5c00000000000003", fields: { activity_key: "a21", start_date: null, duration_days: "2.5" } },
  ]);
});

test("schedule.set: duration_days null clears a typed duration", () => {
  const b = WB();
  const e = normalizeEdits(b, edits({ dur: { "601|a12": null } })).edits;
  assert.deepEqual(e.dur, { "601|a12": null });
  assert.deepEqual(changeSet(b, e), [
    { op: "schedule.set", ref: 601, v: "5c00000000000002", fields: { activity_key: "a12", duration_days: null } },
  ]);
  // Clearing a bar with no typed duration is a no-op, and is dropped.
  assert.deepEqual(normalizeEdits(b, edits({ dur: { "601|a11": null } })).edits.dur, {});
  // The page can't know the computed duration until BidSheet.ai answers: it keeps the bar as drawn.
  assert.equal(applyEdits(b, e, Engine).lanes[0].segments[1].duration, 2);
  const [row] = changeList(b, e, recompute(b, e));
  assert.deepEqual([row.change, row.server, row.edited], ["typed duration cleared", "2", "computed by BidSheet.ai on Save"]);
});

test("decimal strings: durations and lags never carry float noise", () => {
  const ops = changeSet(WB(), edits({ dur: { "601|a11": 0.1 + 0.2 }, links: { "602|a21": [["601|a12", "FS", 1 / 3]] } }));
  assert.equal(ops[0].fields.duration_days, "0.3");
  assert.equal(ops[1].fields.lag_days, "0.333333");
});

test("dependency.update: ref and v are the edge's; only the changed fields", () => {
  const b = WB();
  assert.deepEqual(changeSet(b, edits({ links: { "602|a21": [["601|a12", "SS", 0]] } })), [
    { op: "dependency.update", ref: 71, v: "de00000000000071", fields: { dep_type: "SS" } },
  ]);
  assert.deepEqual(changeSet(b, edits({ links: { "602|a21": [["601|a12", "FS", 1.5]] } })), [
    { op: "dependency.update", ref: 71, v: "de00000000000071", fields: { lag_days: "1.5" } },
  ]);
  assert.deepEqual(changeSet(b, edits({ links: { "602|a21": [["601|a12", "FF", -2]] } })), [
    { op: "dependency.update", ref: 71, v: "de00000000000071", fields: { dep_type: "FF", lag_days: "-2" } },
  ]);
});

test("dependency.delete: ref and v, no fields", () => {
  assert.deepEqual(changeSet(WB(), edits({ links: { "602|a21": [] } })), [
    { op: "dependency.delete", ref: 71, v: "de00000000000071" },
  ]);
});

test("dependency.create: a new: ref, the four ends, dep_type and lag_days as a decimal string", () => {
  assert.deepEqual(changeSet(WB(), edits({ links: { "602|a21": [["601|a12", "FS", 0], ["601|a11", "FF", -2]] } })), [
    {
      op: "dependency.create",
      ref: "new:link-1",
      fields: {
        successor_item_id: 602, successor_key: "a21", predecessor_item_id: 601, predecessor_key: "a11",
        dep_type: "FF", lag_days: "-2",
      },
    },
  ]);
  const [op] = changeSet(WB(), edits({ links: { "601|a11": [["602|a21", "SS", 0.5]] } }));
  assert.equal(op.fields.lag_days, "0.5");
  assert.equal(op.fields.dep_type, "SS");
});

test("a link re-pointed to another predecessor is a delete plus a create", () => {
  const ops = changeSet(WB(), edits({ links: { "602|a21": [["601|a11", "FS", 0]] } }));
  assert.deepEqual(ops, [
    { op: "dependency.delete", ref: 71, v: "de00000000000071" },
    {
      op: "dependency.create",
      ref: "new:link-1",
      fields: {
        successor_item_id: 602, successor_key: "a21", predecessor_item_id: 601, predecessor_key: "a11",
        dep_type: "FS", lag_days: "0",
      },
    },
  ]);
});

test("op order: schedule.set, then deletes, updates and creates, so a delete frees a reversal", () => {
  const b = WB();
  // Reverse the one edge: a21 no longer waits on a12, a12 now waits on a21... through a create
  // on another activity, which must come after the delete for D3's check.
  const e = edits({ dur: { "602|a21": 4 }, links: { "601|a11": [["602|a21", "FS", 0]], "602|a21": [] } });
  const ops = changeSet(b, e);
  assert.deepEqual(ops.map((o) => o.op), ["schedule.set", "dependency.delete", "dependency.create"]);
  assert.deepEqual(ops.map((o) => o.ref), [602, 71, "new:link-1"]);
});

test("new: tokens are unique in one set", () => {
  const ops = changeSet(WB(), edits({ links: { "601|a11": [["602|a21", "FS", 0]], "601|a12": [["602|a21", "SS", 0]], "602|a21": [] } }));
  const refs = ops.filter((o) => o.op === "dependency.create").map((o) => o.ref);
  assert.deepEqual(refs, ["new:link-1", "new:link-2"]);
});

test("opTarget maps an op back to the bar and the link the viewer edited", () => {
  const b = WB();
  const ops = changeSet(b, edits({ dur: { "601|a11": 5 }, links: { "602|a21": [["601|a11", "FS", 0]], "601|a12": [["602|a21", "SS", 0]] } }));
  assert.deepEqual(ops.map((o) => opTarget(b, o)), [
    { key: "601|a11", pred: null },
    { key: "602|a21", pred: "601|a12" },
    { key: "601|a12", pred: "602|a21" },
    { key: "602|a21", pred: "601|a11" },
  ]);
  assert.deepEqual(opTarget(b, { op: "dependency.update", ref: 999 }), { key: null, pred: null });
  assert.deepEqual(opTarget(b, null), { key: null, pred: null });
});

test("changeSet: an activity key holding a bar keeps it (split batches)", () => {
  const b = modelFrom("workbook", { schedule: {
    anchor: null, calendar: { working_weekdays: null, holidays: [] }, cycle_detected: false, edges: [],
    activities: [{ item_id: 5, activity_key: "a9#002", name: "Split", start_offset: "0", duration_days: "2", end_offset: "2", v: "5c00000000000009" }],
  } }, Engine);
  const [op] = changeSet(b, edits({ dur: { "5|a9#002": 3 } }));
  assert.equal(op.ref, 5);
  assert.equal(op.fields.activity_key, "a9#002");
});

// ---- Markdown and the finish line ---------------------------------------------

test("markdown: the table, the finish line, then the JSON change set", () => {
  const b = WB();
  const e = edits({ dur: { "601|a11": 5 } });
  const rows = changeList(b, e, recompute(b, e));
  const ops = changeSet(b, e);
  const md = markdown(rows, { title: "Schedule edits: Bridge | east", date: "2026-12-17", finish: "Finish: 2026-03-20", ops });
  const lines = md.split("\n");
  assert.equal(lines[0], "## Schedule edits: Bridge \\| east (2026-12-17)");
  assert.ok(md.includes("| Activity | Change | Server | Edited | Start | Finish |\n|---|---|---|---|---|---|\n"));
  assert.ok(md.includes("| Dig (item 10) | duration (WD) | 4 | 5 | 2026-03-02 | 2026-03-06 |"));
  assert.ok(md.includes("\nFinish: 2026-03-20\n"));
  const json = md.slice(md.indexOf("```json\n") + 8, md.lastIndexOf("\n```"));
  assert.deepEqual(JSON.parse(json), { contract_version: "1.9", ops });
});

test("markdown: no changes says so, and cell text cannot break the table", () => {
  assert.ok(markdown([], { title: "T", date: "2026-12-17", finish: "", ops: [] }).includes("No changes from BidSheet.ai's schedule."));
  const md = markdown([{ key: "1|a", name: "A|B\nC", change: "x", server: "1", edited: "2", start: "–", finish: "–" }],
    { title: "T", date: "2026-12-17", finish: "", ops: [] });
  assert.ok(md.includes("| A\\|B C | x | 1 | 2 | – | – |"));
});

test("finishLine: the computed finish and its change from the server's", () => {
  assert.equal(finishLine({ offset: 13, date: "2026-03-19" }, { offset: 15.5, date: "2026-03-24" }),
    "Finish: 2026-03-24, +2.5 WD later than BidSheet.ai's 2026-03-19.");
  assert.equal(finishLine({ offset: 13, date: null }, { offset: 11, date: null }),
    "Finish: day 11, 2 WD earlier than BidSheet.ai's day 13.");
  assert.equal(finishLine({ offset: 13, date: "2026-03-19" }, { offset: 13, date: "2026-03-19" }),
    "Finish: 2026-03-19, the same as BidSheet.ai's.");
  // A held offset with a later stored date: the date moved, the offset didn't.
  assert.equal(finishLine({ offset: 6, date: "2026-03-12" }, { offset: 6, date: "2026-03-13" }),
    "Finish: 2026-03-13, moved from BidSheet.ai's 2026-03-12.");
});

// ---- one finish convention: the inclusive last working day -------------------

// The view as the page draws it with no edits: the server's rows.
const shownOf = (b) => {
  const m = new Map();
  for (const l of b.server.lanes) for (const s of l.segments) m.set(s.k, { end: s.end, end_date: s.end_date, finish_date: s.finish_date, moved: false });
  return m;
};

test("projectFinish: BidSheet.ai's finish_date for its side, the last working day for the edited side", () => {
  const b = WB();
  const f = projectFinish(b, shownOf(b), true);
  assert.deepEqual(f, { server: { offset: 13, date: "2026-03-18" }, edited: { offset: 13, date: "2026-03-18" } });
  // No date axis: working days only.
  assert.deepEqual(projectFinish(b, shownOf(b), false), { server: { offset: 13, date: null }, edited: { offset: 13, date: null } });
  // A moved activity with no date: the edited finish has no date to claim.
  const m = shownOf(b); m.set("602|a21", { end: 15, end_date: null, finish_date: null, moved: true });
  assert.equal(projectFinish(b, m, true).edited.date, null);
});

test("the finish line and Review name the same date for the same schedule", () => {
  const b = WB();
  // Unedited: the line and a dry run of nothing agree on 2026-03-18.
  const f0 = projectFinish(b, shownOf(b), true);
  const line0 = finishLine(f0.server, f0.edited);
  const review0 = planFinish({ totals: { before: { schedule: { max_days: "13", finish_date: "2026-03-18" } }, after: { schedule: { max_days: "13", finish_date: "2026-03-18" } } } });
  assert.equal(line0, "Finish: 2026-03-18, the same as BidSheet.ai's.");
  assert.equal(review0, "Finish: 2026-03-18 → 2026-03-18");
  // a21 (pinned Mon 03-16) at 5 WD runs Mon-Fri: BidSheet.ai's dry run says Fri 2026-03-20.
  const e = edits({ dur: { "602|a21": 5 } });
  const r = recompute(b, e);
  const m = new Map();
  for (const l of b.server.lanes) for (const s of l.segments) {
    const d = r.dates[s.k];
    m.set(s.k, { end: r.fwd.end[s.k], end_date: d.end, finish_date: d.finish, moved: true });
  }
  const f1 = projectFinish(b, m, true);
  const line1 = finishLine(f1.server, f1.edited);
  const review1 = planFinish({ totals: { before: { schedule: { max_days: "13", finish_date: "2026-03-18" } }, after: { schedule: { max_days: "15", finish_date: "2026-03-20" } } } });
  assert.equal(line1, "Finish: 2026-03-20, +2 WD later than BidSheet.ai's 2026-03-18.");
  assert.equal(review1, "Finish: 2026-03-18 → 2026-03-20");
  const lineDates = line1.match(/\d{4}-\d\d-\d\d/g), reviewDates = review1.match(/\d{4}-\d\d-\d\d/g);
  assert.deepEqual([lineDates[1], lineDates[0]], reviewDates);
});

test("planFinish: formats each side, day N without a date, empty without schedule totals", () => {
  const fmt = (iso) => `<${iso}>`;
  assert.equal(planFinish({ totals: { before: { schedule: { max_days: "13", finish_date: null } }, after: { schedule: { max_days: "14.5", finish_date: null } } } }, fmt),
    "Finish: day 13 → day 14.5");
  assert.equal(planFinish({ totals: { before: { schedule: { max_days: "1", finish_date: "2026-03-02" } }, after: { schedule: { max_days: "2", finish_date: "2026-03-03" } } } }, fmt),
    "Finish: <2026-03-02> → <2026-03-03>");
  assert.equal(planFinish({ totals: { before: {}, after: {} } }), "");
  assert.equal(planFinish(null), "");
});

// ---- conflicted rows block Review until re-edited or discarded ---------------

test("settleConflicts: a row stays blocked until its edit changes or goes", () => {
  const before = edits({ dur: { "601|a11": 5 }, pin: { "602|a21": "2026-03-18" } });
  const blocked = ["601|a11", "602|a21"];
  // Nothing changed (a refetch that kept the edits): both stay.
  assert.deepEqual(settleConflicts(blocked, before, structuredClone(before)), blocked);
  // a11 re-edited, a21 untouched: only a21 stays.
  assert.deepEqual(settleConflicts(blocked, before, edits({ dur: { "601|a11": 6 }, pin: { "602|a21": "2026-03-18" } })), ["602|a21"]);
  // a21's edit discarded (or dropped as equal to their change): a21 goes.
  assert.deepEqual(settleConflicts(blocked, before, edits({ dur: { "601|a11": 5 } })), ["601|a11"]);
  // An edit to some other row unblocks nothing.
  assert.deepEqual(settleConflicts(blocked, before, edits({ dur: { "601|a11": 5, "601|a12": 3 }, pin: { "602|a21": "2026-03-18" } })), blocked);
  assert.deepEqual(settleConflicts([], before, before), []);
});

// ---- typed values within BidSheet.ai's bounds; a span the page can draw ----

test("durationProblem: refused as BidSheet.ai refuses it (> 0, under 1e6, not 0 at six decimals)", () => {
  assert.equal(VALUE_LIMIT, 1e6);
  for (const ok of [0.5, 1, 2.25, 999999.99, 0.000001]) assert.equal(durationProblem(ok), null, String(ok));
  for (const bad of [0, -1, 1e6, 1e7, 1e20, 0.0000004, NaN, Infinity]) assert.match(durationProblem(bad), /duration/i, String(bad));
  assert.match(durationProblem(1e6), /under 1,000,000/);
  assert.match(durationProblem(0.0000004), /more than 0/);
});

test("lagProblem: |lag| under 1e6, a finite number; leads are fine", () => {
  for (const ok of [0, 1.5, -3, 999999, -999999]) assert.equal(lagProblem(ok), null, String(ok));
  for (const bad of [1e6, -1e6, 1e8, NaN, -Infinity]) assert.match(lagProblem(bad), /lag/i, String(bad));
  assert.match(lagProblem(-1e6), /under 1,000,000/);
});

test("spanWD: the working days from the earliest start to the latest finish", () => {
  assert.equal(spanWD({ start: { a: 2, b: 0 }, end: { a: 5, b: 9.5 } }), 9.5);
  assert.equal(spanWD({ start: {}, end: {} }), 0);
  assert.equal(spanWD(null), 0);
});

test("a lag just inside the bound recomputes fast, and its span is past what the page draws", () => {
  const b = NET();
  const e = edits({ links: { "302|b1": [["301|a2", "FS", 999999]] } });
  const t = Date.now();
  const fwd = Engine.forward(applyEdits(b, e, Engine));
  assert.ok(Date.now() - t < 1000);
  assert.ok(spanWD(fwd) > MAX_SPAN_WD);
  assert.ok(spanWD(Engine.forward(b.model)) <= MAX_SPAN_WD);
});

// ---- a cleared typed duration: BidSheet.ai computes it, so the page can't ----

test("hasClearedDuration: only a pending clear (null), not a typed value", () => {
  assert.equal(hasClearedDuration(emptyEdits()), false);
  assert.equal(hasClearedDuration(edits({ dur: { "601|a12": 3 } })), false);
  assert.equal(hasClearedDuration(edits({ dur: { "601|a11": 5, "601|a12": null } })), true);
  assert.equal(hasClearedDuration(null), false);
});

test("finishLine with a cleared typed duration pending: Review recomputes it, never 'the same'", () => {
  const same = { offset: 13, date: "2026-03-18" };
  const line = finishLine(same, same, true);
  assert.doesNotMatch(line, /the same as BidSheet\.ai's/);
  assert.match(line, /recomputed by BidSheet\.ai on Review/);
  assert.equal(line, "Finish: recomputed by BidSheet.ai on Review, since a typed duration is cleared.");
  // Without one, unchanged.
  assert.equal(finishLine(same, same, false), "Finish: 2026-03-18, the same as BidSheet.ai's.");
});
