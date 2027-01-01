"""V7-123: an upload has to be what its name says. Streamlit itself only looks at the name.

The file starts used here are the published signatures: PK 03 04 for a zip (and so for .xlsx and .docx), D0 CF 11 E0
A1 B1 1A E1 for an old Office file, 89 50 4E 47 0D 0A 1A 0A for PNG, FF D8 FF for JPEG and "%PDF-" for PDF.
"""
from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path

import pytest
import streamlit as st
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest

import shoir_upload_checks as checks

ROOT = Path(__file__).resolve().parents[1]
ZIP = b"PK\x03\x04rest"
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest"
PNG = b"\x89PNG\r\n\x1a\nrest"
JPEG = b"\xff\xd8\xff\xe0rest"
PDF = b"%PDF-1.7\nrest"


@pytest.mark.parametrize("name,content", [
    ("plan.xlsx", ZIP), ("plan.XLSM", ZIP), ("old.xls", OLE), ("renamed.xls", ZIP), ("notes.docx", ZIP), ("all.zip", ZIP),
    ("shot.png", PNG), ("shot.jpg", JPEG), ("shot.JPEG", JPEG), ("bill.pdf", PDF), ("bill.pdf", b"\n\n" + PDF),
    ("data.csv", b"PK,Name\n1,Press\n"),  # a heading "PK" is text, not a zip file
    ("data.csv", "Part,Größe\n1,5\n".encode("utf-8")), ("data.csv", "a,b\n1,2\n".encode("latin-1")),
    ("unicode.txt", "a\tb\n".encode("utf-16")), ("paper.tex", b"\\section{A}"), ("refs.bib", b"@article{a,}"),
    ("model.step", b"\x00\x01"),  # a kind that is not judged
    ("README", b"\x00\x01"),
])
def test_a_file_that_is_what_its_name_says_passes(name, content):
    assert checks.upload_problem(name, content) is None


@pytest.mark.parametrize("name,content,words", [
    ("plan.xlsx", b"Machine,Minutes\n1,2\n", "Excel workbook"),
    ("old.xls", b"<html><table></table></html>", "Excel workbook"),
    ("shot.png", JPEG, "PNG image"),
    ("shot.jpg", PNG, "JPEG image"),
    ("all.zip", PDF, "zip archive"),
    ("bill.pdf", b"MZ\x90\x00program", "not a PDF"),
    ("data.csv", ZIP, "not text"),
    ("data.csv", b"a,b\n\x00\x00\x01", "not text"),
    ("notes.txt", PDF, "not text"),
    ("data.json", OLE, "not text"),
    ("data.tsv", b"", "empty"),
    ("plan.xlsx", b"", "empty"),
])
def test_a_file_that_is_something_else_is_named(name, content, words):
    assert words in checks.upload_problem(name, content)


class Upload(io.BytesIO):
    def __init__(self, name: str, content: bytes):
        super().__init__(content)
        self.name = name


def uploader(value, messages, **options):
    """A guarded uploader whose Streamlit original returns ``value``; ``messages`` collects what is put on screen."""
    class Screen:
        def error(self, text):
            messages.append(text)

    return checks._guard(lambda self, label, type=None, *args, **kwargs: value)(Screen(), "File", **options)


def test_the_screen_gets_only_the_files_that_pass_and_names_the_others():
    good, bad = Upload("a.csv", b"a\n1\n"), Upload("b.csv", ZIP)
    messages: list[str] = []
    assert uploader(good, messages, type=["csv"]) is good and messages == []
    assert uploader(bad, messages, type=["csv"]) is None
    assert uploader([good, bad], messages, type=["csv"], accept_multiple_files=True) == [good]
    assert messages == ["b.csv: Its name says a .csv text file, but its content is not text. Nothing was read from it."] * 2
    assert good.tell() == 0  # the screen reads the file from its start


def test_nothing_chosen_and_a_screen_that_takes_any_file_are_left_alone():
    messages: list[str] = []
    assert uploader(None, messages, type=["csv"]) is None
    assert uploader([], messages, type=["csv"], accept_multiple_files=True) == []
    anything = Upload("b.csv", ZIP)
    assert uploader(anything, messages) is anything and messages == []


@pytest.fixture
def fresh_streamlit(monkeypatch):
    current = DeltaGenerator.file_uploader
    original = current.__wrapped__ if getattr(current, checks._MARK, False) else current
    monkeypatch.setattr(DeltaGenerator, "file_uploader", original)
    monkeypatch.setattr(st, "file_uploader", st._main.file_uploader)


def checked() -> bool:
    return bool(getattr(DeltaGenerator.file_uploader, checks._MARK, False))


def test_installing_covers_the_function_and_the_columns_and_again_changes_nothing(fresh_streamlit):
    assert not checked()
    checks.install_upload_checks()
    first = DeltaGenerator.file_uploader
    checks.install_upload_checks()
    assert checked() and DeltaGenerator.file_uploader is first and st.file_uploader.__func__ is first


def test_the_main_screen_installs_it(fresh_streamlit):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert not at.exception and checked()


def test_a_page_that_is_opened_first_installs_it():
    """In a new process, because the import of the page's access check happens once per process."""
    code = ("import shoir_page_access, shoir_upload_checks as c; from streamlit.delta_generator import DeltaGenerator as D; "
            "print(getattr(D.file_uploader, c._MARK, False))")
    done = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); {code}"],
                          capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert done.returncode == 0, done.stderr[-800:]
    assert done.stdout.strip().splitlines()[-1] == "True"
