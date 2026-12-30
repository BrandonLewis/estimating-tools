"""The assemble-site-model helper, end to end on a synthetic culvert."""
import csv
import math
import sys
from pathlib import Path

import pytest
import yaml

pytest.importorskip("bimforge")
pytest.importorskip("ifcopenshell")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/calc-bim/skills/assemble-site-model/scripts"))

import site_model  # noqa: E402

BASE = [6000000.0, 2000000.0, 100.0]
# a tangent bearing due north: station = 1000 + northing, Rt = east
LIST = {"epsg": 2226, "alignments": [{
    "name": "CULVERT 1",
    "pob": {"station": 1000.0, "northing": BASE[1], "easting": BASE[0]},
    "run": [{"kind": "tangent", "bearing": "N 0-00-00 E", "length": 100.0}]}]}


def wall(**over):
    return {"name": "HW-1", "alignment": "CULVERT 1", "length_ft": 12.0,
            "front_ft": 1.0, "base_ft": 1.0, "elevation": 99.5, "end": "begin",
            "corners": [{"station": 1020.0, "offset": 6.0, "side": "Lt"},
                        {"station": 1020.0, "offset": 6.0, "side": "Rt"}], **over}


@pytest.fixture
def alignments(tmp_path):
    path = tmp_path / "alignments.yaml"
    path.write_text(yaml.safe_dump(LIST))
    return path


def test_shared_form_keys_alignments_by_name():
    shared = site_model.shared_form(LIST)
    assert shared["crs_epsg"] == 2226
    assert set(shared["alignments"]["CULVERT 1"]) == {"pob", "run"}


@pytest.mark.parametrize("end,x,y", [("begin", "right", "ahead"), ("end", "left", "back")])
def test_placement_item_square_wall(alignments, end, x, y):
    item, span = site_model.placement_item(wall(end=end), site_model.alignment_set(alignments))
    assert span == pytest.approx(12.0)
    assert item["station"] == pytest.approx(1020.0)
    assert item["offset"] == pytest.approx(0.0, abs=1e-3)
    assert (item["x"], item["y"]) == (x, y)
    assert item["skew_deg"] == pytest.approx(0.0, abs=1e-3)
    assert item["anchor"] == [6.0, 1.0, 1.0]


def test_inverse_round_trips_an_offset_point(alignments):
    al = site_model.alignment_set(alignments)["CULVERT 1"]
    n, e = site_model.northing_easting(al, 1042.15, 6.87, "Lt")
    station, offset, side = site_model.inverse(al, n, e)
    assert (station, offset, side) == (pytest.approx(1042.15), pytest.approx(6.87), "Lt")


def skewed_corners(al, station, half, skew_deg):
    """Callouts for a wall centred on the line, turned `skew_deg` clockwise from
    square: left corner first, looking ahead."""
    n0, e0, az = al.point_az(station)
    t = math.radians(az + 90.0 + skew_deg)          # azimuth of left-to-right
    out = []
    for sign in (-1, 1):
        s, off, side = site_model.inverse(al, n0 + sign * half * math.cos(t),
                                          e0 + sign * half * math.sin(t))
        out.append({"station": s, "offset": off, "side": side})
    return out


CURVED = {"C": site_model.Alignment(
    {"station": 1000.0, "northing": BASE[1], "easting": BASE[0]},
    [{"kind": "tangent", "bearing": "N 30-00-00 E", "length": 50.0},
     {"kind": "curve", "delta": "20-0-0", "radius": 200.0, "turn": "R", "length": 69.81317},
     {"kind": "tangent", "bearing": "N 50-00-00 E", "length": 50.0}], name="C")}


@pytest.mark.parametrize("station", [1020.0, 1085.0])     # on the tangent, on the curve
@pytest.mark.parametrize("skew", [10.0, -10.0, 35.0])
@pytest.mark.parametrize("end", ["begin", "end"])
def test_placement_item_skewed_wall(station, skew, end):
    corners = skewed_corners(CURVED["C"], station, 6.0, skew)
    item, span = site_model.placement_item(
        wall(alignment="C", end=end, corners=corners), CURVED)
    assert span == pytest.approx(12.0, abs=1e-3)
    assert item["station"] == pytest.approx(station, abs=1e-3)
    assert item["offset"] == pytest.approx(0.0, abs=1e-3)
    assert item["skew_deg"] == pytest.approx(skew, abs=1e-2)    # clockwise positive


def test_inverse_round_trips_on_a_curve():
    n, e = site_model.northing_easting(CURVED["C"], 1090.0, 8.5, "Rt")
    station, offset, side = site_model.inverse(CURVED["C"], n, e)
    assert (station, offset, side) == (pytest.approx(1090.0, abs=1e-3),
                                       pytest.approx(8.5, abs=1e-3), "Rt")


def test_reversed_corners_stop_the_run(alignments, tmp_path):
    backwards = wall(corners=wall()["corners"][::-1])
    with pytest.raises(ValueError, match="corners run against the wall"):
        site_model.placement_item(backwards, site_model.alignment_set(alignments))
    walls = tmp_path / "walls.yaml"
    walls.write_text(yaml.safe_dump({"walls": [backwards]}))
    with pytest.raises(SystemExit, match="HW-1"):
        site_model.main(["place", str(walls), "--alignments", str(alignments)])


@pytest.mark.parametrize("station,label", [
    (1020.0, "10+20.00"), (1099.999, "11+00.00"), (5.5, "0+05.50"), (1099.994, "10+99.99")])
def test_station_label_rounds_before_splitting(station, label):
    assert site_model.station_label(station) == label


@pytest.mark.parametrize("drop", ["project", "outputs"])
def test_federate_names_the_missing_block(tmp_path, drop):
    spec = {"project": {"guid_ns": "x", "epsg": 2226, "base": BASE},
            "outputs": {"ifc": "out/hw.ifc"}}
    del spec[drop]
    path = tmp_path / "hw.spec.yaml"
    path.write_text(yaml.safe_dump(spec))
    with pytest.raises(SystemExit, match=drop):
        site_model.main(["federate", str(path), "--out", str(tmp_path / "site.ifc")])


def test_federate_then_points(tmp_path, alignments):
    import ifcopenshell
    from bimforge.bim.cli import main as est_bim

    item, _ = site_model.placement_item(wall(), site_model.alignment_set(alignments))
    shared = tmp_path / "shared.yaml"
    assert site_model.main(["alignments", str(alignments), str(shared)]) == 0
    extra = yaml.safe_load(alignments.read_text())
    extra["alignments"].append({**extra["alignments"][0], "name": "CULVERT 2"})
    alignments.write_text(yaml.safe_dump(extra))
    import bimforge.author
    examples = Path(bimforge.author.__file__).parent / "examples"
    spec = {
        "family": "pipe-headwall",
        "params": {
            "tables_file": str(examples / "caltrans-pipe-headwall-tables.example.yaml"),
            "headwalls": [{
                "name": "HW-1", "form": "straight", "loading_case": 1,
                "design_h_ft": 3.8, "length_ft": 12.0,
                "openings": [{"shape": "circular", "dia_ft": 2.0, "center_ft": 6.0}]}]},
        "paycodes": str(examples / "caltrans-pipe-headwall.paycodes.yaml"),
        "outputs": {"dxf": "out/hw.dxf", "ifc": "out/hw.ifc"},
        "project": {"name": "Test", "guid_ns": "11111111-2222-3333-4444-555555555555",
                    "epsg": 2226, "base": BASE, "alignments": "shared.yaml",
                    "facility": {"kind": "road", "name": "Road"}},
        "placement": {"require_all": True, "items": [item]},
    }
    spec_path = tmp_path / "hw.spec.yaml"
    spec_path.write_text(yaml.safe_dump(spec, sort_keys=False))
    assert not est_bim(["build", str(spec_path)])

    out = tmp_path / "site.ifc"
    assert site_model.main(["federate", str(spec_path), "--out", str(out),
                            "--alignments", str(alignments)]) == 0
    control = tmp_path / "control.csv"
    control.write_text("point_id,description,northing_ft,easting_ft,elevation_ft\n"
                       "CP1,mon,2000050,6000010,101\n")
    layout = tmp_path / "layout.csv"
    with layout.open("w", newline="") as fh:
        rows = csv.writer(fh)
        rows.writerow(["alignment", "station", "offset", "side", "elevation"])
        rows.writerow(["CULVERT 1", 1020, 6, "Rt", 99.5])
    args = ["points", str(out), "--control", str(control), "--layout", str(layout),
            "--alignments", str(alignments)]
    federated = out.read_bytes()
    assert site_model.main(args) == 0

    model = ifcopenshell.open(str(out))
    assert {a.Name for a in model.by_type("IfcAlignment")} == {"CULVERT 1", "CULVERT 2"}
    scale = model.by_type("IfcMapConversion")[0].Scale
    notes = {a.ObjectType: a for a in model.by_type("IfcAnnotation")}
    got = [v * scale + b for v, b in zip(
        notes["Layout point"].ObjectPlacement.RelativePlacement.Location.Coordinates, BASE)]
    assert got == pytest.approx([6000006.0, 2000020.0, 99.5], abs=1e-3)
    with pytest.raises(SystemExit):     # a second run must not duplicate the points
        site_model.main(args)

    # GlobalIds follow the callout, not its row: a reordered CSV keeps them
    with layout.open("w", newline="") as fh:
        rows = csv.writer(fh)
        rows.writerow(["alignment", "station", "offset", "side", "elevation"])
        rows.writerow(["CULVERT 1", 1030, 0, "", 99.4])
        rows.writerow(["CULVERT 1", 1020, 6, "Rt", 99.5])
        rows.writerow(["CULVERT 1", 1020, 6, "Rt", 99.5])      # a repeated callout
    again = tmp_path / "again.ifc"
    again.write_bytes(federated)
    assert site_model.main(["points", str(again), "--layout", str(layout),
                            "--alignments", str(alignments)]) == 0
    redone = [a for a in ifcopenshell.open(str(again)).by_type("IfcAnnotation")
              if a.ObjectType == "Layout point"]
    assert len({a.GlobalId for a in redone}) == 3
    assert notes["Layout point"].GlobalId in {a.GlobalId for a in redone}

    # a site placed off the model origin still lands the point on its grid value
    moved = tmp_path / "moved.ifc"
    shifted = ifcopenshell.file.from_string(federated.decode("utf-8"))
    site = shifted.by_type("IfcSite")[0]
    site.ObjectPlacement = shifted.createIfcLocalPlacement(None, shifted.createIfcAxis2Placement3D(
        shifted.createIfcCartesianPoint((10.0, -5.0, 2.0)), None,
        shifted.createIfcDirection((0.0, 1.0, 0.0))))
    shifted.write(str(moved))
    assert site_model.main(["points", str(moved), "--control", str(control)]) == 0
    import ifcopenshell.util.placement as placement
    cp = next(a for a in ifcopenshell.open(str(moved)).by_type("IfcAnnotation"))
    world = placement.get_local_placement(cp.ObjectPlacement)[:3, 3]
    assert [v * scale + b for v, b in zip(world, BASE)] == pytest.approx(
        [6000010.0, 2000050.0, 101.0], abs=1e-3)

    # a grid turned half round is still a rotation
    turned = ifcopenshell.file.from_string(federated.decode("utf-8"))
    conv = turned.by_type("IfcMapConversion")[0]
    conv.XAxisAbscissa, conv.XAxisOrdinate = -1.0, 0.0
    turned.write(str(tmp_path / "turned.ifc"))
    with pytest.raises(SystemExit, match="rotated"):
        site_model.main(["points", str(tmp_path / "turned.ifc"), "--control", str(control)])
