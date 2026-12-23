import os
import warnings
from pathlib import Path

import pytest
import yaml

from estimating_tools.profiles.loader import (ProfileSelectionError, discover, load,
                                              _TAIL, load_one, select)
from estimating_tools.setup import paths, record


def _write(d: Path, text: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "profile.yaml").write_text(text)
    return d


def test_discover_orders_existing_dirs_and_skips_missing(tmp_path):
    a = tmp_path / "a"; a.mkdir()
    b = tmp_path / "b"; b.mkdir()
    env = {"ESTIMATING_PROFILES": os.pathsep.join([str(a), str(tmp_path / "missing"), str(b)])}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        dirs = discover(env)
    assert dirs == [a, b]


def test_discover_unset_is_empty():
    assert discover({}) == []


def test_load_cascades_org_then_agency(tmp_path):
    org = _write(tmp_path / "org", "kind: org\nname: Acme\nletterhead:\n  company_name: Acme\n")
    agency = _write(tmp_path / "ag", "kind: agency\nname: CT\nargot:\n  spec_note: 'CT 48-2'\n")
    prof = load([org, agency])
    assert prof.section("letterhead")["company_name"] == "Acme"
    assert prof.section("argot")["spec_note"] == "CT 48-2"
    assert prof.sources == (str(org), str(agency))


def test_load_default_when_no_dirs():
    prof = load([])
    assert prof.is_empty


def test_per_field_validation_drops_bad_field_keeps_rest(tmp_path):
    # argot must be an object; here it's a string -> dropped, name kept
    d = _write(tmp_path / "p", "name: P\nargot: 'not-an-object'\n")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prof = load([d])
    assert prof.data.get("name") == "P"
    assert "argot" not in prof.data
    assert any("argot" in str(w.message) for w in caught)


def test_unknown_field_dropped_with_warning(tmp_path):
    d = _write(tmp_path / "p", "name: P\nbogus: 1\n")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prof = load([d])
    assert "bogus" not in prof.data
    assert any("bogus" in str(w.message) for w in caught)


def test_house_rules_survive_validation(tmp_path):
    d = _write(tmp_path / "p", (
        "name: P\n"
        "house_rules:\n"
        "  - name: unit price governs\n"
        "    rule: recompute extension as qty x unit; never back-solve unit\n"
        "    exceptions: display-rounded units whose extensions reconcile to the total\n"
    ))
    with warnings.catch_warnings():
        warnings.simplefilter("error")          # a dropped-field warning fails the test
        prof = load([d])
    assert prof.data["house_rules"][0]["name"] == "unit price governs"


def test_asset_paths_resolve_to_absolute(tmp_path):
    d = _write(tmp_path / "p", "letterhead:\n  template: lh.docx\nfolder_conventions:\n  tree: trees/t.yaml\n")
    sections = load_one(d)
    assert sections["letterhead"]["template"] == str((d / "lh.docx").resolve())
    assert sections["folder_conventions"]["tree"] == str((d / "trees" / "t.yaml").resolve())


def test_discover_warns_on_missing_entry(tmp_path):
    a = tmp_path / "a"; a.mkdir()
    env = {"ESTIMATING_PROFILES": os.pathsep.join([str(a), str(tmp_path / "missing")])}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        discover(env)
    assert any("missing" in str(w.message) for w in caught)


def test_asset_absolute_ref_left_unchanged(tmp_path):
    abs_tpl = (tmp_path / "abs" / "lh.docx")
    d = tmp_path / "p"; d.mkdir()
    (d / "profile.yaml").write_text(f"letterhead:\n  template: {abs_tpl}\n")
    sections = load_one(d)
    assert sections["letterhead"]["template"] == str(abs_tpl)


def test_non_mapping_profile_yields_empty_with_warning(tmp_path):
    d = tmp_path / "p"; d.mkdir()
    (d / "profile.yaml").write_text("just a scalar string\n")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        prof = load([d])
    assert prof.is_empty
    assert any("not a mapping" in str(w.message) for w in caught)


# --- default profile location (#542) -------------------------------------------------


def _firm(slug: str, body: str = "kind: org\nname: X\n") -> Path:
    return _write(paths.profiles_root() / slug, body)


def test_one_default_directory_is_found_with_the_variable_unset():
    only = _firm("acme")
    assert discover({}) == [only]
    assert load().sources == (str(only),)


def test_a_recorded_profile_dir_selects_that_one_only():
    a = _firm("a", "kind: org\nname: A\nletterhead:\n  company_name: A Co\n")
    _firm("b", "kind: org\nname: B\nletterhead:\n  company_name: B Co\nhouse_rules:\n  x: 1\n")
    record.mark("profile", "done", path=str(a))
    prof = load()
    assert prof.sources == (str(a),)
    assert prof.section("letterhead")["company_name"] == "A Co"
    assert "house_rules" not in prof.data


def test_two_directories_and_no_record_refuse_naming_both():
    a, b = _firm("a"), _firm("b")
    with pytest.raises(ProfileSelectionError) as ei:
        discover({})
    msg = str(ei.value)
    assert str(a) in msg and str(b) in msg
    assert "est-setup done profile --path" in msg
    assert msg.endswith("New here? Run /estimating-core:setup.")
    assert isinstance(ei.value, RuntimeError) and not isinstance(ei.value, ValueError)


def test_with_the_variable_set_the_default_location_is_ignored(tmp_path):
    _firm("a"); _firm("b")
    mine = _write(tmp_path / "mine", "kind: org\nname: M\n")
    assert discover({"ESTIMATING_PROFILES": str(mine)}) == [mine]
    assert select({"ESTIMATING_PROFILES": str(mine)}).reason == "ESTIMATING_PROFILES"


def test_a_variable_whose_entries_are_all_missing_still_wins(tmp_path, monkeypatch):
    _firm("acme")
    monkeypatch.setenv("ESTIMATING_PROFILES", str(tmp_path / "nope"))
    with pytest.warns(UserWarning, match="not a directory"):
        prof = load()
    assert prof.sources == ()


def test_no_directories_give_the_empty_profile():
    assert discover({}) == []
    assert load().is_empty


def test_a_recorded_dir_that_is_gone_refuses_and_does_not_fall_through(tmp_path):
    _firm("acme")
    gone = tmp_path / "gone"
    record.mark("profile", "done", path=str(gone))
    with pytest.raises(ProfileSelectionError) as ei:
        discover({})
    msg = str(ei.value)
    assert str(gone) in msg
    assert "est-setup done profile --path" in msg and "est-setup reset profile" in msg
    assert msg.endswith("New here? Run /estimating-core:setup.")


def test_a_recorded_dir_without_profile_yaml_refuses(tmp_path):
    _firm("acme")
    empty = tmp_path / "empty"; empty.mkdir()
    record.mark("profile", "done", path=str(empty))
    with pytest.raises(ProfileSelectionError, match="est-setup reset profile"):
        discover({})


def test_a_stray_folder_or_file_under_profiles_is_not_counted():
    real = _firm("acme")
    (paths.profiles_root() / "scratch").mkdir()
    (paths.profiles_root() / "notes.txt").write_text("x")
    assert discover({}) == [real]


def test_select_reports_why(tmp_path):
    assert select({}).reason == "no profile"
    assert select({}).dirs == []
    only = _firm("a")
    sel = select({})
    assert sel.dirs == [only]
    assert sel.reason == f"the only profile under {paths.profiles_root()}"
    other = _write(tmp_path / "o", "kind: org\nname: O\n")
    record.mark("profile", "done", path=str(other))
    sel = select({})
    assert sel.dirs == [other] and sel.reason == f"recorded in {paths.record_path()}"
    sel = select({"ESTIMATING_PROFILES": str(only)})
    assert sel.reason == "ESTIMATING_PROFILES"


def test_profile_init_names_est_setup(tmp_path, capsys):
    from estimating_tools.profiles.cli import main
    assert main([str(tmp_path / "p"), "--name", "Acme"]) == 0
    out = capsys.readouterr().out
    assert "est-setup done profile --path" in out
    assert "ESTIMATING_PROFILES" not in out


def test_an_odd_step_entry_does_not_lose_the_recorded_profile(tmp_path):
    a = _write(tmp_path / "a", "kind: org\nname: A\n")
    _firm("b")
    record.mark("profile", "done", path=str(a))
    text = paths.record_path().read_text()
    paths.record_path().write_text(text + "\n" if "steps" not in text else text)
    rec = paths.record_path()
    import yaml
    data = yaml.safe_load(rec.read_text())
    data.setdefault("steps", {})["bogus_step"] = {"state": "done"}
    rec.write_text(yaml.safe_dump(data))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sel = select({})
    assert sel.dirs == [a]
    assert sel.reason == f"recorded in {paths.record_path()}"


def test_a_corrupt_record_refuses_rather_than_picking_the_only_profile(tmp_path):
    only = _firm("acme")
    elsewhere = _write(tmp_path / "other", "kind: org\nname: Other\n")
    record.mark("profile", "done", path=str(elsewhere))     # recorded dir is outside the root
    paths.record_path().write_text("steps: [unclosed\n  - : :")
    with pytest.raises(ProfileSelectionError) as exc:
        select({})
    msg = str(exc.value)
    assert str(paths.record_path()) in msg
    assert "est-setup done profile --path" in msg and "delete" in msg
    assert msg.endswith(_TAIL)
    assert str(only) not in msg


def test_env_still_wins_over_a_corrupt_record(tmp_path):
    _firm("acme")
    mine = _write(tmp_path / "mine", "kind: org\nname: Mine\n")
    paths.record_path().write_text("- not a mapping\n")
    sel = select({"ESTIMATING_PROFILES": str(mine)})
    assert sel.dirs == [mine]


def test_an_odd_but_readable_record_does_not_warn_on_load(tmp_path):
    a = _write(tmp_path / "a", "kind: org\nname: A\n")
    record.mark("profile", "done", path=str(a))
    data = yaml.safe_load(paths.record_path().read_text())
    data["steps"]["bogus_step"] = {"state": "done"}
    paths.record_path().write_text(yaml.safe_dump(data))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        load()   # discovers through select()
        assert select({}).dirs == [a]
