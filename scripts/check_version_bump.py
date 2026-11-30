#!/usr/bin/env python3
"""PR gate: a change the marketplace ships must carry a new plugin version.

Claude Code updates an installed plugin only when its `plugin.json` version
changes. Everything under `plugins/` is what the marketplace installs (skills,
agents, hooks, scripts, the bundled wheels), so a PR that changes any of it
while the version still equals the last release tag reaches nobody who already
has that version. That is how BIMForge 0.1.114 stayed on machines for weeks
after main bundled 0.1.126: the wheels were rebuilt in place under 0.1.100.

The rule: if the PR changes a file under `plugins/`, every
`plugins/*/.claude-plugin/plugin.json` version must be greater than the newest
`v*` tag reachable from HEAD. So the first shipped change after a release opens
the next version (bump all three version strings, see RELEASING.md), and later
PRs in that cycle pass as they are.

Usage (CI, on pull_request, with full history and tags):
    python scripts/check_version_bump.py --base origin/main
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIPPED_PREFIX = "plugins/"
TAG_RE = re.compile(r"^v(\d+(?:\.\d+)*)$")


def version_key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout


def latest_release(tags: list[str]) -> str | None:
    """The highest `vX.Y.Z` among `tags`, as `X.Y.Z`, compared numerically."""
    versions = [m.group(1) for t in tags if (m := TAG_RE.match(t.strip()))]
    return max(versions, key=version_key) if versions else None


def shipped_changes(paths: list[str]) -> list[str]:
    return [p for p in paths if p.startswith(SHIPPED_PREFIX)]


def plugin_versions(root: Path = ROOT) -> dict[str, str]:
    out = {}
    for f in sorted(glob.glob(str(root / "plugins/*/.claude-plugin/plugin.json"))):
        out[str(Path(f).relative_to(root))] = json.loads(Path(f).read_text())["version"]
    return out


def check(changed: list[str], released: str | None, versions: dict[str, str]) -> list[str]:
    """Errors for this PR; empty when it may merge."""
    shipped = shipped_changes(changed)
    if not shipped or released is None:
        return []
    stale = {f: v for f, v in versions.items() if version_key(v) <= version_key(released)}
    if not stale:
        return []
    errs = [f"{f}: version {v} is not above the last release v{released}" for f, v in stale.items()]
    errs.append(f"this PR changes {len(shipped)} shipped file(s) under plugins/, e.g. {shipped[0]}")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="the PR's base ref, e.g. origin/main")
    a = ap.parse_args()
    changed = _git("diff", "--name-only", f"{a.base}...HEAD").split()
    released = latest_release(_git("tag", "--list", "v*", "--merged", "HEAD").split())
    errs = check(changed, released, plugin_versions())
    if errs:
        print("VERSION NOT BUMPED: installed plugins would not update.")
        for e in errs:
            print(" -", e)
        print("Bump the version in packages/estimating-tools/pyproject.toml and both plugin.json "
              "files, rebuild the bundled estimating_tools wheel, and re-run "
              "openworker/port_skills.py (RELEASING.md step 1).")
        return 1
    if shipped_changes(changed):
        print(f"version bump OK: plugins are above the last release v{released}")
    else:
        print("version bump OK: nothing under plugins/ changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
