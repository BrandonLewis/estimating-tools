#!/usr/bin/env python
"""Assemble one site IFC from built structures, alignments and survey points.

Run with the plugin runtime: ``~/.estimating/bin/est-python site_model.py <cmd>``.

  alignments  IN.yaml OUT.yaml                list form -> shared ``{name: {pob, run}}`` form
  place       WALLS.yaml --alignments A.yaml  plan corner callouts -> spec placement items
  federate    SPEC... --out SITE.ifc          merge the built specs' IFCs, add the other alignments
  points      SITE.ifc --alignments A.yaml    add control and layout points as SURVEY annotations

``--alignments`` and ``federate`` take the ``est-bim landxml-alignments`` list
file (or the shared form the ``alignments`` command writes).
"""
from __future__ import annotations

import argparse
import csv
import math
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import yaml

from bimforge.author.alignment import Alignment


def _load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def shared_form(data: dict) -> dict:
    """``est-bim landxml-alignments`` output (a list) -> ``{name: {pob, run}}``."""
    items = data["alignments"]
    if isinstance(items, list):
        items = {a["name"]: {k: a[k] for k in ("pob", "run", "desc") if k in a}
                 for a in items}
    return {**({"crs_epsg": data["epsg"]} if "epsg" in data else {}),
            "alignments": items}


def alignment_set(path) -> dict[str, Alignment]:
    return {n: Alignment(v["pob"], v["run"], name=n)
            for n, v in shared_form(_load(path))["alignments"].items()}


def northing_easting(al: Alignment, station: float, offset: float = 0.0, side: str = "Rt"):
    if offset:
        return al.station_offset(station, offset, side)[:2]
    return al.point_az(station)[:2]


def inverse(al: Alignment, northing: float, easting: float):
    """(station, offset, side) of a point, by search then projection."""
    def along(s):
        n, e, az = al.point_az(s)
        a = math.radians(az)
        return (northing - n) * math.cos(a) + (easting - e) * math.sin(a)

    steps = max(1, int((al.s_end - al.s_start) / 0.25))
    grid = [al.s_start + i * (al.s_end - al.s_start) / steps for i in range(steps + 1)]
    s = min(grid, key=lambda g: math.dist(al.point_az(g)[:2], (northing, easting)))
    for _ in range(5):
        s = min(max(s + along(s), al.s_start), al.s_end)
    n, e, az = al.point_az(s)
    a = math.radians(az)
    right = (easting - e) * math.cos(a) - (northing - n) * math.sin(a)
    return s, abs(right), "Rt" if right >= 0 else "Lt"


def station_label(station: float) -> str:
    """``1099.999`` -> ``11+00.00``: round first, so the feet never print as 100.00."""
    hundredths = round(station * 100)
    sign = "-" if hundredths < 0 else ""
    full, feet = divmod(abs(hundredths), 10000)
    return f"{sign}{full}+{feet / 100:05.2f}"


# --------------------------------------------------------------------- place --
def placement_item(wall: dict, als: dict[str, Alignment]) -> tuple[dict, float]:
    """One spec ``placement.items`` entry and the corner-to-corner span.

    ``wall``: name, alignment, corners (two ``{station, offset, side[, alignment]}``
    in the order left-of-pipe, right-of-pipe looking ahead), length_ft,
    front_ft (stem front face, local y), base_ft (top of footing, local z),
    elevation (world, for that local z), end (``begin`` = wall at the low-station
    end, ``end`` = at the high-station end), optional anchor_at
    ``{station, offset, side}`` to centre the wall somewhere other than midway.
    """
    pts, al_names = [], []
    for c in wall["corners"]:
        name = c.get("alignment", wall["alignment"])
        al_names.append(name)
        pts.append(northing_easting(als[name], c["station"], c.get("offset", 0.0),
                                    c.get("side", "Rt")))
    (n1, e1), (n2, e2) = pts
    span = math.hypot(n2 - n1, e2 - e1)
    at = wall.get("anchor_at")
    if at:
        mn, me = northing_easting(als[wall["alignment"]], at["station"],
                                  at.get("offset", 0.0), at.get("side", "Rt"))
    else:
        mn, me = (n1 + n2) / 2, (e1 + e2) / 2
    al = als[wall["alignment"]]
    station, offset, side = inverse(al, mn, me)
    az = math.radians(al.point_az(station)[2])
    ahead = (math.sin(az), math.cos(az))            # (E, N)
    right = (ahead[1], -ahead[0])
    far_end = wall.get("end", "begin") == "end"
    # local +x runs from corner to corner; at the far end the wall faces back
    u = (e1 - e2, n1 - n2) if far_end else (e2 - e1, n2 - n1)
    nominal = (-right[0], -right[1]) if far_end else right
    skew = math.degrees(math.atan2(nominal[1], nominal[0]) - math.atan2(u[1], u[0]))
    skew = (skew + 180) % 360 - 180
    if abs(skew) > 90:
        raise ValueError(
            f"{wall['name']}: the corners run against the wall (skew {skew:.1f} deg). "
            "List the corner left of the pipe first, looking ahead, and check each "
            "callout's Lt/Rt")
    item = {
        "match": wall.get("match", f"^{wall['name']} "),
        "alignment": wall["alignment"],
        "station": round(station, 3), "offset": round(offset, 3), "side": side,
        "anchor": [round(wall["length_ft"] / 2, 4), wall["front_ft"], wall["base_ft"]],
        "elevation": round(wall["elevation"], 3),
        "x": "left" if far_end else "right", "y": "back" if far_end else "ahead",
        "skew_deg": round(skew, 3),
    }
    return item, span


def cmd_place(args) -> int:
    als = alignment_set(args.alignments)
    items, bad = [], 0
    for wall in _load(args.walls)["walls"]:
        try:
            item, span = placement_item(wall, als)
        except ValueError as exc:
            raise SystemExit(str(exc))
        items.append(item)
        miss = span - wall["length_ft"]
        flag = ""
        if abs(miss) > args.tol_ft:
            bad += 1
            flag = "  <-- corners disagree with the wall length"
        print(f"# {wall['name']}: corners {span:.2f} ft apart, "
              f"length {wall['length_ft']:.2f}{flag}", file=sys.stderr)
    print(yaml.safe_dump({"placement": {"require_all": True, "items": items}},
                         sort_keys=False), end="")
    return 1 if bad and args.strict else 0


# ------------------------------------------------------------------ federate --
def cmd_federate(args) -> int:
    import ifcopenshell
    from bimforge.author.federate import federate
    from bimforge.author.project import ProjectContext

    sources, project = [], None
    for spec_path in map(Path, args.specs):
        spec = _load(spec_path)
        if not isinstance(spec.get("project"), dict):
            raise SystemExit(f"{spec_path}: no project block; federation needs "
                             "guid_ns, epsg and base in every spec")
        if not (spec.get("outputs") or {}).get("ifc"):
            raise SystemExit(f"{spec_path}: no outputs.ifc to federate")
        if project is None:
            project = spec["project"]
        for key in ("guid_ns", "epsg", "base"):
            if spec["project"].get(key) != project.get(key):
                raise SystemExit(f"{spec_path}: project.{key} differs from "
                                 f"{args.specs[0]}; federation needs one frame")
        ifc = spec_path.parent / spec["outputs"]["ifc"]
        if not ifc.is_file():
            raise SystemExit(f"{ifc} is missing - build {spec_path} first")
        sources.append((str(ifc), spec_path.name.split(".")[0]))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    print(federate(sources, str(out), ProjectContext.from_spec(project),
                   merge_facilities=True))
    if not args.alignments:
        return 0
    have = {a.Name for a in ifcopenshell.open(str(out)).by_type("IfcAlignment")}
    rest = [{"name": n, **v}
            for n, v in shared_form(_load(args.alignments))["alignments"].items()
            if n not in have]
    if not rest:
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        extra = Path(tmp) / "alignments.yaml"
        extra.write_text(yaml.safe_dump({"alignments": rest}, sort_keys=False),
                         encoding="utf-8")
        return subprocess.call([sys.executable, "-m", "bimforge.bim.cli",
                                "add-alignments", str(out), "--spec", str(extra),
                                "--path", "alignments"])


# -------------------------------------------------------------------- points --
def _rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def cmd_points(args) -> int:
    import ifcopenshell
    import ifcopenshell.api
    import ifcopenshell.guid
    import ifcopenshell.util.placement
    import numpy as np

    f = ifcopenshell.open(args.ifc)
    if f.by_type("IfcAnnotation"):
        have = [g.Name for g in f.by_type("IfcGroup")
                if g.Name in ("Project Control", "Layout Points")]
        if have:
            raise SystemExit(f"{args.ifc} already holds {have}; rerun from the federated file")
    conv = f.by_type("IfcMapConversion")
    if not conv:
        raise SystemExit(f"{args.ifc} is not georeferenced (no IfcMapConversion)")
    conv = conv[0]
    # IfcMapConversion.Scale is map units per model length unit
    scale = conv.Scale or 1.0
    base = (conv.Eastings, conv.Northings, conv.OrthogonalHeight)
    # XAxisAbscissa/XAxisOrdinate default to (1, 0); anything else turns the grid
    if abs(conv.XAxisOrdinate or 0.0) > 1e-9 or (
            conv.XAxisAbscissa is not None and conv.XAxisAbscissa <= 0):
        raise SystemExit("rotated map conversion is not supported")
    site = f.by_type("IfcSite")[0]
    # the points hang off the site's placement, which need not be the model origin
    to_site = np.linalg.inv(ifcopenshell.util.placement.get_local_placement(
        site.ObjectPlacement))
    model = next(c for c in f.by_type("IfcGeometricRepresentationContext", include_subtypes=False)
                 if c.ContextType == "Model")
    context = ifcopenshell.api.run("context.add_context", f, context_type="Model",
                                   context_identifier="Annotation",
                                   target_view="MODEL_VIEW", parent=model)
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, site.GlobalId)

    def gid(key):
        return ifcopenshell.guid.compress(uuid.uuid5(namespace, key).hex)

    origin = site.ObjectPlacement

    def point(key, name, description, kind, easting, northing, elevation, props):
        model_xyz = [(v - b) / scale for v, b in zip((easting, northing, elevation), base)]
        local = tuple(float(v) for v in (to_site @ np.array(model_xyz + [1.0]))[:3])
        placement = f.createIfcLocalPlacement(origin, f.createIfcAxis2Placement3D(
            f.createIfcCartesianPoint(local)))
        shape = f.createIfcShapeRepresentation(
            context, "Annotation", "Point", [f.createIfcCartesianPoint((0.0, 0.0, 0.0))])
        note = f.createIfcAnnotation(
            gid(key), None, name, description, kind, placement,
            f.createIfcProductDefinitionShape(None, None, [shape]), "SURVEY")
        pset = ifcopenshell.api.run("pset.add_pset", f, product=note, name="EST_SurveyPoint")
        ifcopenshell.api.run("pset.edit_pset", f, pset=pset,
                             properties={k: v for k, v in props.items() if v not in (None, "")})
        return note

    def group(name, description, members):
        made = f.createIfcGroup(gid("group:" + name), None, name, description)
        f.createIfcRelAssignsToGroup(gid("assign:" + name), None, None, None,
                                     members, None, made)

    control, layout = [], []
    for row in _rows(args.control) if args.control else []:
        n, e, z = (float(row[k]) for k in ("northing_ft", "easting_ft", "elevation_ft"))
        control.append(point(
            "control:" + row["point_id"], row["point_id"], row.get("description", ""),
            "Control point", e, n, z,
            {"PointId": row["point_id"], "Northing": n, "Easting": e, "Elevation": z}))
    if args.layout:
        if not args.alignments:
            raise SystemExit("--layout needs --alignments")
        als = alignment_set(args.alignments)
        seen: dict[str, int] = {}
        for i, row in enumerate(_rows(args.layout)):
            name, station = row["alignment"], float(row["station"])
            offset = float(row.get("offset") or 0.0)
            side = row.get("side") or "Rt"
            if name not in als:
                raise SystemExit(f"layout row {i + 2}: no alignment {name!r}")
            al = als[name]
            if not al.s_start - 0.5 <= station <= al.s_end + 0.5:
                raise SystemExit(f"layout row {i + 2}: {name} station {station} is outside "
                                 f"{al.s_start:.2f}-{al.s_end:.2f}")
            if not row.get("elevation"):
                raise SystemExit(f"layout row {i + 2}: elevation is required")
            z = float(row["elevation"])
            n, e = northing_easting(al, station, offset, side)
            label = f"{name} {station_label(station)} {offset:.2f} {side if offset else 'CL'}"
            # keyed by what the point is, not its row, so reordering the CSV keeps
            # every GlobalId; a repeated callout takes a counter
            key = f"layout:{label}:{z:.3f}"
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                key += f":{seen[key]}"
            layout.append(point(
                key, label, row.get("text", ""), "Layout point", e, n, z,
                {"Alignment": name, "Station": station, "Offset": offset,
                 "Side": side if offset else "CL", "Northing": round(n, 3),
                 "Easting": round(e, 3), "Elevation": z,
                 "ElevationSource": row.get("elevation_source"),
                 "Sheet": row.get("sheet"), "PlanText": row.get("text")}))
    if not control and not layout:
        raise SystemExit("nothing to add: give --control and/or --layout")
    if control:
        group("Project Control", "Survey control points", control)
    if layout:
        group("Layout Points", "Station/offset callouts computed onto the alignments", layout)
    f.createIfcRelContainedInSpatialStructure(
        gid("contain:survey"), None, "Survey points", None, control + layout, site)
    f.write(args.out or args.ifc)
    print(f"added {len(control)} control and {len(layout)} layout points to "
          f"{args.out or args.ifc}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("alignments")
    a.add_argument("input")
    a.add_argument("output")
    a = sub.add_parser("place")
    a.add_argument("walls")
    a.add_argument("--alignments", required=True)
    a.add_argument("--tol-ft", type=float, default=0.1)
    a.add_argument("--strict", action="store_true",
                   help="exit 1 when corner callouts disagree with a wall length")
    a = sub.add_parser("federate")
    a.add_argument("specs", nargs="+")
    a.add_argument("--out", required=True)
    a.add_argument("--alignments")
    a = sub.add_parser("points")
    a.add_argument("ifc")
    a.add_argument("--control")
    a.add_argument("--layout")
    a.add_argument("--alignments")
    a.add_argument("--out")
    args = p.parse_args(argv)
    if args.cmd == "alignments":
        Path(args.output).write_text(
            yaml.safe_dump(shared_form(_load(args.input)), sort_keys=False), encoding="utf-8")
        return 0
    return {"place": cmd_place, "federate": cmd_federate, "points": cmd_points}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
