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


# --- zip bundles: which ones record the release (the part of V11A-8.7 that is still open) -----------------------

def zip_bundles(root: Path) -> dict[str, tuple[int, bool]]:
    """Each place that writes a zip: ``file::function`` -> (how many zips it writes, whether that scope calls ``release()``).

    The scope is the function around the zip, or the ``with`` block when the zip is written at the top level of a module.
    """
    found: dict[str, list[bool]] = {}

    def writes_zip(node: ast.Call) -> bool:
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        modes = [a for a in node.args[1:2]] + [k.value for k in node.keywords if k.arg == "mode"]
        return name == "ZipFile" and any(isinstance(m, ast.Constant) and m.value == "w" for m in modes)

    def calls_release(scope: ast.AST) -> bool:
        return any(isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "release" for n in ast.walk(scope))

    def visit(node: ast.AST, scope: ast.AST | None, label: str, path: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope, label = node, node.name
        elif isinstance(node, ast.With) and scope is None:
            scope = node
        if isinstance(node, ast.Call) and writes_zip(node):
            found.setdefault(f"{path}::{label}", []).append(calls_release(scope if scope is not None else node))
        for child in ast.iter_child_nodes(node):
            visit(child, scope, label, path)

    for path in sorted([*root.glob("*.py"), *root.glob("pages/*.py")]):
        visit(ast.parse(path.read_text(encoding="utf-8")), None, "<module>", path.relative_to(root).as_posix())
    return {key: (len(values), all(values)) for key, values in found.items()}


# Every place in the application that writes a zip, and whether it records the release. Two do. A new zip writer fails the test
# below until it is added here, which is the moment to decide whether its manifest should say which release wrote it.
ZIP_WRITERS = {
    "app.py::<module>": (3, False), "app.py::_zip_bundle": (1, False),
    "industrial_experience.py::_evidence_bundle": (1, False), "industrial_experience.py::research_evidence_bundle": (1, False),
    "shoir_160.py::evidence_bundle": (1, False), "shoir_commercial.py::_download_bundle": (1, False),
    "shoir_copilot_orchestrator.py::build_export_bundle": (1, False), "shoir_data_export.py::build_export": (1, True),
    "shoir_digital_thread.py::_export_bundle": (1, False), "shoir_enterprise_layer.py::build_research_paper_bundle": (1, False),
    "shoir_excel_foundation.py::augment_evidence_bundle": (1, False), "shoir_excel_studio.py::build_ultimate_bundle": (2, False),
    "shoir_industrial_workbook.py::_build_workbook_evidence_bundle": (1, False),
    "shoir_module_parity.py::_build_export_zip": (1, True), "shoir_target_engines.py::build_reproducibility_pack": (1, False),
    "shoir_unified_product.py::evidence_bundle": (1, False), "shoir_upgrade.py::build_workbook_bundle": (1, False),
    "shoir_venture_studio.py::_room_export": (1, False),
}


def test_the_application_writes_21_zips_and_only_the_account_export_and_the_module_export_record_the_release():
    found = zip_bundles(ROOT)
    assert found == ZIP_WRITERS
    assert sum(count for count, _ in found.values()) == 21
    assert sorted(key for key, (_, records) in found.items() if records) == [
        "shoir_data_export.py::build_export", "shoir_module_parity.py::_build_export_zip"]


def test_the_zip_scan_tells_a_zip_that_records_the_release_from_one_that_does_not_and_ignores_reading(tmp_path):
    (tmp_path / "pages").mkdir()
    (tmp_path / "bundles.py").write_text(
        "import zipfile\nfrom zipfile import ZipFile\n"
        "def stamped(buffer):\n    with zipfile.ZipFile(buffer, 'w') as z:\n        z.writestr('manifest.json', release())\n"
        "def plain(buffer):\n    with ZipFile(buffer, mode='w') as z:\n        z.writestr('a.csv', '')\n"
        "def twice(a, b):\n    ZipFile(a, 'w')\n    ZipFile(b, 'w')\n"
        "def reads(buffer):\n    return ZipFile(buffer).namelist() + ZipFile(buffer, 'r').namelist()\n"
        "with ZipFile('top.zip', 'w') as z:\n    z.writestr('m.json', 'no release here')\n", encoding="utf-8")
    (tmp_path / "pages" / "more.py").write_text("import zipfile\ndef page(b):\n    zipfile.ZipFile(b, 'w'); lineage.release()\n", encoding="utf-8")
    assert zip_bundles(tmp_path) == {"bundles.py::stamped": (1, True), "bundles.py::plain": (1, False), "bundles.py::twice": (2, False),
                                     "bundles.py::<module>": (1, False), "pages/more.py::page": (1, True)}
