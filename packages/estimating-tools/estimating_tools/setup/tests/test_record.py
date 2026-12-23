import json
import os
from pathlib import Path

import pytest
import yaml

from estimating_tools.setup import paths, record
from estimating_tools.setup.record import (
    STEPS, UnknownStepError, mark, read_record, recorded_profile_dir, reset,
    write_record)

EMPTY = {"version": 1, "surface": "local", "steps": {}}


def test_no_file_reads_as_empty_without_a_problem():
    rec, problem = read_record()
    assert rec == EMPTY
    assert problem is None


def test_done_skip_defer_round_trip_as_distinct_states():
    mark("rates", "done", source="x.xlsx")
    mark("directory", "skipped", note="later")
    mark("assemblies", "deferred")
    rec, problem = read_record()
    assert problem is None
    assert {s: rec["steps"][s]["state"] for s in rec["steps"]} == {
        "rates": "done", "directory": "skipped", "assemblies": "deferred"}
    assert rec["steps"]["rates"]["source"] == "x.xlsx"
    assert rec["steps"]["directory"]["note"] == "later"
    assert rec["steps"]["rates"]["at"].endswith("Z")


def test_steps_are_in_the_documented_order():
    assert STEPS == ("profile", "cost_codes", "rates", "directory",
                     "assemblies", "historicals", "format_pack", "first_bid")


def test_profile_done_records_an_absolute_profile_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "acme").mkdir()
    rec = mark("profile", "done", path="acme")
    assert rec["profile_dir"] == str((tmp_path / "acme").resolve())
    assert rec["steps"]["profile"]["path"] == rec["profile_dir"]
    assert recorded_profile_dir(read_record()[0]) == (tmp_path / "acme").resolve()


def test_reset_clears_one_step_and_profile_dir(tmp_path):
    mark("profile", "done", path=str(tmp_path))
    mark("rates", "done")
    rec = reset("profile")
    assert "profile" not in rec["steps"] and "profile_dir" not in rec
    assert "rates" in read_record()[0]["steps"]


def test_an_unknown_step_is_refused_by_name():
    with pytest.raises(UnknownStepError, match="bogus") as ei:
        mark("bogus", "done")
    assert "first_bid" in str(ei.value)
    with pytest.raises(UnknownStepError, match="bogus"):
        reset("bogus")


def test_an_unknown_state_is_refused():
    with pytest.raises(ValueError, match="maybe"):
        mark("rates", "maybe")


def test_an_unreadable_record_is_reported_not_fatal():
    paths.home().mkdir(parents=True, exist_ok=True)
    paths.record_path().write_text(":\n- [", encoding="utf-8")
    rec, problem = read_record()
    assert rec == EMPTY
    assert problem


def test_a_non_mapping_record_is_reported_not_fatal():
    paths.home().mkdir(parents=True, exist_ok=True)
    paths.record_path().write_text("- a\n- b\n", encoding="utf-8")
    rec, problem = read_record()
    assert rec == EMPTY
    assert problem


def test_a_hand_edited_record_keeps_unknown_keys_on_write():
    paths.home().mkdir(parents=True, exist_ok=True)
    paths.record_path().write_text(yaml.safe_dump({
        "version": 1, "surface": "local", "custom": 1,
        "steps": {"extra": {"state": "odd"}, "rates": "not-a-mapping",
                  "directory": {"state": "perhaps"}}}), encoding="utf-8")
    rec, problem = read_record()
    assert problem and "extra" in problem
    mark("profile", "done")
    on_disk = yaml.safe_load(paths.record_path().read_text(encoding="utf-8"))
    assert on_disk["custom"] == 1
    assert on_disk["steps"]["extra"] == {"state": "odd"}
    assert on_disk["steps"]["rates"] == "not-a-mapping"
    assert on_disk["steps"]["directory"] == {"state": "perhaps"}
    assert on_disk["steps"]["profile"]["state"] == "done"


def test_the_write_is_atomic(monkeypatch):
    mark("rates", "done")
    before = paths.record_path().read_bytes()

    def boom(*a, **k):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        mark("directory", "done")
    assert paths.record_path().read_bytes() == before
    assert not list(paths.home().glob("*.tmp"))
    assert not list(paths.home().glob(".*.tmp"))


def test_a_tilde_path_is_expanded_on_read(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    rec = dict(EMPTY, profile_dir="~/firm")
    write_record(rec)
    got = recorded_profile_dir(read_record()[0])
    assert got == tmp_path / "firm"
    assert recorded_profile_dir(EMPTY) is None


def test_the_record_lives_under_the_runtime_home_and_survives_a_runtime_change():
    home = paths.home()
    assert paths.record_path() == home / "setup.yaml"
    assert paths.profiles_root() == home / "profiles"
    state = home / "state.json"
    home.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"version": "0.1.1"}), encoding="utf-8")
    mark("rates", "done")
    before = paths.record_path().read_bytes()
    state.write_text(json.dumps({"version": "0.1.2"}), encoding="utf-8")
    assert paths.record_path().read_bytes() == before
    assert read_record()[0]["steps"]["rates"]["state"] == "done"


def test_home_defaults_to_dot_estimating(monkeypatch, tmp_path):
    monkeypatch.delenv(paths.HOME_ENV)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert paths.home() == Path(tmp_path) / ".estimating"


def test_a_non_utf8_record_is_unreadable_not_a_crash():
    """Bytes that are not UTF-8 are reported like any unreadable record (#546 review)."""
    paths.record_path().parent.mkdir(parents=True, exist_ok=True)
    paths.record_path().write_bytes(b"steps:\n  profile: {state: done}\n\xff\xfe\x00bad\n")
    rec, problem, unreadable = record.read_record_checked()
    assert rec == EMPTY and unreadable
    assert "not UTF-8" in problem
    assert read_record() == (EMPTY, problem)


def test_the_suite_never_touches_the_real_runtime_home():
    """The package conftest points the runtime home at a temp dir, so no test here can
    read or overwrite a developer's real ~/.estimating/setup.yaml (#546 review)."""
    real = Path(os.path.expanduser("~")) / ".estimating"
    assert paths.home() != real
    assert real not in paths.record_path().parents
