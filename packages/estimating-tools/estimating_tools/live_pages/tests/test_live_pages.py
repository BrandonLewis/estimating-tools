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
import shutil
import subprocess

import pytest

from estimating_tools import live_pages as lp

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
@pytest.mark.parametrize("rendered", [False, True])
def test_page_calls_exactly_the_declared_tools(name, rendered):
    text = render_page(name) if rendered else template_text(name)
    called = set(_CALL.findall(text))
    assert called, "no connector calls found: the pattern no longer matches the template"
    # Every call goes through SERVER with a literal tool name, or the set above is incomplete.
    assert len(_ANY_CALL.findall(text)) == len(_CALL.findall(text))
    assert called == set(PAGES[name].tools)


@pytest.mark.parametrize("name", sorted(PAGES))
@pytest.mark.parametrize("rendered", [False, True])
def test_page_never_writes_markup(name, rendered):
    text = render_page(name) if rendered else template_text(name)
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
    with pytest.raises(LivePageError, match="known: estimate-review, estimate-schedule"):
        render_page("nope")


def test_capabilities_match_the_tools():
    caps = capabilities("estimate-review")
    assert caps == {"mcp": {"servers": [{"server": DEFAULT_SERVER,
                                         "tools": list(PAGES["estimate-review"].tools)}]}}


def test_capabilities_downloads_only_for_the_schedule_page():
    assert capabilities("estimate-review") == {"mcp": {"servers": [
        {"server": DEFAULT_SERVER, "tools": list(PAGES["estimate-review"].tools)}]}}
    caps = capabilities("estimate-schedule")
    assert caps["downloads"] is True
    assert caps["mcp"]["servers"][0]["tools"] == [
        "list_estimates", "get_estimate_workbook", "apply_estimate_workbook_changes"]
    assert set(caps) == {"mcp", "downloads"}


def test_review_desk_renders_byte_identically_to_its_template():
    assert render_page("estimate-review") == template_text("estimate-review").replace(
        SERVER_PLACEHOLDER, json.dumps(DEFAULT_SERVER))


def test_schedule_page_inlines_the_engine():
    html = render_page("estimate-schedule")
    assert "const ScheduleEngine = (() =>" in html
    assert "/*__INLINE:" not in html
    assert "export " not in html
    engine = html.split("const ScheduleEngine = (() =>")[1].split("\n})();")[0]
    exposed = engine.split("return {")[-1]
    assert "roundHalfUp" in exposed and "forward" in exposed
    assert html.count("const ScheduleEngine") == 1


def _fake_pkg(monkeypatch, tmp_path, files, template):
    """Point the renderer at a temp package dir holding ``files``."""
    for fname, body in files.items():
        (tmp_path / fname).write_text(body, encoding="utf-8")
    (tmp_path / "t.html").write_text(template, encoding="utf-8")
    page = lp.LivePage(name="t", template="t.html", title="T", description="d", icon="i", tools=())
    monkeypatch.setitem(lp.PAGES, "t", page)
    monkeypatch.setattr(lp, "_package_dir", lambda: tmp_path)


_T = '<title>T</title>const SERVER = "__BIDMANAGER_SERVER__";\n/*__INLINE:m.js__*/'


def test_inliner_wraps_a_module(monkeypatch, tmp_path):
    _fake_pkg(monkeypatch, tmp_path, {"m.js": "export function a() {}\nexport const b = 1;\nfunction c() {}\n"}, _T)
    html = render_page("t")
    assert "const M = (() => {" in html and "return { a, b };" in html and "export " not in html


@pytest.mark.parametrize("body", [
    'import x from "./y.js";\nexport function a() {}',
    "export default function a() {}",
    "function a() {}\nexport { a };",
])
def test_inliner_refuses_unsupported_module_syntax(monkeypatch, tmp_path, body):
    _fake_pkg(monkeypatch, tmp_path, {"m.js": body}, _T)
    with pytest.raises(LivePageError):
        render_page("t")


def test_inliner_refuses_a_repeated_marker(monkeypatch, tmp_path):
    _fake_pkg(monkeypatch, tmp_path, {"m.js": "export function a() {}"}, _T + "\n/*__INLINE:m.js__*/")
    with pytest.raises(LivePageError, match="more than once"):
        render_page("t")


def test_inliner_refuses_a_missing_file(monkeypatch, tmp_path):
    _fake_pkg(monkeypatch, tmp_path, {}, _T)
    with pytest.raises(LivePageError, match="m.js"):
        render_page("t")


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_rendered_engine_block_runs_in_node(tmp_path):
    html = render_page("estimate-schedule")
    start = html.index("const ScheduleEngine = (() =>")
    end = html.index("})();", start) + len("})();")
    script = tmp_path / "engine.js"
    script.write_text(html[start:end] + '\nconsole.log(typeof ScheduleEngine.forward);\n', encoding="utf-8")
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "function"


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


# ---- the schedule page (Task 3: read and draw) ------------------------------

_SCHED = "estimate-schedule"


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_reads_live(rendered):
    text = render_page(_SCHED) if rendered else template_text(_SCHED)
    assert 'mcp.watchTool(SERVER, "list_estimates",' in text
    assert 'mcp.watchTool(SERVER, "get_estimate_workbook", { estimate_id: id, include: ["schedule"] },' in text
    # One read: no fallback to the pre-1.9 schedule tool.
    assert '"get_estimate_schedule"' not in text
    assert "refetchInterval: 120000" in text
    assert "estimate_id: 0" not in text
    # The null-mcp guard: no connector outside claude.ai means a notice, not a crash.
    assert 'window.claude.use("mcp")' in text and "if (!mcp)" in text
    assert "can't reach BidSheet.ai in this view" in text
    # The deep link, as the Review Desk does it.
    assert "/^#estimate-(\\d+)$/" in text and "history.replaceState" in text


def test_schedule_page_inlines_the_model_once():
    tpl = template_text(_SCHED)
    assert tpl.count("/*__INLINE:schedule_model.js__*/") == 1
    assert tpl.count("/*__INLINE:schedule_engine.js__*/") == 1
    html = render_page(_SCHED)
    assert html.count("const ScheduleModel = (() =>") == 1
    assert "modelFrom" in html.split("const ScheduleModel = (() =>")[1].split("})();")[0]
    assert 'ScheduleModel.modelFrom("workbook", ' in html
    assert 'modelFrom("schedule"' not in html.split("const ScheduleModel = (() =>")[1].split("})();", 1)[1]


def test_schedule_page_states_parity_and_where_float_comes_from():
    text = template_text(_SCHED)
    assert "This page's schedule differs from BidSheet.ai's for " in text
    assert "; showing BidSheet.ai's." in text
    assert "computed in this page" in text
    assert "ScheduleEngine.parity(" in text and "ScheduleModel.mismatches(" in text


def test_schedule_page_draws_extras_only_through_extras_of():
    text = template_text(_SCHED)
    assert "ScheduleModel.extrasOf(" in text
    # No slot reads its data key straight off the model.
    for key in ("windows", "stages", "nights", "scenario"):
        assert f"model.{key}" not in text and f'model["{key}"]' not in text


def test_schedule_page_keeps_the_review_desk_conventions():
    text = template_text(_SCHED)
    assert text.startswith("<title>Estimate Schedule</title>\n<meta name=\"claude:search\"")
    for code in ("needs_reauth", "server_not_connected", "selection_required", "not_in_manifest",
                 "approval_required", "blocked_by_policy", "server_unavailable", "tool_error"):
        assert f'case "{code}"' in text
    assert "prefers-color-scheme: dark" in text and ':root[data-theme="dark"]' in text
    assert "env(safe-area-inset-left" in text


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_names_no_project(rendered):
    text = (render_page(_SCHED) if rendered else template_text(_SCHED)).lower()
    # Spelled backwards so this guard does not trip scripts/deorg_scan.py itself.
    for word in (w[::-1] for w in ("7722b", "nruhc", "snartlac", "bnd")):
        assert word not in text, word


def test_schedule_page_says_when_only_the_page_sees_a_loop():
    text = template_text(_SCHED)
    assert "S.cycle && !S.built.server.cycle" in text
    assert "that BidSheet.ai doesn't report; the two disagree." in text


def test_schedule_page_colours_lanes_by_bid_item():
    text = template_text(_SCHED)
    assert "ScheduleModel.laneColour(lane.item_id)" in text


# ---- the schedule page (Task 4: editing, Undo and Copy changes) --------------


def test_schedule_page_inlines_the_changes_module_once():
    assert template_text(_SCHED).count("/*__INLINE:schedule_changes.js__*/") == 1
    html = render_page(_SCHED)
    assert html.count("const ScheduleChanges = (() =>") == 1
    block = html.split("const ScheduleChanges = (() =>")[1].split("\n})();")[0]
    for name in ("changeList", "changeSet", "markdown", "applyEdits", "refuseLinks"):
        assert name in block.split("return {")[-1], name


def _handler_blocks(text, anchor):
    """The bodies of every ``anchor ... });`` listener block in ``text``."""
    out, i = [], 0
    while (i := text.find(anchor, i)) != -1:
        end = text.index("\n  });", i)
        out.append((i, end))
        i = end
    return out


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_writes_the_clipboard_only_from_a_click(rendered):
    text = render_page(_SCHED) if rendered else template_text(_SCHED)
    uses = [m.start() for m in re.finditer(r"navigator\.clipboard", text)]
    assert len(uses) == 1, "one clipboard write, from the Copy changes click"
    assert text.count("navigator.clipboard.writeText(") == 1
    blocks = _handler_blocks(text, '$("copy").addEventListener("click", ')
    assert blocks and any(a < uses[0] < b for a, b in blocks)
    # A refusal is caught and shown in the page.
    copy = text[blocks[0][0]:blocks[0][1]]
    assert ".catch(" in copy or "catch (" in copy


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_uses_no_blocked_dialogs(rendered):
    text = render_page(_SCHED) if rendered else template_text(_SCHED)
    assert not re.search(r"(?<![\w.$])(?:window\.)?(?:confirm|alert|prompt)\(", text)


def test_schedule_page_says_why_a_start_cannot_move_without_an_anchor():
    text = template_text(_SCHED)
    assert "Moving a start needs a start date on the estimate in BidSheet.ai; durations and links can be edited." in text
    assert "S.built.canPin && S.built.model.anchor" in text


def test_schedule_page_keeps_200_undo_snapshots_and_an_in_page_reset():
    text = template_text(_SCHED)
    assert "UNDO_MAX = 200" in text
    assert "e.ctrlKey || e.metaKey" in text
    assert 'id="reset-confirm"' in text


def test_schedule_page_refuses_loops_through_the_engine():
    text = template_text(_SCHED)
    assert "ScheduleChanges.refuseLinks(" in text and "ScheduleEngine" in text
    assert "would make a loop" in text


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_schedule_page_script_parses(tmp_path):
    html = render_page(_SCHED)
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == 1
    path = tmp_path / "page.js"
    path.write_text(scripts[0], encoding="utf-8")
    out = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr


def test_schedule_page_shows_no_stale_dates_for_moved_activities():
    text = template_text(_SCHED)
    shown = text[text.index("function shownAll()"):text.index("function refresh()")]
    # A moved activity with no computed date shows "–", never the server's old date.
    assert "d ? d.start : seg.start_date" not in shown and "d ? d.end : seg.end_date" not in shown
    assert "start_date: d ? d.start : null" in shown
    # The finish (projectFinish, in schedule_changes.js) drops the date when a
    # moved activity has none; the node tests cover it.
    fin = text[text.index("function finishes()"):text.index("function summary()")]
    assert "ScheduleChanges.projectFinish(" in fin


def test_schedule_page_says_when_a_loop_cannot_be_checked():
    text = template_text(_SCHED)
    assert "this schedule already has a loop, so new links can't be checked for one until it's fixed" in text


def test_schedule_page_words_a_dropped_link_source_as_a_removed_link():
    text = template_text(_SCHED)
    assert "n.droppedLinks" in text
    assert "so the links you added from them were removed" in text


# ---- the schedule page (Task 5: Excel and PDF downloads) ---------------------


def test_schedule_page_inlines_the_export_module_once():
    assert template_text(_SCHED).count("/*__INLINE:schedule_export.js__*/") == 1
    html = render_page(_SCHED)
    assert html.count("const ScheduleExport = (() =>") == 1
    block = html.split("const ScheduleExport = (() =>")[1]
    exposed = re.search(r"\nreturn \{ ([^}]*) \};\n\}\)\(\);", block).group(1).split(", ")
    for name in ("xlsxBytes", "pdfBytes", "safeFilename"):
        assert name in exposed, name


def test_export_module_has_no_dom_calls():
    body = (lp._package_dir() / "schedule_export.js").read_text(encoding="utf-8")
    for word in (r"\bdocument\.", r"\bwindow\.", r"\bnavigator\.", r"\bBlob\(", "createObjectURL", "localStorage"):
        assert not re.search(word, body), word


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_saves_only_from_a_click(rendered):
    text = render_page(_SCHED) if rendered else template_text(_SCHED)
    # The capability comes through claude.use, and outsiders get null.
    assert 'window.claude.use("downloads")' in text
    assert text.count('use("downloads")') == 1
    uses = [m.start() for m in re.finditer(r"downloads\.save\(", text)]
    assert len(uses) == 1, "one save, from the download click"
    blocks = _handler_blocks(text, '$("downloads").addEventListener("click", ')
    assert blocks and all(any(a < u < b for a, b in blocks) for u in uses)
    body = text[blocks[0][0]:blocks[0][1]]
    # A refusal is caught and shown in the page, never thrown.
    assert "catch (" in body and "Download cancelled" in body
    # The bytes are built from the edited view at the click.
    assert "exportDoc()" in body
    assert "ScheduleExport.xlsxBytes(" in body and "ScheduleExport.pdfBytes(" in body
    assert "ScheduleExport.safeFilename(" in body


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_uses_no_blocked_download_paths(rendered):
    text = render_page(_SCHED) if rendered else template_text(_SCHED)
    assert ".print(" not in text
    assert not re.search(r"\bdownload\s*=", text)
    assert ".download =" not in text and "createObjectURL" not in text


def test_schedule_page_hides_downloads_without_the_capability():
    text = template_text(_SCHED)
    assert 'id="dl-xlsx"' in text and ">Download Excel<" in text
    assert 'id="dl-pdf"' in text and ">Download PDF<" in text
    assert "Downloads aren't available here." in text
    # The buttons live in the edit bar, which stays hidden until a schedule loads.
    bar = text[text.index('<section class="editbar" id="editbar" hidden>'):text.index("</section>", text.index('id="editbar"'))]
    assert 'id="downloads"' in bar and 'id="dl-none"' in bar
    assert '$("downloads").hidden = !downloads' in text
    assert '$("dl-none").hidden = Boolean(downloads)' in text


def test_schedule_page_colours_export_bars_from_the_one_palette():
    text = template_text(_SCHED)
    doc = text[text.index("function exportDoc()"):text.index("// ---- commit, Undo, Reset")]
    assert "ScheduleModel.laneColour(lane.item_id)" in doc
    assert "ScheduleModel.extrasOf(S.model)" in doc
    assert "ScheduleChanges.changeList(" in doc
    assert "read live" in doc
    body = (lp._package_dir() / "schedule_export.js").read_text(encoding="utf-8")
    assert "PALETTE" not in body and "laneColour" not in body


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_export_xlsx_opens_in_a_reader(tmp_path):
    """The workbook node writes opens with openpyxl (or, without it, zipfile)."""
    import base64
    import io
    import zipfile

    mod = (lp._package_dir() / "schedule_export.js").as_uri()
    script = tmp_path / "make.mjs"
    script.write_text(
        f"import {{ xlsxBytes, pdfBytes }} from {json.dumps(mod)};\n"
        "const act = (o) => ({ key: 'a', wbs: '01', item: '10', activity: 'Pour – deck', duration: 4,"
        " start: '2027-03-01', finish: '2027-03-04', float: -1.5, preds: '', edited: false, crit: true, colour: '#3b7dd8', ...o });\n"
        "const doc = { title: 'T', subtitle: 's', exportedAt: '2027-01-01 08:00', axis: 'dates',\n"
        "  rows: [{ group: true, level: 'item', label: 'Item 10 · Deck' }, act(), act({ key: 'b', edited: true, float: 2 })],\n"
        "  changes: [], summary: [['Estimate', 'T'], ['Computed finish', { date: '2027-03-04' }], ['Edits', 1]] };\n"
        "process.stdout.write(JSON.stringify({ x: Buffer.from(xlsxBytes(doc)).toString('base64'),"
        " p: Buffer.from(pdfBytes(doc)).toString('base64') }));\n",
        encoding="utf-8",
    )
    out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    data = base64.b64decode(got["x"])
    assert base64.b64decode(got["p"]).startswith(b"%PDF-1.4")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        assert {i.compress_type for i in z.infolist()} == {zipfile.ZIP_STORED}
    try:
        import openpyxl
    except ImportError:  # pragma: no cover - the venv has it
        return
    import datetime

    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["Schedule", "Changes", "Summary"]
    sh = wb["Schedule"]
    assert sh["A1"].value == "WBS" and sh["G1"].value.startswith("Total float (WD)")
    assert sh["A2"].value == "Item 10 · Deck"
    assert sh["C3"].value == "Pour – deck"
    assert sh["E3"].value == datetime.datetime(2027, 3, 1)
    assert sh["E3"].number_format == "mm/dd/yyyy"
    assert sh["G3"].value == -1.5
    assert sh["I4"].value == "yes" and sh["C4"].fill.fgColor.rgb == "FFFCE4D6"
    assert wb["Changes"]["A2"].value.startswith("No changes")
    assert wb["Summary"]["B3"].value == datetime.datetime(2027, 3, 4)


def test_schedule_page_stamps_the_export_once():
    text = template_text(_SCHED)
    doc = text[text.index("function exportDoc()"):text.index("// ---- commit, Undo, Reset")]
    assert "summary[1][1]" not in doc
    assert '["Exported at", stamp]' in doc and "exportedAt: stamp" in doc
    body = (lp._package_dir() / "schedule_export.js").read_text(encoding="utf-8")
    # save() takes {filename, data}: the type comes from the extension, so no MIME exports.
    assert "XLSX_TYPE" not in body and "PDF_TYPE" not in body


# ---- the schedule page (Task 7: Save, contract 1.9) --------------------------


def _between(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


@pytest.mark.parametrize("rendered", [False, True])
def test_schedule_page_writes_only_through_the_apply_from_review_and_save(rendered):
    text = render_page(_SCHED) if rendered else template_text(_SCHED)
    # One callTool, the apply, with its tool name as a literal.
    assert len(re.findall(r"\bcallTool\(", text)) == 1
    assert text.count('mcp.callTool(SERVER, "apply_estimate_workbook_changes", {') == 1
    apply = _between(text, "function apply(dryRun)", "// A refused set.")
    assert "callTool(" in apply
    for arg in ("estimate_id: estimateId", "ops: plan.ops", "dry_run: dryRun",
                "request_id: plan.requestId", "contract_version: plan.contractVersion"):
        assert arg in apply, arg
    # apply() is called from review() (a dry run) and save() (the commit), nowhere else.
    calls = [m.start() for m in re.finditer(r"\bapply\((?:true|false)\)", text)]
    review = _between(text, "async function review()", "async function save()")
    save = _between(text, "async function save()", '$("review").addEventListener')
    assert "await apply(true)" in review and "apply(false)" not in review
    assert "await apply(false)" in save and "apply(true)" not in save
    r0, s0 = text.index(review), text.index(save)
    assert all(r0 < c < r0 + len(review) or s0 < c < s0 + len(save) for c in calls) and len(calls) == 2
    # review() and save() run only from their buttons' clicks.
    assert not re.search(r"(?<!function )\breview\(\)", text) and not re.search(r"(?<!function )\bsave\(\)", text)
    assert '$("review").addEventListener("click", review);' in text
    assert '$("save").addEventListener("click", save);' in text
    assert len(re.findall(r"[(,]\s*review\s*[,)]", text)) == 1
    assert len(re.findall(r"[(,]\s*save\s*[,)]", text)) == 1


def test_schedule_page_commits_the_reviewed_ops_under_the_same_request_id():
    text = template_text(_SCHED)
    review = _between(text, "async function review()", "async function save()")
    assert "requestId: newRequestId()" in review
    assert "ScheduleChanges.changeSet(S.built, edits)" in review
    assert "contractVersion: ScheduleChanges.CONTRACT_VERSION" in review
    save = _between(text, "async function save()", '$("review").addEventListener')
    # The commit and any retry never mint a new id or rebuild the ops.
    assert "newRequestId" not in save and "changeSet" not in save and "plan = {" not in save
    # An unknown outcome keeps the plan for "Try the save again".
    assert '"server_unavailable", "upstream_error", "cancelled"' in save and 'phase = "unknown"' in save
    assert "Try the save again" in text


def test_schedule_page_speaks_contract_1_9_and_writes_no_anchor_or_calendar():
    body = (lp._package_dir() / "schedule_changes.js").read_text(encoding="utf-8")
    assert 'export const CONTRACT_VERSION = "1.9";' in body
    for name in ("schedule.set", "dependency.create", "dependency.update", "dependency.delete"):
        # The op names live once, in the constant block at the top.
        assert body.count(f'"{name}"') == 1, name
    for text in (body, template_text(_SCHED), render_page(_SCHED)):
        assert "estimate.update" not in text and "calendar.set" not in text
        assert "schedule_start_date" not in text and "working_weekdays:" not in text


def test_schedule_page_needs_contract_1_9_and_has_no_fallback_read():
    text = template_text(_SCHED)
    assert "This page needs BidSheet.ai's schedule contract (1.9)." in text
    assert "ScheduleModel.hasSchedule(p)" in text
    assert text.count("watchTool(SERVER, ") == 2  # list_estimates and the workbook read


def test_schedule_page_review_shows_the_finish_warnings_and_refusals():
    text = template_text(_SCHED)
    bar = _between(text, "function saveBar()", "function applyDoc(")
    assert "plan.preview.warnings" in bar
    assert "ScheduleChanges.planFinish(plan.preview, fmtDate)" in bar
    ref = _between(text, "function refused(doc, p)", "async function review()")
    assert "doc.conflicts" in ref and "ScheduleChanges.opTarget(" in ref and "conflicted.add(" in ref
    assert ("Changed in BidSheet.ai since you read it. The page has reloaded their change; "
            "check these rows and redo your edit.") in ref
    assert "doc.op_index" in ref and "op ${idx}: ${msg}" in ref
    save = _between(text, "async function save()", '$("review").addEventListener')
    # After a commit the finish shown is the commit's own totals.after; the re-read clears the edits.
    assert "ScheduleChanges.planFinish(doc, fmtDate)" in save and "reread = true" in save
    assert 'mcp.invalidate(SERVER, "get_estimate_workbook")' in save
    load = _between(text, "function load(payload)", "const labelOf")
    assert "if (reread)" in load and "edits = ScheduleChanges.emptyEdits()" in load


def test_schedule_page_freezes_edits_while_a_save_is_out():
    text = template_text(_SCHED)
    assert 'const canEdit = () => phase !== "saving" && phase !== "unknown" && !reread;' in text
    commit = _between(text, "function commit(before)", "function undo()")
    assert "if (!canEdit())" in commit and "resetPlan()" in commit
    assert "!canEdit()" in _between(text, "function undo()", '$("undo")')


def test_schedule_page_offers_to_clear_a_typed_duration():
    text = template_text(_SCHED)
    assert "Clear typed duration (use the computed one)" in text
    assert "edits.dur[LK] = null" in text
    # A blank WD still reverts the page's own edit.
    assert 'if (raw === "") delete edits.dur[k];' in text


# ---- Task 7 fix round 1: one finish convention, conflicts, unpin ------------


def test_schedule_page_shows_the_last_working_day_as_finish():
    text = template_text(_SCHED)
    # One computation for the tile, the finish line, Copy changes and the downloads.
    assert "function finishes()" in text
    fin = _between(text, "function finishes()", "function summary()")
    assert "ScheduleChanges.projectFinish(S.built, SHOWN, S.axis === \"date\")" in fin
    assert "end_date > sDate" not in text and "end_date > eDate" not in text
    # The Finish column, aria-label, tooltip and links subtitle all go through endText.
    assert "ScheduleModel.finishLabel(S.axis, shownOf(seg), fmtDate)" in _between(text, "const endText", "\n")
    assert "fmtDate(v.end_date)" not in text
    shown = _between(text, "function shownAll()", "function refresh()")
    assert "finish_date: seg.finish_date" in shown and "finish_date: d ? d.finish : null" in shown
    comp = _between(text, "function computedShown()", "function finishText()")
    assert "finish: v.finish_date" in comp
    doc = _between(text, "function exportDoc()", "// ---- commit, Undo, Reset")
    assert "finish: dates ? v.finish_date : v.end" in doc and "end: dates ? v.end_date : v.end" in doc
    # Bars stay [start, end): span() and dragging read the exclusive end.
    assert "ScheduleModel.barSpan(S.axis, v," in _between(text, "function span(seg)", "const labelWidth")
    model = (lp._package_dir() / "schedule_model.js").read_text(encoding="utf-8")
    assert "e = v.end_date || s" in _between(model, "export function barSpan(", "\n}")
    assert "const end = v.end_date || isoOf(sp[1]);" in text
    # Review and the save note share the finish line's convention (finish_date).
    assert "function planFinish(" not in text


def test_schedule_page_conflicted_rows_block_review_until_redone():
    text = template_text(_SCHED)
    bar = _between(text, "function saveBar()", "function applyDoc(")
    assert "conflicted.size" in bar
    review = _between(text, "async function review()", "async function save()")
    assert "conflicted.size" in review.split("\n", 2)[1]
    commit = _between(text, "function commit(before)", "function undo()")
    assert "ScheduleChanges.settleConflicts(conflicted, JSON.parse(before), edits)" in commit
    assert "conflicted.clear()" not in commit
    load = _between(text, "function load(payload)", "const labelOf")
    assert "ScheduleChanges.settleConflicts(" in load


def test_schedule_page_offers_unpin_without_an_anchor():
    text = template_text(_SCHED)
    pin = _between(text, 'const pin = $("lk-pin");', 'const dsec = $("lk-dur");')
    # The Unpin button is built once, outside the pinOK() branch.
    assert pin.count('b.id = "lk-unpin"') == 1
    tail = pin[pin.index("} else {"):]
    assert 'b.id = "lk-unpin"' in tail.split("\n    }\n", 1)[1]


def test_schedule_page_search_text_promises_no_wbs_rows():
    text = template_text(_SCHED)
    meta = _between(text, '<meta name="claude:search"', ">")
    assert "WBS" not in meta and "bid-item group rows" in meta
    assert "if (lane.wbs && lane.wbs !== wbs)" in text


# ---- final review: a pin with no anchor keeps the working-day axis ----------


def test_schedule_page_draws_every_bar_when_a_pin_has_no_anchor():
    text = template_text(_SCHED)
    model = (lp._package_dir() / "schedule_model.js").read_text(encoding="utf-8")
    # The axis is dates only with an anchor; a pinned bar's dates don't switch it.
    axis = _between(model, "export function axisOf(built)", "\n}")
    assert 'built.model.anchor ? "date" : "workday"' in axis and "hasDates" not in axis
    assert "S.axis = " not in text and "axis: ScheduleModel.axisOf(built)" in text
    # Start and Finish keep a pinned bar's dates on a working-day axis.
    assert "ScheduleModel.startLabel(S.axis, shownOf(seg), fmtDate)" in _between(text, "const startText", "\n")


# ---- final review: typed values within BidSheet.ai's bounds; a robust redraw ----


def test_schedule_page_refuses_out_of_range_durations_and_lags_as_typed():
    text = template_text(_SCHED)
    typed = _between(text, '$("chart").addEventListener("change"', "// ---- dragging a bar")
    assert "ScheduleChanges.durationProblem(v)" in typed and "if (problem)" in typed
    assert "v > 0" not in typed  # the bound is the module's, tested in node
    table = _between(text, '$("links").addEventListener("change"', '$("links").addEventListener("click"')
    assert "ScheduleChanges.lagProblem(v)" in table
    add = _between(text, "function addLink()", '$("lk-add")')
    assert "ScheduleChanges.lagProblem(lag)" in add


def test_schedule_page_undoes_a_change_it_cannot_draw():
    text = template_text(_SCHED)
    rec = _between(text, "function recompute()", "function shownAll()")
    # The span is checked after the forward pass and before the day-by-day dates.
    assert rec.index("ScheduleChanges.spanWD(fwd)") < rec.index("ScheduleEngine.datesOf(model, fwd)")
    assert "ScheduleChanges.MAX_SPAN_WD" in rec and "throw new Error(" in rec
    ref = _between(text, "function refresh()", "function undrawable()")
    assert "try {" in ref and "catch (err)" in ref
    assert "That change couldn't be drawn and was undone." in ref
    assert "drawnEdits" in ref and "undrawable();" in ref
    # The last resort never leaves the old chart up.
    gone = _between(text, "function undrawable()", "function redraw()")
    assert '$("chart").replaceChildren()' in gone and "setEmpty(" in gone


# ---- final review: a reply attaches only to the plan it was sent under ------


@pytest.mark.parametrize("name", [_SCHED, "estimate-review"])
def test_review_and_save_ignore_a_reply_whose_plan_was_replaced(name):
    text = template_text(name)
    review = _between(text, "async function review()", "async function save()")
    save = _between(text, "async function save()", '$("review").addEventListener' if name == _SCHED else "function pickFromHash()")
    for body, await_ in ((review, "await apply(true)"), (save, "await apply(false)")):
        # The plan is captured before the await, and every reply path checks it first.
        assert body.index("const mine = ") < body.index(await_)
        after = body[body.index(await_):]
        # The first statement after the reply arrives, and the first in its
        # catch, return when the plan is no longer the one sent.
        for part in after.split("} catch (err) {"):
            lines = [ln.strip() for ln in part.splitlines()[1:]]
            first = next(ln for ln in lines if ln and not ln.startswith("//"))
            assert first.startswith("if (plan !== mine) return;"), (name, first)
        # Nothing after the await writes through the global plan.
        assert "plan.preview" not in after and "plan.ops" not in after
        assert "refused(doc)" not in body
    assert "mine.preview = doc" in review
    assert "function refused(doc, p)" in text and "plan.ops[" not in _between(text, "function refused(doc, p)", "async function review()")


def test_schedule_page_refetches_after_every_refusal():
    text = template_text(_SCHED)
    ref = _between(text, "function refused(doc, p)", "async function review()")
    call = 'mcp.invalidate(SERVER, "get_estimate_workbook")'
    # Once, after the conflict and the other-refusal branches both: any refusal refetches.
    assert ref.count(call) == 1
    assert ref.index(call) > ref.index('saveNote("bad", "BidSheet.ai refused the change. Nothing was saved."')


def test_schedule_page_says_a_cleared_duration_is_computed_on_save():
    text = template_text(_SCHED)
    assert 'const COMPUTED_ON_SAVE = "computed by BidSheet.ai on Save";' in text
    # The finish line, Copy changes and the tile never claim the old finish.
    assert text.count("ScheduleChanges.hasClearedDuration(edits)") >= 3
    assert "pretty(f.edited), ScheduleChanges.hasClearedDuration(edits))" in _between(text, "function finishText()", "function editBar()")
    assert "f.edited, ScheduleChanges.hasClearedDuration(edits))" in _between(text, "function copyText()", "function copyStatus(")
    # The bar's duration says so in the WD cell, its label, the tooltip and the links panel.
    dur = _between(text, "function durInput(seg)", "function draw()")
    assert "if (durCleared(seg.k))" in dur and 'inp.value = ""' in dur
    assert "${durText(seg)}" in _between(text, "function tipFor(k)", "function hideTip()")
    assert "${durText(seg)}" in _between(text, "function renderLinks()", "const pin = $(\"lk-pin\");")
    assert "WD, float ${ft}" not in text and "${durText(seg)}, float ${ft}" in text


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_inlined_modules_expose_every_export(tmp_path):
    """Each inlined module exposes exactly the names node sees it export, so a
    form the inliner reads short (a multi-declarator export) fails here."""
    pkg = lp._package_dir()
    files = sorted({m for page in lp.PAGES.values() for m in lp._INLINE_RE.findall(
        (pkg / page.template).read_text(encoding="utf-8"))})
    assert files, "no page inlines a module"
    for fname in files:
        exposed = sorted(lp._EXPORT_DECL_RE.findall((pkg / fname).read_text(encoding="utf-8")))
        script = tmp_path / "keys.mjs"
        script.write_text(
            f"const m = await import({json.dumps((pkg / fname).as_uri())});\n"
            "console.log(JSON.stringify(Object.keys(m).sort()));\n", encoding="utf-8")
        out = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        assert json.loads(out.stdout) == exposed, fname
