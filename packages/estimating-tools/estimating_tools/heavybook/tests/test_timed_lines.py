"""A non-labor line with a ``time_value`` prices over time, as BidSheet.ai's
``Component.rate_time`` does (BidSheet.ai #1701, #498): days when the line's
unit is a day unit, hours otherwise, converted through the activity's hours
per shift, a blank ``time_unit`` reading as the activity's production unit.
A subcontractor line, and a line with no ``time_value``, is quantity x unit
cost. The figures are BidSheet.ai's rule worked by hand."""
from __future__ import annotations

import pytest

from estimating_tools.heavybook.columns import CK, CR
from estimating_tools.heavybook.tests import _readback as H

#: (id, activity, type, quantity, unit, unit_cost, time_value, time_unit, cost)
#: Activity 1 runs 8-hour shifts, activity 3 10-hour shifts and activity 8 is
#: priced in HOURS (all set below); every other activity is 8 hours in DAYS.
LINES = (
    # BidSheet.ai #1779's own case: one excavator at 145/hour for two
    # eight-hour days.
    (21, 1, "equipment", "1", "HR", "145.00", "2", "DAYS", "2320.00"),
    # A day rate timed in days, its unit blank so it reads as the activity's.
    (22, 1, "equipment", "2", "DAY", "500.00", "3", "", "3000.00"),
    # A day rate timed in hours: 4 hours of a 10-hour shift, the unit matched
    # case-blind and trimmed.
    (23, 3, "material", "1", " daily ", "200.00", "4", "HOURS", "80.00"),
    # An hourly rate timed in days, through the 10-hour shift.
    (24, 3, "other", "2", "EA", "7.50", "1.5", "DAYS", "225.00"),
    # A blank time unit on an HOURS activity: hours as they are.
    (25, 8, "material", "3", "HR", "20.00", "6", "", "360.00"),
    # A time_value of 0 prices the line at 0.
    (26, 3, "equipment", "4", "HR", "90.00", "0", "DAYS", "0.00"),
    # A subcontractor's price is never over time.
    (27, 3, "subcontractor", "1", "LS", "500.00", "5", "DAYS", "500.00"),
)


def _timed_doc():
    doc = H.fixture_doc()
    template = next(r for r in doc["resources"] if r["id"] == 4)
    for a in doc["activities"]:
        if a["id"] == 1:
            # The fixture's activity 1 follows its crew's 10-hour shift
            # (contract 1.6); #1779's case is two eight-hour days.
            a.update(hours_per_shift="8.00", hours_per_shift_override="8.00",
                     hours_per_shift_source="activity")
        if a["id"] == 3:
            a.update(hours_per_shift="10.00", hours_per_shift_override="10.00",
                     hours_per_shift_source="activity")
        if a["id"] == 8:
            a["production_unit"] = "HOURS"
    for n, (rid, act, kind, qty, unit, ucost, tv, tu, cost) in enumerate(LINES):
        doc["resources"].append({**template, "id": rid, "activity_id": act,
                                 "component_type": kind, "name": f"timed {rid}",
                                 "quantity": qty, "unit": unit, "unit_cost": ucost,
                                 "time_value": tv, "time_unit": tu, "cost": cost,
                                 "sort_order": 100 + n, "v": f"t{rid}"})
    return doc


@pytest.fixture(scope="module")
def timed(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("timed")
    book = H.build_wb(_timed_doc(), tmp)
    return H.plan_of(book), H.evaluate(book, tmp)


@pytest.mark.parametrize("line", LINES, ids=[f"{ln[2]}-{ln[0]}" for ln in LINES])
def test_a_timed_line_costs_what_bidsheet_prices_it_at(timed, line):
    plan, ev = timed
    rid, cost = line[0], float(line[-1])
    r = plan.resource_rows[rid].row
    assert ev[f"Cost Report!{CR.H2}{r}"] == pytest.approx(cost, abs=0.005)
    assert ev[f"Cost Report!{CR.TOTAL}{r}"] == pytest.approx(cost, abs=0.005)


def test_every_timed_line_checks_ok_against_the_server(timed):
    """Check 11 (``RESOURCE_COST``) sets the line's cost beside BidSheet.ai's."""
    _plan, ev = timed
    ids = {str(ln[0]) for ln in LINES}
    seen = {}
    n = H.FIRST_ROW
    while ev.get(f"Checks!{CK.KIND}{n}"):
        # J holds the check's name and K the row's id (hb.fill.checks.resource).
        if ev[f"Checks!J{n}"] == "RESOURCE_COST" and str(ev[f"Checks!K{n}"]) in ids:
            seen[str(ev[f"Checks!K{n}"])] = ev[f"Checks!{CK.STATUS}{n}"]
        n += 1
    assert seen == dict.fromkeys(ids, "OK")
