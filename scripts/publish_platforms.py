#!/usr/bin/env python3
"""Fill a checkout of the public estimating-plugins repo with every platform's build.

    python scripts/publish_platforms.py <dist-dir> --version 0.1.101 --zips build/zips

estimating-plugins is release-only distribution output; estimating-tools stays
the source repo (and the Claude Code marketplace). Each platform owns one
top-level folder there, rebuilt wholesale on every publish, so renamed or
dropped bundles disappear instead of lingering. Repo-level files come from
platforms/ (README.md, each platform's README.md) and the public LICENSE/NOTICE.
Everything else in <dist-dir> (.git, files a future platform puts at the root)
is left alone.

Add a platform: create platforms/<name>/ (config + README.md) and a builder
that takes --out/--version/--zips/--zip-prefix, then register it in PLATFORMS.
"""
from __future__ import annotations

import argparse, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLATFORMS_DIR = ROOT / "platforms"
PUBLIC_TEMPLATES = ROOT / "scripts" / "estimating_tools_public"


def _public_file(name: str) -> Path:
    """LICENSE or NOTICE for the platform repo. The monorepo keeps them as
    templates under scripts/estimating_tools_public/; the public export ships
    those templates at its root and leaves the template folder out."""
    template = PUBLIC_TEMPLATES / name
    return template if template.exists() else ROOT / name

#: platform folder name -> builder script (relative to the repo root)
PLATFORMS: dict[str, str] = {
    "perplexity": "scripts/build_perplexity_plugins.py",
}


def publish(dist: Path, version: str, zips: Path) -> int:
    dist.mkdir(parents=True, exist_ok=True)
    zips.mkdir(parents=True, exist_ok=True)
    for name, builder in PLATFORMS.items():
        out = dist / name
        if out.exists():                     # a failed removal aborts the publish
            shutil.rmtree(out)
        print(f"{name}:")
        r = subprocess.run([sys.executable, str(ROOT / builder), "--out", str(out), "--version", version,
                            "--zips", str(zips), "--zip-prefix", f"{name}-"])
        if r.returncode:
            print(f"ERROR: {name} build failed"); return r.returncode
        shutil.copy2(PLATFORMS_DIR / name / "README.md", out / "README.md")
    shutil.copy2(PLATFORMS_DIR / "README.md", dist / "README.md")
    for f in ("LICENSE", "NOTICE"):
        shutil.copy2(_public_file(f), dist / f)
    (dist / "VERSION").write_text(version + "\n", encoding="utf-8")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dist", help="checkout of BrandonLewis/estimating-plugins (or any empty dir)")
    ap.add_argument("--version", required=True)
    ap.add_argument("--zips", default="build/zips")
    a = ap.parse_args(argv)
    return publish(Path(a.dist), a.version, Path(a.zips))


if __name__ == "__main__":
    sys.exit(main())
