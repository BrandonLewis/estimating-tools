// The schedule page's adapter: one function, modelFrom(source, payload), turns a
// BidSheet.ai read into the engine's model (see schedule_engine.js) plus what
// the page needs to draw the server's own numbers and to check parity.
//
// Self-contained on purpose (no imports, and it never imports the engine): the
// page renderer inlines this file as ScheduleModel. Where the engine is needed
// (pinOffsets) the caller passes it in, so node tests and the page share code.
//
// The source is "workbook": get_estimate_workbook(include=["schedule"]),
// contract 1.9 (D1), the page's only read. It carries the anchor, the
// calendar, every bar's computed offsets and dates, its pin (pinned_start) and
// typed duration (duration_override), and the edges with their ids, each row
// with its v. So the model is complete: pins, full parity, canPin true.
//
// built = modelFrom("workbook", payload, engine) = {
//   model:  the engine's model,
//   canPin: whether a start date can be pinned from this read (date dragging),
//   server: {source, cycle, hasDates, lanes: [{item_id, item_number, wbs,
//            description, segments: [{k, key, name, batch_label, crew,
//            cost_code, start, end, duration, durOverride, start_date,
//            end_date (exclusive), finish_date (the inclusive last working
//            day, through the engine's lastWorkingDay), overridden, pinned,
//            manhours, cost, v}]}], edges, parity, maxDays, finishDate,
//            calendarV},
// }

function num(x) {
  if (x === null || x === undefined || x === "") return null;
  const n = Number(x);
  return Number.isFinite(n) ? n : null;
}

function keyOf(item, key) {
  return `${Math.trunc(Number(item))}|${String(key)}`;
}

function calendarFrom(weekdays, holidays) {
  if (!Array.isArray(weekdays) || weekdays.length === 0) return null;
  return { weekdays: weekdays.map(Number), holidays: Array.isArray(holidays) ? holidays.map(String) : [] };
}

function edgeOf(e) {
  return {
    succ: [Number(e.successor_item_id), String(e.successor_key)],
    pred: [Number(e.predecessor_item_id), String(e.predecessor_key)],
    type: e.dep_type || "FS",
    lag: num(e.lag_days) || 0,
  };
}

function rowOf(itemId, s) {
  return {
    k: keyOf(itemId, s.activity_key),
    key: String(s.activity_key),
    name: s.name || "",
    batch_label: s.batch_label || "",
    crew: s.crew || "",
    cost_code: s.cost_code || "",
    start: num(s.start_offset),
    end: num(s.end_offset),
    duration: num(s.duration_days) || 0,
    // The typed duration (1.9's duration_override): null when the duration is
    // BidSheet.ai's own. duration is the effective one either way.
    durOverride: num(s.duration_override),
    start_date: s.start_date || null,
    end_date: s.end_date || null,
    finish_date: null, // set by finishDates() once the calendar is known
    overridden: num(s.duration_override) !== null || Boolean(s.pinned_start),
    pinned: s.pinned_start || null,
    manhours: num(s.manhours),
    cost: num(s.cost),
    v: s.v === undefined ? null : s.v,
  };
}

function parityServer(cycle, lanes) {
  return {
    cycle_detected: cycle,
    lanes: lanes.map((l) => ({
      estimate_item_id: l.item_id,
      segments: l.segments.map((s) => ({
        activity_key: s.key, start_offset: s.start, end_offset: s.end,
        start_date: s.start_date, end_date: s.end_date,
      })),
    })),
  };
}

// Each row's finish as people read it: the last working day of [start, end).
function finishDates(lanes, calendar, engine) {
  if (!engine || typeof engine.lastWorkingDay !== "function") return;
  for (const l of lanes) for (const s of l.segments) s.finish_date = engine.lastWorkingDay(calendar, s.start_date, s.end_date);
}

function modelOfLanes(lanes) {
  return lanes.map((l) => ({ item_id: l.item_id, segments: l.segments.map((s) => ({ key: s.key, duration: s.duration })) }));
}

// The extras the drawing can show, copied from where the read carries them.
function extrasFrom(src) {
  const out = {};
  for (const k of EXTRAS) if (src && src[k] !== undefined && src[k] !== null) out[k] = src[k];
  return out;
}

// ---- source: "workbook" (get_estimate_workbook, include ["schedule"], 1.9) ---
// D1: schedule = {anchor, calendar {working_weekdays, holidays, v}, max_days,
// finish_date (inclusive), cycle_detected, activities [{item_id, activity_key,
// name, duration_days, duration_override, start_offset, end_offset,
// start_date, end_date (exclusive), pinned_start, v}] in lane order, edges
// [{id, successor_item_id, successor_key, predecessor_item_id,
// predecessor_key, dep_type, lag_days (a decimal string), v}]}. Lanes group
// the activities on item_id in read order, joined to the workbook's items for
// the item number, WBS and description.
function fromWorkbook(p, engine) {
  const sched = (p && p.schedule) || {};
  const items = new Map(((p && p.items) || []).map((i) => [Number(i.id), i]));
  const lanes = [];
  const byItem = new Map();
  for (const a of sched.activities || []) {
    const id = Number(a.item_id);
    let lane = byItem.get(id);
    if (!lane) {
      const it = items.get(id) || {};
      lane = {
        item_id: id,
        item_number: it.item_number == null || it.item_number === "" ? String(id) : String(it.item_number),
        wbs: a.wbs || it.wbs || "", // activities[].wbs once BidSheet.ai #1995 lands
        description: it.description || "",
        segments: [],
      };
      byItem.set(id, lane);
      lanes.push(lane);
    }
    lane.segments.push(rowOf(id, a));
  }
  const cal = sched.calendar || {};
  const calendar = calendarFrom(cal.working_weekdays, cal.holidays);
  const anchor = sched.anchor || null;
  finishDates(lanes, calendar, engine);
  const pinDates = {};
  for (const l of lanes) for (const s of l.segments) if (s.pinned) pinDates[s.k] = s.pinned;
  const pins = engine && typeof engine.pinOffsets === "function" ? engine.pinOffsets(pinDates, anchor, calendar) : {};
  const cycle = Boolean(sched.cycle_detected);
  const model = {
    lanes: modelOfLanes(lanes),
    edges: (sched.edges || []).map(edgeOf),
    pins,
    pinDates,
    calendar,
    anchor,
    extras: extrasFrom(sched),
  };
  let maxDays = num(sched.max_days);
  if (maxDays === null) {
    for (const l of lanes) for (const s of l.segments) if (s.end !== null && (maxDays === null || s.end > maxDays)) maxDays = s.end;
  }
  return {
    model,
    canPin: true,
    server: {
      source: "workbook",
      cycle,
      hasDates: Boolean(anchor) || lanes.some((l) => l.segments.some((s) => s.start_date)),
      lanes,
      edges: (sched.edges || []).map((e) => ({ ...e })),
      parity: parityServer(cycle, lanes),
      maxDays,
      finishDate: sched.finish_date || null,
      calendarV: cal.v === undefined ? null : cal.v,
    },
  };
}

// Whether a workbook read carries contract 1.9's schedule section. A server
// below 1.9 (or one that refused the include) gives a read without it.
export function hasSchedule(payload) {
  const s = payload && payload.schedule;
  return Boolean(s && typeof s === "object" && Array.isArray(s.activities) && Array.isArray(s.edges));
}

export function modelFrom(source, payload, engine) {
  if (source === "workbook") return fromWorkbook(payload || {}, engine);
  throw new Error(`modelFrom: unknown source ${JSON.stringify(source)}`);
}

// What to hand the engine's parity(): the model (with the read's anchor) and
// the server's rows.
export function parityInputs(built) {
  return { model: built.model, server: built.server.parity };
}

// The engine's parity rows reduced to the activities that differ, date fields
// dropped when the estimate has no anchor. A cycle that only one side sees is
// reported as "cycle".
export function mismatches(rows, built) {
  const noDates = !built.model.anchor;
  const out = [];
  for (const r of rows || []) {
    const k = r.key === null ? "cycle" : r.key;
    if (noDates && (r.field === "start_date" || r.field === "end_date")) continue;
    if (!out.includes(k)) out.push(k);
  }
  return out;
}

// Working days for people: at most two decimals, no trailing zeros.
export function wd(n) {
  return String(Math.round(n * 100) / 100);
}

// Total float as shown. Negative float is real (an overridden duration that
// overruns the next activity) and is never clamped to 0.
export function floatText(f) {
  if (typeof f !== "number" || !Number.isFinite(f)) return "–";
  if (f < -1e-9) return `−${wd(-f)} WD (overlaps the next activity)`;
  return `${wd(Math.abs(f) < 1e-9 ? 0 : f)} WD`;
}

// The optional drawing extras, in drawing order, kept in model.extras. Each
// one renders only when its key is present; the read carries none today.
export const EXTRAS = ["windows", "stages", "nights", "scenario"];

export function extrasOf(model) {
  const x = (model && model.extras) || {};
  return EXTRAS.filter((k) => x[k] !== undefined && x[k] !== null);
}

// A date axis when the estimate has an anchor; else working days from day 0.
// Contract 1.9 accepts a pin with no anchor, and the read then dates that one
// bar only: the axis stays in working days, so every bar draws from its
// offsets, and the pinned bar's dates show in its Start and Finish text.
export function axisOf(built) {
  return built.model.anchor ? "date" : "workday";
}

function dayNum(iso) {
  const [y, m, d] = String(iso).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / 86400000;
}

// Where a bar sits on the axis, [from, to): UTC day numbers from its dates on
// a date axis, its offsets otherwise (fallback {start, end}, the recompute's,
// when the row has none). v = {start, end, start_date, end_date}. Null when
// there is nothing to draw.
export function barSpan(axis, v, fallback) {
  if (axis === "date") {
    const s = v.start_date, e = v.end_date || s;
    return s ? [dayNum(s), dayNum(e)] : null;
  }
  const f = fallback || {};
  const s = v.start !== null && v.start !== undefined ? v.start : f.start;
  const e = v.end !== null && v.end !== undefined ? v.end : f.end;
  return typeof s === "number" ? [s, typeof e === "number" ? e : s] : null;
}

// The Start and Finish text: the date on a date axis; on a working-day axis
// the date when the bar has one (a pin with no anchor), else "day N". Finish
// is the last working day (finish_date); the end offset off dates. fmt
// formats an ISO date.
export function startLabel(axis, v, fmt) {
  if (axis === "date" || v.start_date) return v.start_date ? fmt(v.start_date) : "–";
  return v.start === null || v.start === undefined ? "–" : `day ${wd(v.start)}`;
}

export function finishLabel(axis, v, fmt) {
  if (axis === "date" || v.finish_date) return v.finish_date ? fmt(v.finish_date) : "–";
  return v.end === null || v.end === undefined ? "–" : `day ${wd(v.end)}`;
}

// Bid-item colours: mid tones that hold up on both the light and dark panels.
export const PALETTE = ["#3b7dd8", "#2a9d8f", "#c47f2c", "#8e6cc4", "#5a9e3a", "#c4566e", "#4c6fd0", "#a08a28"];

// Keyed on the bid item's id (a small string hash), so a lane keeps its
// colour when a refetch adds, drops or reorders lanes.
export function laneColour(itemId) {
  let h = 0;
  for (const ch of String(itemId)) h = (Math.imul(h, 31) + ch.charCodeAt(0)) | 0;
  return PALETTE[Math.abs(h) % PALETTE.length];
}
