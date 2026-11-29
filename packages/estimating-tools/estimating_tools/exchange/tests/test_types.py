from __future__ import annotations

from typing import get_args

import pytest

from estimating_tools.exchange.types import (ApplyResult, BookFacts, NotYet, PatchReport,
                                             ReadResult, Verdict)


def test_verdict_values_match_the_navigator_stamp_kinds():
    assert set(get_args(Verdict)) == {"none", "ok", "newer", "bad"}


def test_apply_result_from_a_plan_dict():
    plan = {"request_id": "r-1", "replayed": False,
            "created": {"new:r1": "resource:41", "new:r2": "resource:42"},
            "versions": {"resource:41": "aaaa", "resource:42": "bbbb"},
            "deleted": [], "warnings": [], "totals": {"before": 1, "after": 2}}
    r = ApplyResult.from_plan(plan, dry_run=False)
    assert r.created == {"new:r1": ("resource", 41), "new:r2": ("resource", 42)}
    assert r.versions == {("resource", 41): "aaaa", ("resource", 42): "bbbb"}
    assert r.request_id == "r-1" and r.dry_run is False and r.replayed is False


def test_apply_result_tolerates_a_plan_without_versions():
    r = ApplyResult.from_plan({"created": {}, "deleted": [], "totals": {}}, dry_run=True)
    assert r.versions == {} and r.request_id is None


def test_read_result_is_one_or_the_other():
    with pytest.raises(ValueError):
        ReadResult(change_set={"ops": []}, problems=["x"])


def test_book_facts_defaults():
    f = BookFacts(path="x.xlsx")
    assert f.properties == {} and f.names == {} and f.sheets == []


def test_not_yet_is_an_exception_with_a_message():
    with pytest.raises(NotYet, match="fieldbook"):
        raise NotYet("fieldbook reads back through est-estimate read-back until roadmap 1.11")


def test_patch_report_counts():
    r = PatchReport(cells_written=3, rows_tagged=2, baseline_replaced=True)
    assert r.text() == "2 row(s) tagged, 3 cell(s) written, baseline replaced"
    assert r.problems == []


def test_patch_report_lists_what_was_not_written_like_a_change_sets_notes():
    r = PatchReport(cells_written=3, rows_tagged=2, baseline_replaced=True,
                    problems=["Crews rows 6-7: crew A's member rows could not be matched to "
                              "BidSheet.ai's -- rebuild the book from BidSheet.ai",
                              "Cost Report row 9: x -- rebuild the book from BidSheet.ai"])
    assert r.text().splitlines() == [
        "2 row(s) tagged, 3 cell(s) written, baseline replaced",
        "",
        "Not written:",
        "  Crews rows 6-7: crew A's member rows could not be matched to BidSheet.ai's -- "
        "rebuild the book from BidSheet.ai",
        "  Cost Report row 9: x -- rebuild the book from BidSheet.ai"]


def test_apply_result_names_a_malformed_ref():
    with pytest.raises(ValueError, match="resource"):
        ApplyResult.from_plan({"created": {"new:r1": "resource"}}, dry_run=False)
    with pytest.raises(ValueError, match="resource:abc"):
        ApplyResult.from_plan({"created": {"new:r1": "resource:abc"}}, dry_run=False)


def test_read_result_states():
    assert ReadResult(change_set={"ops": []}).refused is False
    assert ReadResult(problems=["x"]).refused is True
    with pytest.raises(ValueError):
        ReadResult()


@pytest.mark.parametrize("key,bad", [("created", ["a"]), ("versions", "x"), ("totals", 3),
                                     ("deleted", {"a": 1}), ("warnings", "w")])
def test_apply_result_refuses_a_malformed_plan_shape_with_a_value_error(key, bad):
    with pytest.raises(ValueError, match=key):
        ApplyResult.from_plan({key: bad}, dry_run=True)


def test_change_set_protocol_is_what_the_cli_touches():
    from estimating_tools.exchange.types import ChangeSet
    from estimating_tools.exchange.reader.report import ChangeSet as HeavyBook
    cs = HeavyBook(estimate_id=1, estimate_v="v")
    assert isinstance(cs, ChangeSet)
    assert cs.as_json()["ops"] == [] and cs.text() == "no changes"

    class Bare:
        estimate_id = 1
        ops = []
        rows = []

    assert not isinstance(Bare(), ChangeSet)      # no text(), no as_json()


def test_build_refused_names_its_kind():
    from estimating_tools.exchange.types import BuildRefused
    exc = BuildRefused("style", "no such style pack")
    assert exc.kind == "style" and str(exc) == "no such style pack"
    with pytest.raises(ValueError):
        BuildRefused("colour", "x")


def test_refresh_report_says_what_was_written_or_why_not():
    from estimating_tools.exchange.types import Collision, RefreshReport

    clean = RefreshReport(dry_run=False, baseline_replaced=True, cells_written=3, rows_added=1,
                          written=["Cost Report row 9: line 'CAT 336' quantity 30 -> 32"])
    assert clean.clean
    assert clean.text().startswith("refreshed -- 3 cell(s), 1 row(s) added, 0 removed")
    c = Collision("Cost Report", 9, "line 'CAT 336' Quantity: BidSheet.ai 32, this book 31 "
                                    "(built with 30)")
    assert str(c).startswith("Cost Report row 9: line 'CAT 336' Quantity")
    assert str(Collision("Cost Report", None, "gone")) == "Cost Report: gone"
    blocked = RefreshReport(dry_run=False, baseline_replaced=False, collisions=[c],
                            structural=["item Z9 was added in BidSheet.ai -- rebuild"])
    assert not blocked.clean
    text = blocked.text()
    assert "nothing written" in text and str(c) in text and "Needs a rebuild" in text
    current = RefreshReport(dry_run=False, baseline_replaced=False, current=True)
    assert current.text().startswith("the book is current")


def test_patch_report_lists_its_notes_last():
    from estimating_tools.exchange.types import PatchReport

    report = PatchReport(cells_written=1, rows_tagged=1, baseline_replaced=True,
                         notes=["Checks row 25: no figure now"])
    assert report.text().endswith("Notes:\n  Checks row 25: no figure now")


# ---- created ids as BidSheet.ai sends them ----------------------------------

def _scenarios():
    from pathlib import Path
    for parent in Path(__file__).resolve().parents:
        found = parent / "docs" / "estimate-exchange-contract" / "scenarios"
        if found.is_dir():
            return sorted(found.glob("*.plan.json"))
    return []


def _with_real_ids(plan: dict) -> tuple[dict, dict]:
    """The golden plan with its normalised ``created`` values (each the row's
    kind) put back as the integer ids BidSheet.ai sends, and what they mean."""
    want, created = {}, {}
    for n, (key, kind) in enumerate(sorted(plan["created"].items()), start=501):
        created[key], want[key] = n, (kind, n)
    return {**plan, "created": created}, want


@pytest.mark.parametrize("path", _scenarios(), ids=lambda p: p.name)
def test_a_real_plans_integer_ids_read_with_their_kinds(path):
    import json
    plan, want = _with_real_ids(json.loads(path.read_text(encoding="utf-8")))
    assert ApplyResult.from_plan(plan, dry_run=True).created == want


def test_the_golden_scenarios_were_found_and_cover_every_kind_of_created_key():
    import json
    kinds = {v for p in _scenarios()
             for v in json.loads(p.read_text(encoding="utf-8"))["created"].values()}
    assert {"activity", "resource", "crew"} <= kinds


def test_integer_ids_take_the_kind_of_the_op_that_made_them():
    plan = {"ops": [{"index": 0, "op": "activity.create", "ref": "new:a1"},
                    {"index": 1, "op": "step.add", "ref": "new:s1"},
                    {"index": 2, "op": "resource.create", "ref": "new:r1"},
                    {"index": 3, "op": "resource.update", "ref": "new:r1"}],
            "created": {"new:a1": 504, "new:s1": 77, "new:r1": "41",
                        "crew:12": 90, "crew_member:7": 301}}
    assert ApplyResult.from_plan(plan, dry_run=False).created == {
        "new:a1": ("activity", 504), "new:s1": ("step", 77), "new:r1": ("resource", 41),
        "crew:12": ("crew", 90), "crew_member:7": ("member", 301)}


def test_a_forked_crew_s_token_is_a_crew():
    """``crew.fork`` (1.5) defines its token in its fields; the plan names the
    copy as the fork's ``after.crew_id``."""
    plan = {"ops": [{"index": 0, "op": "crew.fork", "ref": 1,
                     "before": {"activity_id": 1, "crew_id": 1},
                     "after": {"activity_id": 1, "crew_id": 88}},
                    {"index": 1, "op": "activity.set_crew", "ref": 6}],
            "created": {"new:c1": 88}}
    assert ApplyResult.from_plan(plan, dry_run=False).created == {"new:c1": ("crew", 88)}


@pytest.mark.parametrize("created,match", [
    ({"new:x9": 5}, "new:x9"),            # no op names the token
    ({"new:r1": True}, "True"),           # a bool is not an id
    ({"new:r1": 4.5}, "4.5"),
])
def test_an_id_whose_kind_or_value_cannot_be_read_is_refused(created, match):
    plan = {"ops": [{"index": 0, "op": "resource.create", "ref": "new:r1"}], "created": created}
    with pytest.raises(ValueError, match=match):
        ApplyResult.from_plan(plan, dry_run=False)
