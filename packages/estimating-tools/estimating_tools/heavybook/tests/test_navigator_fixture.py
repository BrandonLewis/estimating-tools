"""The Estimate Navigator's HeavyBook test fixture: the template book built
from the committed estimate fixture, read the way Office.js reads it (every
cell of columns A to AK, a blank as "", a formula by its computed value),
and checked for drift: ``excel-addin/tests/fixtures/heavybook-book.json``.

The declaration the add-in reads names the item and figure columns; this
book is what those names are checked against. Regenerate with
UPDATE_FIXTURE=1 only after a reviewed change.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import column_index_from_string

from estimating_tools.exchange import facts as exchange_facts
from estimating_tools.heavybook import declaration as HD
from estimating_tools.heavybook.tests import _readback as H

#: tests/ -> heavybook -> estimating_tools -> estimating-tools -> packages -> the root.
ROOT = Path(__file__).resolve().parents[5]
FIXTURE = ROOT / "excel-addin" / "tests" / "fixtures" / "heavybook-book.json"
PACK_YAML = Path(__file__).resolve().parents[1] / "template" / "pack.yaml"
SOURCE = "packages/estimating-tools/estimating_tools/heavybook/tests/test_navigator_fixture.py"
TABS = ("Cost Report", "Crews", "Checks", "Bid Form")
LAST_COLUMN = "AK"

ITEMS = {"sheet": "cost_report", "code": "A", "description": "B", "total": "R"}
CHECK_COLUMNS = {"kind": "A", "code": "B", "description": "C", "measure": "D",
                 "excel": "E", "server": "F", "difference": "G", "status": "I"}


def test_the_declaration_names_the_item_columns():
    nav = yaml.safe_load(PACK_YAML.read_text(encoding="utf-8"))["navigator"]
    assert nav["items"] == ITEMS
    assert nav["tables"]["checks"]["columns"] == CHECK_COLUMNS
    gen = HD.generate()["navigator"]
    assert gen["items"] == ITEMS
    assert gen["tables"]["checks"]["columns"] == CHECK_COLUMNS
    assert gen["tables"]["checks"]["name"] == nav["tables"]["checks"]["name"] == "hc.checks"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("navfixture")
    path = H.build_book(H.fixture_doc(), tmp / "book.xlsx")
    from openpyxl import load_workbook
    book = load_workbook(path)
    return path, book, H.evaluate(book, tmp)


def test_the_named_columns_are_the_headings_they_claim(built):
    _, book, _ = built
    cr = book["Cost Report"]
    assert [cr[f"{c}4"].value for c in "ABR"] == ["Code", "Description", "Total"]
    ck = book["Checks"]
    assert [ck[f"{c}4"].value for c in "CEFG"] == [
        "Description", "Excel", "BidSheet.ai", "Difference"]


def _office(value):
    """A cell value as Office.js ``Range.values`` returns it."""
    return "" if value is None else value


def book_fixture(path, book, evaluated) -> dict:
    last_col = column_index_from_string(LAST_COLUMN)
    sheets = {}
    for tab in TABS:
        ws = book[tab]
        cols = [get_column_letter(i) for i in range(1, last_col + 1)]
        grid = {c: [] for c in cols}
        last = 0
        for r in range(1, ws.max_row + 1):
            row = {c: _office(evaluated.get(f"{tab}!{c}{r}", ws[f"{c}{r}"].value))
                   for c in cols}
            if any(v != "" for v in row.values()):
                last = r
            for c in cols:
                grid[c].append(row[c])
        sheets[tab] = {"last": last, "truncated": False,
                       "columns": {c: v[:last] for c, v in grid.items()}}
    return {"source": SOURCE,
            "sheetNames": list(book.sheetnames),
            "props": {"estimate_format": exchange_facts.read_facts(path).properties
                      .get("estimate_format")},
            "cells": {"exchange.stamp": book["_wb"]["A1"].value},
            "sheets": sheets}


@pytest.mark.skipif(not FIXTURE.parent.is_dir(), reason="not run from a repo checkout")
def test_heavybook_book_fixture_has_not_drifted(built):
    path, book, evaluated = built
    got = book_fixture(path, book, evaluated)
    text = json.dumps(got, indent=1, sort_keys=True) + "\n"
    if os.environ.get("UPDATE_FIXTURE") == "1":
        FIXTURE.write_text(text, encoding="utf-8")
    assert got == json.loads(FIXTURE.read_text(encoding="utf-8")), (
        "excel-addin/tests/fixtures/heavybook-book.json is stale: regenerate it with "
        "UPDATE_FIXTURE=1 pytest .../heavybook/tests/test_navigator_fixture.py")
