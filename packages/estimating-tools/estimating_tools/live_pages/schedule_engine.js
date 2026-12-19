// Schedule engine for the estimate schedule live page: a port of BidSheet.ai's
// own CPM forward pass and date layer, so the page can recompute what the
// server computes and prove it agrees (parity) before an estimator edits.
//
// Ported from BidManager:
//   Projects/services/schedule_network.py  apply_network, _bound
//   Projects/services/schedule_overlay.py  apply_schedule_overrides, _pin_offsets,
//                                          _start_from_anchor, _end_from_start,
//                                          _add_days, _whole
//   Projects/services/working_calendar.py  WorkingCalendar, for_estimate
// backward() is the page's own: BidSheet.ai has no backward pass.
//
// Self-contained on purpose (no imports): the page renderer inlines this file
// into a <script> and strips the `export` keywords.
//
// model = {
//   lanes: [{item_id, segments: [{key, duration}]}],          // WBS order
//   edges: [{succ: [item, key], pred: [item, key], type, lag}],
//   pins: {"item|key": offset},       // Start-On offsets, see pinOffsets()
//   pinDates: {"item|key": "YYYY-MM-DD"},  // optional: the stored start dates
//   calendar: {weekdays: [0..6 Mon..Sun], holidays: ["YYYY-MM-DD"]} | null,
//   anchor: "YYYY-MM-DD" | null,
// }
// Offsets are working days (decimals) from the anchor. Dates are ISO strings;
// day maths runs on UTC day numbers, never local time.

const DAY_MS = 86400000;

// Decimal arithmetic in binary floats: snap every sum to 1e-9 so offsets built
// from decimal durations (0.1 + 0.2) land on the value Decimal would hold.
function q(x) {
  return Math.round(x * 1e9) / 1e9;
}

function num(x) {
  const n = Number(x);
  return Number.isFinite(n) ? n : 0;
}

// Decimal.quantize(Decimal("1"), rounding=ROUND_HALF_UP): halves go away from zero.
export function roundHalfUp(x) {
  const r = Math.floor(q(Math.abs(num(x))) + 0.5);
  return x < 0 && r !== 0 ? -r : r;
}

export function keyOf(item, key) {
  return `${Math.trunc(Number(item))}|${String(key)}`;
}

// ---- dates on UTC day numbers -------------------------------------------

function dayNum(iso) {
  const [y, m, d] = String(iso).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / DAY_MS;
}

function isoOf(dn) {
  return new Date(dn * DAY_MS).toISOString().slice(0, 10);
}

// Python's date.weekday(): Monday 0 .. Sunday 6. Day 0 (1970-01-01) was a Thursday.
function weekday(dn) {
  return (((dn + 3) % 7) + 7) % 7;
}

// working_calendar.for_estimate: null or empty weekdays opt out (7-day maths).
function calendarOf(calendar) {
  if (!calendar || !Array.isArray(calendar.weekdays)) return null;
  const weekdays = new Set(
    calendar.weekdays.map(Number).filter((d) => Number.isInteger(d) && d >= 0 && d <= 6),
  );
  if (weekdays.size === 0) return null;
  return { weekdays, holidays: new Set((calendar.holidays || []).map(dayNum)) };
}

function isWorking(cal, dn) {
  return cal.weekdays.has(weekday(dn)) && !cal.holidays.has(dn);
}

function nextWorking(cal, dn) {
  while (!isWorking(cal, dn)) dn += 1;
  return dn;
}

function addWorking(cal, dn, n) {
  let remaining = n;
  while (remaining > 0) {
    dn += 1;
    if (isWorking(cal, dn)) remaining -= 1;
  }
  return dn;
}

function between(cal, base, target) {
  if (target <= base) return 0;
  let n = 0;
  for (let d = base; d < target; ) {
    d += 1;
    if (isWorking(cal, d)) n += 1;
  }
  return n;
}

// WorkingCalendar.next_working_day / add_working_days / working_days_between,
// on ISO dates (the calendar in the model's shape).
export function nextWorkingDay(calendar, iso) {
  return isoOf(nextWorking(calendarOf(calendar), dayNum(iso)));
}

export function addWorkingDays(calendar, iso, n) {
  return isoOf(addWorking(calendarOf(calendar), dayNum(iso), n));
}

export function workingDaysBetween(calendar, base, target) {
  return between(calendarOf(calendar), dayNum(base), dayNum(target));
}

// estimate_model._finish: the inclusive last working day of an activity
// running [start, end): the day before end, stepped back over non-working
// days (every day works without a calendar), never before start. This is the
// "Finish" people read (BidSheet.ai's finish_date, P6's and MS Project's);
// end stays exclusive for the maths and the drawing. ISO dates, or null.
export function lastWorkingDay(calendar, start, end) {
  if (!start || !end) return null;
  const cal = calendarOf(calendar);
  const s = dayNum(start);
  let d = dayNum(end) - 1;
  if (cal !== null) while (d > s && !isWorking(cal, d)) d -= 1;
  return isoOf(Math.max(d, s));
}

// _start_from_anchor: with a calendar, snap the anchor to a working day and
// count the offset in working days; otherwise the plain 7-day offset.
function startFromAnchor(cal, anchorDn, offset) {
  if (cal === null) return anchorDn + roundHalfUp(offset);
  return addWorking(cal, nextWorking(cal, anchorDn), roundHalfUp(offset));
}

// _end_from_start: start + duration, in working days when a calendar is set.
function endFromStart(cal, startDn, duration) {
  if (startDn === null) return null;
  if (cal === null) return startDn + roundHalfUp(duration);
  return addWorking(cal, startDn, roundHalfUp(duration));
}

// _pin_offsets: stored start dates to Start-On offsets, only when an anchor exists.
export function pinOffsets(pinDates, anchor, calendar) {
  const pins = {};
  if (!anchor) return pins;
  const cal = calendarOf(calendar);
  const anchorDn = dayNum(anchor);
  const snapped = cal !== null ? nextWorking(cal, anchorDn) : anchorDn;
  for (const [k, iso] of Object.entries(pinDates || {})) {
    if (!iso) continue;
    pins[k] = cal !== null ? between(cal, snapped, dayNum(iso)) : dayNum(iso) - anchorDn;
  }
  return pins;
}

// ---- the network ----------------------------------------------------------

// _bound: the earliest successor start one predecessor edge implies.
function bound(type, sPred, fPred, dSucc, lag) {
  if (type === "SS") return sPred + lag;
  if (type === "FF") return fPred + lag - dSucc;
  if (type === "SF") return sPred + lag - dSucc;
  return fPred + lag; // FS (default)
}

// The graph exactly as apply_network builds it: nodes in lane order (a
// duplicate key keeps its first place and its last duration), the implicit
// FS 0 lane chain first, then the explicit edges whose ends both exist.
function graphOf(model) {
  const duration = new Map();
  for (const lane of model.lanes || []) {
    for (const seg of lane.segments || []) duration.set(keyOf(lane.item_id, seg.key), num(seg.duration));
  }
  const succs = new Map();
  const preds = new Map();
  const indeg = new Map();
  for (const k of duration.keys()) {
    succs.set(k, []);
    preds.set(k, []);
    indeg.set(k, 0);
  }
  const add = (pred, succ, type, lag) => {
    succs.get(pred).push([succ, type, lag]);
    preds.get(succ).push([pred, type, lag]);
    indeg.set(succ, indeg.get(succ) + 1);
  };
  for (const lane of model.lanes || []) {
    let prev = null;
    for (const seg of lane.segments || []) {
      const k = keyOf(lane.item_id, seg.key);
      // A self-edge from duplicate consecutive keys would be a false cycle.
      if (prev !== null && prev !== k) add(prev, k, "FS", 0);
      prev = k;
    }
  }
  const edges = model.edges || [];
  for (const e of edges) {
    const pk = keyOf(e.pred[0], e.pred[1]);
    const sk = keyOf(e.succ[0], e.succ[1]);
    if (duration.has(pk) && duration.has(sk)) add(pk, sk, e.type || "FS", num(e.lag));
  }
  // As BidSheet.ai's does since #1992, the network always runs, pins
  // included, so an overridden duration reflows the later bars in its lane
  // and a pin moves its successors, with or without an edge.
  const pins = model.pins || {};
  return { duration, succs, preds, indeg, pins };
}

// Kahn's algorithm in apply_network's order. Returns the processing order, or
// null on a cycle.
function topo(g) {
  const indeg = new Map(g.indeg);
  const queue = [];
  for (const [k, n] of indeg) if (n === 0) queue.push(k);
  for (let i = 0; i < queue.length; i++) {
    for (const [v] of g.succs.get(queue[i])) {
      indeg.set(v, indeg.get(v) - 1);
      if (indeg.get(v) === 0) queue.push(v);
    }
  }
  return queue.length === g.duration.size ? queue : null;
}

const has = (obj, k) => Object.prototype.hasOwnProperty.call(obj, k);

// The forward pass. start/end are early offsets; drv names the predecessor
// whose bound set each start (null when pinned or held at zero).
export function forward(model) {
  const g = graphOf(model);
  const order = topo(g);
  if (order === null) return { start: {}, end: {}, cycle: true, drv: {} };
  const lower = new Map();
  const by = new Map();
  for (const k of g.duration.keys()) {
    lower.set(k, 0);
    by.set(k, null);
  }
  const start = {};
  const end = {};
  const drv = {};
  for (const u of order) {
    let su;
    if (has(g.pins, u)) {
      su = q(num(g.pins[u]));
      drv[u] = null;
    } else {
      su = Math.max(0, lower.get(u));
      drv[u] = lower.get(u) > 0 ? by.get(u) : null;
    }
    start[u] = su;
    const fu = q(su + g.duration.get(u));
    end[u] = fu;
    for (const [v, type, lag] of g.succs.get(u)) {
      const b = q(bound(type, su, fu, g.duration.get(v), lag));
      if (b > lower.get(v)) {
        lower.set(v, b);
        by.set(v, u);
      }
    }
  }
  return { start, end, cycle: false, drv };
}

// The page's backward pass, in the same offset space: late finish is
// max(end) over all activities; float = late start - early start. An edge into
// a pinned activity does not hold its predecessor back (a pin ignores it).
export function backward(model, fwd) {
  if (!fwd || fwd.cycle) return { lateStart: {}, lateEnd: {}, float: {} };
  const g = graphOf(model);
  const order = topo(g);
  if (order === null) return { lateStart: {}, lateEnd: {}, float: {} };
  let finish = 0;
  for (const k of order) finish = Math.max(finish, fwd.end[k]);
  const lateStart = {};
  const lateEnd = {};
  const float = {};
  for (let i = order.length - 1; i >= 0; i--) {
    const u = order[i];
    const du = g.duration.get(u);
    let ls = finish - du;
    for (const [v, type, lag] of g.succs.get(u)) {
      if (has(g.pins, v)) continue;
      const lv = lateStart[v];
      const dv = g.duration.get(v);
      let limit;
      if (type === "SS") limit = lv - lag;
      else if (type === "FF") limit = lv + dv - lag - du;
      else if (type === "SF") limit = lv + dv - lag;
      else limit = lv - lag - du;
      if (limit < ls) ls = limit;
    }
    lateStart[u] = q(ls);
    lateEnd[u] = q(ls + du);
  }
  for (const k of Object.keys(fwd.start)) float[k] = q(lateStart[k] - fwd.start[k]);
  // Report in lane order, like forward().
  const ordered = (m) => Object.fromEntries(Object.keys(fwd.start).map((k) => [k, m[k]]));
  return { lateStart: ordered(lateStart), lateEnd: ordered(lateEnd), float };
}

// The date layer: a stored start date wins; else anchor + start offset; else
// null. End = start + duration (working days with a calendar), exclusive;
// finish = lastWorkingDay(start, end), the inclusive day people read. Returns
// null with no anchor and no stored start, or on a cycle.
export function datesOf(model, fwd) {
  const pinDates = model.pinDates || {};
  const hasPinDates = Object.values(pinDates).some(Boolean);
  if (!fwd || fwd.cycle || (!model.anchor && !hasPinDates)) return null;
  const g = graphOf(model);
  const cal = calendarOf(model.calendar);
  const anchorDn = model.anchor ? dayNum(model.anchor) : null;
  const out = {};
  for (const k of Object.keys(fwd.start)) {
    let s = null;
    if (pinDates[k]) s = dayNum(pinDates[k]);
    else if (anchorDn !== null) s = startFromAnchor(cal, anchorDn, fwd.start[k]);
    const e = endFromStart(cal, s, g.duration.get(k));
    const start = s === null ? null : isoOf(s), end = e === null ? null : isoOf(e);
    out[k] = { start, end, finish: lastWorkingDay(model.calendar, start, end) };
  }
  return out;
}

// Compare the page's numbers with the server's serialized schedule
// (serialize_estimate_schedule: offsets as Decimal strings). Returns one row
// per disagreement: [{key, field, page, server}].
export function parity(model, server) {
  const fwd = forward(model);
  const serverCycle = Boolean(server && server.cycle_detected);
  if (fwd.cycle !== serverCycle) return [{ key: null, field: "cycle_detected", page: fwd.cycle, server: serverCycle }];
  if (fwd.cycle) return [];
  const dates = datesOf(model, fwd) || {};
  const out = [];
  const seen = new Set();
  for (const lane of (server && server.lanes) || []) {
    for (const seg of lane.segments || []) {
      const k = keyOf(lane.estimate_item_id, seg.activity_key);
      seen.add(k);
      if (!has(fwd.start, k)) {
        out.push({ key: k, field: "missing", page: null, server: k });
        continue;
      }
      const page = {
        start_offset: fwd.start[k],
        end_offset: fwd.end[k],
        start_date: dates[k] ? dates[k].start : null,
        end_date: dates[k] ? dates[k].end : null,
      };
      for (const field of ["start_offset", "end_offset"]) {
        const sv = seg[field] === null || seg[field] === undefined ? null : Number(seg[field]);
        if (sv === null || Math.abs(sv - page[field]) > 1e-6) out.push({ key: k, field, page: page[field], server: sv });
      }
      for (const field of ["start_date", "end_date"]) {
        const sv = seg[field] || null;
        if (sv !== page[field]) out.push({ key: k, field, page: page[field], server: sv });
      }
    }
  }
  for (const k of Object.keys(fwd.start)) {
    if (!seen.has(k)) out.push({ key: k, field: "missing", page: k, server: null });
  }
  return out;
}
