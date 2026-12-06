"""A bond grosses every bid up, as BidSheet.ai's single-rate pricing does
(``estimate_pricing._gross_up``, contract 1.4): the Bid Form's factor is
(base + markup) / cost ÷ (1 − ``bond_percentage`` / 100), and an override
carries none (#500). The Bid Form holds the bond as of export (row 11); a
book or a template copy built before that row cannot price one, so a bond
there is refused."""
from __future__ import annotations

import shutil
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
import yaml
from openpyxl import load_workbook

from estimating_tools.exchange import model as M
from estimating_tools.exchange.types import BuildRefused
from estimating_tools.heavybook import pack as hb_pack
from estimating_tools.heavybook.columns import BF
from estimating_tools.heavybook.tests import _readback as H

CENT = Decimal("0.01")
BOND_ROW = 11


def _cents(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def bonded(doc: dict, bond: str) -> dict:
    """``doc`` at ``bond`` percent, with every bid figure BidSheet.ai's read
    would carry: the factor, each item's unit price and line, the bid totals.
    The fixture's item totals are a few cents off the costs its rows give
    (within the cost check's tolerance), so a bond is chosen at which both
    round to the same unit price: 2.00 is."""
    doc["estimate"]["bond_percentage"] = bond
    H.priced(doc)
    factor = M.percentage_factor(M.parse(doc).estimate)
    lines = {}
    for item in doc["items"]:
        if item["scope"] == "excluded":
            continue
        sq = Decimal(item["schedule_quantity"])
        if item["bid_unit_price_override"] is not None:
            unit = Decimal(item["bid_unit_price_override"])
        else:
            unit = _cents(Decimal(item["total"]) * factor / sq)
        item["bid_unit_price"], item["bid_total"] = str(unit), str(_cents(unit * sq))
        lines[item["schedule"]["id"]] = lines.get(item["schedule"]["id"], Decimal(0)) + _cents(unit * sq)
    for bt in doc["estimate"]["bid_totals"]:
        bt["amount"] = str(sum((lines.get(s, Decimal(0)) for s in bt["schedule_ids"]), Decimal(0)))
        if bt["is_primary"]:
            doc["estimate"]["totals"]["bid_total"] = bt["amount"]
    return doc


def _bid_form(ev, col, row):
    return ev[f"Bid Form!{col}{row}"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("bond")
    book = H.build_wb(bonded(H.fixture_doc(), "2.00"), tmp)
    return book, H.plan_of(book), H.evaluate(book, tmp)


def test_the_bid_factor_is_grossed_up_for_bond(built):
    book, _plan, ev = built
    assert book["Bid Form"][f"{BF.INPUT}{BOND_ROW}"].value == "bond_percentage"
    assert _bid_form(ev, BF.VALUE, BOND_ROW) == 2
    # The fixture's 10% + 250.00 over 18,095.00 is 1.1138159713; / 0.98.
    assert _bid_form(ev, BF.VALUE, BF.ROWS["bid_factor"]) == pytest.approx(1.1365469095, abs=1e-9)
    # The markup is before bond, as BidSheet.ai's markup_total is.
    assert _bid_form(ev, BF.VALUE, BF.ROWS["markup_total"]) == pytest.approx(2059.50)


def test_each_bid_price_is_bidsheets(built):
    _book, plan, ev = built
    # Item 12: 14,657.38 x 1.1365469095 / 10 = 1,665.88. M1's override, 30.00,
    # carries no bond.
    expected = {1: (1665.88, 16658.80), 4: (113.65, 568.25), 2: (189.67, 3793.40),
                3: (30.00, 120.00)}
    for iid, (unit, total) in expected.items():
        r = plan.bid_rows[iid].row
        assert _bid_form(ev, BF.PRICE, r) == pytest.approx(unit, abs=0.005), iid
        assert _bid_form(ev, BF.TOTAL, r) == pytest.approx(total, abs=0.005), iid


def test_every_check_is_ok(built):
    _book, _plan, ev = built
    assert ev["Checks!E3"] == 0


def test_without_bond_the_factor_is_unchanged(tmp_path):
    ev = H.evaluate(H.build_wb(H.fixture_doc(), tmp_path), tmp_path)
    assert _bid_form(ev, BF.VALUE, BF.ROWS["bid_factor"]) == pytest.approx(1.1138159713, abs=1e-9)
    assert ev["Checks!E3"] == 0


def test_a_refresh_brings_a_new_bond_in(tmp_path):
    path = H.build_book(H.fixture_doc(), tmp_path / "r.xlsx")
    report = hb_pack.pack().refresh(path, bonded(H.fixture_doc(), "2.00"))
    assert not report.structural and not report.collisions
    book = load_workbook(path)
    assert book["Bid Form"][f"{BF.VALUE}{BOND_ROW}"].value == pytest.approx(2)
    ev = H.evaluate(book, tmp_path)
    assert _bid_form(ev, BF.VALUE, BF.ROWS["bid_factor"]) == pytest.approx(
        1.1365469095, abs=1e-9)
    assert ev["Checks!E3"] == 0


def _template_before_bond(tmp_path) -> Path:
    """A copy of the template as it was before the Bid Form priced bond: no
    bond row, and the factor without the gross-up."""
    import estimating_tools.heavybook.template as shipped

    d = tmp_path / "old-template"
    shutil.copytree(Path(shipped.__file__).parent, d,
                    ignore=shutil.ignore_patterns("__init__.py", "__pycache__"))
    wb = load_workbook(d / "template.xlsx")
    ws = wb["Bid Form"]
    for col in "ACJT":
        ws[f"{col}{BOND_ROW}"] = None
    ws[f"C{BF.ROWS['bid_factor']}"] = "=IF(C7<=0,1,(C7+C6+C8)/C7)"
    del wb.defined_names["hb.bond_percentage"]
    wb.save(d / "template.xlsx")
    doc = yaml.safe_load((d / "pack.yaml").read_text(encoding="utf-8"))
    del doc["sheets"]["bid_form"]["named_rows"]["rows"]["bond_percentage"]
    (d / "pack.yaml").write_bytes(yaml.safe_dump(doc, sort_keys=False).encode())
    return d


def test_a_template_copy_without_the_bond_row_refuses_a_bond(tmp_path):
    d = _template_before_bond(tmp_path)
    out = tmp_path / "b.xlsx"
    with pytest.raises(BuildRefused, match="#500") as exc:
        hb_pack.pack().build(bonded(H.fixture_doc(), "2.00"), out,
                             options={"exported_at": H.AT, "template": str(d)})
    assert exc.value.kind == "template" and "no bond_percentage row" in str(exc.value)
    assert not out.exists()


def test_a_refresh_into_a_bond_refuses_a_book_without_the_bond_row(tmp_path):
    d = _template_before_bond(tmp_path)
    path = tmp_path / "old.xlsx"
    hb_pack.pack().build(H.fixture_doc(), path, options={"exported_at": H.AT, "template": str(d)})
    before = path.read_bytes()
    report = hb_pack.pack().refresh(path, bonded(H.fixture_doc(), "2.00"))
    assert not report.clean and not report.baseline_replaced
    assert any("built before it priced bond" in line for line in report.structural)
    assert path.read_bytes() == before


def test_a_patch_into_a_bond_leaves_a_book_without_the_bond_row_stale(tmp_path):
    """The bond guard blocks a patch's new baseline as it blocks a refresh
    (PR #525 review): the applied book keeps its old baseline and goes stale."""
    from estimating_tools.heavybook.tests.test_unbalance import _quantity_edit_applied

    d = _template_before_bond(tmp_path)
    path = tmp_path / "old.xlsx"
    hb_pack.pack().build(H.fixture_doc(), path, options={"exported_at": H.AT, "template": str(d)})
    report = _quantity_edit_applied(path, lambda fresh: bonded(fresh, "2.00"))
    assert not report.baseline_replaced
    assert any("built before it priced bond" in p for p in report.problems), report.problems
