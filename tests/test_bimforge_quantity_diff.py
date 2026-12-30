"""scripts/bimforge_quantity_diff.py: the report a bimforge bump PR carries."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "bimforge_quantity_diff", ROOT / "scripts" / "bimforge_quantity_diff.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


qd = _load()


def test_rows_on_one_code_and_unit_add_up():
    takeoff = {"rows": [{"item_number": "510053", "unit": "CY", "quantity": 1403.1431},
                        {"item_number": "510053", "unit": "CY", "quantity": 231.055},
                        {"cost_code": "BAR-STEEL-HW", "unit": "LB", "quantity": 1694.3433}]}
    rows = qd.rows_of(takeoff)
    assert rows[("510053", "CY")] == 1634.1981
    assert rows[("BAR-STEEL-HW", "LB")] == 1694.3433


def test_only_moved_rows_are_changes():
    old = {"slab": {("510086", "CY"): 61.0189, ("520102", "LB"): 18113.2615}}
    new = {"slab": {("510086", "CY"): 61.0189, ("520102", "LB"): 18200.0}}
    assert qd.diff(old, new) == [{"example": "slab", "kind": "row", "code": "520102", "unit": "LB",
                                  "old": 18113.2615, "new": 18200.0}]


def test_rounding_noise_is_not_a_change():
    assert qd.diff({"a": {("x", "CY"): 1.0}}, {"a": {("x", "CY"): 1.0004}}) == []


def test_new_and_gone_rows_examples_and_failures_are_reported():
    old = {"hw": {("510092", "CY"): 11.4}, "gone": {}, "breaks": {("x", "LF"): 1.0}, "both": None}
    new = {"hw": {("839742", "LF"): 33.33}, "added": {}, "breaks": None, "both": None}
    kinds = {(c["example"], c["kind"], c.get("code")) for c in qd.diff(old, new)}
    assert kinds == {("hw", "row", "510092"), ("hw", "row", "839742"), ("gone", "only in old", None),
                     ("added", "only in new", None), ("breaks", "fails in new", None),
                     ("both", "fails in both", None)}


def test_the_report_tables_each_moved_row_with_its_change():
    changes = qd.diff({"box": {("520107", "LB"): 5000.0}}, {"box": {("520107", "LB"): 5993.543}})
    text = qd.report("bimforge 0.1.144", "bimforge 0.1.145", changes, 1)
    assert "| `box` | 520107 | LB | 5,000.0000 | 5,993.5430 | +993.5430 (+19.9%) | — → — |" in text
    assert qd.report("a", "b", [], 7).endswith("No quantity moved in the 7 shipped examples.\n")


def test_the_built_ifc_is_whichever_the_build_wrote(tmp_path):
    out = tmp_path / "out"
    assert qd.built_ifc(out, qd._stamp(out)) is None  # no out/ yet
    out.mkdir()
    (out / "old.ifc").write_text("a")
    seen = qd._stamp(out)
    (out / "caltrans-b3.ifc").write_text("b")
    assert qd.built_ifc(out, seen) == out / "caltrans-b3.ifc"
    seen = qd._stamp(out)
    assert qd.built_ifc(out, seen) is None  # nothing new
    (out / "CAD").mkdir()
    (out / "CAD" / "barrier-842.ifc").write_text("c")
    assert qd.built_ifc(out, seen) == out / "CAD" / "barrier-842.ifc"  # in a subfolder too


def test_an_example_whose_own_inputs_changed_is_marked(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for d, length in ((old, 40), (new, 10)):
        d.mkdir()
        (d / "box.spec.yaml").write_text(f"params:\n  tables_file: ./box-tables.yaml\n  barrel_length_ft: {length}\n")
        (d / "box-tables.yaml").write_text("rows: 1\n")
        (d / "unrelated.yaml").write_text(str(length))
    assert qd.inputs_digest(old, old / "box.spec.yaml") != qd.inputs_digest(new, new / "box.spec.yaml")
    # a file the spec does not name is not an input
    (new / "box.spec.yaml").write_text((old / "box.spec.yaml").read_text())
    assert qd.inputs_digest(old, old / "box.spec.yaml") == qd.inputs_digest(new, new / "box.spec.yaml")
    # a named tables file is
    (new / "box-tables.yaml").write_text("rows: 2\n")
    assert qd.inputs_digest(old, old / "box.spec.yaml") != qd.inputs_digest(new, new / "box.spec.yaml")

    changes = qd.diff({"box": {("510090", "CY"): 85.8032}}, {"box": {("510090", "CY"): 21.4508}})
    text = qd.report("a", "b", changes, 1, {"box"})
    assert "| `box` † | 510090 |" in text and "own spec or tables differ" in text
    assert "†" not in qd.report("a", "b", changes, 1)


def test_element_counts_ride_along_per_row_and_per_example():
    def doc(n):
        return {"rows": [{"item_number": "520107", "unit": "LB", "quantity": float(n),
                          "elements": [{"global_id": f"g{i}"} for i in range(n)]},
                         {"item_number": "510090", "unit": "CY", "quantity": 1.0,
                          "elements": [{"global_id": "body"}]}]}
    old, new = doc(1), doc(570)
    oc, nc = {"box": qd.elements_of(old)}, {"box": qd.elements_of(new)}
    assert oc["box"] == {"rows": {("520107", "LB"): 1, ("510090", "CY"): 1}, "total": 2}
    changes = qd.diff({"box": qd.rows_of(old)}, {"box": qd.rows_of(new)}, oc, nc)
    text = qd.report("a", "b", changes, 1, totals={"box": (2, 571), "slab": (613, 613)})
    assert "| +569.0000 (+56900.0%) | 1 → 570 |" in text
    assert "| **`box`** | 2 | 571 |" in text and "| `slab` | 613 | 613 |" in text


def test_inputs_are_whole_relative_paths_in_any_subfolder(tmp_path):
    ex = tmp_path
    (ex / "tables").mkdir()
    (ex / "box.spec.yaml").write_text("params:\n  tables_file: ./tables/data.csv\n")
    (ex / "tables" / "data.csv").write_text("1")
    (ex / "a.csv").write_text("x")  # a substring of data.csv's name, not an input
    base = qd.inputs_digest(ex, ex / "box.spec.yaml")
    (ex / "a.csv").write_text("y")
    assert qd.inputs_digest(ex, ex / "box.spec.yaml") == base
    (ex / "tables" / "data.csv").write_text("2")  # a named input in a subfolder
    assert qd.inputs_digest(ex, ex / "box.spec.yaml") != base
