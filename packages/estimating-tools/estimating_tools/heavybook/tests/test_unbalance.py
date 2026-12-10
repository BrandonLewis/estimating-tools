"""An item's unbalance (contract 1.7, BidSheet.ai #1699 item 2) is signed
dollars added to its bid after markup and before bond, as BidSheet.ai's
``EstimatePricing._item_bid`` does: (cost x factor before bond + unbalance) /
(1 - bond / 100). The Bid Form shows it as of export in column Y and prices
with it; the book never writes it (it sits outside the item's ``v``, so a
stale book could overwrite a newer one unseen), and an edit of it refuses the
read. A book, or a template copy, from before the column refuses an estimate
that carries one (#517)."""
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
UNBALANCE = "Y"
#: Item 12 carries 300.00 more, B3 300.00 less: they net to zero.
SHIFTS = {1: "300.00", 2: "-300.00"}


def _cents(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def unbalanced(doc: dict, shifts: dict, bond: str = "0.00") -> dict:
    """``doc`` with ``shifts`` ({item id: amount}) and ``bond``, and every bid
    figure BidSheet.ai's read would carry. The fixture's item totals are a few
    cents off its rows' costs (within the cost check's tolerance); at the
    figures used here both round to the same unit prices."""
    doc["estimate"]["bond_percentage"] = bond
    for item in doc["items"]:
        item["unbalance_amount"] = shifts.get(item["id"], "0.00")
    H.priced(doc)
    est = M.parse(doc).estimate
    gross = 1 - est.bond_percentage / 100
    factor = M.percentage_factor(est) * gross          # before bond
    lines = {}
    for item in doc["items"]:
        if item["scope"] == "excluded":
            continue
        sq = Decimal(item["schedule_quantity"])
        if item["bid_unit_price_override"] is not None:
            unit = Decimal(item["bid_unit_price_override"])
        else:
            bid = Decimal(item["total"]) * factor + Decimal(item["unbalance_amount"])
            unit = _cents(bid / gross / sq)
        item["bid_unit_price"], item["bid_total"] = str(unit), str(_cents(unit * sq))
        sid = item["schedule"]["id"]
        lines[sid] = lines.get(sid, Decimal(0)) + _cents(unit * sq)
    for bt in doc["estimate"]["bid_totals"]:
        bt["amount"] = str(sum((lines.get(s, Decimal(0)) for s in bt["schedule_ids"]),
                               Decimal(0)))
        if bt["is_primary"]:
            doc["estimate"]["totals"]["bid_total"] = bt["amount"]
    doc["estimate"]["unbalance_net"] = str(sum(
        (Decimal(i["unbalance_amount"]) for i in doc["items"] if i["scope"] != "excluded"),
        Decimal(0)))
    return doc


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("unbalance")
    book = H.build_wb(unbalanced(H.fixture_doc(), SHIFTS, bond="2.00"), tmp)
    return book, H.plan_of(book), H.evaluate(book, tmp)


def test_the_bid_form_shows_each_unbalance_beside_the_bid_total(built):
    book, plan, ev = built
    ws = book["Bid Form"]
    assert ws[f"{UNBALANCE}{BF.HEADER_ROW}"].value == "Unbalance $"
    assert not ws.column_dimensions[UNBALANCE].hidden
    shown = {iid: ev[f"Bid Form!{UNBALANCE}{plan.bid_rows[iid].row}"] for iid in (1, 2, 3, 4)}
    assert shown == {1: 300, 2: -300, 3: 0, 4: 0}


def test_each_bid_price_adds_the_unbalance_before_bond(built):
    _book, plan, ev = built
    # Item 12: (14,657.38 x 1.1138159713 + 300.00) / 0.98 / 10 = 1,696.49.
    # B3: (3,337.63 x 1.1138159713 - 300.00) / 0.98 / 20 = 174.36. A1 has no
    # unbalance (113.65 at the 2% bond); M1's 30.00 override carries neither.
    expected = {1: (1696.49, 16964.90), 2: (174.36, 3487.20), 4: (113.65, 568.25),
                3: (30.00, 120.00)}
    for iid, (unit, total) in expected.items():
        r = plan.bid_rows[iid].row
        assert ev[f"Bid Form!{BF.PRICE}{r}"] == pytest.approx(unit, abs=0.005), iid
        assert ev[f"Bid Form!{BF.TOTAL}{r}"] == pytest.approx(total, abs=0.005), iid


def test_the_bid_factor_leaves_the_unbalance_out(built):
    _book, _plan, ev = built
    assert ev[f"Bid Form!{BF.VALUE}{BF.ROWS['bid_factor']}"] == pytest.approx(
        1.1365469095, abs=1e-9)


def test_every_check_is_ok(built):
    _book, _plan, ev = built
    assert ev["Checks!E3"] == 0


def test_an_unbalance_typed_in_the_book_refuses_the_read(tmp_path):
    path = H.build_book(unbalanced(H.fixture_doc(), SHIFTS), tmp_path / "u.xlsx")
    wb = load_workbook(path)
    row = H.plan_of(wb).bid_rows[1].row
    wb["Bid Form"][f"{UNBALANCE}{row}"] = 500
    wb.save(path)
    result = hb_pack.pack().read(path)
    assert result.change_set is None and result.problems
    assert any(f"row {row} column {UNBALANCE}" in p and "read-only" in p
               for p in result.problems), result.problems


def test_a_book_left_alone_sends_nothing(tmp_path):
    path = H.build_book(unbalanced(H.fixture_doc(), SHIFTS), tmp_path / "u.xlsx")
    assert hb_pack.pack().read(path).change_set.ops == []


def test_a_refresh_brings_a_new_unbalance_in(tmp_path):
    path = H.build_book(H.fixture_doc(), tmp_path / "r.xlsx")
    report = hb_pack.pack().refresh(path, unbalanced(H.fixture_doc(), SHIFTS, bond="2.00"))
    assert not report.structural and not report.collisions
    book = load_workbook(path)
    plan = H.plan_of(book)
    assert book["Bid Form"][f"{UNBALANCE}{plan.bid_rows[1].row}"].value == pytest.approx(300)
    ev = H.evaluate(book, tmp_path)
    assert ev[f"Bid Form!{BF.PRICE}{plan.bid_rows[1].row}"] == pytest.approx(1696.49, abs=0.005)
    assert ev["Checks!E3"] == 0


def _template_before_unbalance(tmp_path) -> Path:
    """A copy of the template as it was before the Bid Form priced an
    unbalance: no column Y, and the unit price without it."""
    import estimating_tools.heavybook.template as shipped

    d = tmp_path / "old-template"
    shutil.copytree(Path(shipped.__file__).parent, d,
                    ignore=shutil.ignore_patterns("__init__.py", "__pycache__"))
    wb = load_workbook(d / "template.xlsx")
    wb["Bid Form"][f"{UNBALANCE}{BF.HEADER_ROW}"] = None
    wb["_templates"]["H32"] = ('=IF(OR(F32="excluded",P32=0,D32="",D32=0),"",IF(G32<>"",G32,'
                               'ROUND(N32*hb.bid_factor/D32,2)))')
    wb.save(d / "template.xlsx")
    doc = yaml.safe_load((d / "pack.yaml").read_text(encoding="utf-8"))
    bf = doc["sheets"]["bid_form"]
    del bf["columns"][UNBALANCE]
    del bf["export_values"]["ITEM_BID"][UNBALANCE]
    (d / "pack.yaml").write_bytes(yaml.safe_dump(doc, sort_keys=False).encode())
    return d


def test_a_template_copy_without_the_column_refuses_an_unbalance(tmp_path):
    d = _template_before_unbalance(tmp_path)
    out = tmp_path / "u.xlsx"
    with pytest.raises(BuildRefused, match="#517") as exc:
        hb_pack.pack().build(unbalanced(H.fixture_doc(), SHIFTS), out,
                             options={"exported_at": H.AT, "template": str(d)})
    assert exc.value.kind == "template" and "item 12" in str(exc.value)
    assert not out.exists()


def test_a_template_copy_without_the_column_still_builds_with_no_unbalance(tmp_path):
    d = _template_before_unbalance(tmp_path)
    out = tmp_path / "u.xlsx"
    hb_pack.pack().build(H.fixture_doc(), out, options={"exported_at": H.AT, "template": str(d)})
    assert out.exists()


def test_a_refresh_into_an_unbalance_refuses_a_book_without_the_column(tmp_path):
    d = _template_before_unbalance(tmp_path)
    path = tmp_path / "old.xlsx"
    hb_pack.pack().build(H.fixture_doc(), path, options={"exported_at": H.AT, "template": str(d)})
    before = path.read_bytes()
    report = hb_pack.pack().refresh(path, unbalanced(H.fixture_doc(), SHIFTS))
    assert not report.clean and not report.baseline_replaced
    assert any("built before it priced one" in line for line in report.structural)
    assert path.read_bytes() == before


def _quantity_edit_applied(path, then):
    """Edit item 12's quantity override on the Cost Report, apply it on the
    stand-in server, let ``then`` change the fresh read the way another user
    would at the same time, and patch. Returns the patch report."""
    from estimating_tools.heavybook.columns import CR
    from estimating_tools.heavybook.tests.test_patch import _server

    wb = H.open_book(path)
    ws = wb[H.CR_TAB]
    ws[f"{CR.QTY}{H.cr_row(ws, 'ITEM', 1)}"] = 11
    H.save_book(wb, path)
    p = hb_pack.pack()
    read = p.read(path)
    assert [o["op"] for o in read.change_set.ops] == ["item.update"], read.problems
    fresh, plan = _server(H.fixture_doc(), read.change_set)
    then(fresh)
    return p.patch(path, read.change_set, plan, fresh)


def _unbalance_item_12(fresh):
    """Another user's unbalance on item 12 (the applied row) and B3, outside
    either item's ``v``."""
    v = {i["id"]: i["v"] for i in fresh["items"]}
    unbalanced(fresh, SHIFTS, bond="2.00")
    assert {i["id"]: i["v"] for i in fresh["items"]} == v


def test_an_applied_rows_unbalance_changed_meanwhile_is_brought_in(tmp_path):
    """PR #525 review: the patch skipped the apply's own rows, so item 12's
    column Y kept 0 against a baseline of 300 and the book read stale."""
    path = H.build_book(H.fixture_doc(), tmp_path / "p.xlsx")
    report = _quantity_edit_applied(path, _unbalance_item_12)
    assert report.baseline_replaced and not report.problems, report.problems
    book = load_workbook(path)
    plan = H.plan_of(book)
    assert book["Bid Form"][f"{UNBALANCE}{plan.bid_rows[1].row}"].value == pytest.approx(300)
    assert book["Bid Form"][f"{UNBALANCE}{plan.bid_rows[2].row}"].value == pytest.approx(-300)
    again = hb_pack.pack().read(path)
    assert not again.problems and again.change_set.ops == [], again.problems


def test_a_patch_into_an_unbalance_leaves_a_book_without_the_column_stale(tmp_path):
    """PR #525 review: a patch took the pricing guard as a note and adopted a
    baseline the book's formulas misprice. It now keeps the old baseline and
    stamps the applied book stale until it is rebuilt."""
    d = _template_before_unbalance(tmp_path)
    path = tmp_path / "old.xlsx"
    hb_pack.pack().build(H.fixture_doc(), path, options={"exported_at": H.AT, "template": str(d)})
    report = _quantity_edit_applied(path, _unbalance_item_12)
    assert not report.baseline_replaced
    assert any("built before it priced one" in p for p in report.problems), report.problems
    again = hb_pack.pack().read(path)
    assert again.change_set is None and any("rebuild" in p for p in again.problems)


def _excluded_unbalance(doc):
    """X1 (id 5, excluded) carries an unbalance BidSheet.ai never prices."""
    return unbalanced(doc, {5: "250.00"})


def test_an_excluded_items_unbalance_builds_from_a_template_without_the_column(tmp_path):
    """PR #525 review: the guard counted an excluded item's unbalance, which
    is not in the price, and refused the build."""
    d = _template_before_unbalance(tmp_path)
    out = tmp_path / "x.xlsx"
    hb_pack.pack().build(_excluded_unbalance(H.fixture_doc()), out,
                         options={"exported_at": H.AT, "template": str(d)})
    assert out.exists()


def test_an_excluded_items_unbalance_refreshes_a_book_without_the_column(tmp_path):
    d = _template_before_unbalance(tmp_path)
    path = tmp_path / "old.xlsx"
    hb_pack.pack().build(H.fixture_doc(), path, options={"exported_at": H.AT, "template": str(d)})
    report = hb_pack.pack().refresh(path, _excluded_unbalance(H.fixture_doc()))
    assert not report.structural and not report.collisions, report.structural
