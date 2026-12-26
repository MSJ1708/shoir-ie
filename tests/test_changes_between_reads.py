"""Two reads of the same source are compared record by record, by a column that names each record."""
from __future__ import annotations

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from shoir_table_checks import compare_by_key, key_columns

BEFORE = pd.DataFrame({"id": [1, 2, 3], "site": ["A", "A", "B"], "qty": [5, None, 7], "tags": [["x"], ["y"], []], "old": [1, 1, 1]})
AFTER = pd.DataFrame({"id": [2.0, 3.0, 4.0], "site": ["A", "C", "B"], "qty": [None, 7.0, 1.0], "tags": [["y"], ["z"], []], "new": [1, 1, 1]})


def test_new_gone_and_changed_records():
    found = compare_by_key(BEFORE, AFTER, "id")
    assert (found["new"], found["gone"], found["changed"], found["same"]) == ([4], [1], 1, 1)
    assert found["changes"].values.tolist() == [[3, "site", "B", "C"], [3, "tags", "[]", "['z']"]]
    assert found["columns_not_compared"] == ["new", "old"]


def test_only_a_column_that_names_each_row_can_be_the_key():
    assert key_columns(BEFORE, AFTER) == ["id"]
    assert key_columns(pd.DataFrame({"id": [1, 1]}), pd.DataFrame({"id": [1, 2]})) == []
    assert key_columns(pd.DataFrame({"id": [1, None]}), pd.DataFrame({"id": [1, 2]})) == []
    assert key_columns(pd.DataFrame([[1, 2]], columns=["id", "id"]), pd.DataFrame({"id": [1]})) == []
    assert key_columns(pd.DataFrame({"id": [1, "1"]}), pd.DataFrame({"id": [1]})) == ["id"]
    assert key_columns(pd.DataFrame({"id": [5, 5.0]}, dtype=object), pd.DataFrame({"id": [1]})) == []
    with pytest.raises(ValueError, match="does not name each row"):
        compare_by_key(BEFORE, AFTER, "site")


def _screen():
    import pandas as pd
    import streamlit as st

    from shoir_enterprise_ops import render_changes_since_last_read

    render_changes_since_last_read({"frame": pd.DataFrame({"id": [1, 2], "q": [1, 2]}), "complete": st.session_state.get("whole", True)}, pd.DataFrame({"id": [2, 3], "q": [5, 3]}), True)
    render_changes_since_last_read(None, pd.DataFrame({"id": [2]}), True)


def test_the_screen_does_not_call_a_record_gone_after_an_incomplete_read():
    at = AppTest.from_function(_screen, default_timeout=30).run()
    assert not at.exception
    assert {metric.label: metric.value for metric in at.metric} == {"New": "1", "Not in this read": "1", "Changed": "1", "Same": "0"}
    assert not any("incomplete" in item.value for item in at.caption)
    at.session_state["whole"] = False
    at.run()
    assert any("incomplete" in item.value for item in at.caption)


def _hub():
    import pandas as pd
    import streamlit as st

    import shoir_enterprise_layer as ent
    from shoir_enterprise_ops import render_connectivity_extension

    reads = st.session_state.setdefault("reads", [])

    def fetch(*_args, **_kwargs):
        reads.append(1)
        return {"status": "Healthy", "detail": "ok", "complete": True, "schema_mapping": {}, "frame": pd.DataFrame({"id": [1, len(reads) + 1], "qty": [len(reads), 9]})}

    ent.fetch_connector_sample = fetch
    render_connectivity_extension()


def test_the_second_read_of_a_source_is_compared_with_the_first(tmp_path, monkeypatch):
    import shoir_enterprise_layer as ent

    monkeypatch.setattr(ent, "DEFAULT_DB", str(tmp_path / "hub.db"))
    monkeypatch.setattr(ent, "_remote", lambda: False)
    monkeypatch.setattr(ent, "fetch_connector_sample", ent.fetch_connector_sample)
    at = AppTest.from_function(_hub, default_timeout=60)
    at.session_state["current_user"] = "alice"
    at.run()
    assert not at.exception, [item.value for item in at.exception]
    at.selectbox(key="conn_wizard_system").select("REST").run()
    at.text_input(key="conn_wizard_endpoint").set_value("https://data.example.com/orders").run()
    protocol = at.selectbox(key="conn_wizard_protocol_REST")
    at.session_state["connector_last_test"] = {"connector_id": "C1", "status": "Healthy", "latency_ms": 1.0, "detail": "ok"}
    at.session_state["_connector_tested"] = ["alice", protocol.value, "https://data.example.com/orders"]
    at.run()
    at.button(key="conn_sample_fetch").click().run()
    assert not at.exception and "New" not in [metric.label for metric in at.metric]
    at.button(key="conn_sample_fetch").click().run()
    assert not at.exception, [item.value for item in at.exception]
    counts = {metric.label: metric.value for metric in at.metric}
    assert (counts["New"], counts["Not in this read"], counts["Changed"], counts["Same"]) == ("1", "1", "1", "0")

    at.session_state["_connector_tested"] = ["alice", protocol.value, "https://other.example.com/orders"]
    at.text_input(key="conn_wizard_endpoint").set_value("https://other.example.com/orders").run()
    at.button(key="conn_sample_fetch").click().run()
    assert not at.exception and "New" not in [metric.label for metric in at.metric]


def test_the_earlier_read_and_its_address_are_not_saved():
    from workspace_persistence import _EXACT_EXCLUDE

    from shoir_data_export import _not_saved_tables

    read = {"frame": pd.DataFrame({"id": [1]}), "complete": True, "read_from": ["x"]}
    assert {"_connector_sample_before", "_connector_sample_latest"} <= _EXACT_EXCLUDE
    assert _not_saved_tables({"_connector_sample_before": read, "_connector_sample_latest": read}) == []


def test_blank_and_rounding_are_no_changes():
    import numpy as np

    before = pd.DataFrame({"id": [1, 2], "a": [0.3, ""], "b": [np.array([1, 2]), "x"]})
    after = pd.DataFrame({"id": [1, 2], "a": [0.1 + 0.2, None], "b": [np.array([1, 2]), "x"]})
    found = compare_by_key(before, after, "id")
    assert (found["changed"], found["same"]) == (0, 2)
    assert key_columns(pd.DataFrame({"id": ["x", ""]}), pd.DataFrame({"id": ["x"]})) == []


def test_long_numbers_stay_exact():
    whole, other = 1234567890123456, 1234567890123457
    found = compare_by_key(pd.DataFrame({"id": [whole, 1]}), pd.DataFrame({"id": [float(whole), 1.0]}), "id")
    assert (found["new"], found["gone"], found["same"]) == ([], [], 2)
    assert key_columns(pd.DataFrame({"id": [float(whole), float(other)]})) == ["id"]
