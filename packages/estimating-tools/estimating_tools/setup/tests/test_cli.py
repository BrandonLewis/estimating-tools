import json

import yaml

from estimating_tools.setup import paths, record
from estimating_tools.setup.cli import main
from estimating_tools.setup.detect import detect, status_rows
from estimating_tools.setup.record import STEPS


def _profile(root, name="acme"):
    d = root / name
    d.mkdir(parents=True)
    (d / "profile.yaml").write_text("name: Acme\n", encoding="utf-8")
    return d


def _default_profile(name="acme"):
    return _profile(paths.profiles_root(), name)


def _status_json(capsys):
    capsys.readouterr()  # drop output of earlier verbs
    assert main(["status", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _rows(data):
    return {r["step"]: r for r in data["rows"]}


def test_status_with_no_record_and_no_profile(capsys):
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    for step in STEPS:
        assert step in out
    data = _status_json(capsys)
    assert [r["step"] for r in data["rows"]] == list(STEPS)
    assert {r["state"] for r in data["rows"]} == {"missing"}


def test_a_removed_profile_dir_shows_as_a_mismatch(tmp_path, capsys):
    gone = _profile(tmp_path, "gone")
    assert main(["done", "profile", "--path", str(gone)]) == 0
    (gone / "profile.yaml").unlink()
    gone.rmdir()
    row = _rows(_status_json(capsys))["profile"]
    assert row["state"] == "done"
    assert "recorded done, but" in row["mismatch"] and str(gone) in row["mismatch"]


def test_a_detected_profile_counts_with_nothing_recorded(capsys):
    d = _default_profile()
    data = _status_json(capsys)
    row = _rows(data)["profile"]
    assert row["state"] == "detected"
    assert str(d) in row["detail"]
    assert data["detected"]["profile_dir"] == str(d)


def test_a_deferred_format_pack_stays_listed():
    rec = {"steps": {"format_pack": {"state": "deferred"}}}
    base = {"profile_dir": None, "profile_error": None, "format_pack": None,
            "pack_error": None}
    row = {r["step"]: r for r in status_rows(rec, base)}["format_pack"]
    assert row["state"] == "deferred"
    named = dict(base, format_pack="/packs/acme")
    row = {r["step"]: r for r in status_rows(rec, named)}["format_pack"]
    assert row["state"] == "detected"


def test_done_profile_without_path_records_the_active_one(capsys):
    d = _default_profile()
    assert main(["done", "profile"]) == 0
    rec, _ = record.read_record()
    assert rec["steps"]["profile"]["state"] == "done"
    assert rec["profile_dir"] == str(d.resolve())


def test_done_profile_with_no_active_profile_is_refused():
    assert main(["done", "profile"]) == 1
    assert not paths.record_path().exists()


def test_done_profile_path_must_hold_profile_yaml(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["done", "profile", "--path", str(empty)]) == 1
    assert not paths.record_path().exists()


def test_skip_defer_and_reset_round_trip(capsys):
    assert main(["skip", "rates", "--note", "later"]) == 0
    assert main(["defer", "directory"]) == 0
    rows = _rows(_status_json(capsys))
    assert rows["rates"]["state"] == "skipped" and "later" in rows["rates"]["detail"]
    assert rows["directory"]["state"] == "deferred"
    assert main(["reset", "rates"]) == 0
    assert _rows(_status_json(capsys))["rates"]["state"] == "missing"


def test_an_unknown_step_exits_2_naming_it(capsys):
    assert main(["done", "bogus"]) == 2
    assert "bogus" in capsys.readouterr().err
    assert main(["reset", "bogus"]) == 2


def test_status_and_where_report_an_ambiguous_profile_not_fail(capsys):
    _default_profile("a")
    _default_profile("b")
    assert main(["status"]) == 0
    assert "Several profiles" in capsys.readouterr().out
    assert main(["where"]) == 0
    assert "Several profiles" in capsys.readouterr().out
    data = _status_json(capsys)
    assert "Several profiles" in data["detected"]["profile_error"]
    assert "Several profiles" in _rows(data)["profile"]["detail"]


def test_an_unreadable_record_is_reported_in_status(capsys):
    paths.record_path().write_text("steps: [unclosed\n", encoding="utf-8")
    assert main(["status"]) == 0
    assert "not valid YAML" in capsys.readouterr().out
    data = _status_json(capsys)
    assert "not valid YAML" in data["record_problem"]
    assert {r["state"] for r in data["rows"]} == {"missing"}


def test_status_does_not_print_the_record_warning_twice(capsys, recwarn):
    paths.record_path().write_text("- not a mapping\n", encoding="utf-8")
    assert main(["status"]) == 0
    captured = capsys.readouterr()
    assert (captured.out + captured.err).count("record problem:") == 1
    assert not [w for w in recwarn if "not a mapping" in str(w.message)]


def test_status_json_shape(capsys):
    (paths.home() / "bin").mkdir()
    (paths.home() / "bin" / "est-estimate").write_text("", encoding="utf-8")
    (paths.home() / "state.json").write_text('{"version": "0.1.99"}', encoding="utf-8")
    data = _status_json(capsys)
    assert set(data) == {"rows", "detected", "record_problem", "organization", "from_online",
                         "server_profile", "pinned"}
    assert data["record_problem"] is None
    assert set(data["detected"]) == {
        "shims", "runtime_version", "profile_dir", "profile_reason", "profile_error",
        "format_pack", "pack_error", "projects_root_exists"}
    assert data["detected"]["shims"] is True
    assert data["detected"]["runtime_version"] == "0.1.99"
    assert all(set(r) == {"step", "state", "detail", "mismatch"} for r in data["rows"])


def test_projects_root_exists_reads_the_record(tmp_path):
    rec, _ = record.read_record()
    rec["projects_root"] = str(tmp_path)
    record.write_record(rec)
    assert detect()["projects_root_exists"] is True
    rec["projects_root"] = str(tmp_path / "nope")
    record.write_record(rec)
    assert detect()["projects_root_exists"] is False


def test_a_named_format_pack_that_will_not_load_is_a_pack_error(tmp_path, monkeypatch, capsys):
    d = _profile(tmp_path, "org")
    (d / "profile.yaml").write_text(
        yaml.safe_dump({"estimating": {"format": str(tmp_path / "nopack")}}), encoding="utf-8")
    monkeypatch.setenv("ESTIMATING_PROFILES", str(d))
    detected = _status_json(capsys)["detected"]
    assert detected["pack_error"]


def test_where_and_status_survive_a_corrupt_record_with_one_profile(capsys, monkeypatch):
    monkeypatch.delenv("ESTIMATING_PROFILES", raising=False)
    _default_profile()
    paths.record_path().write_text("steps: [unclosed\n", encoding="utf-8")
    assert main(["where"]) == 0
    out = capsys.readouterr().out
    assert "not valid YAML" in out and "profile problem" in out
    assert "Traceback" not in out
    assert main(["status"]) == 0
    out = capsys.readouterr().out
    assert "not valid YAML" in out
    assert _rows(_status_json(capsys))["profile"]["state"] == "missing"


def test_skip_on_a_corrupt_record_refuses_and_keeps_the_file(capsys):
    original = b"steps: [unclosed\n  - : :\n"
    paths.record_path().write_bytes(original)
    capsys.readouterr()
    assert main(["skip", "cost_codes"]) == 1
    err = capsys.readouterr().err
    assert "cannot be read" in err and "done profile --path" in err
    assert paths.record_path().read_bytes() == original
    assert not paths.record_path().with_name("setup.yaml.bak").exists()


def test_reset_on_a_corrupt_record_refuses_too(capsys):
    original = b"- not a mapping\n"
    paths.record_path().write_bytes(original)
    assert main(["reset", "profile"]) == 1
    assert paths.record_path().read_bytes() == original


def test_rechoosing_the_profile_on_a_corrupt_record_backs_it_up_and_selects_it(
        capsys, tmp_path):
    from estimating_tools.profiles.loader import select
    chosen = tmp_path / "outside" / "acme"
    chosen.mkdir(parents=True)
    (chosen / "profile.yaml").write_text("name: Acme\n")
    other = paths.profiles_root() / "a"   # the only profile under the root: never guessed
    other.mkdir(parents=True)
    (other / "profile.yaml").write_text("name: Other Firm\n")
    original = b"steps: [unclosed\n"
    paths.record_path().write_bytes(original)
    capsys.readouterr()
    assert main(["done", "profile", "--path", str(chosen)]) == 0
    out = capsys.readouterr().out
    bak = paths.record_path().with_name("setup.yaml.bak")
    assert bak.read_bytes() == original and str(bak) in out
    assert select({}).dirs == [chosen.resolve()]


def test_a_readable_record_makes_no_backup(capsys):
    assert main(["skip", "cost_codes"]) == 0
    assert main(["skip", "rates"]) == 0
    assert not paths.record_path().with_name("setup.yaml.bak").exists()
    assert "backed up" not in capsys.readouterr().out


def test_format_pack_done_with_no_pack_in_use_is_a_mismatch(capsys):
    _default_profile()   # a profile that names no estimating.format
    assert main(["done", "format_pack", "--path", "/tmp/somewhere"]) == 0
    row = _rows(_status_json(capsys))["format_pack"]
    assert row["state"] == "done"
    assert "names no format pack" in row["mismatch"]
    assert "scaffold, apply-takeoff and scaffold-save will refuse" in row["mismatch"]


def test_a_detected_profile_wins_over_a_recorded_defer(capsys):
    """Detection wins for the profile as it does for the format pack (#546 review)."""
    d = _default_profile()
    assert main(["defer", "profile"]) == 0
    row = _rows(_status_json(capsys))["profile"]
    assert row["state"] == "detected"
    assert str(d) in row["detail"]


def test_a_format_pack_that_cannot_be_checked_says_so(monkeypatch):
    """A missing format_pack module is 'cannot check', not 'no pack named' (#546 review)."""
    import sys
    from estimating_tools.setup import detect as detect_mod
    monkeypatch.setitem(sys.modules, "estimating_tools.estimate_spec.format_pack", None)
    pack, err = detect_mod._format_pack(None)
    assert pack is None
    assert err and err.startswith("cannot check the format pack")
