"""Raise the bundled bimforge to PyPI's newest release, as RELEASING.md's
bimforge bullet does by hand.

    python scripts/bimforge_bump.py [--to VERSION] [--body PATH]

Run by `.github/workflows/bimforge-bump.yml`. When PyPI's bimforge is newer
than the floor in `packages/estimating-tools/pyproject.toml` it:

- raises both floors (`bimforge>=` and `bimforge[all]>=`);
- opens the next version (pyproject and both plugin.json files) only when the
  current one is already tagged `vX.Y.Z`, the way the first PR after a release
  does, and adds `## X.Y.Z — unreleased` to the changelog; otherwise it adds
  to the unreleased section already there;
- writes a changelog bullet and, with `--body`, a pull request body quoting
  BIMForge's changelog sections for every version the bump takes in, read at
  the new version's tag (BIMForge's main can carry unreleased notes under the
  last released heading).

It edits the three version files and the changelog only. The workflow then
bundles the wheels (`build_plugin_wheel.py --pypi bimforge`), rebuilds
estimating_tools and re-runs `openworker/port_skills.py`. Prints the new
floor, or nothing (exit 0) when the floor is current.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "packages" / "estimating-tools" / "pyproject.toml"
PLUGIN_JSONS = (ROOT / "plugins" / "estimating-core" / ".claude-plugin" / "plugin.json",
                ROOT / "plugins" / "calc-bim" / ".claude-plugin" / "plugin.json")
CHANGELOG = ROOT / "CHANGELOG.md"
BIMFORGE_CHANGELOG = "https://raw.githubusercontent.com/BrandonLewis/BIMForge/v{version}/CHANGELOG.md"

_FLOOR = re.compile(r'"bimforge(\[all\])?>=(\d+\.\d+\.\d+)"')
_VERSION = re.compile(r'^version = "(\d+\.\d+\.\d+)"$', re.M)
_SECTION = re.compile(r"^## (\d+\.\d+\.\d+)\b.*$", re.M)
_RELEASE = re.compile(r"^\d+\.\d+\.\d+$")


class BumpError(ValueError):
    """The files are not in the shape this script edits."""


def key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def release(version: str) -> str:
    """``version`` when it is a plain X.Y.Z release; the floors take nothing
    else (a pre-release such as 0.1.146rc1, or a short 0.2, would not match
    the floor pattern and leave the pyproject unreadable)."""
    if not _RELEASE.match(version or ""):
        raise BumpError(f"not an X.Y.Z release: {version!r}")
    return version


def floors(pyproject: str) -> set[str]:
    """Every bimforge floor in the pyproject (base and `[all]`)."""
    found = [m.group(2) for m in _FLOOR.finditer(pyproject)]
    if len(found) != 2:
        raise BumpError(f"expected two bimforge floors, found {len(found)}")
    return set(found)


def floor(pyproject: str) -> str:
    found = floors(pyproject)
    if len(found) != 1:
        raise BumpError(f"the two bimforge floors differ: {sorted(found)}")
    return found.pop()


def raise_floors(pyproject: str, new: str) -> str:
    return _FLOOR.sub(lambda m: f'"bimforge{m.group(1) or ""}>={new}"', pyproject)


def version(pyproject: str) -> str:
    m = _VERSION.search(pyproject)
    if not m:
        raise BumpError("no version line in the pyproject")
    return m.group(1)


def next_version(current: str) -> str:
    major, minor, patch = key(current)
    return f"{major}.{minor}.{patch + 1}"


def set_version(pyproject: str, new: str) -> str:
    return _VERSION.sub(f'version = "{new}"', pyproject, count=1)


def set_plugin_version(plugin_json: str, new: str) -> str:
    out, n = re.subn(r'("version":\s*")\d+\.\d+\.\d+(")', rf"\g<1>{new}\g<2>", plugin_json, count=1)
    if n != 1:
        raise BumpError("no version in plugin.json")
    return out


def entry(old: str, new: str) -> str:
    return (f"- The bundled bimforge is {new}, up from {old}, and estimating-tools floors it there\n"
            f"  (`bimforge>={new}`, `bimforge[all]>={new}`); opened by the bimforge bump workflow.\n"
            f"  Its pull request quotes BIMForge's changelog for each version and diffs the shipped\n"
            f"  examples' takeoff quantities; say here what changes for takeoffs before merging.\n")


def add_entry(changelog: str, text: str, *, open_version: str | None) -> str:
    """Add ``text`` to the newest section's ``### Changed``. With
    ``open_version``, first open ``## open_version — unreleased`` above the
    newest section. Without it, the newest section must be unreleased."""
    first = _SECTION.search(changelog)
    if not first:
        raise BumpError("the changelog has no version section")
    if open_version:
        head = f"## {open_version} — unreleased\n\n### Changed\n\n{text}\n"
        return changelog[:first.start()] + head + changelog[first.start():]
    if "unreleased" not in first.group(0):
        raise BumpError(f"the newest section ({first.group(1)}) is released; open a new one")
    nxt = _SECTION.search(changelog, first.end())
    end = nxt.start() if nxt else len(changelog)
    section = changelog[first.end():end]
    changed = re.search(r"^### Changed\n\n", section, re.M)
    if changed:
        at = first.end() + changed.end()
        return changelog[:at] + text + changelog[at:]
    at = first.end()
    return changelog[:at] + f"\n\n### Changed\n\n{text}\n" + changelog[at:].lstrip("\n")


def sections_between(changelog: str, old: str, new: str) -> list[tuple[str, str]]:
    """BIMForge's changelog sections for versions after ``old`` up to and
    including ``new``, newest first, as ``(version, text)``."""
    heads = list(_SECTION.finditer(changelog))
    out = []
    for i, head in enumerate(heads):
        v = head.group(1)
        if key(old) < key(v) <= key(new):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(changelog)
            out.append((v, changelog[head.start():end].strip()))
    return out


def body(old: str, new: str, sections: list[tuple[str, str]], opened: str | None) -> str:
    lines = [f"Bundles bimforge {new} (up from {old}), opened by `.github/workflows/bimforge-bump.yml`.",
             "",
             f"- estimating-tools floors `bimforge>={new}` and `bimforge[all]>={new}`.",
             "- The wheels in `plugins/estimating-core/dist`, `plugins/calc-bim/dist` and "
             "`openworker/skills/_dist` are PyPI's (CI checks their sha256); estimating_tools "
             "is rebuilt and the OpenWorker port re-run.",
             (f"- Opens {opened} (the current version is already tagged)." if opened
              else "- Rides the version already open."),
             "- CI's `bimforge quantities` job builds the shipped examples under both bimforge "
             "versions and comments the takeoff quantities that move.",
             "",
             "Before merging: read the sections below for renamed quantities, refused spec fields "
             "and changed pay items; update the skills and the changelog entry to say what "
             "changes for takeoffs.",
             ""]
    if not sections:
        lines += [f"_BIMForge's changelog at v{new} has no section for these versions._"]
    for v, text in sections:
        lines += ["<details>", f"<summary>BIMForge {v}</summary>", "", text, "", "</details>", ""]
    return "\n".join(lines) + "\n"


def tags() -> set[str]:
    out = subprocess.run(["git", "tag", "--list", "v*"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    return {t.strip() for t in out.splitlines() if t.strip()}


def pypi_latest() -> str:
    with urllib.request.urlopen("https://pypi.org/pypi/bimforge/json", timeout=30) as r:
        return json.load(r)["info"]["version"]


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode("utf-8")


def bump(new: str, *, tagged: set[str], body_path: Path | None,
         since: str | None = None) -> str | None:
    """Edit the files for ``new``; returns the version opened, if any. The
    body quotes BIMForge's sections after ``since`` (default: the floor being
    raised), so a PR updated on its own branch still quotes every version
    since main's floor."""
    pyproject = PYPROJECT.read_text(encoding="utf-8")
    old = floor(pyproject)
    current = version(pyproject)
    opened = next_version(current) if f"v{current}" in tagged else None
    # Every edit is computed, and so every shape check runs, before any file
    # is written: a BumpError leaves the tree as it was.
    pyproject = raise_floors(pyproject, release(new))
    plugin_jsons = {}
    if opened:
        pyproject = set_version(pyproject, opened)
        plugin_jsons = {path: set_plugin_version(path.read_text(encoding="utf-8"), opened)
                        for path in PLUGIN_JSONS}
    changelog = add_entry(CHANGELOG.read_text(encoding="utf-8"), entry(old, new), open_version=opened)
    for path, text in plugin_jsons.items():
        path.write_text(text, encoding="utf-8")
    PYPROJECT.write_text(pyproject, encoding="utf-8")
    CHANGELOG.write_text(changelog, encoding="utf-8")
    if body_path:
        try:
            sections = sections_between(fetch(BIMFORGE_CHANGELOG.format(version=new)),
                                        since or old, new)
        except OSError as exc:
            print(f"BIMForge's changelog at v{new} could not be read: {exc}", file=sys.stderr)
            sections = []
        body_path.write_text(body(since or old, new, sections, opened), encoding="utf-8")
    return opened


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--to", help="the bimforge version to take (default: PyPI's newest)")
    ap.add_argument("--body", type=Path, help="write the pull request body here")
    ap.add_argument("--since", help="quote BIMForge's changelog after this version "
                                    "(default: the floor being raised)")
    args = ap.parse_args(argv)
    old = floor(PYPROJECT.read_text(encoding="utf-8"))
    if args.to:
        new = release(args.to)  # a bad --to is the caller's mistake: fail
    else:
        new = pypi_latest()
        if not _RELEASE.match(new):  # PyPI's newest is not a plain release: wait for one
            print(f"PyPI's newest bimforge is {new!r}, not an X.Y.Z release; nothing to bump",
                  file=sys.stderr)
            return 0
    if key(new) <= key(old):
        print(f"bimforge floor {old} is current (PyPI: {new})", file=sys.stderr)
        return 0
    opened = bump(new, tagged=tags(), body_path=args.body, since=args.since)
    print(new)
    if opened:
        print(f"opened {opened}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
