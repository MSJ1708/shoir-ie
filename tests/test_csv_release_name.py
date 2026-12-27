"""V11A-8.7: a CSV file says which release of the app wrote it, and stays a plain CSV file.

The release is put in the file name and never in the file, so every program that reads the file back
(pandas, a spreadsheet, the record exchange of this app) sees exactly the table that was exported.
The expected names are written out here and not computed with the helper.
"""
from __future__ import annotations

import ast
import io
from pathlib import Path

import pandas as pd
import pytest

import shoir_lineage
from shoir_safe_export import release_file_name, safe_csv

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def release(monkeypatch):
    """Make the app report a release that this test chose."""
    def name(value: str) -> None:
        monkeypatch.setattr(shoir_lineage, "release", lambda: value)
    return name


# --- the helper ---------------------------------------------------------------------------------

def test_the_release_goes_before_the_extension(release):
    release("a1b2c3d4e5f6")
    assert release_file_name("regression_summary.csv") == "regression_summary_release-a1b2c3d4e5f6.csv"
    assert release_file_name("shoir_ie_table.v2.csv") == "shoir_ie_table.v2_release-a1b2c3d4e5f6.csv"
    assert release_file_name("no_extension") == "no_extension_release-a1b2c3d4e5f6"


def test_a_release_with_characters_that_a_file_name_cannot_hold_is_made_safe(release):
    release("2026.12 / hot fix: 3")
    # runs of anything outside letters, digits, dot, dash and underscore become one dash
    assert release_file_name("a.csv") == "a_release-2026.12-hot-fix-3.csv"
    release("../../etc")
    assert release_file_name("a.csv") == "a_release-etc.csv"


def test_a_release_that_is_not_known_is_said_so_in_the_name(release):
    release(shoir_lineage.NOT_RECORDED)  # "Not recorded"
    assert release_file_name("a.csv") == "a_release-Not-recorded.csv"
    release("")
    assert release_file_name("a.csv") == "a_release-Not-recorded.csv"


def test_a_long_release_is_cut_and_a_name_is_stamped_once(release):
    release("x" * 90)
    stamped = release_file_name("a.csv")
    assert stamped == "a_release-" + "x" * 40 + ".csv"
    assert release_file_name(stamped) == stamped


def test_the_content_of_the_file_is_the_table_and_nothing_else():
    """The name is the only thing that changes: the bytes read back as the frame that was written."""
    frame = pd.DataFrame({"Machine": ["Press 1", "Press 2"], "Minutes": [12.5, 3.0], "Note": ["a,b", 'say "hi"']})
    back = pd.read_csv(io.StringIO(safe_csv(frame, index=False)))
    pd.testing.assert_frame_equal(back, frame)
    assert safe_csv(frame, index=False).splitlines()[0] == "Machine,Minutes,Note"  # the first line is the header


# --- every CSV download in the app --------------------------------------------------------------

def csv_buttons(root: Path) -> tuple[int, list[str]]:
    """(how many CSV download buttons there are, those whose file name does not pass through release_file_name)."""
    found, loose = 0, []
    for path in sorted([*root.glob("*.py"), *root.glob("pages/*.py")]):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "download_button"):
                continue
            argument = {k.arg: k.value for k in node.keywords}
            name = argument.get("file_name", node.args[2] if len(node.args) > 2 else None)
            mime = argument.get("mime", node.args[3] if len(node.args) > 3 else None)
            if not (_csv_mime(mime) or _csv_name(name)):
                continue
            found += 1
            if not (isinstance(name, ast.Call) and isinstance(name.func, ast.Name) and name.func.id == "release_file_name"):
                loose.append(f"{path.relative_to(root)}:{node.lineno}")
    return found, loose


def _csv_mime(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value == "text/csv"


def _csv_name(node: ast.AST | None) -> bool:
    if isinstance(node, ast.JoinedStr):
        node = node.values[-1] if node.values else None
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.endswith(".csv")


def test_every_csv_download_button_names_the_release():
    found, loose = csv_buttons(ROOT)
    assert found >= 45, "the scan found too few CSV buttons to mean anything"
    assert loose == []


def test_the_scan_catches_a_button_that_does_not_name_the_release(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "shown.py").write_text(
        "from shoir_safe_export import release_file_name, safe_csv\n"
        "def page(st, frame, module):\n"
        "    st.download_button('ok', safe_csv(frame), file_name=release_file_name('a.csv'), mime='text/csv')\n"      # line 3
        "    st.download_button('loose', safe_csv(frame), file_name='b.csv', mime='text/csv')\n"                      # line 4
        "    st.download_button('loose f-string', safe_csv(frame), f'{module}_c.csv', 'text/csv')\n"                  # line 5
        "    st.download_button('loose, no mime', safe_csv(frame), file_name='d.csv')\n"                              # line 6
        "    st.download_button('loose, no name', safe_csv(frame), mime='text/csv')\n"                                # line 7
        "    st.download_button('workbook', b'', file_name='e.xlsx')\n"                                               # not a CSV
        "    st.download_button('stamped f-string', 'x', release_file_name(f'{module}.csv'), 'text/csv')\n",          # line 9
        encoding="utf-8",
    )
    (tmp_path / "pages" / "more.py").write_text(
        "def page(st):\n    st.download_button('loose', 'x', 'p.csv', 'text/csv')\n", encoding="utf-8")
    found, loose = csv_buttons(tmp_path)
    assert found == 7
    assert loose == ["pages/more.py:2", "shown.py:4", "shown.py:5", "shown.py:6", "shown.py:7"]
