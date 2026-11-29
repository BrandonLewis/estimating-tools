import json, shutil, subprocess, sys, tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/publish_platforms.py"


# Outside pytest's basetemp: the builds are real plugins with dist/*.whl and
# plugin_runtime's sibling-plugin glob would find them from other tests.
@pytest.fixture(scope="module")
def published():
    base = Path(tempfile.mkdtemp(prefix="pplx-publish-"))
    dist, zips = base / "dist", base / "zips"
    (dist / "stale-root-file").parent.mkdir(parents=True)
    (dist / "keep.txt").write_text("not ours")
    (dist / "perplexity" / "old-bundle").mkdir(parents=True)
    r = subprocess.run([sys.executable, str(SCRIPT), str(dist), "--version", "9.9.9", "--zips", str(zips)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    yield dist, zips
    shutil.rmtree(base, ignore_errors=True)


def test_distribution_layout(published):
    dist, zips = published
    for f in ("README.md", "LICENSE", "NOTICE", "VERSION", "perplexity/README.md"):
        assert (dist / f).is_file(), f
    assert (dist / "VERSION").read_text().strip() == "9.9.9"
    bundles = json.loads((ROOT / "platforms/perplexity/bundles.json").read_text())["bundles"]
    assert sorted(p.name for p in (dist / "perplexity").iterdir() if p.is_dir()) == sorted(bundles)
    for b in bundles:
        manifest = json.loads((dist / "perplexity" / b / ".claude-plugin/plugin.json").read_text())
        assert manifest["version"] == "9.9.9"
        assert (zips / f"perplexity-{b}.zip").is_file()
    assert not list((dist / "perplexity").glob("*.zip"))  # zips go to --zips only


def test_platform_folder_is_rebuilt_but_other_files_are_kept(published):
    dist, _ = published
    assert not (dist / "perplexity" / "old-bundle").exists()
    assert (dist / "keep.txt").read_text() == "not ours"


def test_every_platform_has_a_readme_and_builder():
    sys.path.insert(0, str(ROOT / "scripts"))
    from publish_platforms import PLATFORMS
    for name, builder in PLATFORMS.items():
        assert (ROOT / "platforms" / name / "README.md").is_file()
        assert (ROOT / builder).is_file()


def test_a_platform_folder_that_cannot_be_removed_aborts_the_publish(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import publish_platforms as pp
    (tmp_path / "dist" / "perplexity" / "old-bundle").mkdir(parents=True)
    def locked(path, *a, **k):
        raise PermissionError(f"locked: {path}")
    monkeypatch.setattr(pp.shutil, "rmtree", locked)
    monkeypatch.setattr(pp.subprocess, "run", lambda *a, **k: pytest.fail("built over a stale folder"))
    with pytest.raises(PermissionError):
        pp.publish(tmp_path / "dist", "9.9.9", tmp_path / "zips")


def test_the_public_repo_takes_license_and_notice_from_its_root(tmp_path, monkeypatch):
    """The export ships the templates at the public repo's root and leaves
    scripts/estimating_tools_public/ out, so the publish must find them there."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import publish_platforms as pp
    for f in ("LICENSE", "NOTICE"):
        (tmp_path / f).write_text(f"public {f}\n")
    monkeypatch.setattr(pp, "ROOT", tmp_path)
    monkeypatch.setattr(pp, "PUBLIC_TEMPLATES", tmp_path / "scripts" / "estimating_tools_public")
    assert pp._public_file("LICENSE").read_text() == "public LICENSE\n"
    assert pp._public_file("NOTICE").read_text() == "public NOTICE\n"


@pytest.mark.skipif(not (ROOT / "scripts/estimating_tools_public").exists(),
                    reason="the public export has no template folder")
def test_the_monorepo_takes_license_and_notice_from_the_templates():
    sys.path.insert(0, str(ROOT / "scripts"))
    import publish_platforms as pp
    assert pp._public_file("LICENSE") == pp.PUBLIC_TEMPLATES / "LICENSE"
