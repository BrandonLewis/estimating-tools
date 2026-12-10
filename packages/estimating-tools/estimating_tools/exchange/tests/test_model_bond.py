"""``percentage_factor`` grosses up for bond as BidSheet.ai's single-rate
pricing does (``estimate_pricing``: ``_gross_up(before_bond, bond)``, the
no-cost factor of 1 included), and a bond is no longer a markup the
percentage surfaces refuse (#500)."""
from __future__ import annotations

from decimal import Decimal

import pytest

from estimating_tools.exchange import model as M
from estimating_tools.heavybook.tests import _readback as H


def _est(**over):
    doc = H.fixture_doc()
    doc["estimate"].update(over)
    return M.parse(doc).estimate


def test_without_bond_the_factor_is_the_percentage_and_amount():
    # (18,095.00 + 1,809.50 + 250.00) / 18,095.00
    assert M.percentage_factor(_est()) == Decimal("1.1138159713")


def test_a_bond_divides_the_factor():
    assert M.percentage_factor(_est(bond_percentage="2.00")) == Decimal("1.1365469095")


def test_with_no_cost_the_bond_still_grosses_up():
    doc = H.fixture_doc()
    doc["estimate"]["bond_percentage"] = "20.00"
    doc["estimate"]["totals"]["total_estimated_cost"] = "0.00"
    assert M.percentage_factor(M.parse(doc).estimate) == Decimal("1.25")


def test_a_priced_bond_is_not_refused():
    doc = H.fixture_doc()
    doc["estimate"]["bond_percentage"] = "2.00"
    H.priced(doc)
    assert M.markup_unpriceable(M.parse(doc).estimate) is None


def test_a_read_before_1_4_whose_factor_only_a_bond_explains_is_refused():
    doc = H.fixture_doc()
    for key in ("markup_mode", "markup_lines", "bond_percentage"):
        doc["estimate"].pop(key, None)
    doc["estimate"]["bid_factor"] = doc["estimate"]["live_bid_factor"] = "1.1365469095"
    why = M.markup_unpriceable(M.parse(doc).estimate)
    assert why is not None and "contract before 1.4" in why


@pytest.mark.parametrize("bond", ["100", "100.00", "150", "-1", "25", "25.00"])
def test_a_bond_outside_the_contracts_range_is_a_payload_error(bond):
    """0 up to but not including 25; at 100 the gross-up would divide by zero,
    above it every bid would turn negative."""
    doc = H.fixture_doc()
    doc["estimate"]["bond_percentage"] = bond
    with pytest.raises(M.PayloadError, match=r"estimate\.bond_percentage: expected 0 up to"):
        M.parse(doc)


@pytest.mark.parametrize("bond", ["0", "0.00", "24.99"])
def test_a_bond_inside_the_range_parses(bond):
    doc = H.fixture_doc()
    doc["estimate"]["bond_percentage"] = bond
    assert M.parse(doc).estimate.bond_percentage == Decimal(bond)


def test_a_1_7_read_carries_each_items_unbalance_and_the_net():
    doc = H.fixture_doc()
    doc["items"][0]["unbalance_amount"] = "-12.50"
    doc["estimate"]["unbalance_net"] = "-12.50"
    wb = M.parse(doc)
    assert wb.items[0].unbalance_amount == Decimal("-12.50")
    assert wb.estimate.unbalance_net == Decimal("-12.50")


def test_a_read_before_1_7_has_no_unbalance():
    doc = H.fixture_doc()
    del doc["estimate"]["unbalance_net"]
    for item in doc["items"]:
        del item["unbalance_amount"]
    wb = M.parse(doc)
    assert wb.estimate.unbalance_net == 0 and all(i.unbalance_amount == 0 for i in wb.items)
