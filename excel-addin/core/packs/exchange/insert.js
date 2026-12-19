/**
 * Insert for an exchange book: which prototype rows the declaration offers, and where each copy lands. The
 * prototypes are `navigator.templates`; the marker kinds that bound an activity's steps and resources, and a crew's
 * members, come from the sheets' `blocks` (core/packs/exchange/layout.js). Pure: no Office.js, and nothing here
 * throws except on a kind that is not one of the five.
 */

const WHATS = ["activity", "stepped", "resource", "step", "member"];

const KINDS = {
  activity: { label: "New activity", sub: "An activity with one resource line, as the item's first activity or after the activity the cursor is in. Its Shifts is typed. Bid items are not inserted here: add one in BidSheet.ai, then rebuild." },
  stepped: { label: "New stepped activity", sub: "The same with one step: its Shifts sums its steps." },
  resource: { label: "New resource line", sub: "A line inside this activity, between its START and END rows." },
  step: { label: "New step", sub: "A step inside this activity's steps, between its STEPS and START rows." },
  member: { label: "New crew member", sub: "A member inside this crew, on the Crews sheet." },
};

export const INSERT_FOOTER = "Rows are copied from the hidden _templates sheet with Excel's own copy, exactly like a copy-paste, so read-back accepts them. A new activity is a root of its item, priced without a crew: for a crew-priced or child activity, copy an existing one instead. It reaches the item's total only after the change is applied and the book rebuilt.";

export const FIRST_STEP = "This activity has no steps: add the activity's first step in BidSheet.ai, then rebuild. Or insert a New stepped activity instead.";

const text = (v) => (v === null || v === undefined ? "" : String(v).trim());

/** One button per template the declaration names, in the pane's order. */
export function insertKinds(layout) {
  const templates = layout?.templates ?? {};
  return WHATS.filter((what) => typeof templates[what] === "string" && templates[what]).map((what) => ({ what, ...KINDS[what] }));
}

/**
 * What the cursor's sheet is, by tab: the Cost Report's activity blocks or the Crews' crew blocks, each with the
 * tag letters the declaration gives its kind, id and parent columns.
 */
function sheetsOf(layout) {
  return [["cost", layout?.sheets?.cost], ["crews", layout?.sheets?.crews]].filter(([, s]) => s);
}

/**
 * The cursor context: {sheet, row, layout, kinds, ids, parents} for the active cell, where `kinds[i]` is row i+1's
 * kind on the active sheet (empty off the Cost Report and Crews). Reads both sheets' kind/id/parent letters off
 * whichever sheet is active, because the pane cannot know the sheet before it reads.
 */
export async function readCursor(x, layout) {
  const sheets = sheetsOf(layout).map(([, s]) => s);
  const letters = [...new Set(sheets.flatMap((s) => [s.tags.kind, s.tags.id, s.tags.parent]).filter(Boolean))];
  const got = await x.readActiveColumns(letters);
  const own = sheets.find((s) => s.tab === got.sheet);
  const col = (tag) => ((own && got.columns?.[own.tags[tag]]) || []).map(text);
  return { sheet: got.sheet, row: got.row, layout, kinds: col("kind"), ids: col("id"), parents: col("parent") };
}

/** The activity block holding `row`: {head, steps, start, end} (1-based; steps null without one), or null. */
function activityBlock(def, kinds, row) {
  const { head: A, open, close, steps } = def;
  const family = new Set([A, ...def.family]);
  if (row < 1 || row > kinds.length) return null;
  let head = null;
  for (let r = row; r >= 1; r -= 1) {
    const k = kinds[r - 1];
    if (k === A) { head = r; break; }
    if (!family.has(k) || (k === close && r !== row)) return null;
  }
  if (head === null) return null;
  const block = { head, steps: null, start: null, end: null };
  for (let r = head + 1; r <= kinds.length; r += 1) {
    const k = kinds[r - 1];
    if (steps && k === steps.open && block.steps === null && block.start === null) block.steps = r;
    else if (k === open && block.start === null) block.start = r;
    else if (k === close) { block.end = r; break; }
    else if (k === A || !family.has(k)) return null;
  }
  return block.start !== null && block.end !== null && row <= block.end ? block : null;
}

/**
 * Where a new activity goes, or null. On the item's own rows (its ITEM row, its quantity rows, anything before its
 * first activity): after the last row that is neither an activity row nor another item, so the new activity is the
 * item's first. Anywhere in a top-level activity's tree: after the tree's last close marker. A root is an activity
 * with a blank parent or a blank id (a new row, which read-back makes a root); its tree runs to the next root or
 * item. Null in the GROUP section and above the first item.
 */
function activityAt(def, kinds, parents, ids, row) {
  if (row < 1 || row > kinds.length) return null;
  const { head: A, close, item, refuse } = def;
  const family = new Set([A, ...def.family]);
  const within = new Set([item, ...refuse]);
  const root = (r) => kinds[r - 1] === A && (!parents[r - 1] || !ids[r - 1]);
  for (let r = row; r >= 1; r -= 1) {
    const k = kinds[r - 1];
    if (refuse.includes(k)) return null;
    if (k === item) {
      let at = r + 1;
      while (at <= kinds.length && kinds[at - 1] && !family.has(kinds[at - 1]) && !within.has(kinds[at - 1])) at += 1;
      return at;
    }
    if (root(r)) {
      let end = null;
      for (let s = r + 1; s <= kinds.length; s += 1) {
        if (within.has(kinds[s - 1]) || root(s)) break;
        if (kinds[s - 1] === close) end = s;
      }
      return end === null ? null : end + 1;
    }
  }
  return null;
}

/** The crew block holding `row`: {head, note, end} (note null without a banner row), or null. */
function crewBlock(def, kinds, row) {
  const { head: C, close, banner } = def;
  if (row < 1 || row > kinds.length) return null;
  let head = null;
  for (let r = row; r >= 1; r -= 1) {
    const k = kinds[r - 1];
    if (k === C) { head = r; break; }
    if (k === close && r !== row) return null;
  }
  if (head === null) return null;
  let note = null;
  for (let r = head + 1; r <= kinds.length; r += 1) {
    const k = kinds[r - 1];
    if (banner && k === banner && note === null) note = r;
    else if (k === close) return row <= r ? { head, note, end: r } : null;
    else if (k === C) return null;
  }
  return null;
}

/** The post-insert note for a new activity: which bid item it belongs to, and that items come from BidSheet.ai. */
function activityFill(kinds, item, at) {
  let r = at - 1;
  while (r >= 1 && kinds[r - 1] !== item) r -= 1;
  const owner = r >= 1 ? `It is an activity of the bid item on row ${r}. ` : "";
  return `${owner}Type its description and Shifts. To add a bid item, add it in BidSheet.ai, then rebuild the book.`;
}

/** The activity definition the cost sheet's blocks give, or null when the declaration has none. */
function activityDef(blocks) {
  const a = blocks?.activity, res = blocks?.resources, st = blocks?.steps;
  if (!a?.kind || !res?.marker?.open || !res.marker.close) return null;
  const within = Array.isArray(a.within) ? a.within : [];
  const markers = [res.marker.open, res.marker.close, ...(st?.marker ? [st.marker.open, st.marker.close] : [])];
  const rows = [res.row, st?.row].filter(Boolean);
  return {
    head: a.kind, open: res.marker.open, close: res.marker.close,
    steps: st?.marker?.open ? { open: st.marker.open } : null,
    family: [...markers, ...rows],
    // the first container kind is the bid item; any other (GROUP) holds activities this pane does not place into
    item: within[0], refuse: within.slice(1),
  };
}

function crewDef(blocks) {
  const crew = blocks?.crew, members = blocks?.members;
  if (!crew?.kind || !members?.marker?.close) return null;
  return { head: crew.kind, close: members.marker.close, banner: members.banner ?? null };
}

/**
 * {sheet, at, template, confirm?} or {refused}. `ctx` is readCursor's. Throws on a `what` that is not one of the
 * five kinds. A plan names no cells to fill: the declaration's `fields` are not part of the Layout.
 */
export function planInsert(what, ctx) {
  if (!WHATS.includes(what)) throw new Error(`unknown insert kind ${what}`);
  const { layout } = ctx;
  const template = layout?.templates?.[what];
  if (!template) return { refused: `This workbook has no prototype for ${KINDS[what].label}. Rebuild it with est-estimate build --pack ${layout.pack}.` };
  const costTab = layout.sheets?.cost?.tab, crewsTab = layout.sheets?.crews?.tab;
  const plan = (at, extra = {}) => ({ sheet: ctx.sheet, at, template, ...extra });
  const kinds = ctx.kinds ?? [];

  if (what === "member") {
    const refused = `Put the cursor inside a crew on the ${crewsTab} sheet: from its crew row down to its end row.`;
    const def = crewDef(layout.blocks?.crews?.blocks);
    if (ctx.sheet !== crewsTab || !def) return { refused };
    const block = crewBlock(def, kinds, ctx.row);
    if (!block) return { refused };
    const at = Math.max(ctx.row, (block.note ?? block.head) + 1);
    if (block.note === null) return plan(at);
    return plan(at, { confirm: "This crew is a library crew: adding a member edits it, so read-back copies the crew into this estimate." });
  }

  const activity = what === "activity" || what === "stepped";
  const inBlock = `Put the cursor inside an activity on the ${costTab} sheet: from its ACTIVITY row down to its END row.`;
  const def = activityDef(layout.blocks?.cost?.blocks);
  if (ctx.sheet !== costTab || !def) {
    return { refused: activity ? `Put the cursor on a bid item or one of its activities on the ${costTab} sheet.` : inBlock };
  }
  if (activity) {
    const at = activityAt(def, kinds, ctx.parents ?? [], ctx.ids ?? ctx.parents ?? [], ctx.row);
    if (at === null) return { refused: "Put the cursor on a bid item or one of its activities." };
    return plan(at, { fill: activityFill(kinds, def.item, at) });
  }
  const block = activityBlock(def, kinds, ctx.row);
  if (!block) return { refused: inBlock };
  if (what === "resource") return plan(ctx.row > block.start ? ctx.row : block.start + 1);
  if (block.steps === null) return { refused: FIRST_STEP };
  return plan(ctx.row > block.steps && ctx.row <= block.start ? ctx.row : block.steps + 1);
}
