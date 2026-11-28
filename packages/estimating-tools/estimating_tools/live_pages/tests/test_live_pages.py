"""Contract tests for the live pages published as claude.ai artifacts.

Each page runs in a viewer we cannot drive from CI, so these pin what would
otherwise only fail in front of an estimator:

* the manifest's tools and the tools the page calls are the same set
  (a call outside the manifest rejects ``not_in_manifest`` at view time; a
  declared tool the page never calls asks the viewer for access it never uses);
* connector data reaches the DOM only as text, never as markup;
* Save goes through the exchange contract's apply: every op carries its row's
  ``v``, a dry run comes before the commit, and the commit and any retry reuse
  the preview's ops and ``request_id`` (same id + same ops is replayed by
  BidSheet.ai, never applied twice);
* the connector name is the only thing rendering changes, and it cannot
  break out of its JS string.
"""
from __future__ import annotations

import json
import re

import pytest

from estimating_tools.live_pages import (
    DEFAULT_SERVER,
    PAGES,
    SERVER_PLACEHOLDER,
    LivePageError,
    capabilities,
    publish_plan,
    render_page,
    template_text,
)
from estimating_tools.live_pages.cli import main

_CALL = re.compile(r"\b(?:callTool|watchTool)\(\s*SERVER\s*,\s*\"([A-Za-z0-9_.\-]+)\"")
_ANY_CALL = re.compile(r"\b(?:callTool|watchTool)\(")
_MARKUP_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function")


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_calls_exactly_the_declared_tools(name):
    text = template_text(name)
    called = set(_CALL.findall(text))
    assert called, "no connector calls found: the pattern no longer matches the template"
    # Every call goes through SERVER with a literal tool name, or the set above is incomplete.
    assert len(_ANY_CALL.findall(text)) == len(_CALL.findall(text))
    assert called == set(PAGES[name].tools)


@pytest.mark.parametrize("name", sorted(PAGES))
def test_page_never_writes_markup(name):
    text = template_text(name)
    found = [s for s in _MARKUP_SINKS if s in text]
    assert not found, f"connector data must be set with textContent; found {found}"


def test_estimate_review_applies_through_the_contract():
    text = template_text("estimate-review")
    assert "bulk_update_estimate_items" not in text
    build = text[text.index("function buildOps()"):text.index("function apply(dryRun)")]
    assert 'op: "item.update"' in build and "v: byId.get(id).v" in build
    apply = text[text.index("function apply(dryRun)"):text.index("// A refused set")]
    for arg in ("ops: plan.ops", "dry_run: dryRun", "request_id: plan.requestId",
                "contract_version: plan.contractVersion"):
        assert arg in apply
    review = text[text.index("async function review()"):text.index("async function save()")]
    assert "requestId: newRequestId()" in review and "await apply(true)" in review
    save = text[text.index("async function save()"):text.index("function pickFromHash()")]
    assert "await apply(false)" in save
    # The commit never mints a new id or rebuilds the ops: a retry must replay.
    assert "newRequestId" not in save and "buildOps" not in save


@pytest.mark.parametrize("name", sorted(PAGES))
def test_render_fills_the_server_once(name):
    assert template_text(name).count(SERVER_PLACEHOLDER) == 1
    html = render_page(name, "BidSheet.ai")
    assert "__BIDMANAGER_SERVER__" not in html
    assert 'const SERVER = "BidSheet.ai";' in html
    assert html.startswith("<title>")


@pytest.mark.parametrize("bad", ['bid"manager', "bid\\x", "<script>", "", "a" * 65, "bid\nmanager", " lead"])
def test_render_refuses_names_that_could_escape_the_string(bad):
    with pytest.raises(LivePageError):
        render_page("estimate-review", bad)


def test_unknown_page():
    with pytest.raises(LivePageError, match="known: estimate-review"):
        render_page("nope")


def test_capabilities_match_the_tools():
    caps = capabilities("estimate-review")
    assert caps == {"mcp": {"servers": [{"server": DEFAULT_SERVER,
                                         "tools": list(PAGES["estimate-review"].tools)}]}}


def test_publish_plan_writes_the_page(tmp_path):
    out = tmp_path / "bid" / "estimate-review.html"
    plan = publish_plan("estimate-review", out)
    assert out.read_text(encoding="utf-8") == render_page("estimate-review")
    assert plan["file_path"] == str(out.resolve())
    assert plan["title"] == "Estimate Review Desk"
    assert plan["icon"] == "ledger"
    assert plan["deep_link"] == "#estimate-{id}"


def test_cli_render_prints_the_plan(tmp_path, capsys):
    out = tmp_path / "page.html"
    assert main(["render", "estimate-review", "--out", str(out), "--server", "bidmanager"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["capabilities"]["mcp"]["servers"][0]["server"] == "bidmanager"
    assert out.exists()


def test_cli_render_refuses_a_bad_server(tmp_path, capsys):
    assert main(["render", "estimate-review", "--out", str(tmp_path / "p.html"), "--server", 'x"y']) == 1
    assert "not a plain display name" in capsys.readouterr().err


def test_cli_render_wants_html(tmp_path):
    assert main(["render", "estimate-review", "--out", str(tmp_path / "p.txt")]) == 2


def test_cli_list(capsys):
    assert main(["list"]) == 0
    names = [json.loads(line)["name"] for line in capsys.readouterr().out.splitlines()]
    assert names == sorted(PAGES)
