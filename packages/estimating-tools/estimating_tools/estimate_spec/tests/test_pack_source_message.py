"""#539: a shipped example that fails only on a machine whose org profile
names another pack must say which pack, where it came from, and the way out."""
from __future__ import annotations

from pathlib import Path

from estimating_tools.estimate_spec import format_pack as fp
from estimating_tools.estimate_spec.cli import main

HERE = Path(__file__).parent
EXAMPLE = fp.BUNDLED / "examples" / "demo-pipeline.estimate.yaml"
ALT = HERE / "fixtures" / "packs" / "alt"  # a pack that does not opt in to markup by type


def _org_profile(tmp_path, pack: Path) -> Path:
    d = tmp_path / "other-co"
    d.mkdir()
    (d / "profile.yaml").write_text(f"name: Other Co\nestimating:\n  format: {pack}\n",
                                    encoding="utf-8")
    return d


def test_the_refusal_names_the_org_profiles_pack_and_format(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ESTIMATING_PROFILES", str(_org_profile(tmp_path, ALT)))
    assert main(["build", str(EXAMPLE), str(tmp_path / "out.xlsx")]) == 1
    err = capsys.readouterr().err
    assert "'alt'" in err
    assert "org profile" in err and "other-co" in err
    assert "--format" in err
    assert not (tmp_path / "out.xlsx").exists()


def test_format_still_wins_over_the_org_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("ESTIMATING_PROFILES", str(_org_profile(tmp_path, ALT)))
    out = tmp_path / "out.xlsx"
    assert main(["build", str(EXAMPLE), str(out), "--format", "fieldbook"]) == 0
    assert out.is_file()


def test_resolve_pack_says_where_each_pack_came_from(tmp_path, monkeypatch):
    assert fp.resolve_pack(str(ALT), None).source == "the --format flag"
    assert fp.resolve_pack(None, None).source == "the bundled default"
    monkeypatch.setenv("ESTIMATING_PROFILES", str(_org_profile(tmp_path, ALT)))
    pack = fp.resolve_pack(None, fp.profile_for_pack())
    assert pack.name == "alt" and pack.source.startswith("the org profile's estimating.format")
    # the cached loaders' shared objects are left alone
    assert fp.bundled_pack().source is None
