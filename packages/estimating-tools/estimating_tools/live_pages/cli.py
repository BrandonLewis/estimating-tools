"""est-live-page -- render a live page for publishing as a claude.ai artifact.

Subcommands:
  list     the live pages this release ships, one JSON object per line.
  render   NAME --out FILE [--server NAME] -> writes the page to FILE and prints
           the publish plan as JSON: file_path, title, description, icon,
           capabilities and the deep-link pattern. Pass those fields to Claude
           Code's Artifact tool unchanged.

No network. Publishing stays at the skill layer, through the Artifact tool.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from estimating_tools.live_pages import (
    DEFAULT_SERVER,
    PAGES,
    LivePageError,
    publish_plan,
)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="est-live-page", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list the shipped live pages")
    r = sub.add_parser("render", help="write a page and print its publish plan")
    r.add_argument("name", help="live page name, e.g. estimate-review")
    r.add_argument("--out", required=True, help="where to write the page (.html)")
    r.add_argument("--server", default=DEFAULT_SERVER,
                   help=f"BidSheet.ai connector display name (default: {DEFAULT_SERVER})")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        for page in PAGES.values():
            print(json.dumps({"name": page.name, "title": page.title,
                              "description": page.description, "tools": list(page.tools)}))
        return 0

    if not args.out.endswith(".html"):
        print("est-live-page: --out must end in .html", file=sys.stderr)
        return 2
    try:
        plan = publish_plan(args.name, Path(args.out), server=args.server)
    except LivePageError as e:
        print(f"est-live-page: {e}", file=sys.stderr)
        return 1
    print(json.dumps(plan, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
