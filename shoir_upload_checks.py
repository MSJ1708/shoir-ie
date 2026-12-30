"""A file that a person uploads has to be what its name says (V7-123).

Streamlit filters an upload by its file name only. A renamed file then reaches a parser that was written for something
else, or is kept as a receipt that nobody can open. ``install_upload_checks`` looks at the first bytes of every upload
whose screen names the file types it takes, once, for ``st.file_uploader`` and ``column.file_uploader``. A file that fails
is named on screen and the screen gets nothing from it. It is a check of the file's kind, not a virus scan.
"""
from __future__ import annotations

import functools
from typing import Any

import streamlit as st

_MARK = "_shoir_checked_uploads"
_ZIP = (b"PK\x03\x04", b"PK\x05\x06")
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # The old Office container, such as .xls.
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
_WIDE_TEXT = (b"\xff\xfe", b"\xfe\xff")  # UTF-16 with its byte order mark holds zero bytes and is still text.
_TEXT = frozenset({"csv", "tsv", "txt", "md", "json", "bib", "tex"})
# The kind of file a name stands for, and the ways in which such a file starts.
_STARTS: dict[str, tuple[str, tuple[bytes, ...]]] = {
    "xlsx": ("an Excel workbook", _ZIP),
    "xlsm": ("an Excel workbook", _ZIP),
    "xls": ("an Excel workbook", (_OLE, *_ZIP)),  # Some tools save a new-style workbook under the old name.
    "docx": ("a Word document", _ZIP),
    "zip": ("a zip archive", _ZIP),
    "png": ("a PNG image", (_PNG,)),
    "jpg": ("a JPEG image", (_JPEG,)),
    "jpeg": ("a JPEG image", (_JPEG,)),
}


def upload_problem(name: str, content: Any) -> str | None:
    """Why ``content`` cannot be the file that ``name`` says it is, or None. An unknown kind of name is not judged."""
    kind = str(name).rsplit(".", 1)[-1].lower() if "." in str(name) else ""
    if kind not in _STARTS and kind not in _TEXT and kind != "pdf":
        return None
    head = bytes(content[:65_536])
    if not head:
        return "The file is empty."
    if kind == "pdf":  # The PDF rules allow a few bytes before the header.
        return None if b"%PDF-" in head[:1024] else "Its name says PDF, but its content is not a PDF."
    if kind in _STARTS:
        what, starts = _STARTS[kind]
        return None if head.startswith(starts) else f"Its name says {what}, but its content is something else."
    if head.startswith(_WIDE_TEXT):
        return None
    if head.startswith((*_ZIP, _OLE, _PNG, _JPEG, b"%PDF-")) or b"\x00" in head:
        return f"Its name says a .{kind} text file, but its content is not text."
    return None


def _guard(original: Any) -> Any:
    @functools.wraps(original)
    def guarded(self: Any, label: str, type: Any = None, *args: Any, **options: Any) -> Any:  # noqa: A002 - Streamlit's name
        value = original(self, label, type, *args, **options)
        if value is None or type is None:  # Nothing chosen, or a screen that takes any file, such as a file store.
            return value
        many = isinstance(value, list)
        kept = []
        for upload in value if many else [value]:
            reason = upload_problem(upload.name, upload.getbuffer())
            if reason:
                self.error(f"{upload.name}: {reason} Nothing was read from it.")
            else:
                kept.append(upload)
        if many:
            return kept
        return kept[0] if kept else None

    setattr(guarded, _MARK, True)
    return guarded


def install_upload_checks() -> None:
    """Check every upload. It holds no state: one process serves every customer. Calling it again changes nothing."""
    from streamlit.delta_generator import DeltaGenerator

    method = DeltaGenerator.file_uploader
    if not getattr(method, _MARK, False):
        method = _guard(method)
        DeltaGenerator.file_uploader = method
    # ``st.file_uploader`` is Streamlit's own bound method, made when Streamlit loads (see shoir_table_view).
    shown = getattr(st, "file_uploader", None)
    if getattr(shown, "__self__", None) is st._main and getattr(shown, "__func__", None) is not method:
        st.file_uploader = getattr(st._main, "file_uploader")
