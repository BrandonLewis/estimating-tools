"""Every profile caller refuses an ambiguous profile and the refusal names setup (#542)."""
import pytest

from estimating_tools.estimate_spec.format_pack import (
    FormatPack, FormatPackError, profile_for_pack, require_chosen)
from estimating_tools.profiles.loader import ProfileSelectionError
from estimating_tools.setup import paths

_PROFILE = "kind: org\nname: {n}\nletterhead:\n  company_name: {n}\n"


@pytest.fixture
def ambiguous():
    root = paths.profiles_root()
    dirs = []
    for n in ("a", "b"):
        d = root / n
        d.mkdir(parents=True)
        (d / "profile.yaml").write_text(_PROFILE.format(n=n))
        dirs.append(d)
    return dirs


def test_waste_factors_refuse_ambiguity(ambiguous):
    from estimating_tools.takeoff.core import profile_waste_factors
    with pytest.raises(ProfileSelectionError):
        profile_waste_factors()


def test_estimate_cli_refuses_ambiguity(ambiguous, tmp_path, capsys):
    from estimating_tools.estimate_spec import cli
    rc = cli.main(["scaffold", "--manifest", str(tmp_path / "m.json"),
                   "-o", str(tmp_path / "x.estimate.yaml")])
    err = capsys.readouterr().err
    assert rc == 1
    assert err.startswith("error: ")
    assert all(str(d) in err for d in ambiguous)
    assert "/estimating-core:setup" in err


def test_profile_for_pack_refuses_ambiguity(ambiguous):
    with pytest.raises(ProfileSelectionError) as ei:
        profile_for_pack()
    assert not isinstance(ei.value, FormatPackError)


def test_profile_for_pack_does_not_wrap_selection_error(monkeypatch):
    """A selection error raised inside the guarded block is not turned into a FormatPackError."""
    import estimating_tools.profiles.loader as loader
    monkeypatch.setattr(loader, "discover", lambda env=None: ["x"])

    def boom(dirs=None):
        raise ProfileSelectionError("ambiguous")
    monkeypatch.setattr(loader, "load", boom)
    with pytest.raises(ProfileSelectionError):
        profile_for_pack()


def test_letterhead_refuses_ambiguity(ambiguous, tmp_path, capsys):
    from estimating_tools.docgen import letterhead_cli
    draft = tmp_path / "d.md"
    draft.write_text("---\nto: X\n---\nbody\n")
    rc = letterhead_cli.main([str(draft)])
    err = capsys.readouterr().err
    assert rc == 1
    assert err.startswith("error: ")
    assert "/estimating-core:setup" in err
    assert "no template" not in err


def test_est_scaffold_refuses_ambiguity(ambiguous, tmp_path, capsys):
    from estimating_tools.profiles import scaffold
    rc = scaffold.main(["proj", "--parent", str(tmp_path)])
    err = capsys.readouterr().err
    assert rc == 1
    assert err.startswith("error: ")
    assert "/estimating-core:setup" in err
    assert not (tmp_path / "proj").exists()


def test_cad_style_pack_raises_on_ambiguity(ambiguous):
    from estimating_tools.profiles import wires
    with pytest.raises(ProfileSelectionError):
        wires.cad_style_pack()


def test_addin_never_discovers(ambiguous):
    from estimating_tools.addin import cli
    assert cli._profile(None).data == {}


def test_require_chosen_names_setup_not_the_variable():
    from estimating_tools.estimate_spec.format_pack import bundled_pack
    pack = bundled_pack()
    assert not pack.chosen
    with pytest.raises(FormatPackError) as ei:
        require_chosen(pack, "scaffold")
    msg = str(ei.value)
    assert msg.endswith("New here? Run /estimating-core:setup.")
    assert "--format PATH" in msg
    assert "Set ESTIMATING_PROFILES" not in msg
    assert "ESTIMATING_PROFILES to your org profile" not in msg


@pytest.fixture
def heavybook_payload(tmp_path, monkeypatch):
    import json

    from estimating_tools.estimate_spec import pack as fb_pack
    from estimating_tools.exchange import registry
    from estimating_tools.heavybook import pack as hb_pack
    from estimating_tools.heavybook.tests import _readback as H
    monkeypatch.setattr(registry, "discover",
                        lambda: registry.Discovery([fb_pack.pack(), hb_pack.pack()], []))
    src = tmp_path / "e1.workbook.json"
    src.write_text(json.dumps(H.fixture_doc()), encoding="utf-8")
    return src


@pytest.mark.parametrize("argv_head", [["build", "--pack", "heavybook"], ["heavybook", "build"]],
                         ids=["build-pack", "heavybook-build-alias"])
def test_heavybook_build_refuses_ambiguity(ambiguous, heavybook_payload, tmp_path, capsys,
                                           argv_head):
    from estimating_tools.estimate_spec import cli
    out = tmp_path / "out.xlsx"
    rc = cli.main([*argv_head, str(heavybook_payload), str(out), "--exported-at", "x"])
    err = capsys.readouterr().err
    assert rc == 1
    assert err.startswith("error: ")
    assert "/estimating-core:setup" in err
    assert not out.exists()


def test_est_scaffold_layout_never_loads_the_profile(ambiguous, tmp_path, capsys):
    from estimating_tools.profiles import scaffold
    rc = scaffold.main(["proj", "--parent", str(tmp_path), "--layout", "work-project"])
    assert rc == 0
    assert (tmp_path / "proj").is_dir()
