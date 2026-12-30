"""Build bimforge's shipped examples under two bimforge wheels and table the
takeoff quantities that differ.

    python scripts/bimforge_quantity_diff.py OLD.whl NEW.whl [--out REPORT.md] [--work DIR]

For each wheel: a fresh venv with `bimforge[bim,draw,ids]` and openpyxl (what
the plugin runtime installs), a copy of that wheel's `bimforge/author/examples`, then
`est-bim build` and `est-bim takeoff` for every `*.spec.yaml` there. The
report lists every (example, pay code, unit) row whose quantity moved, every
row that appeared or went away, and every example that failed to build under
either. A row whose example's own spec or tables differ between the two
wheels is marked †: its quantity can move for that reason alone. CI's
`bimforge quantities` job runs it on a pull request that changes
the bundled bimforge and posts the report there, so a quantity change is
seen before the bump merges. Exit 0 whatever the quantities do: the report is
for a reviewer, not a gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

#: A quantity moves when it differs by more than this (the takeoff rounds to 4 places).
TOLERANCE = 5e-4
BUILD_TIMEOUT = 1200


def rows_of(takeoff: dict) -> dict[tuple[str, str], float]:
    """``{(pay code, unit): quantity}`` of one takeoff document; rows on the
    same code and unit add up."""
    out: dict[tuple[str, str], float] = {}
    for row in takeoff.get("rows", []):
        code = str(row.get("item_number") or row.get("cost_code") or "?")
        k = (code, str(row.get("unit") or ""))
        out[k] = out.get(k, 0.0) + float(row.get("quantity") or 0.0)
    return out


def elements_of(takeoff: dict) -> dict:
    """``{"rows": {(pay code, unit): elements}, "total": distinct elements}``
    of one takeoff document: a per-bar change shows as a count that moves."""
    rows: dict[tuple[str, str], int] = {}
    ids = set()
    for row in takeoff.get("rows", []):
        code = str(row.get("item_number") or row.get("cost_code") or "?")
        k = (code, str(row.get("unit") or ""))
        els = row.get("elements") or []
        rows[k] = rows.get(k, 0) + len(els)
        ids.update(e.get("global_id") or e.get("name") or id(e) for e in els if isinstance(e, dict))
    return {"rows": rows, "total": len(ids)}


def diff(old: dict[str, dict | None], new: dict[str, dict | None],
         old_counts: dict[str, dict] | None = None, new_counts: dict[str, dict] | None = None) -> list[dict]:
    """The changes between two runs, each ``{example: rows or None}`` (None:
    the example did not build). One dict per change, sorted."""
    changes = []
    for example in sorted(set(old) | set(new)):
        a, b = old.get(example, "absent"), new.get(example, "absent")
        if a == "absent" or b == "absent":
            changes.append({"example": example, "kind": "only in new" if a == "absent" else "only in old"})
            continue
        if a is None or b is None:
            if not (a is None and b is None):
                changes.append({"example": example,
                                "kind": "fails in new" if b is None else "fails in old"})
            else:
                changes.append({"example": example, "kind": "fails in both"})
            continue
        for k in sorted(set(a) | set(b)):
            qa, qb = a.get(k), b.get(k)
            if qa is None or qb is None or abs(qa - qb) > TOLERANCE:
                change = {"example": example, "kind": "row", "code": k[0], "unit": k[1],
                          "old": qa, "new": qb}
                if old_counts is not None and new_counts is not None:
                    change["old_n"] = old_counts.get(example, {}).get("rows", {}).get(k)
                    change["new_n"] = new_counts.get(example, {}).get("rows", {}).get(k)
                changes.append(change)
    return changes


def _n(v: int | None) -> str:
    return "—" if v is None else f"{v:,}"


def _q(v: float | None) -> str:
    return "—" if v is None else f"{v:,.4f}"


def inputs_digest(examples: Path, spec: Path) -> str:
    """A digest of one example's inputs: its spec and every file under the
    examples directory that the spec names by its relative path (tables,
    paycodes), matched as a whole path, not a substring of a longer one. Run
    before any build, so outputs the specs also name do not exist yet. The shipped examples change
    between bimforge versions too (0.1.145 cut the box culvert's barrels from
    40 to 10 ft), and a quantity that moves because its input did is not a
    bimforge change."""
    text = spec.read_text(encoding="utf-8")
    h = hashlib.sha256(text.encode("utf-8"))
    for other in sorted(examples.rglob("*")):
        if not other.is_file() or other == spec:
            continue
        rel = other.relative_to(examples).as_posix()
        if re.search(r"(?<![\w./-])(?:\./)?" + re.escape(rel) + r"(?![\w.-])", text):
            h.update(rel.encode("utf-8") + b"\0" + other.read_bytes())
    return h.hexdigest()


def report(old_name: str, new_name: str, changes: list[dict], examples: int,
           inputs_changed: set[str] = frozenset(),
           totals: dict[str, tuple[int | None, int | None]] | None = None) -> str:
    lines = [f"### Takeoff quantities: {old_name} → {new_name}", ""]
    rows = [c for c in changes if c["kind"] == "row"]
    other = [c for c in changes if c["kind"] != "row"]
    if not changes:
        lines.append(f"No quantity moved in the {examples} shipped examples.")
    if rows:
        lines += ["| Example | Pay code | Unit | Old | New | Change | Elements |",
                  "|---|---|---|---:|---:|---:|---:|"]
        for c in rows:
            delta = ("—" if c["old"] is None or c["new"] is None
                     else f"{c['new'] - c['old']:+,.4f}"
                     + (f" ({(c['new'] - c['old']) / c['old']:+.1%})" if c["old"] else ""))
            mark = " †" if c["example"] in inputs_changed else ""
            lines.append(f"| `{c['example']}`{mark} | {c['code']} | {c['unit']} | {_q(c['old'])} "
                         f"| {_q(c['new'])} | {delta} | {_n(c.get('old_n'))} → {_n(c.get('new_n'))} |")
        lines.append("")
    if inputs_changed & {c["example"] for c in rows}:
        lines += ["† The example's own spec or tables differ between the two versions, so its "
                  "quantities can move for that reason alone; compare the inputs before reading "
                  "the change as bimforge's.", ""]
    for c in other:
        lines.append(f"- `{c['example']}`: {c['kind']}")
    if totals:
        lines += ["", "<details>", "<summary>Elements per example</summary>", "",
                  "| Example | Old | New |", "|---|---:|---:|"]
        for example, (a, b) in sorted(totals.items()):
            moved = a != b
            name = f"**`{example}`**" if moved else f"`{example}`"
            lines.append(f"| {name} | {_n(a)} | {_n(b)} |")
        lines += ["", "</details>"]
    return "\n".join(lines).rstrip() + "\n"


def _run(cmd: list[str], cwd: Path, timeout: int) -> bool:
    try:
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"timed out: {' '.join(cmd)}", file=sys.stderr)
        return False
    if done.returncode:
        print(f"failed ({done.returncode}): {' '.join(cmd)}\n{done.stderr[-2000:]}", file=sys.stderr)
    return done.returncode == 0


def _stamp(root: Path) -> dict[Path, int]:
    """Each IFC anywhere under ``root`` with its modification time."""
    return {p: p.stat().st_mtime_ns for p in root.rglob("*.ifc")} if root.is_dir() else {}


def built_ifc(root: Path, seen: dict[Path, int]) -> Path | None:
    """The one IFC a build wrote or rewrote since ``seen`` was stamped; None
    when it wrote none, or more than one."""
    fresh = [p for p, t in _stamp(root).items() if seen.get(p) != t]
    if len(fresh) != 1:
        print(f"expected one new IFC under {root}, found {len(fresh)}", file=sys.stderr)
        return None
    return fresh[0]


def run_wheel(wheel: Path, work: Path) -> tuple[dict[str, dict | None], dict[str, str], dict[str, dict]]:
    """Install ``wheel`` in a venv under ``work``, build and take off each
    shipped example; ``({example: rows or None}, {example: inputs digest},
    {example: elements_of})``."""
    env = work / "venv"
    venv.create(env, with_pip=True)
    bin_ = env / ("Scripts" if sys.platform == "win32" else "bin")
    py = bin_ / "python"
    # openpyxl: the QTO workbook a build writes; the plugin runtime gets it from estimating-tools.
    subprocess.run([str(py), "-m", "pip", "install", "-q", f"{wheel}[bim,draw,ids]", "openpyxl"],
                   check=True)
    examples = Path(subprocess.run(
        [str(py), "-c", "import bimforge.author, pathlib; "
                        "print(pathlib.Path(bimforge.author.__file__).parent / 'examples')"],
        check=True, capture_output=True, text=True).stdout.strip())
    here = work / "examples"
    shutil.copytree(examples, here)
    est_bim = str(bin_ / "est-bim")
    out: dict[str, dict | None] = {}
    specs = sorted(here.glob("*.spec.yaml"))
    # Digest every example's inputs before the first build writes anything.
    digests = {spec.name.removesuffix(".spec.yaml"): inputs_digest(here, spec) for spec in specs}
    counts: dict[str, dict] = {}
    for spec in specs:
        name = spec.name.removesuffix(".spec.yaml")
        seen = _stamp(here)
        ok = _run([est_bim, "build", spec.name], here, BUILD_TIMEOUT)
        # A spec names its own outputs (caltrans-b3-retaining-wall writes out/caltrans-b3.ifc,
        # concrete-barrier-842 writes CAD/barrier-842.ifc).
        ifc = built_ifc(here, seen) if ok else None
        ok = ifc is not None
        if ok:
            tmap = ifc.with_name(f"{ifc.stem}-takeoff-map.yaml")
            result = ifc.with_name(f"{ifc.stem}.takeoff.json")
            ok = tmap.exists() and _run([est_bim, "takeoff", "--ifc", str(ifc), "--map", str(tmap),
                                         "--out", str(result)], here, BUILD_TIMEOUT)
        doc = json.loads(result.read_text(encoding="utf-8")) if ok else None
        out[name] = rows_of(doc) if ok else None
        if ok:
            counts[name] = elements_of(doc)
        print(f"{wheel.name}: {name} {'ok' if ok else 'FAILED'}", file=sys.stderr)
    return out, digests, counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--work", type=Path, help="keep the venvs and builds here")
    args = ap.parse_args(argv)
    work = args.work or Path(tempfile.mkdtemp(prefix="bimforge-qdiff-"))
    old, old_inputs, old_counts = run_wheel(args.old.resolve(), work / "old")
    new, new_inputs, new_counts = run_wheel(args.new.resolve(), work / "new")
    totals = {e: (old_counts.get(e, {}).get("total"), new_counts.get(e, {}).get("total"))
              for e in set(old) | set(new)}
    inputs_changed = {e for e in set(old_inputs) & set(new_inputs) if old_inputs[e] != new_inputs[e]}
    names = [w.name.split("-")[1] for w in (args.old, args.new)]
    text = report(f"bimforge {names[0]}", f"bimforge {names[1]}", diff(old, new, old_counts, new_counts),
                  len(set(old) | set(new)), inputs_changed, totals)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
