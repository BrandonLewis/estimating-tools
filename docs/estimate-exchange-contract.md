# The estimate exchange contract

**Contract version:** 1.10
**Verified against:** BidSheet.ai's server repository (BidManager) at commit `920c1561ccad9f686f78b77a5b1527e605eead64` on `master`, and estimating-tools 0.1.107.

**Audience:** anyone building a surface that reads an estimate from
BidSheet.ai, lets an estimator change it, and sends the change back -- a
workbook pack, a desktop application, a script. HeavyBook and fieldbook, the
workbooks this repository ships, are packs of this contract, not the
contract. Nothing here depends on how a surface is built.

The contract is the import and the export: the read model coming in (part 2),
the change set going out (part 3), and the rules every surface honours
(part 4). How a surface keeps itself consistent between those two moments is
its own business, except for workbooks, which part 5 gives a binding
convention. Part 6 says how the contract changes and part 7 how a surface
proves it conforms. BidSheet.ai is described as built at the commit above;
where it and this document disagree, BidSheet.ai is right and this document
has a bug. The tables this document cites are checked in beside it, in
`docs/estimate-exchange-contract/`, and `tests/test_exchange_contract_doc.py`
fails when they and this document disagree. BidSheet.ai's op tables there
(`docs/estimate-exchange-contract/server-tables.json`) are a snapshot,
regenerated from BidSheet.ai's source at the commit above by a maintainers'
script that is not part of the public distribution. This repository's CI
checks the document against that snapshot, not against BidSheet.ai's live
source; BidSheet.ai's own contract test holds the server to the golden plans
(part 7).

## The one-paragraph version

A client fetches an estimate's read model over REST as the user, to a file:
every row an estimator can see, each editable row with an integer `id` and a
fingerprint `v`. A surface lays it out, the estimator edits, and the surface
turns the edits into a change set: a list of ops, each naming a row by `id`
(or by a `new:` token for a row created earlier in the same set), carrying
the `v` it read, and writing only the fields that op may write. BidSheet.ai
runs the whole set in one transaction under the estimate's lock and refuses
all of it if any touched row's `v` has moved. By default it then rolls back
and returns the plan -- what every op would change, what each delete takes
with it, the totals before and after -- which the surface shows the
estimator before sending the same set again with `dry_run` false and a
`request_id` that makes a retry safe.

## 1. Parties and transport

- **BidSheet.ai** owns the estimate model and every operation on it. It
  prices; a surface never does.
- **A pack** knows one layout: how to lay the read model out, and how to read
  that layout back into a change set (part 5 for workbooks).
- **A client** executes: fetch, build, read, apply, patch, refresh. It is this
  repository's `est-estimate` (`packages/estimating-tools/estimating_tools/exchange/cli.py`,
  with its REST client `packages/estimating-tools/estimating_tools/exchange/client.py`),
  a desktop application, or any program holding the user's token.
- **An agent** orchestrates the client: it runs commands, reads summaries and
  plans, and asks the user to confirm. It does not carry data.

<!-- table: transport -->
| Direction | Bulk (a client) | Conversational (an agent) |
|---|---|---|
| Read | `GET /api/estimates/{id}/workbook/` to a file | `get_estimate_workbook(estimate_id, item_ids=None, include=None)` |
| Apply | `POST /api/estimates/{id}/workbook/apply/` from a file | `apply_estimate_workbook_changes(estimate_id, ops, dry_run=True, request_id=None, contract_version=None)` |

Both legs carry the same payloads and run the same services. **The bulk leg
is normative for a surface:** a conforming surface moves the read model and
the change set over REST, through files, losslessly. A payload that crosses a
language model is transcribed, and one mistyped `v` is a false conflict while
one mistyped unit cost is a silent misprice. The conversational leg is for
questions about an estimate and for change sets small enough to read.

**The read.** `GET /api/estimates/{id}/workbook/` returns part 2's document.
`?item_ids=1,2` pages it (part 2, Paging); `?item_ids=` with nothing after it
is an empty page, and leaving the parameter out reads the whole estimate.
Each id is between 1 and 2^63 - 1. This repository's client asks for
at most 100 ids per request and merges the pages, recording the ids it asked
for under `_fetch`. The MCP tool also takes `include` (1.8): `["packages"]`
adds the estimate's packages (part 2, *Packages*), and since 1.9
`["schedule"]` its schedule (part 2, *Schedule*); the REST read takes the
same names as `?include=packages,schedule` (1.9) and refuses any other.

**The apply.** `POST /api/estimates/{id}/workbook/apply/` takes
`{"ops": [...], "dry_run": true, "request_id": "...", "contract_version": "1.0"}`, and
since 1.7 `allow_unbalance_net` (a JSON boolean, default false; part 3).
`dry_run` defaults to true and must be a JSON boolean. `request_id` may come
instead as the `Idempotency-Key` header; when both are sent they must be
equal. `contract_version` is optional: the version of the read the set was
written against, as `MAJOR.MINOR` (part 6). The answers:

| Status | Body | When |
|---|---|---|
| 200 | the plan (part 3) | the set ran (and, on a dry run, rolled back) |
| 400 | `{error, op_index}` | an op was refused, or the set is malformed; `op_index` is null for a whole-set problem (not a list, over the cap, a bad `dry_run`, `request_id` or `contract_version`, a `contract_version` of another major, or since 1.7 unbalance amounts that do not net to zero) |
| 403 | `{error}` | the user may not edit this estimate |
| 404 | a not-found error | the estimate does not exist or the user cannot see it |
| 409 | `{error, conflicts}` | rows the set touches changed since they were read (part 3, Conflicts) |
| 409 | `{error}` | the `request_id` was used with another change set, or is sent with a dry run after its apply committed (part 3, Idempotency) |

The MCP tools return the same documents; an error is `{"error": ...}` with
the same extra keys.

**Authentication** is BidSheet.ai's and is referenced, not restated: an
approved personal API token for REST (`Authorization: Token <token>`), held
by the client on the user's machine and never shown to an agent; OAuth 2.1
for MCP. The apply runs as the user and only when the user may edit the
estimate; the read follows the estimate's visibility.

## 2. The read model

One JSON document: amounts as decimal strings (`"1465.74"`), ids as
integers, absent values as `null`. Every editable row carries `v`. Below,
each field is marked **id**, **key** (it names a row of another section),
**in** (an input: the op in brackets writes it) or **computed** (BidSheet.ai
derives it; never sent). A field marked **read-only** is shown and never
written. `docs/estimate-exchange-contract/read-model.json` is one real
document.

**`contract_version`** -- the contract version the read model is written
to, as `MAJOR.MINOR` (`"1.9"`; BidSheet.ai #1680). Computed; part 6 says
what a reader does with it.

**`estimate`** -- the estimate itself.
- id: `id`; `v`.
- in: `markup_percentage`, `markup_amount` (`estimate.update`); the
  bid-total definitions in `bid_totals` (`bid_totals.set`).
- in, outside `v` (1.6): `shift`, `{shift_hours, shifts_per_week,
  default_work_rule_id}` -- the estimate's shift schedule (`shift_hours` a
  decimal string, 0.25 to 24; `shifts_per_week` an integer, 1 to 7) and the
  work rule (a row of `work_rules`, or null) that members and lines without
  an agreement of their own pay by. Written through `estimate.update` as
  the three field names. An activity or crew whose own hours are null
  follows `shift_hours`.
- read-only (1.4, outside `v`): `markup_mode`. Since 1.10 the
  `markup_lines` rates are written through `markup_line.update`, each line
  against its own `v`, and `bond_percentage` through `estimate.update`,
  outside the estimate's `v`; see *Markup and bond* below.
- read-only (1.7, outside `v`): `unbalance_net`, the included items'
  `unbalance_amount` summed, a decimal string; it should be `"0.00"`.
- read-only: `name`, `status`, `project`
  (`{id, project_id, project_reference, display_project_id, title}`),
  `organization` (`{id, name}`), `schedule` (the calendar: `start_date`,
  `working_weekdays` with 0 for Monday, `holidays`), `takeoff` (null, or the
  takeoff the estimate is linked to).
- computed: `totals` (`bid_total`, `direct_cost`, `indirect_cost`,
  `markup_total`, `total_estimated_cost`, as stored), `bid_factor` (what the
  item rows were priced at, from the stored totals), `live_bid_factor` (what
  a recalculation now would give; equal to `bid_factor` unless the stored
  totals are stale), `excluded_cost`, each bid total's `amount`.
- `sections`: each `{id, name, schedule_id, display_order, v}`, written
  through `section.upsert` and `section.delete`.
- `bid_totals`: each `{id, name, schedule_ids, includes_unscheduled,
  is_primary, display_order, amount}`; `schedule_ids` null means every
  schedule. The ids are reissued on every `bid_totals.set`.

*Markup and bond (1.4; BidSheet.ai #1794, #1798; unbalance 1.7, #1699
item 2).* An estimate marks up in one of two modes, each item's unbalance is
then added, and every item's bid is grossed up for bond.
- `markup_mode`: `"lines"` when the estimate prices by markup lines,
  otherwise `"percentage"`.
- `markup_lines`: the grid in order, empty in percentage mode. Each line
  is `{id, name, position, labor_pct, equipment_pct, material_pct,
  subcontractor_pct, other_pct, v}`, the percentages as decimal strings (the
  shape BidSheet.ai's MCP and REST return, plus the line's `v`, 1.10).
- `bond_percentage`: a decimal string, `"0.00"` with no bond; 0 up to
  but not including 25.

The estimate's `v` covers none of the three. Before 1.10 no op wrote them;
since 1.10 (BidSheet.ai #1938, #2030) `markup_line.update` writes a line's
five percentages against the line's own `v`, and `estimate.update` writes
`bond_percentage`, outside the estimate's `v` and last-writer-wins like the
shift fields. `markup_mode` is still read-only, and no op adds, removes or
renames a line: BidSheet.ai's own markup tools do, and a line they re-create
gets a new `id`, so an op naming the old one is refused. In lines
mode `markup_percentage` reads 0 and is not used, and an `estimate.update`
that sets it to anything other than 0 is refused (one that sends 0, such as
an echo of the read's `"0.00"`, is accepted). Prices come from them as follows.
- **Percentage mode** (`markup_mode` is `percentage`, `markup_lines` empty):
  - the cost is `totals.total_estimated_cost` (the primary bid total's
    included items, rounded to cents), and the base is that cost +
    `indirect_cost`;
  - markup = base × `markup_percentage` / 100 + `markup_amount`, rounded
    half up to cents;
  - factor = (base + markup) / cost, or 1 when the cost is 0 or less;
  - an item's bid = (its own unrounded cost × factor + its
    `unbalance_amount`) ÷ (1 − `bond_percentage` / 100). With no unbalance
    this is the cost × (factor ÷ (1 − bond / 100)), the factor grossed up
    before it is applied.
- **Lines mode:**
  - each cost type's rate is the sum of the lines' percentages for that
    type, divided by 100;
  - an item's bid is the sum of its cost, its indirect share, each of its
    costs by type times that type's rate, its indirect share times the
    `other` rate, its flat share and its `unbalance_amount` (1.7), then ÷
    (1 − `bond_percentage` / 100);
  - the indirect share is `indirect_cost` × the item's cost ÷ the total cost
    of the primary bid total's items (their unrounded sum, which can differ
    from the rounded `total_estimated_cost` by under a cent), and the flat share is `markup_amount`
    in the same way, both kept exact; when that total is 0 there are no
    shares;
  - an item's cost by type is its allocation-aware split. Its whole cost
    goes at the `other` rate when it is hand-priced (a typed
    `estimated_unit_price`, or a public-price stub) or its split is empty,
    and a component type outside labor, equipment, material and
    subcontractor counts as `other`.
- **In both modes:**
  - `bid_unit_price_override` wins and carries no bond;
  - an item's `unbalance_amount` (1.7) is signed dollars added after the
    markup and before bond; an item carries an override or an unbalance,
    never both;
  - the unit price is the bid ÷ the schedule quantity, rounded half up to
    cents, and the line total is that unit price × the schedule quantity,
    rounded to cents;
  - `bid_factor` is the primary items' bid over their cost, bond included,
    before overrides and rounding, and 1 when that cost is 0 or less. It
    leaves the unbalance out.

In lines mode no single factor prices every item. A surface takes each
item's `bid_unit_price` and `bid_total` from the read rather than applying
`bid_factor`, or refuses a read it cannot price (rule 9).

**`items`** -- the estimate's bid items, in item-number order.
- id: `id`; `v`.
- in (`item.update`): `estimated_unit_price`, `bid_unit_price_override`,
  `quantity_override`, `scope` (`included` or `excluded`), `scope_note`; key
  and in: `section_id` (a row of `estimate.sections`, or null).
- in, outside `v` (1.7, `item.update`): `unbalance_amount`, signed dollars
  as a decimal string, `"0.00"` with none; see *Markup and bond*. Because
  `v` does not cover it, an apply cannot detect that another user changed it
  since the read: a surface that writes it brings its own check (such as
  comparing the baseline's value first), and one that does not shows it
  read-only.
- read-only: `item_number`, `item_code`, `description`, `unit`, `schedule`
  (`{id, label, name}`), `schedule_quantity`, `quantity_source` and
  `quantity_ref` (cleared with `quantity_override`).
- computed: `quantity` (effective), `calculated_unit_price`, `unit_price`,
  `pricing_source`, `total`, `bid_unit_price` and `bid_total` (at
  `bid_factor` in percentage mode, plus the unbalance before bond; see
  *Markup and bond*).

**`elements`** -- the estimate's elements, in display order.
- id: `id`; `v`.
- in: `name`, `element_type`, `structure_id`, `ifc_global_id`
  (`element.create`, `element.update`); `display_order` (`element.update`);
  `source` (`element.create` only).
- read-only: `global_id` and `global_id_assigned` (the IFC GlobalId, assigned
  when none is stored), `ifc_class`, `from_takeoff`, `takeoff_element_id`,
  `section_backed` (true when a structure section owns the element: writing
  its `name` or `structure_id`, or deleting it, is refused).
- `quantities`: one per quantity key, each `{key, label, unit, formula,
  derived, override, effective, pay_item_id, v}`, addressed by its element
  and `key`, never by an id of its own. in (`element.set_quantity`):
  `override`, written as `override_value`; key and in: `pay_item_id` (an
  item, or null for work only). computed: `derived`, `effective`.

**`activities`** -- the whole assembly tree, one entry per activity
(including a container with no cost of its own), ordered by item, then
`sort_order`, then id.
- id: `id`; `v`.
- key: `parent_id` (an activity; null for a root), `estimate_item_id` (an
  item), `crew_id` (a crew; it may name one `crews` does not carry),
  `element_ids` (elements), `spread.items` (items), `activity_code`
  (`{id, code}` or null; written as `activity_code_id`).
- in (`activity.update`): `name`, `description`, `count`, `sort_order`,
  `production_rate`, `production_unit`, `hours_per_shift`, `crew_factor`,
  `duration_shifts`, `basis_quantity`, `basis_unit`, `activity_code_id`, and
  on a `STRUCTURE` row the geometry inputs `dimensions`, `structure_count`,
  `structure_quantity`, `waste_factor`, `concrete_section_type`;
  `assembly_type` (`activity.create` only). Placement through
  `activity.move` (`parent_id`, `item_id`, `sort_order`); links through
  `activity.set_links` (`element_ids`, `measured_by`, `paid_as_part_of`); the
  spread through `activity.set_spread` (`spread.basis`, `spread.scope`, and
  `spread.items` as `item_ids`); the crew through `activity.set_crew`.
- *Hours per shift (1.6).* `hours_per_shift` is the **effective** value,
  the one that prices the row. `hours_per_shift_override` is the stored
  value, null when the activity follows; `hours_per_shift_source` says where
  the effective value came from: `activity` (its own), `crew` (its crew's)
  or `estimate` (`estimate.shift.shift_hours`). `activity.update` writes
  `hours_per_shift`; `null` makes the activity follow its crew, or the
  estimate when it has none. Compare an edit against `hours_per_shift`, the
  value the surface showed.
- read-only: `basis_source_measure`, `basis_source_groups`, `geometry` (null
  except on a `STRUCTURE` row).
- computed: `duration_days` (one pass's duration); the extended figures --
  multiplied by `count` and every counted ancestor's -- `cost`,
  `cost_split`, `manhours`; `start_date`, `end_date`, `finish_date` (null
  until the schedule has dates); `warnings`.
- `steps`: each `{id, name, duration, duration_unit, activity_code_id,
  sort_order, notes, v}`. in (`step.add`, `step.update`): `name`, `duration`,
  `duration_unit`, `activity_code_id`. `sort_order` and `notes` are
  read-only; a step is placed with `position` (part 3, Position).

**`resources`** -- the lines (components) under the page's activities.
- id: `id`; `v`.
- key: `activity_id` (an activity; placement on `resource.create`),
  `parent_component_id` (read-only), and the rate links `labor_rate_id`,
  `equipment_rate_id`, `material_cost_id` (rows of `rates`).
- in (`resource.create`, `resource.update`): `name`, `description`,
  `component_type` (`labor`, `equipment`, `material`, `subcontractor`,
  `other`), `quantity`, `unit`, `unit_cost`, `trade`, `time_value`,
  `time_unit`, `includes_burden`, `burden_percentage`, `labor_cost_basis`,
  `pieces`, `sort_order`, `activity_code_id`, `supplier`, and the three
  rate links; or placed with `position` instead of `sort_order` (part 3,
  Position). `supplier` (text, `""` when none; BidSheet.ai #1780) is not in
  `v`, so writing it does not move the row's fingerprint.
- key and in, outside `v` (1.6): `crew_member_id`, a member of the
  activity's crew that an equipment line follows, or null. A follower's
  `quantity` (count × days × hours), `pieces` (the count), `unit` (`HR`)
  and `time_value` are stamped by BidSheet.ai before every reprice, so a
  follower's `v` moves when its crew's or the estimate's hours change, and a
  write of any of the four is refused (part 3). Member ids change on every
  roster write; BidSheet.ai repoints followers by classification, the same
  position first. An activity moved to another crew unlinks its followers
  at the next reprice.
- computed: `cost`.
- `managed_by`: `"allocation"` for a line a subcontractor allocation posts,
  else null (Managed rows, below).

**`crews`** -- every crew local to the estimate, and every library crew a
page activity uses that the estimate may use.
- id: `id`; `v` (over the crew and its whole roster).
- read-only: `name`, `code`, `scope` (`estimate` or `library`); in
  (`crew.update`, 1.6): `hours_per_shift`, `crew_factor`; computed:
  `hourly_rate`.
- *Hours per shift (1.6).* As on an activity, `hours_per_shift` is the
  effective value and `hours_per_shift_override` the stored one, null when
  the crew follows `estimate.shift.shift_hours`.
- `members`: each `{id, classification, count, labor_rate_id,
  hourly_rate_override, effective_hourly_rate, premium_factor, sort_order}`,
  ordered by
  `sort_order`, `classification`, id. The roster is written whole through
  `crew.update_members` (`classification`, `count`, `labor_rate_id`,
  `hourly_rate_override`, `sort_order`); `effective_hourly_rate` is
  computed, and so is `premium_factor` (1.6): paid hours ÷ worked hours for
  the estimate's week under the member's work rule, a decimal string, `"1"`
  under none. Every roster write reissues the member ids.
- computed, read-only, outside `v` (BidSheet.ai #1756): the crew's library
  source and how far the estimate's copy has drifted from it.
  `library_crew_id` and `library_name` name the source; `library_status` is
  `active`, `inactive` or `missing`. `missing` means the copy has no
  library source the estimate can use: the source was hard-deleted (the
  copy's link is cleared), the crew was built by hand and never linked, or
  the source is in an organisation the estimate may not use, which is not
  named. BidSheet.ai cannot tell the first two apart, so no status does.
  A library crew an
  activity links directly (legacy) is its own source, with zero variance.
  `library_hourly_cost`, `estimate_hourly_cost` and `variance_per_hour` are
  exact decimal strings with trailing zeros trimmed (`"161.7"`, `"180"`);
  `variance_percent` keeps two decimals, rounded half up (`"50.00"`);
  `library_hours_per_shift` and `estimate_hours_per_shift` keep two
  decimals (`"8.00"`). Only an `active` source reports a variance:
  otherwise the variance fields are `null` and `hours_per_shift_differs`
  is `false`.

**`rates`** -- the library rows the page's resources and crews reference,
and only those: `labor` (`{id, classification, unit, rate, work_rule_id}`,
unit `HR`; `work_rule_id`, 1.6, a row of `work_rules` or null),
`equipment` (`{id, name, unit, rate}`, unit `HR`) and `material`
(`{id, name, unit, cost}`). Read-only; no `v`.

**`work_rules`** (1.6) -- the active work rules of the estimate's owner
organisations: each a union agreement's overtime terms, `{id, name,
daily_ot_after, daily_dt_after, weekly_ot_after, sixth_day, seventh_day,
ot_multiplier, dt_multiplier}`, the hours and multipliers as decimal
strings. Read-only; no `v`. `estimate.shift.default_work_rule_id` and a
labor rate's `work_rule_id` name one; a crew member's `premium_factor` is
computed from it.

**`shares`** -- the cost allocation, the way the bid is priced: each
`{activity_id, activity_key, item_id, element_id, fraction, cost, manhours,
reason}`. Display only. An excluded item's shares are left out.

*Packages (1.8; BidSheet.ai #1938, #1948).* Only with `include=["packages"]`
(part 1); without it the read is unchanged. Three keys are added.
- **`packages`**: every package on the estimate, in display order, whatever
  the page. Each is `{id, name, package_type, status, assigned_to_id, notes,
  work_package_id, display_order, total_cost, labor_cost, equipment_cost,
  material_cost, quoted_amount, live_quotes, v, members}`. The costs are
  decimal strings; `live_quotes` is the package's live quote summary, or
  null when its work package is not usable by this estimate. In:
  `status`, `assigned_to_id`, `notes` (`package.update`); the rest is
  read-only or computed.
- `members`: each `{id, member_type, estimate_item_id, assembly_id,
  component_id, allocation_type, allocated_quantity, allocation_percentage,
  v}`, `member_type` being `estimate_item`, `assembly` (an activity) or
  `component` (a line). Written through `package_member.add`, `.move` and
  `.remove`.
- **`placements`**: `{"<activity_id>": {package_id, split, share}}`, the
  package each of the page's activities falls in (its own member, or its
  item's), keyed by the activity id as a string. With `item_ids` the
  packages stay whole and `placements` follows the page.
- **`package_assignees`**: `[{id, name}]`, the firms a package may be
  assigned to: those quoting one of the estimate's work packages, and those
  already assigned.

*Schedule (1.9; BidSheet.ai #1985, #1992).* Only with `include=["schedule"]`
(part 1); without it the read is unchanged. One key is added, `schedule`,
always the whole estimate whatever the page (a bar's dates depend on bars
on every other item):
- `anchor`: the estimate's schedule start date, or null for offsets only.
  In, outside every `v` (`estimate.update`'s `schedule_start_date`).
- `calendar`: `{working_weekdays, holidays, v}`, `working_weekdays` 0 for
  Monday to 6 for Sunday, or null for continuous 7-day arithmetic. In
  (`calendar.set`).
- `max_days`, the latest end in working days (a decimal string), and
  `finish_date`, the inclusive last working day of the latest bar, null
  when no bar has dates. Computed.
- `cycle_detected`: the activity links loop, so the offsets are left back
  to back. Computed.
- `activities`: one per bar, in lane order, a split batch (`a<id>#NNN`)
  included: `{item_id, activity_key, name, duration_days,
  duration_override, start_offset, end_offset, start_date, end_date,
  pinned_start, v}`. A bar is keyed by `(item_id, activity_key)`. In
  (`schedule.set`): `pinned_start`, a Start-On date, and
  `duration_override`, a typed duration (null when the duration is
  BidSheet.ai's own). Computed: `duration_days` (the effective duration),
  the offsets, and `start_date` and `end_date` (exclusive), null without an
  anchor unless the bar is pinned.
- `edges`: `{id, successor_item_id, successor_key, predecessor_item_id,
  predecessor_key, dep_type, lag_days, v}`, `dep_type` `FS`, `SS`, `FF` or
  `SF` and `lag_days` signed working days as a decimal string. In
  (`dependency.create`, `.update`, `.delete`).

Every item's bars also follow one another finish to start, in their order
on the item; that chain is implicit and is no edge. Offsets and dates are
BidSheet.ai's forward pass over the chain, the edges and the pins (Start-On),
run whether or not the estimate has an edge (#1992).

### Normative rules

**Identity is per kind, and not always one integer.** A client never
invents an id; new rows use `new:` tokens (part 3).

<!-- table: identity -->
| Kind | Identity | Whose `v` conflicts |
|---|---|---|
| estimate | the estimate's `id` | its own |
| section, item, element, activity, step, resource, crew | integer `id`, unique within the kind | its own |
| package, package member (1.8) | integer `id`, unique within the kind | its own |
| dependency (1.9) | integer `id`, unique within the kind | its own |
| schedule (1.9) | `(item_id, activity_key)`: `ref` is the item's id and `activity_key` a field | its own, over the pin and the typed duration; a bar with neither has one over nulls |
| calendar (1.9) | the estimate's `id` | its own |
| markup line (1.10) | integer `id`, unique within the kind | its own, over its `id`, `name` and five percentages (a line has no `updated_at`) |
| element quantity | `(element_id, key)` | its own, once it exists; a first write has none |
| crew member | `(crew_id, id)` | the crew's |
| bid total | position within `estimate.bid_totals`; ids are reissued on every set | the estimate's |
| estimate input (`markup_percentage`, `markup_amount`) | field name | the estimate's |

**`v` is opaque.** It is a 16-character fingerprint over the row's input
fields and its parent and link keys, leaving computed fields out, so a
reprice changes no `v`. That much is said so a reader knows when a conflict
can and cannot occur, and no more: a client compares `v` for equality and
never computes it. The recipe is BidSheet.ai's and may change without
notice. What a surface may send is each op's writable fields (part 3).

**Source takeover.** Two inputs become computed when a source takes them
over, and a write to them is then refused: `basis_quantity` and
`basis_unit` while an activity's `basis_source_measure` is set (the takeoff
measure restamps them), and `duration_shifts` while an activity has steps
(the steps' durations restamp it), through `activity.update` and
`activity.set_crew` alike. Neither counts in the activity's `v` while taken
over.

**Paging.** `item_ids` narrows the payload to those items and what hangs
off them: `items`, `activities` and their `resources`, `elements` (an
element stays when one of its quantities pays a page item or a page
activity links it) and `shares` (a share stays when its item or its
activity is in the page). `estimate` always comes whole. `crews` carries
every estimate-local crew and the library crews the page's activities use;
`rates` follows the page's `resources` and `crews`. A page is a complete
read for its items. A surface that holds several pages records which items
each covers (part 5) and never merges two pages' copies of the same row; a
row that changed between pages is caught at apply by its `v`. Paging limits
the payload, not the work: every computed figure is the whole estimate's.

**Managed rows.** A resource with `managed_by` set is posted by a
subcontractor allocation. It is read, never written: `resource.update` and
`resource.delete` refuse it, and so does an `activity.move` to another item
of a subtree that holds one.

**Numbers.** Two numbers are the same input when they are equal to 15
significant digits. A surface that reads a spreadsheet applies this before
deciding a cell changed: a cell comes back as a binary float.

## 3. The change set

A change set is a JSON list of ops, run in the order sent. An op is

    {"op": "<name>", "ref": <id> or "new:<token>" or null, "v": "<16 hex>" or null, "fields": {...}}

`ref` names the row: its integer id, or `new:<token>` for a row created
earlier in the same set (a create may name its own token, or none). `v` is
the row's fingerprint from the read. `fields` holds only the op's writable
fields and, on a create, its placement fields; any other field is refused by
name. Writing `null` clears a field where BidSheet.ai has a clearing
spelling for it and is refused ("can't be cleared") where it has none --
never a silent no-op.

The 36 ops as built. **`v`** says when an op carries one: *required* on an
update or delete of an existing row, *never* on a create (nor on any op
whose `ref` is a `new:` token). **Placement fields** say where a created row
goes (for `element.set_quantity`, which of the element's quantities the op
writes); they are not fingerprinted.

<!-- table: ops -->
| Op | Row kind | `v` | Writable fields | Placement fields | Preconditions and cascade |
|---|---|---|---|---|---|
| `estimate.update` | estimate | required | `bond_percentage`, `default_work_rule_id`, `markup_amount`, `markup_percentage`, `schedule_start_date`, `shift_hours`, `shifts_per_week` | none | `ref` is the estimate's id. Neither markup field can be cleared. A `markup_percentage` other than 0 is refused when `markup_mode` is `lines` (1.4). The three shift fields (1.6) are outside the estimate's `v`: `shift_hours` 0.25 to 24 ("shift_hours must be between 0.25 and 24."), `shifts_per_week` 1 to 7 ("shifts_per_week must be 1 to 7."), neither clearable; `default_work_rule_id` a work rule of an owner organisation ("default_work_rule_id N not found in this organization."), `null` to clear. `schedule_start_date` (1.9) is the schedule's anchor, a date or `null`; it is outside the estimate's `v` and last-writer-wins, like the shift fields. `bond_percentage` (1.10) is at least 0 and under 25 ("Bond must be at least 0% and under 25%."), not clearable, and outside the estimate's `v` and last-writer-wins, like the shift fields; the set's one reprice prices it. |
| `markup_line.update` | markup_line | required | `equipment_pct`, `labor_pct`, `material_pct`, `other_pct`, `subcontractor_pct` | none | Writes a markup line's percentages (1.10). `ref` is the line's `id` and `v` the line's own. Each is 0 to 100 ("A markup line's percentages must be between 0 and 100."), kept to cents, and none can be cleared ("labor_pct can't be cleared."). `name` is not writable. A line not on the estimate (one re-created by BidSheet.ai's markup tools has a new `id`) is refused at the dry run ("markup line N is not on this estimate"). The set's one reprice prices it, so the plan's `totals` show the bid before and after. |
| `item.update` | item | required | `bid_unit_price_override`, `estimated_unit_price`, `quantity_override`, `scope`, `scope_note`, `section_id`, `unbalance_amount` | none | `null` clears `bid_unit_price_override`; `null` on `quantity_override` also clears `quantity_source` and `quantity_ref`; `estimated_unit_price` cannot be cleared. `scope` is `included` or `excluded`. `section_id` is a section's id, a `new:` section, or `null`. `unbalance_amount` (1.7) is a finite amount under 10^13, rounded half up to cents; `0` clears it and `null` is refused. It is outside `v` (part 2, `items`). |
| `section.upsert` | section | on an update | `display_order`, `name`, `schedule_id` | none | No `ref`, or a `new:` token, creates; an id with its `v` renames or reorders. `schedule_id` is create-only. A section the set does not name is left alone. |
| `section.delete` | section | required | none | none | Its items are left unsectioned, not deleted. |
| `bid_totals.set` | estimate | required | `totals` | none | `ref` and `v` are the estimate's. `totals` replaces the whole list, each `{name, schedule_ids, includes_unscheduled, is_primary, display_order}` (the last three optional); exactly one is primary; `[]` restores the single implicit Bid Total. The ids are reissued. |
| `element.create` | element | never | `element_type`, `ifc_global_id`, `name`, `source`, `structure_id` | none | A new element is appended; set its order with `element.update`. |
| `element.update` | element | required | `display_order`, `element_type`, `ifc_global_id`, `name`, `structure_id` | none | `name` and `structure_id` are refused on a section-backed element. |
| `element.delete` | element | required | none | none | Refused on a section-backed element. Its quantities go with it; activity links to it are removed. |
| `element.set_quantity` | quantity | when the quantity exists | `override_value`, `pay_item_id` | `key` | `ref` names the element (an id or a `new:` element); `key` names the quantity (`concrete_cy`, `form_contact_sf`, ...). `v` is the quantity's, given only when it already exists. `null` on `override_value` clears an override; `null` on `pay_item_id` makes it work only. |
| `activity.create` | activity | never | `activity_code_id`, `assembly_type`, `basis_quantity`, `basis_unit`, `count`, `crew_factor`, `description`, `hours_per_shift`, `name`, `production_rate`, `production_unit`, `sort_order` | `estimate_item_id`, `parent_id` | `assembly_type` `STRUCTURE` is refused. No `parent_id` makes a root. `duration_shifts` is not a create field: send an `activity.update` on the `new:` row after it. |
| `activity.update` | activity | required | `activity_code_id`, `basis_quantity`, `basis_unit`, `concrete_section_type`, `count`, `crew_factor`, `description`, `dimensions`, `duration_shifts`, `hours_per_shift`, `name`, `production_rate`, `production_unit`, `sort_order`, `structure_count`, `structure_quantity`, `waste_factor` | none | None can be cleared but `hours_per_shift` (1.6): `null` makes the activity follow its crew, else the estimate. Source takeover (part 2) refuses `basis_quantity` and `basis_unit` on a measure-sourced activity and `duration_shifts` on a stepped one. A new `hours_per_shift` on a stepped activity restamps its `duration_shifts`, and the plan shows it. |
| `activity.delete` | activity | required | none | none | Deletes the subtree: child activities, their resources and steps. Refused when the subtree holds a `STRUCTURE` row. |
| `activity.move` | activity | required | `item_id`, `parent_id`, `sort_order` | none | Keeps the id. `item_id` (never with `parent_id`) makes it a root of that item, carrying its subtree; element links and spreads stay. Refused on a `STRUCTURE` row; an `item_id` move is refused when the subtree holds a `STRUCTURE` row or managed lines. Both items are repriced. |
| `activity.set_links` | activity | required | `element_ids`, `measured_by`, `paid_as_part_of` | none | `element_ids` replaces the set (`[]` unlinks); `""` clears either quantity key. Moves money between pay items. |
| `activity.set_spread` | activity | required | `basis`, `item_ids`, `scope` | none | `basis` is `direct_cost`, `labor_cost`, `even` or `""`; `scope` is `all` or `chosen`; `item_ids` are the chosen items. Refused on an activity linked to elements. |
| `activity.set_crew` | activity | required | `crew_id`, `duration_shifts` | none | `crew_id` is an estimate-local crew or a library crew usable on this estimate, never `new:`. `duration_shifts` is refused on a stepped activity. Refused when a later `crew.update_members` in the set first copies the same library crew: edit its members, then assign it. |
| `step.add` | step | never | `activity_code_id`, `duration`, `duration_unit`, `name` | `activity_id`, `position` | `duration_unit` defaults to `DAYS`; `activity_code_id` must sit under the activity's own code. Without `position` the step goes after the activity's last step. |
| `step.update` | step | required | `activity_code_id`, `duration`, `duration_unit`, `name` | `position` | A field left out keeps its value. |
| `step.delete` | step | required | none | none | The step only. |
| `step.move` | step | required | `activity_id`, `position` | none | Keeps the id (1.3). `activity_id` is another activity on this estimate, an id or a `new:` one; without `position` the step goes after that activity's last step. Refused when the target is a `STRUCTURE` row, or when the step's own `activity_code_id` does not sit under the new activity's code (clear it with `step.update` first). Both activities' durations are restamped. Nothing else is written. |
| `resource.create` | resource | never | `activity_code_id`, `burden_percentage`, `component_type`, `crew_member_id`, `description`, `equipment_rate_id`, `includes_burden`, `labor_cost_basis`, `labor_rate_id`, `material_cost_id`, `name`, `pieces`, `quantity`, `sort_order`, `supplier`, `time_unit`, `time_value`, `trade`, `unit`, `unit_cost` | `activity_id`, `position` | `includes_burden` is strictly `true` or `false`. `position` and `sort_order` are never sent together. `crew_member_id` as on `resource.update`. |
| `resource.update` | resource | required | `activity_code_id`, `burden_percentage`, `component_type`, `crew_member_id`, `description`, `equipment_rate_id`, `includes_burden`, `labor_cost_basis`, `labor_rate_id`, `material_cost_id`, `name`, `pieces`, `quantity`, `sort_order`, `supplier`, `time_unit`, `time_value`, `trade`, `unit`, `unit_cost` | `position` | `quantity`, `unit_cost`, the three rate links, `activity_code_id`, `sort_order` and `labor_cost_basis` cannot be cleared; `time_value`, `burden_percentage`, `pieces` and `time_unit` can. Refused on a managed line. `crew_member_id` (1.6, outside `v`; `null` unlinks) is taken only on an equipment line of a crew-priced activity, naming a member of that activity's crew ("line N is not an equipment line", "activity N has no crew", "member N is not on crew M"). On a linked line, `quantity`, `pieces`, `unit` and `time_value` are BidSheet.ai's: sending any of them is refused ("line N follows crew member M; unlink it to type hours"). |
| `resource.delete` | resource | required | none | none | Refused on a managed line. |
| `resource.move` | resource | required | `activity_id`, `position` | none | Keeps the id and the rate links (1.3). `activity_id` is another activity on this estimate, an id or a `new:` one; without `position` the line goes last among that activity's top-level lines. Refused on a managed line, and on a nested line or one with lines under it. Both items are repriced. Nothing else is written. |
| `crew.update_members` | crew | required | `members` | none | `members` replaces the roster, each `{classification, count, labor_rate_id, hourly_rate_override, sort_order}`, all but `classification` optional. A library crew is copied into the estimate first (part 4, rule 5); the copy's id is the plan's `created["crew:<library id>"]`. Refused on a library crew no activity of this estimate uses. Member ids are reissued: the plan's `after.member_ids` lists the new ids, one per member sent, in the order sent (1.2). |
| `crew.update` | crew | required | `crew_factor`, `hours_per_shift` | none | Writes the crew's own figures (1.6). `hours_per_shift` is at least 0.25, or `null` to follow the estimate's `shift_hours`; `crew_factor` is at least 0.001 and cannot be cleared ("hours_per_shift must be at least 0.25.", "crew_factor must be at least 0.001.", "crew_factor can't be cleared."). A library crew is written through the estimate's copy, as `crew.update_members` is: copied first, `v` checked against the copy, refused when no activity of this estimate uses it. Every activity that follows the crew is repriced. |
| `package.update` | package | required | `assigned_to_id`, `notes`, `status` | none | Writes a package's own fields (1.8). `status` is one of the package statuses; `assigned_to_id` is a firm `package_assignees` offers, or `null`; `notes` is text. |
| `package_member.add` | package_member | never | `activity_id`, `estimate_item_id`, `package_id` | none | Files work under a package (1.8): `package_id` and exactly one of `estimate_item_id` or `activity_id` (an id or a `new:` activity), as a full member. Refused when the package or another one already holds that work, whole or in part (a double count: move it with `package_member.move`), and when a carried quote's allocations sit on it. |
| `package_member.move` | package_member | required | `package_id` | none | Moves a member to another package (1.8), keeping its id. Refused when the target already holds the work, and when a carried quote's allocations sit on it in either package. |
| `package_member.remove` | package_member | required | none | none | Takes the work out of its package (1.8). Refused when a carried quote's allocations sit on it. |
| `schedule.set` | schedule | required | `duration_days`, `start_date` | none | Writes one bar's override (1.9). `ref` is the item's id; `fields` also carries `activity_key` (required), naming a bar of that item in the current schedule, a split batch's included. Only the fields sent change: `start_date` is a Start-On pin, `null` unpins; `duration_days` is greater than 0 and under 1,000,000 working days ("duration_days must be a positive number.", "duration_days is out of range."), `null` unsets it. When both end up null the override goes. Offsets and dates are computed: sending one is refused by name ("schedule.set may not write start_offset"). A bar created earlier in the same set can't be named. A pin on an estimate with no anchor is accepted; it fixes that bar's dates only, and the plan warns so. |
| `dependency.create` | dependency | never | `dep_type`, `lag_days` | `predecessor_item_id`, `predecessor_key`, `successor_item_id`, `successor_key` | Adds an edge (1.9). Both items are on this estimate (real ids, never `new:`) and both keys name bars; no self-edge ("an activity cannot depend on itself."); `dep_type` is `FS` (the default), `SS`, `FF` or `SF`; `lag_days` (default 0) is a finite number of working days, its size under 1,000,000. A second edge for the same pair is refused, naming the existing edge's `id` (use `dependency.update`). Refused when it would close a cycle (part 3, *Schedule*). The plan's `created` maps its token to the new id. |
| `dependency.update` | dependency | required | `dep_type`, `lag_days` | none | Changes an edge's type and lag (1.9), as `dependency.create` checks them. Its ends are fixed: re-point an edge by deleting it and creating another in the same set. |
| `dependency.delete` | dependency | required | none | none | Removes an edge (1.9), an existing one (`v` required) or one created earlier in the set (its `new:` token, no `v`). The plan's `deleted` lists it. |
| `calendar.set` | calendar | required | `holidays`, `working_weekdays` | none | Writes the estimate's working calendar (1.9). `ref` is the estimate's id and `v` the calendar's. Only the fields sent change: `working_weekdays` a non-empty list of integers 0 to 6 (Monday 0), or `null` for 7-day arithmetic; `holidays` a list of `YYYY-MM-DD` dates. |
| `crew.fork` | crew | required | `members`, `name` | `activity_id`, `token` | Copies the crew for one activity (1.5). `ref` and `v` are the source crew's own: the crew the activity links now (for an activity on the estimate's copy of a library crew, that copy). `activity_id`, an id or a `new:` one, is relinked to the copy; the source and its other activities are untouched. `name` is the copy's, at most 200 characters; `members`, in `crew.update_members`'s shape, replaces the copy's roster when sent. The copy takes the source's roster, `hours_per_shift`, `crew_factor`, `code` and `description`, and `cloned_from` the library root. `token`, a `new:` token, names the copy for later ops (`activity.set_crew`'s `crew_id`). Refused when the activity is not on this estimate or does not use the source crew ("activity N does not use crew M."), and when `name` is blank or too long. A library source with no estimate copy yet is first copied in faithfully, as `crew.update_members` does (part 4, rule 5), and then forked. |

A creating op, and since 1.3 a move and since 1.5 `crew.fork`, must also carry the fields below. BidSheet.ai checks `activity.create`'s three, `element.create`'s `name`, `crew.fork`'s two, the `activity_id` of `resource.create`, `step.add`, `step.move` and `resource.move`, the `package_id` of `package_member.add` and `package_member.move` (1.8), and `dependency.create`'s four ends (1.9) with the set's shape, before the database is touched; `resource.create`'s and `step.add`'s `name`, `step.add`'s `duration` and `package_member.add`'s one source (`estimate_item_id` or `activity_id`) are checked when the op is applied, a 400 naming the op that rolls the whole set back.

<!-- table: required -->
| Op | Requires |
|---|---|
| `activity.create` | `estimate_item_id`, `name`, `assembly_type` |
| `element.create` | `name` |
| `resource.create` | `activity_id`, `name` |
| `step.add` | `activity_id`, `name`, `duration` |
| `step.move` | `activity_id` |
| `package_member.add` | `package_id`, and exactly one of `estimate_item_id` or `activity_id` |
| `package_member.move` | `package_id` |
| `resource.move` | `activity_id` |
| `crew.fork` | `name`, `activity_id` |
| `dependency.create` | `successor_item_id`, `successor_key`, `predecessor_item_id`, `predecessor_key` |

### Normative rules

- **Refs and tokens.** A `new:` token is `new:` followed by 1 to 64 letters, digits, `_`, `.` or `-`. It is defined once, by the op that creates the row, before any op that uses it -- in its own `ref`, or in a field that names a row (`estimate_item_id`, `parent_id`, `activity_id`, `element_ids`, `item_ids`, `pay_item_id`, `section_id`). A `crew.fork` defines one in its `token` field instead (1.5): its `ref` is the source crew's id. A token used before its create, defined twice, or naming the wrong kind of row ("new:e1 is an element, not an item.") is refused. Since 1.5 `crew_id` may name a forked crew's token; `activity.move`'s `item_id` is always an id: no op creates an item. `element_ids` and `item_ids` are lists; every other reference is one value.
- **Moves.** `activity.move` keeps the id, and since 1.3 so do `step.move` and `resource.move`: a step or a line taken to another activity on the estimate keeps its id, and a line its rate links. A move carries the row's own `v`; nothing but the owner and the place is written. A crew member placed under another crew is a delete and a create (`crew.update_members` replaces a roster): the row gets a new id, and the surface says so in what it shows. A surface may still send a moved step or line as a delete and a create, as a 1.2 surface does; the row then gets a new id. HeavyBook's reader sends a move when the book's baseline read is 1.3 or later, and a delete and a create for an older read and for a cut BidSheet.ai would refuse to move (a nested line or one with lines under it; a step whose cost code is not offered under its new activity's code, or a step moved to a `STRUCTURE` row), noting why. It sends a moved line's `position`, its place among the new activity's top-level manual lines as they stand when the move runs (after the set's creates, updates and line and step deletes, which it sends first), and a moved step none: a step goes last, as its `step.add` does. A row the sheet also edited gets an update of those fields beside its move, with the same `v`.
- **Order.** Ops run in the order sent, so a surface emits creates before the updates, links and children that reference them (an `activity.create`, then the `activity.update` of its `duration_shifts`, then its `step.add` and `resource.create`); a `crew.update_members` of a library crew before an `activity.set_crew` that assigns the same crew (the reverse is refused); and deletes last. The first op naming a row has its `v` checked; a later op on the same row must carry the same `v`, or it is refused naming the first.
- **All or nothing.** One transaction under the estimate's lock. Any refusal refuses the whole set, naming the op index and the reason. The shape -- op names, refs, tokens, `v` syntax, writable fields, the cap -- is checked before the database is touched.
- **Dry run by default.** `dry_run` true runs everything, builds the real plan and rolls back. Its totals are computed fresh, so they equal what the apply produces when nothing else changes in between. A surface shows the dry run's plan before it applies.
- **Conflicts.** Every update and delete carries the `v` the surface read (16 hex characters). A mismatch refuses the set with 409 and lists `{op_index, ref, kind}` for every conflicting row: `ref` is the row's id; for an element quantity it is the element's id and `kind` is `quantity`. Rows not touched are never checked, so a server change elsewhere in the estimate is not a conflict. A delete's cascade is not `v`-checked: the plan lists what went with it, and a surface shows that list.
- **Idempotency.** Every apply carries a `request_id`: a client-chosen string of 1 to 128 of `A-Z a-z 0-9 . _ : -` (a UUID fits), unique per change set, in the body or as the `Idempotency-Key` header. A committed apply is remembered with its plan for 24 hours. The same id with the same ops (key order ignored) returns the stored plan with `replayed: true` and runs nothing; the same id with other ops is refused (409). A dry run is never remembered, so a preview and its commit share one id; a dry run under an id already committed is refused (409), so a client replaying an unknown outcome that forgot `dry_run` false is told rather than shown a fresh plan. After an unknown outcome -- a timeout, a dropped connection, a 5xx -- a surface resends the same ops with the same id and `dry_run` false, and never retries under a new id. A server that predates request ids (BidSheet.ai #1676) ignores the field over REST: there, after an unknown outcome, re-read the estimate and look for the set's creates before resending.
- **Position.**
  - *Storage and order.* `activity.create` and `resource.create` take a `sort_order` and store it as sent: BidSheet.ai never renumbers siblings, and without one it is 0. Rows list by `sort_order`, then id, and a created row's id is higher than every existing row's.
  - *Placing a create.* A surface sends the place it shows, chosen against the siblings' current orders: a created activity or line takes the `sort_order` of the existing sibling it follows (its id sorts it after that sibling and after the creates before it), one less than the first sibling's when it goes first (it may be negative), or 0 when its block has no existing sibling. Orders are integers.
  - *Ties and renumbering.* Where the sibling after it ties with the one before, no order fits between them: the surface renumbers the siblings from there down with `activity.update` or `resource.update` `sort_order`, each to the least order that keeps it after the row above, stopping where a gap opens, and merged into that row's own update when it has one. A renumbering carries the row's `v` like any update (rule 3) and the surface shows it.
  - *Managed lines.* A managed line (rule 6) that would need renumbering is never written: the surface refuses the edit before anything is sent (HeavyBook's reader refuses the read and asks for the new line below it).
  - *Reorders.* Existing siblings are never reordered: a row the user moved within its block is not sent, and the surface says BidSheet.ai keeps its order.
  - *Steps.* A step has no writable `sort_order`: without a `position` a created step goes after its activity's last step.
  - *Positions (1.1).* `step.add`, `step.update`, `resource.create` and `resource.update` (and since 1.3 `step.move` and `resource.move`, among the new activity's rows) also take `position`, the row's place among its siblings counted from 0 in the order they list: a step's siblings are its activity's steps, a line's the lines under the same activity and parent line. The row goes there and the siblings from there down shift one place; BidSheet.ai renumbers them all, so their `v` changes. A position past the last sibling puts the row last. A negative one, or anything but an integer, is refused, and so is a resource op that sends both `position` and `sort_order`. Without `position` an update keeps the row's place. A surface that sends a row's `position` needs none of the placing and renumbering above for it. HeavyBook's reader sends `sort_order`.
  - *Member ids (1.2).* `crew.update_members` replaces the roster, so every member id changes. The plan's `after.member_ids` gives the new ids in the order the op sent its members, so a surface pairs them with its own rows without sorting `members`, whose `sort_order`s often tie. A library crew `activity.set_crew` copies reports each copied member in `created` under `crew_member:<library member id>`, unless a later op in the set replaces the copy's roster. A copy made by `crew.update_members` reports none, since that op replaces the copy's roster at once. A replayed `request_id` returns the same ids.
- **Unbalance (1.7).** An item carries a `bid_unit_price_override` or an `unbalance_amount`, never both: a write that would leave both is refused, naming the op. An unbalance that would price its item below zero before bond is refused, naming the op, once every op has run. A set that writes any `unbalance_amount` and leaves the estimate's `unbalance_net` off zero is refused whole with 400 and a null `op_index`, unless the apply sends `allow_unbalance_net: true`; a set that writes none is not checked. An item that falls below zero later, when its cost drops, is flagged by the estimate summary, not refused.
- **Schedule (1.9).** A `dependency.create` is checked against the graph as the set leaves it up to that op -- the stored edges, less earlier deletes, plus earlier creates, and each item's implicit finish-to-start chain -- and one that would close a cycle is refused at the dry run with its op index and the path ("op 4: dependency.create would close a cycle: 12/a301 → 15/a322 → 12/a301."). A set whose other ops close one (a reorder, an `activity.move`) is refused whole after they run, naming the cycle, when the schedule before the set had none. An estimate that already loops is not blocked: a set that adds no new cycle applies, and `cycle_detected` stays in the read until an edge is deleted to break it. A set that writes a schedule op or the anchor adds `schedule` to both sides of the plan's `totals` (below).
- **The cap.** More than 5,000 ops is refused whole.
- **The plan.** The response holds `dry_run`; `ops`, one `{index, op, ref, before, after}` per op in order (plus `order` on an op that sent a `position`: its siblings' ids in their new order, the row's own among them, and `position` reported in `before` and `after` as the row's place before and after), `ref` being the op's id or the `new:` token it was sent with, and `before` and `after` holding the fields the op wrote (a create has `after` only, a delete neither), each value as the server formats it, a string: decimals as stored (`"32.000"`), booleans as `"True"` or `"False"`, and a `resource.create`'s rate link as a string id (`"material_cost_id": "1"`). An update's values are read back as stored; a create's `after` is the row as it was created, not re-read, so a value comes back as sent (`"quantity": "1"`). The row ids `activity.create` reports (`estimate_item_id`, `parent_id`) and those in the fixed sets below are integers, and so are `estimate.update`'s `shifts_per_week` and `default_work_rule_id` (1.6; the latter null when cleared). A `resource.update` that links a line to a crew member (1.6) reports the `quantity` and `pieces` BidSheet.ai stamped beside `crew_member_id`, which comes back as a string id. Some ops report a fixed set: `section.upsert` always reports `id`, `name`, `schedule_id` and `display_order` after and the three besides `id` before, `activity.move` always `parent_id` and `sort_order`, `step.move` and `resource.move` (1.3) `activity_id`, and after it `position` when one was sent, `activity.set_crew` always `crew_id` and `duration_shifts`, `crew.fork` (1.5) `activity_id` and `crew_id` before and, after, those two (the copy's id), `name`, `cloned_from_id`, `hours_per_shift`, `crew_factor`, `members` and `member_ids`, `crew.update` (1.6) `hours_per_shift`, `crew_factor` and `effective_hours_per_shift`, `crew.update_members` adds `crew_id` and, after, `member_ids` (1.2: the new member ids, one per member sent, in the order sent; `members` stays sorted by `sort_order` and carries no ids), and `bid_totals.set`, though an update, returns `after` only, the stored totals with their ids and amounts; `created`, `{"new:<token>": id}` for every row a creating op made, plus `"crew:<library id>": <copy id>` for each library crew the apply copied into the estimate (by `activity.set_crew`, `crew.update_members` or `crew.fork`), the token a `crew.fork` sent mapped to its copy's id (1.5) and, since 1.2, `"crew_member:<library member id>": <copy member id>` for each member of a copy `activity.set_crew` made, dropped when a later op in the set replaces the copy's roster; a copy made by `crew.update_members` reports none, since that op replaces the copy's roster at once, so `created` names only rows that still exist; `deleted`, `[{index, kind, id, cascade}]`, where an activity's `cascade` lists its `child_activities`, `components` and `steps`, the `element_ids` and `item_ids` whose links went with it and a count of `package_members`, and an element's lists its `quantities` (a count) and the `activities` it was linked to; `warnings`, plain strings -- a library crew's copy note, then the link and spread warnings of every activity an activity op named (`activity <id>: ...`); `totals`, `{before, after}`, each `{bid_total, total_estimated_cost, markup_total, bid_totals}`, plus (1.9) `schedule`, `{max_days, finish_date}`, when the set writes a schedule op or `estimate.update`'s `schedule_start_date` (`finish_date` the inclusive last working day, null without dates; the dry run's equals the commit's, the anchor read as it stands at the dry run); when a package op ran (1.8), `packages`, `{"<package id>": {before, after}}`, each package a package op touched with its `total_cost` before and after, absent otherwise; and, when one was sent, `request_id` echoed and `replayed`. A package op reports in `before` and `after` what it wrote: `package.update` the fields it sent, `package_member.add` after `package_id` and the source under its `member_type` (`estimate_item` or `assembly`), `package_member.move` `package_id` before and after, and `package_member.remove` `package_id` before.

## 4. Rules every surface honours

A numbered list a conformance reviewer can tick.

1. Never send a computed field (part 2).
2. Send `v` on every update and delete; never on a create. Compare `v`; never compute it.
3. Conflict only on a row the user touched, or a row the surface renumbers to place a create (part 3, Position): send ops for what changed and nothing else, bar that renumbering.
4. Library rates are read-only. A rate link on a resource is sent as the link -- `labor_rate_id`, `equipment_rate_id` or `material_cost_id`, the id of a row in `rates` -- never as a number typed into `unit_cost`.
5. Editing a library crew's members copies the crew into the estimate: BidSheet.ai makes the copy, repoints every activity of this estimate that used the library crew, and edits the copy; the library crew and other estimates are untouched. The surface sends the edit against the library crew's id and reads the copy back on its next refresh (the plan's `created` names it as `crew:<library id>`). A library crew no activity of this estimate uses is refused.
6. Managed rows are not written.
7. A row moved to another parent is a move where the kind has a move op (activities, `activity.move`; since 1.3 steps, `step.move`, and resources, `resource.move`, though a surface may still send those as a delete and a create) and a delete plus a create where it does not (crew members). The surface says which happened.
8. A row deleted in the surface is a delete. Its cascade is BidSheet.ai's, appears in the plan's `deleted`, and the surface shows it before applying.
9. Nothing is sent that BidSheet.ai would price differently from what the surface showed. A surface that rebuilds prices from the estimate's inputs honours `markup_mode` and `bond_percentage` (1.4) and each item's `unbalance_amount` (1.7), or refuses a read it cannot price, such as one in lines mode. The proof is BidSheet.ai's dry-run totals, shown before the apply. A workbook additionally compares its live figures with the server's (a Checks sheet) and refuses to read when a bound formula has been overwritten, but those are the pack's guards, not the proof.
10. A surface that cannot tell a user's edit from a server change since its read must not guess. For a workbook this is why the baseline travels in the book (part 5).
11. A copied resource keeps its rate link only while it still is its source: a surface keeps the link when every input it binds on the row, bar the quantity, equals its source's (a field the surface does not bind is carried from the source, so it cannot differ; HeavyBook's reader applies this); an edited copy is sent as a plain resource with a typed unit cost. A resource cut and pasted under another activity keeps its link.
12. Every apply carries a `request_id`. A surface never retries blind.
13. A push never discards what the estimator typed, in bound cells or out of them. A surface that writes server results back into its document patches it; it does not regenerate it.
14. The read model and the change set move over the bulk leg. An agent orchestrates and does not transcribe.

## 5. The binding convention (workbook surfaces)

Normative for a workbook pack; a client that is not a workbook ignores it.
It is what lets a layout be read back without the reader knowing the layout
in advance. This repository's engine
(`packages/estimating-tools/estimating_tools/exchange/`) implements it from a
pack's declaration, which is pure data: the schema is
`packages/estimating-tools/estimating_tools/exchange/schema/declaration.schema.json`,
and HeavyBook's `packages/estimating-tools/estimating_tools/heavybook/template/pack.yaml`,
with the `template.xlsx` beside it, is the worked example. A declaration
names each sheet's tab, its role (`blocks`, `flat`, `rates` or `display`),
its header and first rows, its tag columns, the column each writable field
is bound to, its formula columns, its blocks and their markers, and the
book's prototypes and stamp.

- **Derived structure, stored identity, position wins.** Every row carries
  its `kind` in a hidden tag column: a contract kind (`ITEM`, `ACTIVITY`,
  `STEP`, `RESOURCE`, `CREW`, `MEMBER`, ...), a marker kind, or a display
  kind. A row inside a block also carries tags derived by formula from the
  rows around it, so they heal when the row is cut, copied or pasted: its
  owner row, the nearest owner above (HeavyBook's `owner_row`, `AJ`, holds
  `=IF(W<r>="ACTIVITY",ROW(),MAX(AJ$4:AJ<r-1>))`), and its owner's id
  (`parent`, `Z`: `=INDEX($X:$X,MAX($AJ<r>,1))`). Every row that
  corresponds to a server row also carries stored values: its `id` and `v`
  (part 2's identity table), its `key` for an element quantity, and in `ref`
  a linked resource's rate link (`labor:<id>`, `equipment:<id>`,
  `material:<id>`) or a crew member's labour rate id. Stored values travel
  with a row unchanged, so they say where the row came from, not where it
  is. A reader decides what a row is from the block it sits in, and uses the
  stored tags to decide whether it is the original (an id seen once, or, of
  several, the occurrence under its baseline owner), a copy (an id seen
  again elsewhere), a move (an id gone from its baseline block and present
  in another, for a kind that moves: activities, and since 1.3 steps and
  resources, unless BidSheet.ai would refuse the move, which is then a
  delete and a create; part 3, Moves) or a delete
  (an id gone). A row with a kind and no id, or a row typed into a block
  with neither, is new. A resource whose id the baseline does not hold was
  pasted from another book and is new too; any other row with an id the
  baseline does not hold is refused. The reader never sends the `v` stored
  in a row: every op's `v` comes from the baseline, and the `v` cells are
  informational.
- **The stamp.** One custom document property for detection,
  `estimate_format: <pack name> <pack version>` (HeavyBook: `heavybook 2`),
  with `estimate_id`, `bidsheet_host` and `exported_at` beside it. Excel
  truncates a document property at 255 characters, so nothing larger goes
  there; the stamp itself lives in a cell. The stamp is JSON in one cell
  under the workbook-scoped defined name `exchange.stamp` (the engine puts
  it in `_wb!A1`, on a hidden sheet; the declaration's `stamp` section names
  the cell): `contract` (the contract major, `"1"`), `pack`
  (`{name, version}`), `schema` (the declaration schema's version) and
  `declaration` (the declaration as loaded), `host`, `estimate_id`,
  `estimate_v`, `exported_at`, `page` and `item_ids` (the items a page
  covers; `null` when they do not fit the cell, the baseline then listing
  them), `baseline`, `extra` (what only the pack reads), and `stale`.
  `stale` is absent on a book as built; a patch adds to it when it takes a
  new baseline while the book still shows, as of export, something
  BidSheet.ai changed that the layout cannot take in place (`shares`,
  `crews`, `rates`, or a display sheet's source). It is about what the book
  displays only: the book stays readable, every later patch and refresh
  reports the list as a note, and only a rebuild clears it. This is not
  `exchange_stale`, which a patch sets only when its copy does not read back
  clean, and which makes every read refuse the book. The baseline is the
  read-model payload the book was built from: canonical JSON (sorted keys,
  no spaces), zlib-compressed and base64-encoded (`zlib+base64`), cut into
  chunks of at most 32,000 characters in column B beside it (`_wb!B1`
  downward), with the SHA-256 of the JSON bytes as `baseline`'s `sha256`.
  Readers accept HeavyBook's `hc.layout` and fieldbook's `est.layout` as the
  stamp's name in books stamped before this document.
- **Markers.** Every block that may grow -- an activity's steps and its
  resources, a crew's members -- is bracketed by marker rows (HeavyBook:
  `STEPS` to `START` around steps, `START` to `END` around resources, the
  `CREW` row to `CREW_END` around members), and every formula over a block
  sums the bracketed range, so a row inserted anywhere between its markers
  counts. A reader refuses a marker that is missing, repeated, out of order
  or under the wrong owner, and a value typed on a marker row.
- **Prototypes.** Rows a user may insert exist once as prototypes on a
  hidden sheet the declaration does not declare (`_templates`), each under a
  workbook-scoped defined name over whole rows that the declaration's
  `prototypes` names (HeavyBook: `hc.tpl.activity`, `hc.tpl.stepped`,
  `hc.tpl.resource`, `hc.tpl.step`, `hc.tpl.member`; fieldbook's are
  `est.tpl.*`). A template pack's build fills its sheets from prototypes of
  its own on the same sheet (HeavyBook's `hb.fill.*`). The declaration's
  `navigator.templates` lists the ones Estimate Navigator, or any other
  tool, offers for insertion. An inserted copy carries a kind and no id, so
  it reads as new wherever it is put; a prototype copied by hand reads the
  same.
- **Defined names, not addresses,** for anything a tool must find after the
  user inserts rows: tables (HeavyBook's Checks table, `hc.checks`), totals
  (`hc.bid_totals`), the stamp.
- **Baseline over re-fetch.** A reader diffs the book against its embedded
  baseline, never against a fresh read, because a fresh read cannot separate
  the user's edit from a server change since export. The fresh read's job is
  the `v` check at apply.
- **Patch, never rebuild.** The change set records the sheet and row each op
  came from (`rows`: `{op_index, sheet, row}`, one or more per op, the row
  null for a delete; a `crew.update_members` lists the member rows its
  summary names, in sheet order and each once, then one null row per
  removed member, never the crew's header row).
  After an apply the pack writes the `id`, `v` and stored `parent` tags of
  the rows the ops came from (a created activity's block takes its new id
  as its parent; a row typed with no kind gets its kind and its prototype's
  formulas, in blank cells only; a crew whose roster was replaced or copied
  from the library gets its new ids), takes other users' changes since the
  read as a refresh would, and replaces the baseline, `estimate_v` and the
  export time. All of it is written to a copy that is read back, and the
  book takes the copy only when that read is clean (no problems, no ops).
  When it is not, only the identity cells are written, the old baseline
  stays, and the book is stamped with the document property
  `exchange_stale`, which every read refuses until the book is rebuilt. A
  refresh fetches, compares the server with the baseline (server changes)
  and the book with the baseline (user changes), patches the bound cells of
  rows changed only on the server, inserts rows new on the server from their
  prototypes at the end of their block, removes rows deleted on the server
  and untouched in the book, and reports rows changed on both sides -- and
  changes the layout cannot take in place -- writing nothing when it reports
  anything. Charts, notes, formats, extra sheets and anything outside bound
  cells survive both.
- **What a pack provides.** The pack interface
  (`packages/estimating-tools/estimating_tools/exchange/pack.py`, registered
  under the `estimating_tools.packs` entry point): `detect` a book, `build`
  one from the read model, `read` one into a change set, `patch` it after an
  apply, `refresh` it from a fresh read, name its insert `templates`, and
  give its `declaration`. A template pack -- a `pack.yaml` and a
  `template.xlsx`, no code -- gets all of them from the engine.

## 6. Versioning and change

- **The version.** The read model carries `contract_version` as
  `MAJOR.MINOR` (BidSheet.ai #1680), and this document's header declares the
  version it describes. A reader treats an absent field as `1.0` (a read
  model written before #1680).
- **Minor:** a new op, a new field, a new section, a loosened precondition.
  Readers ignore what they do not know. **Major:** a changed rule, a removed
  or renamed op or field, a change in what `v` covers.
- **Who declares what.** A pack declares the contract major it targets
  (`pack.contract` in its declaration; the book's stamp carries it as
  `contract`), and a reader refuses a book stamped with another major ("this
  book targets contract N"). The apply takes the read's `contract_version`
  (BidSheet.ai #1680) and refuses, whole and before anything is written, a
  change set that names another major; a set that names none runs as
  before. This repository's `est-exchange apply` sends the version of the
  book's baseline read (none for a book read before #1680), so a book read
  under one major is refused once BidSheet.ai has moved to the next.
- **Change process.** A change to BidSheet.ai that changes an op, a field,
  what `v` covers or a rule updates this document in the same release.
  Drift is caught by:
  1. a maintainers' script that is not part of the public distribution,
     which regenerates `docs/estimate-exchange-contract/server-tables.json`
     from BidSheet.ai's source and reports when the two differ; and
     `tests/test_exchange_contract_doc.py`, which holds this document to
     that snapshot;
  2. BidSheet.ai's read-back test, which holds its read of the fixture
     estimate to its own copy of `read-model.json`;
  3. BidSheet.ai's contract test, which dry-runs every golden change set
     and compares the result with its golden plan (part 7).

  The aim is that both repositories' CI fail on drift. The header names the
  BidSheet.ai commit this document was last verified against.

## 7. Conformance

The goldens are checked in beside this document:

    docs/estimate-exchange-contract/
      read-model.json                  the golden read model
      server-tables.json               BidSheet.ai's op tables at the verified commit
      scenarios/<name>.changes.json    HeavyBook's change set for a scenario's edits
      scenarios/<name>.plan.json       BidSheet.ai's dry run of it, in the read model's ids
      scenarios/<name>.refused.json    a scenario HeavyBook's reader refuses: its problems

- **Golden read model.** `read-model.json` is BidSheet.ai's read of one
  fixture estimate, built in BidSheet.ai's test suite by a factory that
  exercises every cost rule; it is also HeavyBook's parity fixture
  (`packages/estimating-tools/estimating_tools/heavybook/tests/fixtures/workbook.json`,
  held equal by `tests/test_exchange_contract_goldens.py`). Its ids and `v`
  values are those of the database it was generated on: a test that replays
  a golden pairs rows by stable keys (item number, activity path, names) and
  takes each `v` from its own live read, as BidSheet.ai's tests do.
- **Golden change sets and plans.** Each scenario is an edit an estimator
  makes in HeavyBook's book of the golden read model. Its `.changes.json` is
  what HeavyBook's reader produces (exactly what `est-estimate read` writes as
  `BOOK.changes.json`: `ops`, the `rows` each op came from, `summary`,
  `notes`), and its `.plan.json` is what BidSheet.ai's dry run returns for
  those ops, written by BidSheet.ai's contract test. A scenario for an op
  HeavyBook's reader does not send is *hand-written* (1.5: `forked-crew`; 1.6: `shift-template`, `crew-hours-override`, `equipment-follows-member`):
  its `.changes.json` is written by hand in the same shape, says so in its
  `notes`, and has no `rows`, since no book row produced it; its plan is
  BidSheet.ai's dry run as for any other. A plan
  is stored in the read model's ids: a live id is written back as its fixture
  row's, a created row's id as the token that created it, and `created` maps
  each token to the kind of row it made.

<!-- table: scenarios -->
| Scenario | The edit | Ops |
|---|---|---|
| `changed-inputs` | an item's unit price, an element quantity, an activity's production, a resource's quantity | `item.update`, `element.set_quantity`, `activity.update`, `resource.update` |
| `bid-form` | the markup percentage, an item excluded, an item's bid price override | `estimate.update`, `item.update` |
| `typed-resource` | a resource line typed into an activity's block | `resource.create` |
| `stale-paste` | a resource row copied into another activity's block, its stored tags still naming the old one | `resource.create` |
| `cut-resource` | a resource row cut and pasted under another activity | `resource.move` |
| `copied-linked-resource` | a rate-linked resource copied, unchanged | `resource.create` |
| `edited-copy-of-linked-resource` | a rate-linked resource copied and its unit cost changed | `resource.create` |
| `reburdened-copy-of-linked-resource` | a rate-linked resource copied and its burden changed, its unit cost not | `resource.create` |
| `renumbered-resource` | a resource line typed between two lines that tie on sort order | `resource.create`, `resource.update` (the line below renumbered) |
| `reordered-activity` | an activity moved above its sibling within its item | none: noted, "is not where BidSheet.ai lists it among its rows" |
| `typed-step` | a step typed into a stepped activity | `step.add` |
| `edited-step` | a step's duration | `step.update` |
| `replaced-step` | a new step typed and the old one deleted | `step.add`, `step.delete` |
| `deleted-activity` | an activity's whole block deleted | `activity.delete` |
| `deleted-member` | a crew member's row deleted | `crew.update_members` |
| `edited-library-crew` | a library crew member's count | `crew.update_members` |
| `copied-activity-with-library-crew` | an activity on a library crew copied, so the apply copies the crew in (1.2: `created` names its members) | `activity.create`, `activity.update`, `activity.set_crew` |
| `moved-and-copied-activities` | the markup, a resource quantity, a typed step, a copied resource, a deleted resource, an activity cut to another item, a crew-priced activity copied, a crew member's count | `estimate.update`, `activity.move`, `activity.create`, `activity.update`, `step.add`, `resource.create`, `resource.update`, `crew.update_members`, `activity.set_crew`, `resource.delete` |
| `forked-crew` | hand-written (HeavyBook's reader has no fork): a crew forked for one activity with one more laborer, then another activity put on the fork (1.5) | `crew.fork`, `activity.set_crew` |
| `shift-template` | hand-written (HeavyBook's reader has no shift template): the estimate's shift set to 10 hours, 5 shifts a week, under a work rule (1.6) | `estimate.update` |
| `crew-hours-override` | hand-written (HeavyBook's reader has no crew shift): a crew's hours cleared to follow the estimate, then typed back (1.6) | `crew.update` |
| `equipment-follows-member` | hand-written (HeavyBook's reader has no crew-member link): an equipment line linked to a crew member, then a second of that member, which restamps the line (1.6) | `resource.update`, `crew.update_members` |
| `formula-overwritten` | a formula cell typed over | refused: "held a formula and now holds a value" |
| `all-steps-deleted` | a stepped activity's only step deleted | refused: "all of its steps were deleted" |

**No scenario yet:** `activity.set_links`, `activity.set_spread`,
`bid_totals.set`, `element.create`, `element.delete`, `element.update`,
`section.delete`, `section.upsert`, `step.move`, `package.update`,
`package_member.add`, `package_member.move`, `package_member.remove`,
`schedule.set`, `dependency.create`, `dependency.update`,
`dependency.delete`, `calendar.set`, `markup_line.update` -- HeavyBook's
reader emits none of the first eight, nor the package ops (1.8), the schedule
ops (1.9) or `markup_line.update` (1.10): its book does not bind sections,
bid totals, an element's own fields, links, spreads, packages, the schedule
or the markup grid. It sends `step.move` for a step cut
to another activity (#495), but the golden read model has one stepped
activity, so no scenario can cut a step to another.

The schedule ops' surface in this repository is the schedule live page (the
`schedule-live` skill), which writes `schedule.set` and the three
`dependency` ops, never `calendar.set` or the anchor; the golden read model
predates 1.9 and has no schedule section to edit.

No scenario writes `item.update`'s `unbalance_amount` (1.7): HeavyBook shows
an item's unbalance read-only, so it never sends one.

Nor does one write `markup_line.update` or `estimate.update`'s
`bond_percentage` (1.10): HeavyBook prices with the markup grid and the bond
but shows both read-only, and the golden read model is in percentage mode
with no markup lines, so no scenario could name one. Their surface is
BidSheet.ai's own fieldbook view (#1938), which sends both.

- **A surface conforms by plan equivalence.** Given the golden read model
  and a scenario's edits, BidSheet.ai's dry run of the surface's change set
  yields a plan equivalent to the golden one. Write both in the read model's
  ids as above; they are equivalent when their `totals` are equal, the same
  rows are deleted with the same cascades (`deleted` compared as a set of
  `{kind, id, cascade}`), every existing row the ops touched ends with the
  same `after` value for each field, and the created rows are the same
  multiset of kinds with the same final fields. Token names, op indexes,
  grouping and order within part 3's constraints are the surface's own.
  Byte equality with HeavyBook's change set is HeavyBook's regression test
  (`tests/test_exchange_contract_goldens.py`), not the conformance bar. A
  workbook pack proves it through its build-then-read; an application
  through its own read.
- **Refusals.** A surface refuses, before anything is sent, what it cannot
  send correctly. The two refusal scenarios are HeavyBook's (a formula typed
  over, a stepped activity left with no step); a conforming surface's
  refusals are its own, but it never sends a change set that misstates the
  edit.
- **Regenerating.** Here: `UPDATE_GOLDEN=1 pytest tests/test_exchange_contract_goldens.py`,
  on purpose, after a reviewed change. In BidSheet.ai: a maintainer copies
  this directory into its contract test's fixtures and runs it with the
  plans' output directory set to this directory's `scenarios/` to write the
  plans, or without one to compare them. A golden that changes is a contract
  change (part 6).
- **Compact copy.** The `apply-estimate-workbook` skill
  (`plugins/estimating-core/skills/apply-estimate-workbook/SKILL.md`)
  carries a one-screen summary of parts 3 and 4, the way `bim-to-takeoff`
  carries the IFC contract's.

## Limits, published as numbers

<!-- table: limits -->
| Limit | Value | Where it bites |
|---|---|---|
| Ops per apply | 5,000 | refused whole above it |
| `new:` token | 1 to 64 letters, digits, `_`, `.` or `-` after `new:` | a malformed token is refused |
| `request_id` | 1 to 128 characters of `A-Z a-z 0-9 . _ : -`, unique per change set | idempotent retry |
| `request_id` retention | 24 hours | the retry window |
| Page size (this client) | 100 item ids per read | this repository's client splits a longer list and merges the pages |
| Document property | 255 characters | why the stamp is a cell |
| Cell | 32,767 characters | why the baseline is chunked |
| Number equality | 15 significant digits | what counts as a changed input |
| Checks tolerance | the pack's, stated per measure | not the contract's |
