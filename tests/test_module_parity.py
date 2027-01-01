import io
import json
import zipfile

import pytest
import pandas as pd

from shoir_module_parity import (
    _build_export_zip,
    parity_keys,
    summarize_module_dataframe,
    validate_module_dataframe,
)


def test_parity_keys_are_stable_and_module_specific():
    first = parity_keys("Quality Engineering & Reliability")
    again = parity_keys("Quality Engineering & Reliability")
    other = parity_keys("Advanced Planning & Scheduling")
    assert first == again
    assert first["data"] != other["data"]
    assert first["validation"] != other["validation"]


def test_validation_detects_duplicates_and_missing_values():
    df = pd.DataFrame([[1, None], [1, 2]], columns=["Metric", "Value"])
    report = validate_module_dataframe(df)
    assert report["rows"] == 2
    assert report["columns"] == 2
    assert report["duplicate_rows"] == 0
    assert report["missing_cells"] == 1
    assert report["score"] < 100
    assert report["status"] == "REVIEW"


def test_summary_contains_numeric_statistics():
    df = pd.DataFrame({"Line": ["A", "B", "C"], "Throughput": [10, 20, 30], "Cost": [5, 7, 9]})
    summary = summarize_module_dataframe(df)
    assert summary["Rows"] == 3
    assert summary["Numeric Measures"] == 2
    numeric = summary["numeric_summary"]
    assert set(["Measure", "mean", "median", "min", "max"]).issubset(numeric.columns)
    assert float(numeric.loc[numeric["Measure"] == "Throughput", "mean"].iloc[0]) == 20.0


def test_evidence_bundle_contains_data_validation_results_and_manifest():
    df = pd.DataFrame({"Category": ["A", "B"], "Value": [10, 20]})
    validation = validate_module_dataframe(df)
    results = summarize_module_dataframe(df)
    bundle = _build_export_zip("Test Module", df, validation, results, b"xlsx-placeholder", None)

    with zipfile.ZipFile(io.BytesIO(bundle), "r") as zf:
        names = set(zf.namelist())
        assert "test_module_data.csv" in names
        assert "test_module_validation.json" in names
        assert "test_module_results.json" in names
        assert "test_module_universal_parity.xlsx" in names
        assert "manifest.json" in names


SHADOW = "ShadowShift \u2014 Micro-Loss & Recovery Intelligence"


def _state(monkeypatch, **tables):
    import streamlit as st
    state = dict(tables)
    monkeypatch.setattr(st, "session_state", state)
    return state


def _open_module(state):
    import shoir_module_parity as parity
    return state[parity._init_state(SHADOW)["data"]]


def test_an_unchanged_copy_of_a_result_follows_the_result(monkeypatch):
    first, second = pd.DataFrame({"Events": [0]}), pd.DataFrame({"Events": [8]})
    state = _state(monkeypatch, shadowshift_next_experiments_df=first)
    assert _open_module(state)["Events"].tolist() == [0]
    state["shadowshift_next_experiments_df"] = second
    assert _open_module(state)["Events"].tolist() == [8]
    assert state[parity_keys(SHADOW)["results"]]["Rows"] == 1
    state["shadowshift_next_experiments_df"] = pd.DataFrame()
    assert _open_module(state).empty


def test_a_copy_of_the_shared_table_follows_it(monkeypatch):
    state = _state(monkeypatch, universal_active_dataset=pd.DataFrame({"Load": [1]}))
    assert _open_module(state)["Load"].tolist() == [1]
    state["universal_active_dataset"] = pd.DataFrame({"Load": [2]})
    assert _open_module(state)["Load"].tolist() == [2]


def test_what_the_user_changed_or_imported_stays(monkeypatch):
    import shoir_module_parity as parity
    state = _state(monkeypatch, shadowshift_event_df=pd.DataFrame({"Events": [0]}))
    _open_module(state)
    parity._apply_module_edit(SHADOW, pd.DataFrame({"Events": [5]}))
    state["shadowshift_event_df"] = pd.DataFrame({"Events": [8]})
    assert _open_module(state)["Events"].tolist() == [5]
    parity._store_import(SHADOW, pd.DataFrame({"Events": [7]}), "mine.csv", "mine", "hash:mine")
    assert _open_module(state)["Events"].tolist() == [7]


def _editor(state, **changes):
    from shoir_module_parity import module_token
    state[f"module_parity_editor_{module_token(SHADOW)}"] = {"edited_rows": {}, "added_rows": [], "deleted_rows": [], **changes}


@pytest.mark.parametrize("changes", [{"edited_rows": {0: {"Events": 999}}}, {"added_rows": [{"Events": 1}]}, {"deleted_rows": [0]}])
def test_a_change_typed_while_the_source_moves_on_is_not_lost(monkeypatch, changes):
    state = _state(monkeypatch, shadowshift_event_df=pd.DataFrame({"Events": [0]}))
    _open_module(state)
    _editor(state, **changes)
    state["shadowshift_event_df"] = pd.DataFrame({"Events": [8]})
    assert _open_module(state)["Events"].tolist() == [0], "the editor still holds a change to this table"
    _editor(state)
    assert _open_module(state)["Events"].tolist() == [8]


def test_a_restored_copy_stays_when_its_source_was_too_large_to_save(monkeypatch):
    for source in ("shadowshift_event_df", "universal_active_dataset"):
        state = _state(monkeypatch, **{source: pd.DataFrame({"Events": [3]})})
        _open_module(state)
        del state[source]
        assert _open_module(state)["Events"].tolist() == [3]


def test_a_copy_of_a_result_does_not_turn_into_the_shared_table(monkeypatch):
    state = _state(monkeypatch, shadowshift_event_df=pd.DataFrame({"Events": [0]}))
    _open_module(state)
    state["universal_active_dataset"] = pd.DataFrame({"Load": [1]})
    state["shadowshift_event_df"] = pd.DataFrame({"Events": [8]})
    assert _open_module(state).to_dict("list") == {"Events": [8]}


def test_a_table_that_the_editor_rewrites_still_follows_its_source():
    from streamlit.testing.v1 import AppTest

    def page():
        import pandas as pd
        import streamlit as st
        from shoir_module_parity import render_universal_module_parity
        st.session_state.setdefault("current_user", "synthetic-user")
        st.session_state["shadowshift_event_df"] = pd.DataFrame({"Mixed": ["a", st.session_state.get("figure", 1)], 7: [1, 2]})
        render_universal_module_parity("ShadowShift \u2014 Micro-Loss & Recovery Intelligence", phase="prepare")

    at = AppTest.from_function(page, default_timeout=60).run().run()
    at.session_state["figure"] = 2
    at.run()
    assert not at.exception and at.session_state[parity_keys(SHADOW)["data"]]["Mixed"].tolist() == ["a", 2]


def test_a_file_named_like_the_data_hub_is_not_replaced_by_the_hub():
    import streamlit as st

    import shoir_module_parity as parity
    keys = parity_keys("Quality Engineering & Reliability")
    st.session_state.clear()
    own = pd.DataFrame({"Hours": [1, 2]})
    parity._store_copy(keys, own, "Shared Data Hub export.csv")
    st.session_state["universal_active_dataset"] = pd.DataFrame({"Hours": [9]})
    assert parity._newer_source("Quality Engineering & Reliability", keys) is None
    parity._store_copy(keys, own, "Shared Data Hub")
    assert parity._newer_source("Quality Engineering & Reliability", keys)[0]["Hours"].tolist() == [9]
    st.session_state.clear()


@pytest.mark.parametrize("label", ["new copy", "copy saved by an earlier release"])
def test_a_module_export_of_built_in_template_rows_says_they_are_sample_data(monkeypatch, label):
    from shoir_first_steps import SAMPLE_SOURCE
    from shoir_industrial_workbook import _starter_templates
    from shoir_lineage import activate_dataset
    import shoir_module_parity as parity

    state = _state(monkeypatch)
    rows = _starter_templates()["OEE Starter"]["data"]
    activate_dataset(state, rows, source="Industrial Workbook template: OEE Starter", status="DEMO", source_key="sample")
    if label != "new copy":
        parity._store_copy(parity_keys(SHADOW), rows, "Shared Data Hub")
    data = _open_module(state)
    archive = _build_export_zip(SHADOW, data, validate_module_dataframe(data), summarize_module_dataframe(data), b"", None)
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        source = json.loads(zf.read("manifest.json"))["table_source"]["source"]
    assert SAMPLE_SOURCE in source and "OEE Starter" in source
