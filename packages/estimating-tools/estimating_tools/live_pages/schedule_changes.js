// The schedule page's edits: what the estimator changed, applied to the
// server's model for a recompute, and written out as a change list, a
// contract 1.9 change set (the ops Review and Save send, and Copy changes
// shows) and the Markdown that Copy changes puts on the clipboard.
//
// Self-contained on purpose (no imports): the page renderer inlines this file
// as ScheduleChanges. Where the engine is needed (pinOffsets, forward) the
// caller passes it in, as schedule_model.js does.
//
// built = ScheduleModel.modelFrom(...)   (the server's model plus its rows)
// edits = {
//   dur:   {"item|key": working days | null},       // duration_days, decimals
//                                                   // allowed; null clears a
//                                                   // typed duration
//   pin:   {"item|key": "YYYY-MM-DD" | null},       // a Start-On date; null unpins
//   links: {"item|key": [[predKey, type, lag], …]}, // the activity's explicit
//                                                   // predecessors, the whole list
// }
// The implicit lane chain (FS 0 in WBS order) is never in `links`: it comes
// from the bid item's order and is not editable here.
//
// The change set writes only what contract 1.9 lets a client write: a pin
// (start_date) and a duration on schedule.set, and dependency create, update
// and delete. Offsets and dates are computed by BidSheet.ai and read-only; the
// anchor and the calendar are never written from this page.

// ---- contract 1.9's names (BidSheet.ai's spec, D2) --------------------------
// Every op and field name the change set writes, in one place: a rename in
// the contract is an edit here and nowhere else.
export const CONTRACT_VERSION = "1.9";
export const OP = {
  scheduleSet: "schedule.set",
  dependencyCreate: "dependency.create",
  dependencyUpdate: "dependency.update",
  dependencyDelete: "dependency.delete",
};
export const FIELD = {
  activityKey: "activity_key",
  startDate: "start_date",
  durationDays: "duration_days",
  successorItem: "successor_item_id",
  successorKey: "successor_key",
  predecessorItem: "predecessor_item_id",
  predecessorKey: "predecessor_key",
  depType: "dep_type",
  lagDays: "lag_days",
};
// A dependency.create's ref: "new:" and a token unique in the set.
const NEW_REF = (n) => `new:link-${n}`;

export function emptyEdits() {
  return { dur: {}, pin: {}, links: {} };
}

export function isEmpty(edits) {
  const e = edits || {};
  return !Object.keys(e.dur || {}).length && !Object.keys(e.pin || {}).length && !Object.keys(e.links || {}).length;
}

const has = (obj, k) => Object.prototype.hasOwnProperty.call(obj || {}, k);

function keyOf(item, key) {
  return `${Math.trunc(Number(item))}|${String(key)}`;
}

// "item|key" back to its parts. The item id is a number, so the first "|"
// splits it; an activity key may hold anything after that.
export function splitKey(k) {
  const i = String(k).indexOf("|");
  return { item_id: Number(String(k).slice(0, i)), activity_key: String(k).slice(i + 1) };
}

// Working days for people: at most two decimals, no trailing zeros.
function wd(n) {
  return String(Math.round(Number(n) * 100) / 100);
}

// A number as the decimal string the contract reads and writes ("1.5",
// "-2", "0"): at most six decimals, no float noise, no exponent.
export function decimalString(n) {
  const x = Math.round(Number(n) * 1e6) / 1e6;
  if (!Number.isFinite(x) || x === 0) return "0";
  return x.toFixed(6).replace(/\.?0+$/, "");
}

function segIndex(built) {
  const out = new Map();
  for (const lane of built.server.lanes) for (const seg of lane.segments) out.set(seg.k, { seg, lane });
  return out;
}

// The server's explicit predecessors of k, in the order the read gave them:
// [[predKey, type, lag]]. Edges whose predecessor isn't scheduled are kept, as
// the engine's model keeps them.
export function serverLinks(built, k) {
  const out = [];
  for (const e of built.model.edges) {
    if (keyOf(e.succ[0], e.succ[1]) === k) out.push([keyOf(e.pred[0], e.pred[1]), e.type || "FS", Number(e.lag) || 0]);
  }
  return out;
}

export function linksOf(built, edits, k) {
  const list = edits && edits.links && has(edits.links, k) ? edits.links[k] : serverLinks(built, k);
  return list.map((l) => l.slice());
}

function sameLink(a, b) {
  return a[0] === b[0] && (a[1] || "FS") === (b[1] || "FS") && Math.abs(Number(a[2]) - Number(b[2])) < 1e-9;
}

function sameLinks(x, y) {
  return x.length === y.length && x.every((p) => y.some((q) => sameLink(p, q)));
}

function serverDur(built, k) {
  for (const l of built.model.lanes) for (const s of l.segments) if (keyOf(l.item_id, s.key) === k) return Number(s.duration);
  return null;
}

const serverPin = (built, k) => (built.model.pinDates && built.model.pinDates[k]) || null;

// The bar's typed duration on the read (1.9's duration_override), or null.
function serverOverride(built, k) {
  for (const l of built.server.lanes) for (const s of l.segments) if (s.k === k) return s.durOverride == null ? null : Number(s.durOverride);
  return null;
}

// The server's model with the edits applied: a copy, never the original.
// Durations replace the lane's; pins set or clear a stored start date (mapped
// to a Start-On offset with the engine's pinOffsets); a link list replaces the
// activity's explicit predecessors.
export function applyEdits(built, edits, engine) {
  const base = built.model;
  const e = edits || emptyEdits();
  const model = {
    ...base,
    lanes: base.lanes.map((l) => ({
      item_id: l.item_id,
      segments: l.segments.map((s) => {
        const k = keyOf(l.item_id, s.key);
        // A cleared typed duration (null) keeps the bar as drawn: the computed
        // duration it falls back to is BidSheet.ai's, and Review shows it.
        return { key: s.key, duration: has(e.dur, k) && e.dur[k] !== null ? Number(e.dur[k]) : s.duration };
      }),
    })),
    edges: base.edges.map((x) => ({ succ: x.succ.slice(), pred: x.pred.slice(), type: x.type, lag: x.lag })),
    pins: { ...(base.pins || {}) },
    pinDates: { ...(base.pinDates || {}) },
  };
  const linked = Object.keys(e.links || {});
  if (linked.length) {
    const replaced = new Set(linked);
    model.edges = model.edges.filter((x) => !replaced.has(keyOf(x.succ[0], x.succ[1])));
    for (const k of linked) {
      const s = splitKey(k);
      for (const [pk, type, lag] of e.links[k]) {
        const p = splitKey(pk);
        model.edges.push({ succ: [s.item_id, s.activity_key], pred: [p.item_id, p.activity_key], type: type || "FS", lag: Number(lag) || 0 });
      }
    }
  }
  const pinned = Object.keys(e.pin || {});
  if (pinned.length) {
    for (const k of pinned) {
      if (e.pin[k]) model.pinDates[k] = e.pin[k];
      else delete model.pinDates[k];
      delete model.pins[k];
    }
    const mapped = engine && typeof engine.pinOffsets === "function"
      ? engine.pinOffsets(Object.fromEntries(pinned.filter((k) => e.pin[k]).map((k) => [k, e.pin[k]])), model.anchor, model.calendar)
      : {};
    Object.assign(model.pins, mapped);
    // The network always runs, so a pin moves its successors with or
    // without edges; the engine decides.
  }
  return model;
}

// Why a new predecessor list for k is refused, or null when it isn't:
// "self" (k waits on itself), "duplicate" (one predecessor twice) or "loop"
// (the engine's forward pass finds a cycle, as BidSheet.ai's dry run would).
// A schedule that already loops refuses nothing for that old loop.
export function refuseLinks(built, edits, k, list, engine) {
  const seen = new Set();
  for (const [pk] of list) {
    if (pk === k) return "self";
    if (seen.has(pk)) return "duplicate";
    seen.add(pk);
  }
  const before = engine.forward(applyEdits(built, edits, engine)).cycle;
  if (before) return null;
  const trial = { ...(edits || emptyEdits()), links: { ...((edits && edits.links) || {}), [k]: list } };
  return engine.forward(applyEdits(built, trial, engine)).cycle ? "loop" : null;
}

// The edits with every no-op removed (a value equal to the server's) and
// every edit on an activity the read no longer has dropped. Returns
// {edits, dropped, droppedLinks}: dropped = edited activities that vanished;
// droppedLinks = vanished activities that a link edit waited on (those links
// were removed). Run on each refetch and each commit.
export function normalizeEdits(built, edits) {
  const index = segIndex(built);
  const out = emptyEdits();
  const dropped = new Set();
  const droppedLinks = new Set();
  const e = edits || emptyEdits();
  for (const [k, v] of Object.entries(e.dur || {})) {
    if (!index.has(k)) { dropped.add(k); continue; }
    if (v === null) {
      // Clearing a typed duration: a no-op when the read has none.
      if (serverOverride(built, k) !== null) out.dur[k] = null;
      continue;
    }
    const n = Number(v);
    if (Number.isFinite(n) && Math.abs(n - serverDur(built, k)) > 1e-9) out.dur[k] = n;
  }
  for (const [k, v] of Object.entries(e.pin || {})) {
    if (!index.has(k)) { dropped.add(k); continue; }
    if ((v || null) !== serverPin(built, k)) out.pin[k] = v || null;
  }
  for (const [k, list] of Object.entries(e.links || {})) {
    if (!index.has(k)) { dropped.add(k); continue; }
    const server = serverLinks(built, k);
    const serverPreds = new Set(server.map((l) => l[0]));
    const kept = [];
    for (const l of list) {
      if (!index.has(l[0]) && !serverPreds.has(l[0])) { droppedLinks.add(l[0]); continue; }
      kept.push([l[0], l[1] || "FS", Number(l[2]) || 0]);
    }
    if (!sameLinks(kept, server)) out.links[k] = kept;
  }
  return { edits: out, dropped: [...dropped], droppedLinks: [...droppedLinks] };
}

// ---- bounds ------------------------------------------------------------------

// BidSheet.ai refuses a duration_days that is not > 0 or not under 1e6, and a
// lag_days whose size is not under 1e6 (contract 1.9's schedule ops). The
// page refuses the same values as they are typed, with a short message, so
// they never reach the recompute or Review. A duration the change set's six
// decimals would round to 0 is refused as 0.
export const VALUE_LIMIT = 1e6;

export function durationProblem(v) {
  const n = Number(v);
  if (!Number.isFinite(n) || n <= 0 || Math.round(n * 1e6) === 0) return "A duration must be more than 0 working days.";
  if (n >= VALUE_LIMIT) return "A duration must be under 1,000,000 working days.";
  return null;
}

export function lagProblem(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return "Lag is a number of working days (negative for a lead).";
  if (Math.abs(n) >= VALUE_LIMIT) return "A lag must be under 1,000,000 working days either way.";
  return null;
}

// The most working days, from the earliest start to the latest finish, that
// the page draws (about 38 years). A change that would draw a longer schedule
// than BidSheet.ai's own is undone before its dates are worked out: dating a
// lag of 999,999 WD day by day freezes the page for seconds.
export const MAX_SPAN_WD = 10000;

// A forward pass's span in working days: {start, end} maps of offsets.
export function spanWD(fwd) {
  let lo = Infinity, hi = -Infinity;
  for (const v of Object.values((fwd && fwd.start) || {})) if (Number.isFinite(v)) lo = Math.min(lo, v);
  for (const v of Object.values((fwd && fwd.end) || {})) if (Number.isFinite(v)) hi = Math.max(hi, v);
  return Number.isFinite(lo) && Number.isFinite(hi) ? hi - lo : 0;
}

// ---- the change list ---------------------------------------------------------

function nameOf(index, k) {
  const a = index.get(k);
  if (!a) return k;
  return `${a.seg.name}${a.seg.batch_label ? ` · ${a.seg.batch_label}` : ""} (item ${a.lane.item_number})`;
}

function linkText(index, l) {
  const lag = Number(l[2]) || 0;
  return `${nameOf(index, l[0])} ${l[1] || "FS"}${lag ? ` ${lag > 0 ? "+" : "-"}${wd(Math.abs(lag))}` : ""}`;
}

// which: "start", or "finish" (the inclusive last working day, from the
// dates' finish; the offset fallback is the end, as the "day N" axis has it).
function whenOf(computed, k, which) {
  const d = computed && computed.dates && computed.dates[k];
  if (d && d[which]) return d[which];
  const off = computed && computed.fwd && computed.fwd[which === "start" ? "start" : "end"];
  return off && typeof off[k] === "number" ? `day ${wd(off[k])}` : "–";
}

function orderedKeys(built, edits) {
  const keys = new Set([...Object.keys(edits.dur || {}), ...Object.keys(edits.pin || {}), ...Object.keys(edits.links || {})]);
  const out = [];
  for (const lane of built.server.lanes) for (const seg of lane.segments) if (keys.has(seg.k)) out.push(seg.k);
  return out;
}

// One row per change, in schedule order: [{key, name, change, server, edited,
// start, finish}]. computed = {fwd, dates} from the recompute, dates as
// datesOf gives them ({start, end, finish}); start and finish are ISO dates
// (finish the last working day), or "day N" (working days) when there are none.
export function changeList(built, edits, computed) {
  const index = segIndex(built);
  const e = edits || emptyEdits();
  const rows = [];
  for (const k of orderedKeys(built, e)) {
    const row = (change, server, edited) => rows.push({
      key: k, name: nameOf(index, k), change, server, edited,
      start: whenOf(computed, k, "start"), finish: whenOf(computed, k, "finish"),
    });
    if (has(e.dur, k) && e.dur[k] === null) row("typed duration cleared", wd(serverOverride(built, k)), "computed by BidSheet.ai on Save");
    else if (has(e.dur, k)) row("duration (WD)", wd(serverDur(built, k)), wd(e.dur[k]));
    if (has(e.pin, k)) row("start pinned", serverPin(built, k) || "not pinned", e.pin[k] || "unpinned");
    if (has(e.links, k)) {
      const was = serverLinks(built, k);
      const now = e.links[k];
      for (const o of was) {
        const n = now.find((x) => x[0] === o[0]);
        if (!n) row("link removed", linkText(index, o), "–");
        else if (!sameLink(o, n)) row("link changed", linkText(index, o), linkText(index, n));
      }
      for (const n of now) if (!was.some((o) => o[0] === n[0])) row("link added", "–", linkText(index, n));
    }
  }
  return rows;
}

// ---- the change set (contract 1.9 ops, D2) --------------------------------------

function withV(op, v) {
  return v === null || v === undefined ? op : { ...op, v };
}

// The raw server edge for succ <- pred, as the read gave it (with its id and v).
function serverEdge(built, succ, pred) {
  for (const e of built.server.edges) {
    if (keyOf(e.successor_item_id, e.successor_key) === succ && keyOf(e.predecessor_item_id, e.predecessor_key) === pred) return e;
  }
  return null;
}

const edgeId = (edge) => (edge && edge.id !== undefined && edge.id !== null ? edge.id : null);

// The ops: every schedule.set (in schedule order), then every dependency
// delete, update and create. Deletes come before creates so a set that
// reverses or re-points a link passes D3's cycle check, which tests each
// create against the graph as the set leaves it up to that op. A link
// re-pointed to another predecessor is a delete plus a create.
// schedule.set: ref = the item id, v = the bar's schedule v, fields =
// activity_key and only what changed (start_date null unpins, duration_days
// null clears a typed duration). Durations and lags are decimal strings.
export function changeSet(built, edits) {
  const index = segIndex(built);
  const e = edits || emptyEdits();
  const sets = [], deletes = [], updates = [], creates = [];
  let token = 0;
  for (const k of orderedKeys(built, e)) {
    const { item_id, activity_key } = splitKey(k);
    const fields = {};
    if (has(e.pin, k)) fields[FIELD.startDate] = e.pin[k] || null;
    if (has(e.dur, k)) fields[FIELD.durationDays] = e.dur[k] === null ? null : decimalString(e.dur[k]);
    if (Object.keys(fields).length) {
      const seg = index.get(k) && index.get(k).seg;
      const op = withV({ op: OP.scheduleSet, ref: item_id }, seg ? seg.v : null);
      op.fields = { [FIELD.activityKey]: activity_key, ...fields };
      sets.push(op);
    }
    if (!has(e.links, k)) continue;
    const was = serverLinks(built, k);
    const now = e.links[k];
    for (const o of was) {
      const n = now.find((x) => x[0] === o[0]);
      const edge = serverEdge(built, k, o[0]);
      if (!n) {
        deletes.push(withV({ op: OP.dependencyDelete, ref: edgeId(edge) }, edge ? edge.v : null));
        continue;
      }
      if (sameLink(o, n)) continue;
      const f = {};
      if ((o[1] || "FS") !== (n[1] || "FS")) f[FIELD.depType] = n[1] || "FS";
      if (Math.abs(Number(o[2]) - Number(n[2])) > 1e-9) f[FIELD.lagDays] = decimalString(n[2]);
      const op = withV({ op: OP.dependencyUpdate, ref: edgeId(edge) }, edge ? edge.v : null);
      op.fields = f;
      updates.push(op);
    }
    for (const n of now) {
      if (was.some((o) => o[0] === n[0])) continue;
      const p = splitKey(n[0]);
      token += 1;
      creates.push({
        op: OP.dependencyCreate,
        ref: NEW_REF(token),
        fields: {
          [FIELD.successorItem]: item_id, [FIELD.successorKey]: activity_key,
          [FIELD.predecessorItem]: p.item_id, [FIELD.predecessorKey]: p.activity_key,
          [FIELD.depType]: n[1] || "FS", [FIELD.lagDays]: decimalString(n[2]),
        },
      });
    }
  }
  return [...sets, ...deletes, ...updates, ...creates];
}

// The bar an op names and, for a link, its predecessor: {key, pred} as
// "item|key" strings (null when the op names nothing on this read). Used to
// mark the rows a conflict names and to name the link a refusal is about.
export function opTarget(built, op) {
  const none = { key: null, pred: null };
  if (!op || typeof op !== "object") return none;
  const f = op.fields || {};
  if (op.op === OP.scheduleSet) return { key: keyOf(op.ref, f[FIELD.activityKey]), pred: null };
  if (op.op === OP.dependencyCreate) {
    return { key: keyOf(f[FIELD.successorItem], f[FIELD.successorKey]), pred: keyOf(f[FIELD.predecessorItem], f[FIELD.predecessorKey]) };
  }
  if (op.op === OP.dependencyUpdate || op.op === OP.dependencyDelete) {
    const edge = built.server.edges.find((x) => x.id !== undefined && x.id !== null && x.id === op.ref);
    if (!edge) return none;
    return { key: keyOf(edge.successor_item_id, edge.successor_key), pred: keyOf(edge.predecessor_item_id, edge.predecessor_key) };
  }
  return none;
}

// ---- Markdown -------------------------------------------------------------------

// A table cell: one line, and a pipe can't end the cell.
function cellText(s) {
  return String(s === null || s === undefined ? "" : s).replace(/\s*[\r\n]+\s*/g, " ").replace(/\|/g, "\\|");
}

// The project's finish, both sides, as {offset, date}: offset the latest end
// in working days, date the inclusive last working day (null off a date axis).
// shown: Map "item|key" -> {end, finish_date, moved} as the page draws it.
// BidSheet.ai's side is its own finish_date when the read has one, else the
// latest finish_date of its rows; the edited side is the latest finish of
// the view, with no date when a moved activity has none.
export function projectFinish(built, shown, dated) {
  let sEnd = null, sDate = null, eEnd = null, eDate = null, undated = false;
  for (const lane of built.server.lanes) {
    for (const seg of lane.segments) {
      if (seg.end !== null && (sEnd === null || seg.end > sEnd)) sEnd = seg.end;
      if (seg.finish_date && (sDate === null || seg.finish_date > sDate)) sDate = seg.finish_date;
      const v = (shown && shown.get(seg.k)) || seg;
      if (v.end !== null && v.end !== undefined && (eEnd === null || v.end > eEnd)) eEnd = v.end;
      if (v.finish_date && (eDate === null || v.finish_date > eDate)) eDate = v.finish_date;
      if (v.moved && !v.finish_date) undated = true;
    }
  }
  if (built.server.finishDate) sDate = built.server.finishDate;
  if (undated) eDate = null;
  return {
    server: { offset: sEnd || 0, date: dated ? sDate : null },
    edited: { offset: eEnd || 0, date: dated ? eDate : null },
  };
}

// Review's and the save note's "Finish: X → Y", from a plan's
// totals.before/after.schedule ({max_days, finish_date}: finish_date is the
// same inclusive last working day the finish line names). fmt formats an ISO
// date. "" when the plan carries no schedule totals.
export function planFinish(doc, fmt) {
  const f = typeof fmt === "function" ? fmt : (x) => x;
  const t = (doc && doc.totals) || {};
  const b = t.before && t.before.schedule, a = t.after && t.after.schedule;
  if (!b || !a) return "";
  const when = (x) => (x.finish_date ? f(x.finish_date) : `day ${wd(Number(x.max_days) || 0)}`);
  return `Finish: ${when(b)} → ${when(a)}`;
}

// The rows BidSheet.ai named in a refusal stay blocked (Review waits) until
// each one's edit is redone or discarded: keep a key while its edit is the
// same in `after` as it was in `before`, and still there.
export function settleConflicts(keys, before, after) {
  const editOf = (e, k) => {
    const x = e || {};
    const part = (m) => (has(m, k) ? JSON.stringify(m[k]) : "-");
    return [part(x.dur), part(x.pin), part(x.links)].join("~");
  };
  const none = "-~-~-";
  return [...keys].filter((k) => editOf(after, k) !== none && editOf(after, k) === editOf(before, k));
}

// Whether a typed duration is being cleared (dur null). BidSheet.ai computes
// the duration it falls back to, so the page keeps drawing the old one and
// can't know the finish until Review.
export function hasClearedDuration(edits) {
  return Object.values((edits && edits.dur) || {}).some((v) => v === null);
}

// The project's finish (an ISO date, or the last working day without dates)
// and its change from the server's, in working days. cleared: a typed
// duration is being cleared (hasClearedDuration), so the finish is
// BidSheet.ai's to compute, and Review shows it.
export function finishLine(server, edited, cleared) {
  if (cleared) return "Finish: recomputed by BidSheet.ai on Review, since a typed duration is cleared.";
  const when = (x) => (x && x.date ? x.date : `day ${wd((x && x.offset) || 0)}`);
  const d = Math.round(((Number(edited.offset) || 0) - (Number(server.offset) || 0)) * 100) / 100;
  if (Math.abs(d) < 1e-9 && when(server) === when(edited)) return `Finish: ${when(edited)}, the same as BidSheet.ai's.`;
  if (Math.abs(d) < 1e-9) return `Finish: ${when(edited)}, moved from BidSheet.ai's ${when(server)}.`;
  const delta = d > 0 ? `+${wd(d)} WD later` : `${wd(-d)} WD earlier`;
  return `Finish: ${when(edited)}, ${delta} than BidSheet.ai's ${when(server)}.`;
}

// The Markdown Copy changes puts on the clipboard: a heading, the change
// table, the finish line, then the contract 1.9 change set as JSON.
// summary = {title, date: "YYYY-MM-DD", finish: finishLine(...), ops: changeSet(...)}
export function markdown(rows, summary) {
  const s = summary || {};
  const L = [`## ${cellText(s.title || "Schedule edits")} (${s.date || ""})`, ""];
  if (!rows || !rows.length) L.push("No changes from BidSheet.ai's schedule.");
  else {
    L.push("| Activity | Change | Server | Edited | Start | Finish |", "|---|---|---|---|---|---|");
    for (const r of rows) {
      L.push(`| ${[r.name, r.change, r.server, r.edited, r.start, r.finish].map(cellText).join(" | ")} |`);
    }
  }
  if (s.finish) L.push("", s.finish);
  const json = JSON.stringify({ contract_version: CONTRACT_VERSION, ops: s.ops || [] }, null, 2);
  // A fence longer than any run of backticks in the JSON, so it can't close early.
  const runs = json.match(/`+/g) || [];
  const fence = "`".repeat(Math.max(3, ...runs.map((r) => r.length + 1)));
  L.push("", `Change set (contract ${CONTRACT_VERSION}):`, "", `${fence}json`, json, fence);
  return L.join("\n");
}
