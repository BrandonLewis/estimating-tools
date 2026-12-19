"""Live pages: claude.ai artifacts that read and write BidSheet.ai as the viewer.

Spec: docs/superpowers/specs/2026-11-25-claude-artifacts-deep-dive.md

A live page is a static HTML template that, once published as a claude.ai
artifact with the ``mcp`` capability, calls the viewer's own BidSheet.ai
connector from the browser. Reads use ``watchTool``; Save uses ``callTool``.
No model turn sits in the write path, and the page never holds a token.

Nothing here talks to the network. This module does two things:

* fills a template's placeholders (today only the connector display name), and
* states what the publish must declare: the ``capabilities`` manifest, the
  title, the description and the icon.

The ``review-estimate-live`` skill passes that output straight to Claude
Code's ``Artifact`` tool, which is the only publisher there is: Anthropic
offers no API for creating artifacts.

The manifest's tool list and the tools the template calls are the same list,
and ``tests/test_live_pages.py`` checks it. A tool the page calls but the
manifest leaves out fails at view time with ``not_in_manifest``. A declared
tool the page never calls asks the viewer for access the page doesn't use.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

#: The connector display name claude.ai gives the BidSheet.ai MCP. A viewer's
#: page resolves connectors by this name, never by id.
DEFAULT_SERVER = "bidmanager"

#: The JS string literal the template carries in place of the server name.
SERVER_PLACEHOLDER = '"__BIDMANAGER_SERVER__"'

#: A connector display name as claude.ai shows it. It is spliced into a JS
#: string, so quotes, backslashes, angle brackets and control characters are
#: refused outright rather than escaped.
_SERVER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._\-]{0,63}$")


@dataclass(frozen=True)
class LivePage:
    name: str
    template: str
    title: str
    description: str
    icon: str
    tools: tuple[str, ...]
    #: The hash route that deep-links to one record, with ``{id}`` for its id.
    deep_link: str | None = None
    #: The page offers file downloads, so the publish must declare ``downloads``.
    downloads: bool = False


PAGES: dict[str, LivePage] = {
    "estimate-review": LivePage(
        name="estimate-review",
        template="estimate_review.html",
        title="Estimate Review Desk",
        description=(
            "Review a BidSheet.ai estimate live and save unit prices and "
            "quantity overrides straight back, as the viewer."
        ),
        icon="ledger",
        tools=("list_estimates", "get_estimate_workbook", "apply_estimate_workbook_changes"),
        deep_link="#estimate-{id}",
    ),
    "estimate-schedule": LivePage(
        name="estimate-schedule",
        template="estimate_schedule.html",
        title="Estimate Schedule",
        description=(
            "An editable schedule Gantt of a BidSheet.ai estimate: drag, "
            "recompute, review and save the schedule live, as the viewer, "
            "and export it."
        ),
        icon="calendar",
        tools=("list_estimates", "get_estimate_workbook", "apply_estimate_workbook_changes"),
        deep_link="#estimate-{id}",
        downloads=True,
    ),
}


class LivePageError(ValueError):
    """A page name or connector name this module refuses."""


def get_page(name: str) -> LivePage:
    try:
        return PAGES[name]
    except KeyError:
        raise LivePageError(
            f"unknown live page {name!r}; known: {', '.join(sorted(PAGES))}"
        ) from None


def _package_dir() -> Path:
    return Path(__file__).resolve().parent


def template_text(name: str) -> str:
    """The page's template, placeholders intact."""
    page = get_page(name)
    return (_package_dir() / page.template).read_text(encoding="utf-8")


def check_server(server: str) -> str:
    if not isinstance(server, str) or not _SERVER_RE.match(server):
        raise LivePageError(
            f"connector name {server!r} is not a plain display name "
            "(letters, digits, spaces, '.', '_', '-'; at most 64 characters)"
        )
    return server


#: ``/*__INLINE:name.js__*/`` in a template is replaced by that module.
_INLINE_RE = re.compile(r"/\*__INLINE:(.*?)__\*/")
_MODULE_FILE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*\.js$")
_EXPORT_DECL_RE = re.compile(r"^export (?:async\s+)?(?:function\*?|const|let|class)\s+([A-Za-z_$][\w$]*)", re.M)


def _inline_module(fname: str) -> str:
    """The module as an IIFE exposing its exports as one PascalCase const.

    One name per export statement: a multi-declarator ``export const a = 1, b = 2``
    would expose only ``a``. The modules don't use that form, and
    test_inlined_modules_expose_every_export holds each to node's own export list.
    """
    if not _MODULE_FILE_RE.match(fname):
        raise LivePageError(f"inline marker names {fname!r}, which is not a plain module file name")
    path = _package_dir() / fname
    if not path.is_file():
        raise LivePageError(f"inline marker names {fname!r}, which is not a file in live_pages/")
    body = path.read_text(encoding="utf-8")
    if re.search(r"^\s*import\b", body, re.M):
        raise LivePageError(f"{fname}: imports cannot be inlined")
    if re.search(r"^\s*export\s+default\b", body, re.M):
        raise LivePageError(f"{fname}: export default cannot be inlined")
    if re.search(r"^\s*export\s*\{", body, re.M):
        raise LivePageError(f"{fname}: export lists cannot be inlined")
    names = _EXPORT_DECL_RE.findall(body)
    if not names:
        raise LivePageError(f"{fname}: no 'export function/const NAME' declarations to expose")
    if re.search(r"^export\b", _EXPORT_DECL_RE.sub("", body), re.M):
        raise LivePageError(f"{fname}: unsupported export form")
    stripped = re.sub(r"^export ", "", body, flags=re.M)
    const = "".join(part.capitalize() for part in fname[:-3].split("_"))
    return f"const {const} = (() => {{\n{stripped}\nreturn {{ {', '.join(names)} }};\n}})();"


def _inline_modules(text: str) -> str:
    markers = _INLINE_RE.findall(text)
    for fname in set(markers):
        if markers.count(fname) > 1:
            raise LivePageError(f"inline marker for {fname!r} appears more than once")
    return _INLINE_RE.sub(lambda m: _inline_module(m.group(1)), text)


def render_page(name: str, server: str = DEFAULT_SERVER) -> str:
    """The publishable HTML: the template with the connector name filled in."""
    check_server(server)
    text = template_text(name)
    if text.count(SERVER_PLACEHOLDER) != 1:
        raise LivePageError(f"template for {name!r} must carry {SERVER_PLACEHOLDER} exactly once")
    return _inline_modules(text.replace(SERVER_PLACEHOLDER, json.dumps(server)))


def capabilities(name: str, server: str = DEFAULT_SERVER) -> dict:
    """The ``capabilities`` argument for the Artifact publish."""
    page = get_page(name)
    caps: dict = {"mcp": {"servers": [{"server": check_server(server), "tools": list(page.tools)}]}}
    if page.downloads:
        caps["downloads"] = True
    return caps


def publish_plan(name: str, out: Path, server: str = DEFAULT_SERVER) -> dict:
    """Write the rendered page to ``out`` and return what the publish needs."""
    page = get_page(name)
    html = render_page(name, server)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return {
        "page": page.name,
        "file_path": str(out.resolve()),
        "title": page.title,
        "description": page.description,
        "icon": page.icon,
        "server": server,
        "capabilities": capabilities(name, server),
        "deep_link": page.deep_link,
    }
