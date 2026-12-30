"""A table on screen carries no formula out through Streamlit's own download or copy (REQ-040).

Streamlit puts a download button and a copy command on every table, and both take what the table holds. The tests look at
what is sent to the browser, which is what a download or a copy would contain, and at the way the two entry points of
the app install the protection. No service is contacted.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pytest
import streamlit as st
from hypothesis import given, settings
from hypothesis import strategies as strategies
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest

import shoir_table_view
from shoir_safe_export import _inert, inert_table, safe_csv

ROOT = Path(__file__).resolve().parents[1]
LINK = '=HYPERLINK("http://example.test","Open")'
COMMAND = "=cmd|' /C calc'!A0"


def imported() -> pd.DataFrame:
    """A table as a supplier's file could bring it: formulas in the cells, in a heading and in a row label."""
    return pd.DataFrame(
        {"Part": [LINK, COMMAND, "Plain", "-5"], "Qty": [-5, 2, 3, 4], "=1+1": ["@SUM(A1)", "ok", "", "a;=b"]},
        index=pd.Index(["+row", "r2", "r3", "r4"]),
    )


def what_the_browser_gets(at: AppTest, position: int = 0) -> pd.DataFrame:
    return at.dataframe[position].value


# --------------------------------------------------------------------------------- the rule on a table

def test_text_that_a_spreadsheet_would_run_gets_an_apostrophe_in_cells_headings_and_row_labels():
    shown = inert_table(imported())
    # Worked by hand from the rule in shoir_safe_export: a text that starts with = + - or @ gets "'", unless it is a plain
    # number ("-5"); a part after ";" is read as a new cell ("a;=b"); numbers and ordinary text stay.
    assert shown["Part"].tolist() == ["'" + LINK, "'" + COMMAND, "Plain", "-5"]
    assert shown["Qty"].tolist() == [-5, 2, 3, 4]
    assert shown["'=1+1"].tolist() == ["'@SUM(A1)", "ok", "", "a;'=b"]
    assert shown.index.tolist() == ["'+row", "r2", "r3", "r4"]
    assert list(shown.columns) == ["Part", "Qty", "'=1+1"]


def test_the_table_that_was_given_is_not_changed():
    table = imported()
    before = table.copy(deep=True)
    inert_table(table)
    pd.testing.assert_frame_equal(table, before)


def test_a_table_with_nothing_to_change_comes_back_as_the_same_object():
    table = pd.DataFrame({"Part": ["Bolt", "Nut", "-5", "+3.2", "1e-3"], "Qty": [1, 2, 3, 4, 5]}, index=["a", "b", "c", "d", "e"])
    assert inert_table(table) is table


def test_headings_stay_when_a_chart_looks_its_columns_up_by_name():
    shown = inert_table(imported(), column_labels=False)
    assert list(shown.columns) == ["Part", "Qty", "=1+1"]
    assert shown.index.tolist() == ["'+row", "r2", "r3", "r4"] and shown["Part"].tolist()[0] == "'" + LINK


def test_text_columns_of_every_kind_are_checked_including_the_ones_that_pyarrow_holds():
    cells = [LINK, "Plain"]
    table = pd.DataFrame({
        "arrow_string": pd.Series(cells, dtype=pd.ArrowDtype(pa.string())),
        "arrow_large": pd.Series(cells, dtype=pd.ArrowDtype(pa.large_string())),
        "arrow_dictionary": pd.Series(cells, dtype=pd.ArrowDtype(pa.dictionary(pa.int8(), pa.string()))),
        "category": pd.Series(cells, dtype="category"),
        "string": pd.Series(cells, dtype="string"),
        "object": pd.Series(cells, dtype=object),
    })
    shown = inert_table(table)
    for name in table.columns:
        assert shown[name].tolist() == ["'" + LINK, "Plain"], name
    # The file that a person downloads from the app's own buttons is written by the same rule.
    lines = safe_csv(table, index=False).splitlines()
    assert lines[1].count("'=HYPERLINK") == 6, lines[1]  # every one of the six columns, none left as a formula
    assert lines[2] == "Plain,Plain,Plain,Plain,Plain,Plain"


def test_an_arrow_backed_index_and_heading_are_checked():
    table = pd.DataFrame({"x": [1, 2]}, index=pd.Index(["=A1", "ok"], dtype=pd.ArrowDtype(pa.string())))
    assert inert_table(table).index.tolist() == ["'=A1", "ok"]


@settings(max_examples=300, deadline=None)
@given(strategies.lists(strategies.text(alphabet="=+-@\t\r\n;'ab1 .%＝＋－＠", max_size=6), min_size=1, max_size=8))
def test_the_quick_check_never_skips_a_text_that_the_rule_would_change(values):
    assert inert_table(pd.DataFrame({"x": values}))["x"].tolist() == [_inert(value) for value in values]


# --------------------------------------------------------------------------------- what reaches the browser

def _show_with_every_call():
    import pandas as pd
    import streamlit as st

    import shoir_table_view

    shoir_table_view.install_safe_tables()
    table = pd.DataFrame({"Part": ['=HYPERLINK("http://example.test","Open")', "Plain"], "Qty": [-5, 2]}, index=["+row", "r2"])
    st.dataframe(table, hide_index=False, width="stretch")
    shoir_table_view.show_first(table, 10, hide_index=False)
    st.write(table)
    st.columns(2)[0].dataframe(table)
    with st.sidebar:
        st.dataframe(table)
    st.dataframe(data=table)


def test_every_way_of_showing_a_table_sends_the_browser_the_safe_text():
    at = AppTest.from_function(_show_with_every_call, default_timeout=60).run()
    assert not at.exception
    assert len(at.dataframe) == 6
    for position in range(6):
        shown = what_the_browser_gets(at, position)
        assert shown["Part"].tolist() == ["'=HYPERLINK(\"http://example.test\",\"Open\")", "Plain"], position
        assert shown["Qty"].tolist() == [-5, 2], position
        assert shown.index.tolist() == ["'+row", "r2"], position


def _show_other_kinds():
    import numpy as np
    import pandas as pd
    import streamlit as st

    import shoir_table_view

    shoir_table_view.install_safe_tables()
    st.dataframe([{"Part": "=1+1", "Qty": 3}, {"Part": "ok", "Qty": 4}])
    st.dataframe({"Part": ["=1+1", "ok"], "Qty": [3, 4]})
    st.dataframe(pd.Series(["=1+1", "ok"], name="Part"))
    st.dataframe(np.array([["=1+1", "ok"], ["x", "y"]]))
    st.dataframe(pd.DataFrame({"Qty": [1.5, -2.5]}).style.format("{:.1f}"))
    st.dataframe(pd.DataFrame({"Part": ["=1+1"], "Qty": [1.5]}).style.format({"Qty": "{:.1f}"}))


def test_lists_dictionaries_series_arrays_and_styled_tables_are_made_safe_too():
    at = AppTest.from_function(_show_other_kinds, default_timeout=60).run()
    assert not at.exception and len(at.dataframe) == 6
    assert what_the_browser_gets(at, 0)["Part"].tolist() == ["'=1+1", "ok"]
    assert what_the_browser_gets(at, 1)["Part"].tolist() == ["'=1+1", "ok"]
    assert what_the_browser_gets(at, 2)["Part"].tolist() == ["'=1+1", "ok"]
    assert what_the_browser_gets(at, 3).iloc[0, 0] == "'=1+1" and what_the_browser_gets(at, 3).iloc[1].tolist() == ["x", "y"]
    assert what_the_browser_gets(at, 4)["Qty"].tolist() == [1.5, -2.5]
    assert what_the_browser_gets(at, 5)["Part"].tolist() == ["'=1+1"]


def test_a_styled_table_of_numbers_keeps_its_style_and_one_with_text_to_make_safe_loses_it():
    numbers = pd.DataFrame({"Qty": [1.5, -2.5]}).style.format("{:.1f}")
    assert shoir_table_view.inert_data(numbers) is numbers
    with_text = pd.DataFrame({"Part": ["=1+1"], "Qty": [1.5]}).style.format({"Qty": "{:.1f}"})
    shown = shoir_table_view.inert_data(with_text)
    assert isinstance(shown, pd.DataFrame) and shown["Part"].tolist() == ["'=1+1"]


def test_what_needs_no_change_reaches_streamlit_as_it_was_given():
    for given_data in (np.array([[1, 2], [3, 4]]), [{"a": 1}], {"a": [1, 2]}, None, pd.DataFrame({"a": [1]})):
        assert shoir_table_view.inert_data(given_data) is given_data


def test_something_that_cannot_be_a_table_is_passed_on_for_streamlit_to_refuse_as_before():
    unknown = object.__new__(type("Unknown", (), {}))
    assert shoir_table_view.inert_data(unknown) is unknown


def test_a_chart_keeps_the_names_of_its_columns_and_has_safe_row_labels():
    seen: list[pd.DataFrame] = []

    def original(self, data=None, **options):
        seen.append(data)

    guarded = shoir_table_view._guard(original, False)
    guarded(None, imported(), x="Part", y="Qty")
    assert list(seen[0].columns) == ["Part", "Qty", "=1+1"]
    assert seen[0].index.tolist() == ["'+row", "r2", "r3", "r4"] and seen[0]["Part"].iloc[0].startswith("'=")


def test_the_options_and_the_answer_of_the_table_pass_through():
    calls = []

    def original(self, data=None, width="stretch", *, key=None, on_select="ignore", **options):
        calls.append((width, key, on_select, options))
        return "the selection"

    guarded = shoir_table_view._guard(original, True)
    assert guarded(None, imported(), "content", key="k", on_select="rerun", hide_index=True) == "the selection"
    assert calls == [("content", "k", "rerun", {"hide_index": True})]


# --------------------------------------------------------------------------------- the two entry points install it

@pytest.fixture
def fresh_streamlit(monkeypatch):
    """Streamlit as it is before the app has touched it, and as it was afterwards."""
    for name in shoir_table_view._GUARDED:
        current = getattr(DeltaGenerator, name)
        original = current.__wrapped__ if getattr(current, shoir_table_view._MARK, False) else current
        monkeypatch.setattr(DeltaGenerator, name, original)
        monkeypatch.setattr(st, name, getattr(st._main, name))
    assert shoir_table_view.guarded_methods() == []


def test_install_guards_streamlit_once_and_again_changes_nothing(fresh_streamlit):
    shoir_table_view.install_safe_tables()
    assert sorted(shoir_table_view.guarded_methods()) == sorted(shoir_table_view._GUARDED)
    first = DeltaGenerator.dataframe
    shoir_table_view.install_safe_tables()
    assert DeltaGenerator.dataframe is first and st.dataframe.__func__ is first


def test_the_function_of_the_module_is_guarded_again_when_something_put_the_original_back(fresh_streamlit, monkeypatch):
    """The tests do this after each test (conftest.py), and a later run of the app has to guard the table function again."""
    streamlits_own = st.dataframe
    shoir_table_view.install_safe_tables()
    guarded = DeltaGenerator.dataframe
    assert st.dataframe.__func__ is guarded
    monkeypatch.setattr(st, "dataframe", streamlits_own)
    assert st.dataframe.__func__ is not guarded
    shoir_table_view.install_safe_tables()
    assert st.dataframe.__func__ is guarded and DeltaGenerator.dataframe is guarded


def test_a_table_function_that_a_test_put_in_place_is_left_alone(fresh_streamlit, monkeypatch):
    mine = lambda *args, **options: "mine"  # noqa: E731
    monkeypatch.setattr(st, "dataframe", mine)
    shoir_table_view.install_safe_tables()
    assert st.dataframe is mine
    assert DeltaGenerator.dataframe is not mine and getattr(DeltaGenerator.dataframe, shoir_table_view._MARK)


def test_the_main_screen_installs_it(fresh_streamlit):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert not at.exception
    assert sorted(shoir_table_view.guarded_methods()) == sorted(shoir_table_view._GUARDED)


def test_a_page_that_is_opened_first_installs_it():
    """In a new process, because the import of the page's access check happens once per process."""
    code = "import shoir_page_access, shoir_table_view; print(sorted(shoir_table_view.guarded_methods()))"
    done = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); {code}"],
                          capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert done.returncode == 0, done.stderr[-800:]
    assert done.stdout.strip().splitlines()[-1] == str(sorted(shoir_table_view._GUARDED))


def _show_static_tables():
    import pandas as pd
    import streamlit as st

    import shoir_table_view

    shoir_table_view.install_safe_tables()
    st.table(pd.DataFrame({"Part": ["=1+1", "Plain"], "Qty": [-5, 2]}, index=["+row", "r2"]))
    st.table({"Factor": ["@SUM(A1)", "ok"], "Value": ["0.500", "1.000"]})


def test_a_static_table_is_made_safe_too():
    at = AppTest.from_function(_show_static_tables, default_timeout=60).run()
    assert not at.exception and len(at.table) == 2
    first, second = at.table[0].value, at.table[1].value
    assert first["Part"].tolist() == ["'=1+1", "Plain"] and first["Qty"].tolist() == [-5, 2]
    assert first.index.tolist() == ["'+row", "r2"]
    assert second["Factor"].tolist() == ["'@SUM(A1)", "ok"] and second["Value"].tolist() == ["0.500", "1.000"]


# --------------------------------------------------------------------------------- tables that a person edits

def _show_an_editor():
    import pandas as pd
    import streamlit as st

    import shoir_table_view

    shoir_table_view.install_safe_tables()
    given = pd.DataFrame({"Part": ["=1+1", "Plain"], "Qty": [-5, 2]})
    returned = st.data_editor(given, key="parts")
    st.session_state["unchanged"] = bool(returned.equals(given)) and list(returned.dtypes) == list(given.dtypes)


def test_an_editable_table_sends_the_browser_safe_text_and_gives_the_app_the_original():
    at = AppTest.from_function(_show_an_editor, default_timeout=60).run()
    assert not at.exception
    assert what_the_browser_gets(at)["Part"].tolist() == ["'=1+1", "Plain"]
    assert at.session_state["unchanged"] is True


def edited(data: object, change, **options):
    """Call a guarded editor whose Streamlit original applies ``change`` to what was shown, as a person's typing does."""
    seen = {}

    def original(self, data, *args, **kwargs):
        seen["shown"], seen["options"] = data, kwargs
        return change(data.copy(deep=True) if hasattr(data, "copy") else data)

    result = shoir_table_view._guard_editor(original)(None, data, **options)
    return result, seen


def test_what_a_person_types_is_kept_and_untouched_cells_keep_their_first_text():
    given = imported()

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        assert shown["Part"].tolist() == ["'" + LINK, "'" + COMMAND, "Plain", "-5"]
        shown.iloc[2, 0] = "=typed by me"  # A cell that the app did not mark: kept as typed.
        shown.iloc[1, 0] = "'=changed"  # A marked cell that the person changed: their text, without the app's mark.
        shown = shown.drop(shown.index[3])  # A deleted row does not move the originals onto other rows.
        shown.loc["new row"] = ["=new", 7, "'as typed"]
        return shown

    result, _ = edited(given, person)
    assert result.iloc[:, 0].tolist() == [LINK, "=changed", "=typed by me", "=new"]
    assert result["=1+1"].tolist() == ["@SUM(A1)", "ok", "", "'as typed"]
    assert result.index.tolist() == ["+row", "r2", "r3", "new row"]
    assert result["Qty"].tolist() == [-5, 2, 3, 7]
    pd.testing.assert_frame_equal(given, imported())


def test_an_edit_next_to_a_mark_inside_the_text_does_not_save_the_apostrophe():
    # A spreadsheet starts a new cell after ";", so the app also marks what follows it.
    given = pd.DataFrame({"Note": ["a;=b", "=c;=d", "x;'=typed before"]})

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        assert shown["Note"].tolist() == ["a;'=b", "'=c;'=d", "x;'=typed before"]
        shown.loc[0, "Note"] = "aa;'=b"
        shown.loc[1, "Note"] = "'=c;'=dd"
        return shown

    result, _ = edited(given, person)
    assert result["Note"].tolist() == ["aa;=b", "=c;=dd", "x;'=typed before"]


def test_a_marked_cell_copied_to_another_place_brings_its_first_text():
    given = pd.DataFrame({"Note": ["- see page 2", "plain", "also plain"], "Other": ["a", "'- see page 2", "c"]})

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        assert shown["Note"].tolist() == ["'- see page 2", "plain", "also plain"]
        shown.loc[1, "Note"] = shown.loc[0, "Note"]  # A row in which this column had no mark.
        shown.loc[2, "Other"] = shown.loc[0, "Note"]  # A column in which the app marked nothing.
        shown.loc[3] = [shown.loc[0, "Note"], "d"]  # A new row.
        return shown

    result, _ = edited(given, person)
    assert result["Note"].tolist() == ["- see page 2", "- see page 2", "also plain", "- see page 2"]
    # The second cell of "Other" held an apostrophe before the app showed it, and nobody touched it.
    assert result["Other"].tolist() == ["a", "'- see page 2", "- see page 2", "d"]


def test_an_edited_copy_of_a_marked_cell_loses_the_mark_in_a_column_that_had_none():
    given = pd.DataFrame({"Note": ["- see page 2", "plain"], "Other": ["a", "b"]})

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        shown.loc[1, "Other"] = "'- see page 3"  # Copied from "Note", then 2 changed to 3.
        shown.loc[2] = ["new", "'- see page 4"]
        return shown

    result, _ = edited(given, person)
    assert result["Other"].tolist() == ["a", "- see page 3", "- see page 4"]


def test_rows_that_share_a_label_keep_their_own_text():
    given = pd.DataFrame({"Note": ["=x", "'=x"]}, index=[0, 0])  # Both are shown as "'=x".
    result, _ = edited(given, lambda shown: shown)
    assert result["Note"].tolist() == ["=x", "'=x"]


def test_a_renamed_row_keeps_the_apostrophe_that_the_person_had_typed():
    given = pd.DataFrame({"Note": ["=x", "x;'=typed before"]}, index=["a", "b"])

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        shown.index = ["a", "c"]
        return shown

    result, _ = edited(given, person)
    assert result["Note"].tolist() == ["=x", "x;'=typed before"] and result.index.tolist() == ["a", "c"]


def test_a_marked_heading_or_row_label_copied_into_a_cell_brings_its_first_text():
    given = pd.DataFrame({"=1+1": ["x"], "Free": ["y"], "More": ["z"]}, index=["+row"])

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        assert list(shown.columns) == ["'=1+1", "Free", "More"] and shown.index.tolist() == ["'+row"]
        shown.iloc[0, 1] = "'=1+1"
        shown.iloc[0, 2] = "'+row"
        return shown

    result, _ = edited(given, person)
    assert result.iloc[0].tolist() == ["x", "=1+1", "+row"]


def test_the_options_that_name_columns_follow_a_marked_heading_and_the_answer_has_the_first_heading():
    given = imported()
    options = {"column_config": {"=1+1": "settings", "Qty": "other"}, "column_order": ["=1+1", "Part"],
               "disabled": ["=1+1"], "hide_index": True}
    result, seen = edited(given, lambda shown: shown, **options)
    assert seen["options"] == {"column_config": {"'=1+1": "settings", "Qty": "other"}, "column_order": ["'=1+1", "Part"],
                               "disabled": ["'=1+1"], "hide_index": True}
    assert list(result.columns) == ["Part", "Qty", "=1+1"]
    pd.testing.assert_frame_equal(result, given, check_index_type=False)


def test_a_choice_column_stays_a_choice_column():
    given = pd.DataFrame({"Mode": pd.Categorical(["=a", "b"], categories=["=a", "b", "c"])})

    def person(shown: pd.DataFrame) -> pd.DataFrame:
        assert isinstance(shown["Mode"].dtype, pd.CategoricalDtype)
        assert list(shown["Mode"].cat.categories) == ["'=a", "b", "c"]
        shown.loc[1, "Mode"] = "'=a"
        return shown

    result, _ = edited(given, person)
    assert result["Mode"].tolist() == ["=a", "=a"] and list(result["Mode"].cat.categories) == ["=a", "b", "c"]


def test_an_original_that_already_carries_an_apostrophe_is_not_taken_for_the_mark():
    given = pd.DataFrame({"Note": ["=x", "'=x", "'+kept"]})
    result, _ = edited(given, lambda shown: shown)
    assert result["Note"].tolist() == ["=x", "'=x", "'+kept"]


def test_an_editor_with_nothing_to_change_is_given_the_table_itself():
    plain = pd.DataFrame({"Part": ["a"], "Qty": [-5]})
    _, seen = edited(plain, lambda shown: shown)
    assert seen["shown"] is plain


def test_rows_given_as_a_list_are_made_safe_and_come_back_as_a_list():
    rows = [{"Part": "=1+1", "Qty": 1}]
    seen = []

    def original(self, data, *args, **options):
        seen.append(data)
        return data.copy()

    result = shoir_table_view._guard_editor(original)(None, rows)
    assert seen[0]["Part"].tolist() == ["'=1+1"]
    assert result == [{"Part": "=1+1", "Qty": 1}]
