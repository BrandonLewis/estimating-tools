"""scripts/bimforge_bump.py: the edits the bimforge bump workflow makes."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("bimforge_bump", ROOT / "scripts" / "bimforge_bump.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bb = _load()

PYPROJECT = '''[project]
name = "estimating_tools"
version = "0.1.108"
dependencies = ["pyyaml", "bimforge>=0.1.145", "jsonschema"]
[project.optional-dependencies]
all = ["openpyxl", "bimforge[all]>=0.1.145", "ruamel.yaml>=0.18,<0.20"]
'''

CHANGELOG = """# Changelog

One version for the whole repo.

## 0.1.108 — unreleased

### Changed

- The contract is 1.10.

## 0.1.107 — 2026-12-21

### Changed

- Older.
"""

BIMFORGE = """# Changelog

## 0.1.148 — 2026-12-30

Newest.

## 0.1.147 — 2026-12-28

Middle.

## 0.1.146 — 2026-12-26

Oldest taken.

## 0.1.145 — 2026-12-22

Already bundled.
"""


def test_the_floor_is_read_and_both_are_raised():
    assert bb.floor(PYPROJECT) == "0.1.145"
    raised = bb.raise_floors(PYPROJECT, "0.1.148")
    assert '"bimforge>=0.1.148"' in raised and '"bimforge[all]>=0.1.148"' in raised
    assert bb.floor(raised) == "0.1.148"
    assert '"ruamel.yaml>=0.18,<0.20"' in raised


def test_floors_that_disagree_are_refused():
    with pytest.raises(bb.BumpError, match="differ"):
        bb.floor(PYPROJECT.replace("bimforge[all]>=0.1.145", "bimforge[all]>=0.1.144"))


def test_versions_compare_as_numbers():
    assert bb.key("0.1.145") > bb.key("0.1.99")
    assert bb.next_version("0.1.108") == "0.1.109"


def test_an_open_unreleased_section_takes_the_entry_at_the_top_of_changed():
    out = bb.add_entry(CHANGELOG, "- bimforge.\n", open_version=None)
    section = out.split("## 0.1.107")[0]
    assert section.index("- bimforge.") < section.index("- The contract is 1.10.")
    assert out.count("## 0.1.108") == 1


def test_a_released_newest_section_needs_a_new_version():
    released = CHANGELOG.replace("## 0.1.108 — unreleased", "## 0.1.108 — 2026-12-29")
    with pytest.raises(bb.BumpError, match="released"):
        bb.add_entry(released, "- bimforge.\n", open_version=None)
    out = bb.add_entry(released, "- bimforge.\n", open_version="0.1.109")
    assert out.index("## 0.1.109 — unreleased") < out.index("## 0.1.108 — 2026-12-29")
    assert "## 0.1.109 — unreleased\n\n### Changed\n\n- bimforge.\n" in out


def test_an_unreleased_section_without_changed_gains_one():
    added_only = CHANGELOG.replace("### Changed\n\n- The contract", "### Added\n\n- The contract", 1)
    out = bb.add_entry(added_only, "- bimforge.\n", open_version=None)
    assert "## 0.1.108 — unreleased\n\n### Changed\n\n- bimforge.\n" in out
    assert "### Added" in out


def test_the_body_quotes_every_version_the_bump_takes_in():
    sections = bb.sections_between(BIMFORGE, "0.1.145", "0.1.148")
    assert [v for v, _ in sections] == ["0.1.148", "0.1.147", "0.1.146"]
    text = bb.body("0.1.145", "0.1.148", sections, None)
    assert "Oldest taken." in text and "Already bundled." not in text
    assert "Rides the version already open." in text


def test_the_bump_opens_a_version_only_when_the_current_one_is_tagged(tmp_path, monkeypatch):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT.replace('version = "0.1.108"', 'version = "0.1.107"'))
    plugins = [tmp_path / "a.json", tmp_path / "b.json"]
    for p in plugins:
        p.write_text('{\n  "name": "x",\n  "version": "0.1.107"\n}\n')
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(CHANGELOG.replace("## 0.1.108 — unreleased\n\n### Changed\n\n- The contract is 1.10.\n\n", ""))
    monkeypatch.setattr(bb, "PYPROJECT", pyproject)
    monkeypatch.setattr(bb, "PLUGIN_JSONS", tuple(plugins))
    monkeypatch.setattr(bb, "CHANGELOG", changelog)
    monkeypatch.setattr(bb, "fetch", lambda url: BIMFORGE)

    body = tmp_path / "body.md"
    assert bb.bump("0.1.148", tagged={"v0.1.107"}, body_path=body) == "0.1.108"
    assert bb.version(pyproject.read_text()) == "0.1.108"
    assert all('"version": "0.1.108"' in p.read_text() for p in plugins)
    assert "## 0.1.108 — unreleased" in changelog.read_text()
    assert "Opens 0.1.108" in body.read_text()

    # A second bump in the same cycle rides the open version, and its body
    # still quotes everything since main's floor.
    assert bb.bump("0.1.149", tagged={"v0.1.107"}, body_path=body, since="0.1.145") is None
    assert "Oldest taken." in body.read_text() and "bimforge 0.1.149 (up from 0.1.145)" in body.read_text()
    assert bb.version(pyproject.read_text()) == "0.1.108"
    assert bb.floor(pyproject.read_text()) == "0.1.149"
    assert changelog.read_text().count("## 0.1.108 — unreleased") == 1


def test_the_bimforge_changelog_is_read_at_the_new_version_s_tag():
    assert bb.BIMFORGE_CHANGELOG.format(version="0.1.148").endswith("/v0.1.148/CHANGELOG.md")


def test_a_refused_bump_writes_nothing(tmp_path, monkeypatch):
    # The current version is untagged, so the bump rides the open section, but
    # the newest section is released: add_entry refuses, and no file may have moved.
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    plugin = tmp_path / "a.json"
    plugin.write_text('{"version": "0.1.108"}\n')
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(CHANGELOG.replace("## 0.1.108 — unreleased", "## 0.1.108 — 2026-12-29"))
    monkeypatch.setattr(bb, "PYPROJECT", pyproject)
    monkeypatch.setattr(bb, "PLUGIN_JSONS", (plugin,))
    monkeypatch.setattr(bb, "CHANGELOG", changelog)
    before = {p: p.read_text() for p in (pyproject, plugin, changelog)}
    with pytest.raises(bb.BumpError, match="released"):
        bb.bump("0.1.148", tagged=set(), body_path=None)
    assert {p: p.read_text() for p in before} == before


@pytest.mark.parametrize("bad", ["0.2", "0.1.146rc1", "v0.1.146", "", "0.1.146.post1"])
def test_only_a_plain_release_can_become_the_floor(bad):
    with pytest.raises(bb.BumpError, match="X.Y.Z"):
        bb.release(bad)
    assert bb.release("0.1.146") == "0.1.146"


def test_a_bad_to_fails_and_a_pre_release_on_pypi_waits(monkeypatch, capsys):
    with pytest.raises(bb.BumpError):
        bb.main(["--to", "0.2"])
    monkeypatch.setattr(bb, "pypi_latest", lambda: "0.1.999rc1")
    monkeypatch.setattr(bb, "bump", lambda *a, **k: pytest.fail("must not bump"))
    assert bb.main([]) == 0
    assert "not an X.Y.Z release" in capsys.readouterr().err
