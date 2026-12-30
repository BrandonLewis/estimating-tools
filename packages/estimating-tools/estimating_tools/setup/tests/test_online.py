"""Roadmap 2.2's client side: tenancy first, then the sync, cache and payload."""
import json

import pytest
import yaml

from estimating_tools.profiles.loader import load
from estimating_tools.setup import online, paths, record
from estimating_tools.setup.cli import main

ACME, OTHER, PLATFORM = 11, 22, 1


def _orgs(*rows):
    return {"user": {"id": 5, "username": "me"}, "organizations": list(rows)}


def _org(org_id, name, role="estimator", active=True, platform=False):
    return {"organization_id": org_id, "name": name, "role": role, "is_active": active,
            "is_personal": False, "is_platform": platform}


MINE = _orgs(_org(ACME, "Acme Paving"), _org(PLATFORM, "Platform", platform=True))


def _file(tmp_path, name, data):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _profile(text="name: Acme\n"):
    d = paths.profiles_root() / "acme"
    d.mkdir(parents=True)
    (d / "profile.yaml").write_text(text, encoding="utf-8")
    record.mark("profile", "done", path=str(d))
    return d


# --- choosing the organization -------------------------------------------

def test_the_only_active_non_platform_membership_is_chosen():
    assert online.choose(MINE)["organization_id"] == ACME


def test_several_memberships_need_an_explicit_choice():
    both = _orgs(_org(ACME, "Acme Paving"), _org(OTHER, "Other Co"))
    with pytest.raises(online.TenancyError, match="several"):
        online.choose(both)
    assert online.choose(both, OTHER)["organization_id"] == OTHER


def test_an_id_that_is_not_an_active_membership_is_refused():
    with pytest.raises(online.TenancyError, match="not one of your active"):
        online.choose(MINE, OTHER)
    lapsed = _orgs(_org(ACME, "Acme Paving", active=False))
    with pytest.raises(online.TenancyError):
        online.choose(lapsed, ACME)


def test_org_verb_records_only_a_membership(tmp_path):
    assert main(["org", "--memberships", _file(tmp_path, "m.json", MINE), "--id", str(OTHER)]) == 1
    assert "organization_id" not in record.read_record()[0]
    assert main(["org", "--memberships", _file(tmp_path, "m.json", MINE)]) == 0
    rec = record.read_record()[0]
    assert (rec["organization_id"], rec["organization_name"]) == (ACME, "Acme Paving")


# --- the platform organization (#580) -------------------------------------

def test_naming_the_platform_org_is_refused_without_allow_platform(tmp_path, capsys):
    with pytest.raises(online.TenancyError, match="platform organization, not a firm"):
        online.choose(MINE, PLATFORM)
    m = _file(tmp_path, "m.json", MINE)
    assert main(["org", "--memberships", m, "--id", str(PLATFORM)]) == 1
    err = capsys.readouterr().err
    assert "platform organization, not a firm" in err and "--allow-platform" in err
    assert "organization_id" not in record.read_record()[0]


def test_allow_platform_records_it_and_its_writes_pass(tmp_path):
    m = _file(tmp_path, "m.json", MINE)
    assert main(["org", "--memberships", m, "--id", str(PLATFORM), "--allow-platform"]) == 0
    rec = record.read_record()[0]
    assert (rec["organization_id"], rec["organization_allow_platform"]) == (PLATFORM, True)
    assert online.require_member(rec, MINE)["organization_id"] == PLATFORM
    assert main(["check-org", "--memberships", m]) == 0
    # choosing a firm afterwards clears the flag
    assert main(["org", "--memberships", m, "--id", str(ACME)]) == 0
    assert "organization_allow_platform" not in record.read_record()[0]


def test_a_recorded_platform_org_without_the_flag_refuses_every_write(tmp_path, capsys):
    """Recorded before #580, or by hand: the fresh list says it is the
    platform organization, so every write verb refuses."""
    record.set_organization(PLATFORM, "Platform")
    m = _file(tmp_path, "m.json", MINE)
    online_rec = _file(tmp_path, "online.json", {"saved": False, "steps": {}})
    row = _file(tmp_path, "row.json", {"organization_id": PLATFORM, "revision": 3, "name": "P"})
    for argv in (["check-org"], ["sync", "--online", online_rec], ["cache-profile", "--row", row],
                 ["profile-payload", "--row", row]):
        assert main([argv[0], "--memberships", m, *argv[1:]]) == 1, argv
        assert "platform organization, not a firm" in capsys.readouterr().err, argv


def test_allow_platform_does_not_reach_another_firm():
    """The flag is about the platform org only: it never admits a non-member."""
    with pytest.raises(online.TenancyError, match="not one of your active"):
        online.choose(MINE, OTHER, allow_platform=True)


# --- the re-check before every write ---------------------------------------

def test_a_stored_org_missing_from_the_list_refuses_every_write(tmp_path, capsys):
    record.set_organization(ACME, "Acme Paving")
    gone = _file(tmp_path, "gone.json", _orgs(_org(OTHER, "Other Co")))
    online_rec = _file(tmp_path, "online.json", {"saved": False, "steps": {}})
    row = _file(tmp_path, "row.json", {"revision": 3, "name": "Acme"})
    for argv in (["check-org", "--memberships", gone],
                 ["sync", "--memberships", gone, "--online", online_rec],
                 ["cache-profile", "--memberships", gone, "--row", row],
                 ["profile-payload", "--memberships", gone, "--row", row]):
        assert main(argv) == 1, argv
        err = capsys.readouterr().err
        assert "no longer one of yours" in err and "not switched" in err
    # never falls back to the organization that is in the list
    assert record.read_record()[0]["organization_id"] == ACME


def test_an_inactive_membership_refuses_and_no_org_recorded_refuses():
    with pytest.raises(online.TenancyError, match="not active"):
        online.require_member({"organization_id": ACME},
                              _orgs(_org(ACME, "Acme Paving", active=False)))
    with pytest.raises(online.TenancyError, match="no BidSheet.ai organization is recorded"):
        online.require_member({}, MINE)


def test_a_role_that_cannot_write_gets_no_profile_payload(tmp_path):
    record.set_organization(ACME, "Acme Paving")
    viewer = _file(tmp_path, "v.json", _orgs(_org(ACME, "Acme Paving", role="viewer")))
    row = _file(tmp_path, "row.json", {"revision": 3})
    assert main(["profile-payload", "--memberships", viewer, "--row", row]) == 1
    assert main(["check-org", "--memberships", viewer]) == 0  # its own record is still writable
    assert main(["check-org", "--memberships", viewer, "--profile-write"]) == 1


# --- the mirror never sends another user's data -----------------------------

def test_the_mirror_pushes_own_newer_steps_without_user_id_or_path():
    local = {"steps": {
        "profile": {"state": "done", "at": "2026-12-27T10:00:00Z", "path": "/opt/acme-profile"},
        "rates": {"state": "skipped", "at": "2026-12-20T00:00:00Z", "note": "later"},
        "cost_codes": {"state": "done", "at": "2026-12-01T00:00:00Z", "origin": "online"}}}
    remote = {"steps": {
        "rates": {"state": "done", "at": "2026-12-26T00:00:00Z", "source": "import"},
        "directory": {"state": "deferred", "at": "2026-12-25T00:00:00Z"}}}
    plan = online.plan_sync(local, remote, ACME)
    assert [c["step"] for c in plan["push"]] == ["profile"]
    for call in plan["push"]:
        assert "user_id" not in call and "path" not in call
        assert call["organization_id"] == ACME and call["surface"] == "local"
    assert set(plan["pull"]) == {"rates", "directory"}  # cost_codes came from online: not re-sent


def test_sync_applies_pulls_marked_online_and_never_a_profile_dir(tmp_path, capsys):
    record.set_organization(ACME, "Acme Paving")
    remote = {"steps": {"profile": {"state": "done", "at": "2027-01-01T00:00:00Z",
                                    "path": "/elsewhere/acme"}}}
    assert main(["sync", "--memberships", _file(tmp_path, "m.json", MINE),
                 "--online", _file(tmp_path, "o.json", remote)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["push"] == [] and out["pulled"] == ["profile"]
    rec = record.read_record()[0]
    assert rec["steps"]["profile"]["origin"] == "online"
    assert "path" not in rec["steps"]["profile"] and "profile_dir" not in rec


# --- org-keyed caches -------------------------------------------------------

ROW = {"revision": 4, "name": "Acme Paving", "argot": {"spec_note": "Std Spec"},
       "naming": {}, "house_rules": ["UPG: unit price governs Exceptions: lump sums"],
       "waste_factors": {"wall_concrete": 0.15, "bad": 1.5}, "format_pack_name": "fieldbook"}


def test_a_cache_for_another_org_is_ignored_by_the_loader():
    d = _profile("name: Acme\n")
    record.set_organization(ACME, "Acme Paving")
    (d / "server.yaml").write_text(yaml.safe_dump(
        {"organization_id": OTHER, "revision": 9, "profile": {"argot": {"spec_note": "LEAK"}}}))
    assert "argot" not in load().data
    (d / "server.yaml").write_text(yaml.safe_dump(
        {"revision": 9, "profile": {"argot": {"spec_note": "LEAK"}}}))  # no id at all
    assert "argot" not in load().data


def test_cache_profile_caches_for_the_recorded_org_and_the_loader_uses_it(tmp_path, capsys):
    d = _profile("name: Acme (local pin)\n")
    record.set_organization(ACME, "Acme Paving")
    m = _file(tmp_path, "m.json", MINE)
    assert main(["cache-profile", "--memberships", m, "--row", _file(tmp_path, "r.json", ROW)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["written"] and any("bad" in n for n in result["notes"])
    data = load().data
    assert data["name"] == "Acme (local pin)"  # profile.yaml pins over the server
    assert data["argot"]["spec_note"] == "Std Spec"
    assert data["estimating"]["waste_factors"] == {"wall_concrete": 1.15}
    assert data["house_rules"] == [{"name": "UPG", "rule": "unit price governs",
                                    "exceptions": "lump sums"}]
    assert main(["status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["pinned"] == ["name"] and status["server_profile"]["revision"] == 4
    # a row stamped for another org is refused, and the cache stays as it was
    other = _file(tmp_path, "x.json", {**ROW, "organization_id": OTHER, "revision": 99})
    assert main(["cache-profile", "--memberships", m, "--row", other]) == 1
    assert yaml.safe_load((d / "server.yaml").read_text())["revision"] == 4


def test_revision_zero_and_older_rows_write_no_cache(tmp_path):
    d = tmp_path
    assert not online.write_cache(d, {"revision": 0}, ACME)["written"]
    assert not (d / "server.yaml").exists()
    assert online.write_cache(d, {"revision": 5}, ACME)["written"]
    assert not online.write_cache(d, {"revision": 5}, ACME)["written"]
    assert online.write_cache(d, {"revision": 6}, ACME)["written"]
    # another org's cache in the same place is never read as this one's
    assert online.read_cache(d, OTHER) is None


# --- profile writes -----------------------------------------------------------

LOCAL = {"name": "Acme Paving", "house_rules": [{"name": "UPG", "rule": "unit price governs"}],
         "estimating": {"waste_factors": {"wall_concrete": 1.15, "riprap": 2.5}}}


def test_only_changed_fields_are_sent_and_waste_is_converted():
    org = _org(ACME, "Acme Paving")
    row = {"revision": 3, "name": "Acme Paving", "house_rules": [], "waste_factors": {}}
    p = online.profile_payload(LOCAL, row, org)
    assert p["arguments"] == {"organization_id": ACME,
                              "house_rules": ["UPG: unit price governs"],
                              "waste_factors": {"wall_concrete": 0.15}}
    assert any("riprap" in n for n in p["notes"])  # 2.5 can't be sent, stays local
    assert "user_id" not in p["arguments"]
    only = online.profile_payload(LOCAL, row, org, fields=["house_rules"])
    assert set(only["arguments"]) == {"organization_id", "house_rules"}


def test_seeding_a_never_saved_profile_needs_the_named_org():
    org = _org(ACME, "Acme Paving")
    with pytest.raises(online.TenancyError, match="--seed-org 11"):
        online.profile_payload(LOCAL, {"revision": 0}, org)
    with pytest.raises(online.TenancyError):
        online.profile_payload(LOCAL, {"revision": 0}, org, seed_org=OTHER)
    seeded = online.profile_payload(LOCAL, {"revision": 0}, org, seed_org=ACME)
    assert seeded["arguments"]["organization_id"] == ACME


def test_house_rules_round_trip():
    rules = [{"name": "UPG", "rule": "unit price governs", "exceptions": "lump sums"},
             {"name": "Mob", "rule": "mob is 5%"}]
    assert online.rules_from_server(online.rules_to_server(rules)) == rules
    assert online.rules_from_server(["no colon here"]) == [{"name": "rule 1", "rule": "no colon here"}]


def test_waste_factors_convert_both_ways():
    assert online.waste_to_server({"a": 1.15})[0] == {"a": 0.15}
    assert online.waste_from_server({"a": 0.15})[0] == {"a": 1.15}
    assert online.waste_from_server({"a": 1.0, "b": -0.1})[0] == {}
