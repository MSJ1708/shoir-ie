"""V7-126: PDF, PowerPoint and Excel reports carry the app's name and the release in their document properties, and every value.

The libraries fill those properties with their own placeholders ("untitled", "anonymous", another person's name and a
date in 2013) unless the app sets them.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import re
import zlib

import openpyxl
import pandas as pd
import pytest
from pptx import Presentation

import industrial_platform
import shoir_lineage
import shoir_safe_export
from industrial_platform import export_pdf, export_pptx

TABLE = pd.DataFrame({"Station": ["Press", "Weld"], "Cycle time (min)": [1.25, 0.75]})
TITLE = "Shoir-IE | Line Balance"
CELLS = ["Station", "Cycle time (min)", "Press", "1.25", "Weld", "0.75"]


@pytest.fixture(autouse=True)
def release(monkeypatch):
    monkeypatch.setattr(shoir_lineage, "release", lambda: "test-release-7")
    monkeypatch.setattr(industrial_platform, "release", lambda: "test-release-7")


def pdf_text(content: bytes) -> str:
    """The words drawn on the pages. ReportLab writes them in streams that are zlib-packed and written in base 85."""
    words = []
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", content, re.S):
        unpacked = zlib.decompress(base64.a85decode(stream.strip().removesuffix(b"~>"), adobe=False))
        words += re.findall(rb"\(((?:\\.|[^\\)])*)\)\s*Tj", unpacked)
    return b" ".join(words).decode("latin-1").replace("\\(", "(").replace("\\)", ")")


def test_the_pdf_says_what_made_it_and_holds_every_value():
    content = export_pdf(TITLE, [("Balance", TABLE)])
    assert f"/Title ({TITLE})".encode() in content
    assert b"/Author (Shoir-IE)" in content and b"/Creator (Shoir-IE release test-release-7)" in content
    assert b"untitled" not in content and b"anonymous" not in content
    shown = pdf_text(content)
    assert all(cell in shown for cell in CELLS + ["test-release-7", "Not certified or approved by a person."]), shown


def test_the_powerpoint_says_what_made_it_and_holds_every_value():
    before = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(minutes=1)
    deck = Presentation(io.BytesIO(export_pptx(TITLE, [("Balance", TABLE)])))
    after = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(minutes=1)

    properties = deck.core_properties
    assert (properties.title, properties.author, properties.last_modified_by) == (TITLE, "Shoir-IE", "Shoir-IE")
    assert properties.comments == "Made with Shoir-IE release test-release-7. Not certified or approved by a person."
    assert before <= properties.created.replace(tzinfo=None) <= after
    assert before <= properties.modified.replace(tzinfo=None) <= after

    cover = "\n".join(shape.text_frame.text for shape in deck.slides[0].shapes if shape.has_text_frame)
    assert TITLE in cover and "test-release-7" in cover
    cells = [cell.text for slide in deck.slides for shape in slide.shapes if shape.has_table
             for row in shape.table.rows for cell in row.cells]
    assert cells == CELLS[:2] + ["Press", "1.25", "Weld", "0.75"]


def test_the_excel_file_says_what_made_it_and_holds_every_value():
    out = io.BytesIO()
    with shoir_safe_export.excel_writer(out) as writer:
        TABLE.to_excel(writer, sheet_name="Balance", index=False)
    book = openpyxl.load_workbook(io.BytesIO(out.getvalue()))
    assert book.properties.creator == "Shoir-IE"
    assert book.properties.description == "Made with Shoir-IE release test-release-7. Not certified or approved by a person."
    assert [[str(cell) for cell in row] for row in book["Balance"].iter_rows(values_only=True)] == [CELLS[:2], CELLS[2:4], CELLS[4:]]
