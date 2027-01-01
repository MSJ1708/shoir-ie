"""ARC-08: tests that search the text of app.py are counted, listed and not allowed to grow.

``scripts/find_source_text_tests.py`` finds them. The list is ``docs/enterprise/ARC08_SOURCE_TEXT_TESTS.md``. Splitting
``app.py`` needs each one replaced first, so the number may only go down.
"""
from __future__ import annotations

import pytest

import application_text as application
import test_data_export as data_export
import test_engineering_calculation_corrections as corrections
from scripts import find_source_text_tests as detector

# The number of tests that search the text of app.py. Lower it when a test is replaced; never raise it.
CEILING = 25


def test_the_list_of_these_tests_is_up_to_date():
    found = detector.find_source_text_tests()
    current = detector.REPORT.read_text(encoding="utf-8") if detector.REPORT.exists() else ""
    assert current == detector.report(found, detector.other_readers(found)), (
        "docs/enterprise/ARC08_SOURCE_TEXT_TESTS.md is out of date; run `python scripts/find_source_text_tests.py --write`"
    )


def test_no_new_test_searches_the_text_of_app_py():
    found = detector.find_source_text_tests()
    assert len(found) <= CEILING, (
        f"{len(found)} tests search the text of app.py; the ceiling is {CEILING}. Test the behaviour instead: run the "
        "application with AppTest, or import the function and call it. List: python scripts/find_source_text_tests.py"
    )


def test_a_replaced_test_lowers_the_ceiling():
    found = detector.find_source_text_tests()
    assert len(found) >= CEILING, f"Only {len(found)} tests search the text of app.py now. Lower CEILING in this file to {len(found)}."


PLANTED = '''
from pathlib import Path
from streamlit.testing.v1 import AppTest
from application_text import application_text

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"
APP = (ROOT / "app.py").read_text(encoding="utf-8")


def test_a_presence_by_module_name():
    assert "widget" in APP


def test_b_absence_by_local_read():
    source = Path("app.py").read_text(encoding="utf-8")
    assert "invented" not in source


def test_c_count_by_path_variable():
    text = APP_PATH.read_text(encoding="utf-8")
    assert text.count("route") == 2


def test_d_another_module():
    text = (APP_PATH.parent / "other_module.py").read_text(encoding="utf-8")
    assert "widget" in text


def test_e_whole_application():
    assert "invented" not in application_text()


def test_f_runs_the_application():
    at = AppTest.from_file(str(ROOT / "app.py")).run()
    assert "widget" in at.title[0].value
'''

PLANTED_PARSER = '''
import ast
from pathlib import Path

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_g_parses_the_file():
    tree = ast.parse(APP_PATH.read_text(encoding="utf-8"))
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "render" in names
'''

PLANTED_BY_TABLE = '''
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = {"app": ROOT / "app.py"}


def test_h_reads_the_table():
    for path in TABLE.values():
        assert path.read_text(encoding="utf-8")
'''


def test_the_detector_counts_a_search_of_the_text_of_app_py_and_nothing_else(tmp_path):
    (tmp_path / "test_planted.py").write_text(PLANTED, encoding="utf-8")
    found = detector.find_source_text_tests(tmp_path)
    # a: a name that holds the text. b: a read inside the test. c: a path variable. Not d (another module), not e (the
    # whole application), not f (runs the application).
    assert {(item.test, item.kind) for item in found} == {
        ("test_a_presence_by_module_name", "presence"),
        ("test_b_absence_by_local_read", "absence"),
        ("test_c_count_by_path_variable", "presence"),
    }


def test_a_file_that_parses_app_py_or_holds_its_path_in_a_table_is_listed_as_a_reader(tmp_path):
    (tmp_path / "test_parser.py").write_text(PLANTED_PARSER, encoding="utf-8")
    (tmp_path / "test_table.py").write_text(PLANTED_BY_TABLE, encoding="utf-8")
    (tmp_path / "test_planted.py").write_text(PLANTED, encoding="utf-8")
    found = detector.find_source_text_tests(tmp_path)
    assert {item.file for item in found} == {"test_planted.py"}  # the parser and the table search no text
    assert detector.other_readers(found, tmp_path) == ["test_parser.py", "test_table.py"]


def make_application(root, **files):
    (root / "pages").mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        folder = root / "pages" if name.startswith("page_") else root
        (folder / f"{name}.py").write_text(text, encoding="utf-8")
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_x.py").write_text("SECRET = 'only in a test'", encoding="utf-8")
    return root


def test_the_application_is_every_module_in_the_root_and_in_pages(tmp_path):
    make_application(tmp_path, app="A = 1", helper="B = 2", page_one="C = 3")
    assert [path.name for path in application.application_paths(tmp_path)] == ["app.py", "helper.py", "page_one.py"]
    assert "only in a test" not in application.application_text(tmp_path)


def test_the_real_application_includes_app_py_the_pages_and_the_other_modules():
    paths = application.application_paths()
    assert application.ROOT / "app.py" in paths
    assert set((application.ROOT / "pages").glob("*.py")) <= set(paths)
    assert application.ROOT / "durable_account_store.py" in paths
    assert not any("tests" in path.parts for path in paths)


@pytest.mark.parametrize(
    "check, forbidden",
    [
        (corrections.test_the_invented_results_are_gone_from_the_application, "94.2%"),
        (corrections.test_the_invented_results_are_gone_from_the_application, "base_score / 3.0"),
        (corrections.test_the_invented_results_are_gone_from_the_application, "0.60 if lifts_per_min"),
        (data_export.test_the_regression_table_is_saved_with_the_workspace, "reg_dataset"),
    ],
)
def test_a_forbidden_text_is_found_after_it_moves_out_of_app_py(monkeypatch, tmp_path, check, forbidden):
    clean = make_application(tmp_path / "clean", app="A = 1", other="B = 2")
    moved = make_application(tmp_path / "moved", app="A = 1", other=f"B = '{forbidden}'")
    monkeypatch.setattr(application, "ROOT", clean)
    check()  # nothing forbidden anywhere: passes
    monkeypatch.setattr(application, "ROOT", moved)
    with pytest.raises(AssertionError):
        check()  # the text is in a module that is not app.py: still found
