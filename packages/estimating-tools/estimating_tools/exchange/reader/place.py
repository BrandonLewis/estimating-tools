"""Where a created activity or resource line goes among its siblings (#458).

``activity.create`` and ``resource.create`` store the ``sort_order`` they are
sent; BidSheet.ai never renumbers siblings (BidManager #1681), and rows list
by ``(sort_order, id)``. A created row's id is higher than every existing
row's, and the creates run in sheet order, so a created row sorts after
every sibling with the same ``sort_order`` it was sent, and after the
creates before it. The rule:

- A created row goes right after the nearest existing sibling above it on
  the sheet (its anchor), in BidSheet.ai's order; with none above, before
  the first existing sibling. Existing siblings keep their BidSheet.ai order:
  the reader never reorders a row the estimator did not create. A block
  whose existing rows the sheet lists in another order is noted
  (``reordered``, ``ops.REORDERED``) and nothing is sent for it.
- It takes its anchor's ``sort_order`` (it sorts after the anchor by id); a
  row with no anchor takes one less than the first sibling's (it may be
  negative), or 0 when the block has no existing siblings -- the rule
  Estimate Navigator's activity inserts already used.
- No gap: when the existing sibling after the anchor has the same
  ``sort_order`` (a tie, broken by id), no value places the created row
  between them. The siblings from there down are renumbered: each one that
  would sort before the row above it is sent the smallest ``sort_order``
  that keeps it after that row (``prev + 1``), so only rows that must move
  are written, and integers stay integers. A renumbered row gets an update
  op (merged into its edit, if it has one) and carries its ``v``; an
  allocation-posted line, which is never written, refuses the read instead
  (``ops.MANAGED_ORDER``).

Moves (contract 1.3, #495). A step or line cut to another activity is sent as a
move.

Since 1.3 BidSheet.ai has ``step.move`` and ``resource.move``: the row keeps
its id (and a line its rate links), so its ``v`` history goes on and
anything keyed on the id keeps track of it. A read whose baseline is older
than 1.3 still sends a cut as a create and a delete, and so does every cut
BidSheet.ai would refuse to move (``line_why_not``, ``step_why_not``), so the
cut still applies; the row then gets a new id, and a note says why.

Where a moved line goes. ``resource.move`` puts the line last among the new
activity's top-level manual lines unless it is sent a ``position``, its place
among them counted from 0; BidSheet.ai then renumbers them all. The reader
sends the moves after every create, update and line and step delete
(``ops.GROUPS``), so the lines there at that point are known: the
activity's baseline top-level manual lines less those deleted, the lines
created there (at the ``sort_order`` ``place`` gives them), and the lines
moved there before, less any moved away before. A moved line goes right
after the last of them that sits above it on the sheet (``positions``). A
step is not placed: ``step.add`` is not either, so a moved step goes last,
as a cut step always has.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Orders:
    """One kind's placement."""
    #: ``id(new row object)`` -> the ``sort_order`` its create sends.
    orders: dict = field(default_factory=dict)
    #: An existing sibling's id -> ``(line, before, after)``: its renumbering.
    bumps: dict = field(default_factory=dict)
    #: ``(line, row)`` per block whose existing rows the sheet lists in
    #: another order than ``(sort_order, id)``: the first row out of place.
    reordered: list = field(default_factory=list)


@dataclass
class Placement:
    activities: Orders = field(default_factory=Orders)
    resources: Orders = field(default_factory=Orders)


def place(siblings, new_rows, out: Orders):
    """Place one block's created rows. ``siblings``: the existing rows that
    stay in the block, as ``(line, row)`` (``row`` has ``id`` and
    ``sort_order``, as in the baseline); ``new_rows``: ``(object, sheet
    row)`` for each created row. Fills ``out``."""
    ordered = sorted(siblings, key=lambda s: (s[1].sort_order, s[1].id))
    by_anchor = {}
    for new, sheet_row in sorted(new_rows, key=lambda n: n[1]):
        above = [s for s in ordered if s[0].row < sheet_row]
        anchor = max(above, key=lambda s: s[0].row)[1].id if above else None
        by_anchor.setdefault(anchor, []).append(new)
    seq = [("new", n) for n in by_anchor.get(None, ())]
    for line, row in ordered:
        seq.append(("old", (line, row)))
        seq += [("new", n) for n in by_anchor.get(row.id, ())]
    first = ordered[0][1].sort_order if ordered else None
    # The previous entry's key: (sort_order, id), id None for a created row
    # (higher than any existing id; created rows tie among themselves in
    # creation order).
    last = None
    for kind, entry in seq:
        if kind == "new":
            value = (last[0] if last is not None
                     else 0 if first is None else first - 1)
            out.orders[id(entry)] = value
            last = (value, None)
            continue
        line, row = entry
        s = row.sort_order
        if last is None or s > last[0] or (s == last[0] and last[1] is not None
                                           and row.id > last[1]):
            last = (s, row.id)
            continue
        out.bumps[row.id] = (line, s, last[0] + 1)
        last = (last[0] + 1, row.id)


def reordered(siblings, out: Orders):
    """Note one block's existing rows (``(line, row)``, as for ``place``)
    when the sheet lists them in another order than BidSheet.ai's."""
    by_sheet = sorted(siblings, key=lambda s: s[0].row)
    ordered = sorted(siblings, key=lambda s: (s[1].sort_order, s[1].id))
    for (line, row), (_line, want) in zip(by_sheet, ordered):
        if row.id != want.id:
            out.reordered.append((line, row))
            return


def placement(book, ch, skip=()) -> Placement:
    """Every created activity's and resource line's ``sort_order``, the
    existing siblings that must be renumbered for them, and the blocks whose
    existing rows were reordered (module doc). ``skip``: ``id()`` of the cut
    lines sent as ``resource.move``, which BidSheet.ai places itself
    (``positions``): they are not placed here."""
    out = Placement()
    _activities(book, ch, out.activities)
    _resources(ch, out.resources, set(skip))
    return out


def _activities(book, ch, out):
    m = book.model
    orig = {o.id: o for o in ch.activities}

    def ends_root(o):
        pid = m.activity(o.id).parent_id
        return pid is None or pid not in orig or orig[pid].item_id != o.item_id

    blocks = {}
    for o in orig.values():
        key = ("root", o.item_id) if ends_root(o) else ("child", m.activity(o.id).parent_id)
        blocks.setdefault(key, []).append((o.line, m.activity(o.id)))
    groups = {}
    for new in ch.new_activities:
        if new.occ.item_id is None:
            continue
        if new.parent is None:
            key = ("root", new.occ.item_id)
        elif isinstance(new.parent, str):
            key = ("new", new.parent)       # under a created parent: all siblings new
        else:
            key = ("child", new.parent)
        groups.setdefault(key, []).append((new, new.occ.line.row))
    for key, news in groups.items():
        place(blocks.get(key, []), news, out)
    for sibs in blocks.values():
        reordered(sibs, out)


def _resources(ch, out, skip=frozenset()):
    blocks = {}
    for line, res in ch.resources:
        blocks.setdefault(id(line.occ), []).append((line, res))
    groups = {}
    for new in ch.new_resources:
        if id(new) in skip:
            continue
        groups.setdefault(id(new.occ), []).append((new, new.line.row))
    for key, news in groups.items():
        place(blocks.get(key, []), news, out)
    for sibs in blocks.values():
        reordered(sibs, out)


# -- moves (contract 1.3) ---------------------------------------------------------

#: The contract version that added ``step.move`` and ``resource.move``.
SINCE = (1, 3)

#: Why a cut line is sent as a new line and a delete (it gets a new id).
NESTED = "it sits under another line"
PARENT = "other lines sit under it"
#: Why a cut step is.
STEP_CODE = "its cost code is not offered under its new activity's code"
STRUCTURE = "its new activity is a structure section"

FALLBACK = ("{what} is sent as a new {kind} and a delete, so it gets a new id: {why} "
            "(BidSheet.ai does not move such a {kind})")


def version(text):
    """``(major, minor)`` of a ``contract_version`` such as ``"1.6"``, or None."""
    parts = str(text or "").split(".")
    try:
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        return None


def supported(book) -> bool:
    """The book's baseline read is 1.3 or later: the server takes moves."""
    v = version(book.doc.get("contract_version"))
    return v is not None and v >= SINCE


def _parent_of(book, rid):
    return book.index.raw_resources.get(rid, {}).get("parent_component_id")


def line_why_not(book, res) -> str | None:
    """Why BidSheet.ai would refuse to move this line, or None. A managed line
    never gets here: classify refuses its cut."""
    if _parent_of(book, res.id) not in (None, ""):
        return NESTED
    if any(_parent_of(book, other.id) == res.id for other in book.model.resources):
        return PARENT
    return None


def step_why_not(book, step, occ) -> str | None:
    """Why BidSheet.ai would refuse to move this step to ``occ``'s activity,
    or None: a structure section takes no steps, and a step's own cost code
    must sit under its new activity's code. Only the code of the activity it
    came from is known to qualify (as ``ops._step_code`` keeps it)."""
    ix = book.index
    if book.model.activity(occ.id).assembly_type == "STRUCTURE":
        return STRUCTURE
    code = ix.raw_steps.get(step.id, {}).get("activity_code_id")
    if code in (None, ""):
        return None
    if ix.activity_code.get(occ.id) != ix.activity_code.get(ix.step_owner[step.id].id):
        return STEP_CODE
    return None


def moving_lines(book, ch) -> set:
    """``id()`` of each cut ``NewResource`` that is sent as ``resource.move``."""
    if not supported(book):
        return set()
    return {id(n) for n in ch.new_resources
            if n.how == "cut" and line_why_not(book, n.source) is None}


def positions(book, ch, placement, moving) -> list:
    """The moved lines in the order they are sent, each with its
    ``position``: ``[(new, position)]`` (module doc)."""
    m = book.model
    deleted = {r.id for r in ch.deleted_resources}
    moved = {n.source.id for n in ch.new_resources if id(n) in moving}
    owner = {occ.id: id(occ) for occ in ch.activities}   # an activity's own block
    bumps = placement.resources.bumps
    # Per block: the lines there when the moves run, as [sort key, line id
    # or the created row, its sheet row in this block or None].
    blocks, rows = {}, {}
    for line, res in ch.resources:
        rows[res.id] = (id(line.occ), line.row)
    for res in m.resources:
        if res.managed_by or _parent_of(book, res.id) not in (None, "") or res.id in deleted:
            continue
        key = owner.get(res.activity_id)
        if key is None:
            continue
        block, row = rows.get(res.id, (None, None))
        order = bumps[res.id][2] if res.id in bumps else res.sort_order
        blocks.setdefault(key, []).append(
            ((order, 0, res.id), ("res", res.id), row if block == key else None))
    for n, new in enumerate(ch.new_resources):
        if id(new) in moving:
            continue
        order = placement.resources.orders.get(id(new))
        if order is None:
            continue
        # A created row's id is higher than every existing one; created rows
        # tie among themselves in creation order.
        blocks.setdefault(id(new.occ), []).append(((order, 1, n), ("new", n), new.line.row))
    for entries in blocks.values():
        entries.sort(key=lambda e: e[0])
    out = []
    for new in sorted((n for n in ch.new_resources if id(n) in moving),
                      key=lambda n: (n.line.sheet, n.line.row)):
        here = blocks.setdefault(id(new.occ), [])
        at = 0
        for i, (_key, _what, row) in enumerate(here):
            if row is not None and row < new.line.row:
                at = i + 1
        away = owner.get(new.source.activity_id)
        if away is not None and new.source.id in moved:
            blocks[away] = [e for e in blocks.get(away, ()) if e[1] != ("res", new.source.id)]
        here = blocks[id(new.occ)]
        here.insert(at, (None, ("res", new.source.id), new.line.row))
        out.append((new, at))
    return out
