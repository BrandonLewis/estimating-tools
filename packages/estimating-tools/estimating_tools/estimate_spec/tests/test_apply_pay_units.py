"""#375: apply-takeoff gives fieldbook's measured lines their pay unit.

The fieldbook measured block totals each line in its Unit (CY, CF, SF, SY,
LF, LB, TON, EA, LS). apply-takeoff writes the unit, count, width, model
weight and model quantity from the CanonicalTakeoff element; a lump sum is
one; an item no takeoff measured keeps its bid schedule quantity as a count
takeoff instead of a zeroed placeholder line.
"""
from __future__ import annotations

import pytest

from estimating_tools.estimate_spec.apply import (
    LUMP_SUM_LABEL, NO_MODEL_LABEL, apply_takeoff, element_to_line, render_apply_report)
from estimating_tools.estimate_spec.build import generate
from estimating_tools.estimate_spec.format_pack import ENGINE_DIR, load_pack
from estimating_tools.estimate_spec.scaffold import PLACEHOLDER_GEOMETRY_LABEL, validate_spec
from estimating_tools.estimate_spec.tests.test_apply import ALT_DIR, sample_bridge_spec
from estimating_tools.takeoff.model import CanonicalTakeoff, TakeoffRow

FT = 0.3048
LB = 0.45359237


@pytest.fixture(scope="module")
def fieldbook():
    return load_pack(ENGINE_DIR / "packs" / "fieldbook")


def _item(spec, item_no):
    return next(it for it in spec["items"] if it["item_no"] == item_no)


def _takeoff(item_no, unit, elements, quantity) -> CanonicalTakeoff:
    return CanonicalTakeoff(organization_id=0, project_ref="demo", rows=[TakeoffRow(
        description="x", kind="quantity", quantity=quantity, unit=unit,
        item_number=item_no, schedule="Base Bid", elements=elements)])


def _apply(spec, takeoff, pack, **kwargs):
    return apply_takeoff(spec, takeoff, pack=pack, source_name="bridge",
                         today="2026-11-24", **kwargs)


# ------------------------------------------------------------ element lines

def test_a_volume_line_carries_its_unit_count_width_and_model_qty(fieldbook):
    el = {"name": "FTG-1", "section_type": "footing", "count": 2, "length_ft": 10.0,
          "width_ft": 3.0, "height_ft": 2.0, "measure": "GrossVolume",
          "value_si": 120 * FT ** 3}
    line, note = element_to_line(el, fieldbook, "CY")
    assert note is None
    assert (line["unit"], line["count"], line["width"]) == ("CY", 2, 3.0)
    assert line["footing_cy"] == pytest.approx(120 / 27, abs=1e-4)
    assert line["model_qty"] == pytest.approx(120 / 27, abs=1e-4)


def test_an_area_line_needs_no_height(fieldbook):
    el = {"name": "Deck seal", "section_type": "covering", "count": 1, "length_ft": 40.0,
          "width_ft": 12.0, "height_ft": None, "measure": "GrossArea",
          "value_si": 480 * FT ** 2}
    line, note = element_to_line(el, fieldbook, "SQFT")
    assert note is None                            # Count x L x W is all SF reads
    assert (line["unit"], line["count"], line["length"], line["width"]) == ("SQFT", 1, 40.0, 12.0)
    assert line["model_qty"] == pytest.approx(480.0)


def test_a_square_yard_line_converts_the_model_area(fieldbook):
    el = {"name": "Cold plane", "section_type": "covering", "count": 1, "length_ft": 90.0,
          "width_ft": 12.0, "measure": "GrossArea", "value_si": 1080 * FT ** 2}
    line, _ = element_to_line(el, fieldbook, "SY")
    assert line["model_qty"] == pytest.approx(120.0)


def test_a_weight_line_carries_the_model_weight(fieldbook):
    el = {"name": "Bars", "section_type": "other", "count": 1, "measure": "GrossWeight",
          "value_si": 2000 * LB}
    line, note = element_to_line(el, fieldbook, "TON")
    assert note is None
    assert line["weight_lb"] == pytest.approx(2000.0)
    assert line["model_qty"] == pytest.approx(1.0)


# bimforge 0.1.136 (M.17) moved quantities into each class's standard Qto set:
# a rebar's weight is now `Weight` and a wall's area `GrossFootPrintArea`
# (IFC4 spells it `GrossFootprintArea`), where 0.1.135 gave GrossWeight and
# GrossArea (bimforge/bim/contract/qto_moves.json).

@pytest.mark.parametrize("unit, qty", [("LB", 2000.0), ("TON", 1.0)])
def test_a_rebar_weight_under_its_standard_name_carries_the_model_weight(fieldbook, unit, qty):
    el = {"name": "HW1 headwall reinforcing a #5", "section_type": "other", "count": 1,
          "measure": "Weight", "value_si": 2000 * LB}
    line, note = element_to_line(el, fieldbook, unit)
    assert note is None
    assert line["weight_lb"] == pytest.approx(2000.0)
    assert line["model_qty"] == pytest.approx(qty)


@pytest.mark.parametrize("measure", ["GrossFootPrintArea", "GrossFootprintArea"])
@pytest.mark.parametrize("unit, qty", [("SF", 1080.0), ("SY", 120.0)])
def test_a_wall_footprint_area_converts_to_its_pay_unit(fieldbook, measure, unit, qty):
    el = {"name": "Stem", "section_type": "wall", "count": 1, "length_ft": 90.0,
          "width_ft": 12.0, "measure": measure, "value_si": 1080 * FT ** 2}
    line, _ = element_to_line(el, fieldbook, unit)
    assert line["model_qty"] == pytest.approx(qty)


@pytest.mark.parametrize("unit, qty", [("SF", 270.0), ("SY", 30.0)])
def test_a_coating_face_area_converts_to_its_pay_unit(fieldbook, unit, qty):
    # bimforge 0.1.144 pays a coating or a sealer by OuterSurfaceArea
    el = {"name": "Pile coating", "section_type": "other", "count": 1, "length_ft": 22.25,
          "width_ft": 1.77, "measure": "OuterSurfaceArea", "value_si": 270 * FT ** 2}
    line, _ = element_to_line(el, fieldbook, unit)
    assert line["model_qty"] == pytest.approx(qty)


def test_a_linear_line_without_a_length_says_what_is_missing(fieldbook):
    el = {"name": "Rail", "section_type": "other", "count": 1, "length_ft": None,
          "measure": "Length", "value_si": None}
    line, note = element_to_line(el, fieldbook, "LF")
    assert note == "Rail: missing length — zero LF line (measure by hand)"
    assert "model_qty" not in line


def test_a_unit_outside_the_dropdown_is_left_blank(fieldbook):
    el = {"name": "X", "section_type": "footing", "count": 1, "length_ft": 1.0,
          "width_ft": 1.0, "height_ft": 27.0}
    line, _ = element_to_line(el, fieldbook, "CWT")
    assert "unit" not in line                      # blank: the item's pay unit


def test_packs_without_pay_units_write_the_old_line_shape():
    alt = load_pack(ALT_DIR)
    el = {"name": "FTG", "section_type": "footing", "count": 1, "length_ft": 3.0,
          "width_ft": 3.0, "height_ft": 3.0, "measure": "GrossVolume", "value_si": 1.0}
    line, _ = element_to_line(el, alt, "CY")
    assert not {"unit", "count", "width", "model_qty"} & set(line)


# --------------------------------------------------------- apply, end to end

def test_apply_writes_the_pay_unit_fields_and_the_spec_validates(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    _item(spec, "2217-39")["uom"] = "SF"
    _item(spec, "2217-39")["qty"] = 480.0
    _item(spec, "2217-39")["scaffold_meta"]["official_qty"] = 480.0
    el = {"name": "Seal", "global_id": "g1", "section_type": "covering", "count": 1,
          "length_ft": 40.0, "width_ft": 12.0, "measure": "GrossArea",
          "value_si": 480 * FT ** 2}
    result = _apply(spec, _takeoff("2217-39", "SF", [el], 480.0), fieldbook, force=True)
    (line,) = _item(result.spec, "2217-39")["takeoff"]["lines"]
    assert (line["unit"], line["count"], line["width"]) == ("SF", 1, 12.0)
    assert line["model_qty"] == pytest.approx(480.0)
    validate_spec(result.spec, pack=fieldbook)


def test_a_lump_sum_line_item_is_one_with_its_elements_on_one_line(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    item = _item(spec, "2217-39")
    item["uom"], item["qty"] = "LS", 1.0
    item["scaffold_meta"]["official_qty"] = 1.0
    els = [{"name": n, "global_id": g, "section_type": "other", "count": 1,
            "measure": "Count", "value_si": 1.0} for n, g in (("Signal A", "a"), ("Signal B", "b"))]
    result = _apply(spec, _takeoff("2217-39", "LS", els, 2.0), fieldbook, force=True)
    item = _item(result.spec, "2217-39")
    assert item["qty"] == 1.0                      # not 2: a lump sum is one
    assert item["takeoff"]["lines"] == [
        {"label": f"{LUMP_SUM_LABEL} (2 modelled: Signal A, Signal B)", "unit": "LS", "count": 1}]
    validate_spec(result.spec, pack=fieldbook)


def test_a_lump_sum_recipe_item_is_one_and_names_its_elements_in_a_note(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    els = [{"name": "Trailer", "global_id": "t", "section_type": "other", "count": 2}]
    result = _apply(spec, _takeoff("2217-1", "LS", els, 2.0), fieldbook, force=True)
    item = _item(result.spec, "2217-1")
    assert item["qty"] == 1.0 and "takeoff" not in item
    assert "apply-takeoff: Lump sum (1 modelled: Trailer)" in item["notes"]


def test_a_lump_sum_measured_by_two_takeoffs_is_still_one(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    item = _item(spec, "2217-39")
    item["uom"] = "LS"
    first = apply_takeoff(spec, _takeoff("2217-39", "LS", [
        {"name": "A", "global_id": "a", "section_type": "other", "count": 1}], 1.0),
        pack=fieldbook, source_name="east", force=True)
    second = apply_takeoff(first.spec, _takeoff("2217-39", "LS", [
        {"name": "B", "global_id": "b", "section_type": "other", "count": 1}], 1.0),
        pack=fieldbook, source_name="west", force=True)
    assert _item(second.spec, "2217-39")["qty"] == 1.0
    assert any("a lump sum measured by 2 takeoffs" in w for w in second.warnings)


def test_an_item_no_takeoff_measured_keeps_its_bid_quantity_as_a_count(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    result = _apply(spec, _takeoff("2217-39", "CY", [], 100.0), fieldbook)
    footing = _item(result.spec, "2217-38")
    assert footing["takeoff"] == {"kind": "count", "units": [
        {"label": NO_MODEL_LABEL, "count": 30.0, "ref": "bid schedule"}]}
    assert {i["item_no"] for i in result.bid_quantity_items} == {"2217-38", "2217-40"}
    assert "Bid schedule quantity kept as the takeoff" in render_apply_report(result)
    validate_spec(result.spec, pack=fieldbook)
    # idempotent, and not mistaken for a hand edit
    again = _apply(result.spec, _takeoff("2217-39", "CY", [], 100.0), fieldbook)
    assert again.bid_quantity_items == [] and again.spec == result.spec


def test_a_takeoff_applied_later_replaces_the_bid_quantity_line(fieldbook):
    spec = _apply(sample_bridge_spec(fieldbook), _takeoff("2217-39", "CY", [], 100.0),
                  fieldbook).spec
    el = {"name": "FTG", "global_id": "f", "section_type": "footing", "count": 1,
          "length_ft": 10.0, "width_ft": 3.0, "height_ft": 27.0}
    later = apply_takeoff(spec, _takeoff("2217-38", "CY", [el], 30.0), pack=fieldbook,
                          source_name="footings", today="2026-11-24")
    footing = _item(later.spec, "2217-38")
    assert later.skipped == [] and later.refused == []
    assert footing["takeoff"]["kind"] == "measured"
    assert [ln["label"] for ln in footing["takeoff"]["lines"]] == ["FTG"]


def test_a_hand_edited_placeholder_item_is_left_alone(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    _item(spec, "2217-38")["qty"] = 31.0           # edited since scaffold
    result = _apply(spec, _takeoff("2217-39", "CY", [], 100.0), fieldbook)
    lines = _item(result.spec, "2217-38")["takeoff"]["lines"]
    assert [ln["label"] for ln in lines] == [PLACEHOLDER_GEOMETRY_LABEL]
    assert "2217-38" not in {i["item_no"] for i in result.bid_quantity_items}


def test_the_workbook_prices_a_lump_sum_line(fieldbook):
    spec = sample_bridge_spec(fieldbook)
    item = _item(spec, "2217-39")
    item["uom"] = "LS"
    result = _apply(spec, _takeoff("2217-39", "LS", [
        {"name": "A", "global_id": "a", "section_type": "other", "count": 1}], 1.0),
        fieldbook, force=True)
    wb = generate(result.spec, pack=fieldbook)
    formulas = [c.value for ws in wb.worksheets for row in ws.iter_rows()
                for c in row if isinstance(c.value, str) and '="LS",MIN(' in c.value]
    assert formulas, "the measured Qty formula has no LS branch"
