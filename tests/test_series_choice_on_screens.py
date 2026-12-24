"""Control charts and Digital Twin alerts do not judge readings of different machines together."""
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

import shoir_live_visuals as visuals
from shoir_enterprise_services import detect_twin_anomalies
from shoir_series_identity import identify


def _two(value="Value", n=40):
    """Rig A runs near 20 and rig B near 80. Reading 4, of rig A, is 50: a fault that lies between the two."""
    i = np.arange(n)
    readings = np.where(i % 2 == 0, 20.0, 80.0) + np.random.default_rng(3).uniform(-1, 1, n)
    readings[4] = 50.0
    return pd.DataFrame({"Rig": np.where(i % 2 == 0, "A", "B"), value: readings})


def test_twin_readings_of_unknown_machines_are_not_called_normal():
    assert set(detect_twin_anomalies(_two())["Alert"]) == {"Series not identified"}


def test_the_choice_finds_the_fault_that_pooling_hides():
    frame = _two()
    chosen = detect_twin_anomalies(frame, 3.0, identify(frame, ["Rig"], "Value"))
    assert list(chosen.index[chosen["Alert"] == "Investigate"]) == [4]
    assert "Investigate" not in set(detect_twin_anomalies(frame, 3.0, identify(frame, [], "Value"))["Alert"])


def test_a_control_chart_of_unknown_machines_draws_readings_without_limits_and_says_why():
    figure = visuals._control_chart_figure(_two("Pressure"), None, "Pressure", "")
    assert [t.name for t in figure.data] == ["Pressure"]
    assert "no limits" in figure.layout.title.text and "Rig" in figure.layout.title.text


def test_a_control_chart_by_the_chosen_column_has_limits_per_machine():
    frame = _two("Pressure")
    figure = visuals._control_chart_figure(frame, None, "Pressure", "", identify(frame, ["Rig"], "Pressure"))
    limits = {t.name: t.y[0] for t in figure.data if "UCL" in t.name}
    assert set(limits) == {"A · UCL", "B · UCL"} and limits["A · UCL"] < 60 < 80 < limits["B · UCL"]


def test_a_drifting_process_with_sample_numbers_keeps_its_limits():
    frame = pd.DataFrame({"Sample": np.repeat(np.arange(1, 9), 5), "Width": np.repeat(np.arange(8) * 2.0, 5) + np.tile([0, .1, .2, .1, 0], 8)})
    assert any("UCL" in t.name for t in visuals._control_chart_figure(frame, None, "Width", "").data)


def _picker():
    import streamlit as st
    from shoir_series_identity import choose_split
    split = choose_split(st.session_state["table"], "t", reading="Value")
    st.text(f"{list(map(str, split.columns))} {bool(split.unsure)}")


def test_the_picker_asks_shows_the_groups_and_accepts_either_answer():
    at = AppTest.from_function(_picker, default_timeout=60)
    at.session_state["table"] = _two()
    at.run()
    assert at.text[0].value == "[] True" and at.warning
    at.checkbox[0].check().run()
    assert at.text[0].value == "[] False"
    at.multiselect[0].set_value(["Rig"]).run()
    assert at.text[0].value == "['Rig'] False" and list(at.dataframe[0].value["Rows"]) == [20, 20]
    at.session_state["table"] = _two().rename(columns={"Rig": "Col 7"})  # Another table: the answer is not carried over.
    at.run()
    assert not at.exception and at.text[0].value == "[] True"


def test_monitoring_judges_nothing_until_the_machines_are_known():
    from shoir_enterprise_ops import build_realtime_monitoring
    frame = _two()
    assert set(build_realtime_monitoring(frame)["Anomaly Status"]) == {"Series not identified"}
    by_rig = build_realtime_monitoring(frame, series_by=["Rig"])
    assert list(by_rig.index[by_rig["Anomaly"]]) == [4]


def _monitoring():
    import streamlit as st
    import shoir_enterprise_ops as ops
    ops._load_persisted_telemetry = lambda *a: __import__("pandas").DataFrame()
    ops._render_universal_viz = lambda *a: None
    ops.render_realtime_monitoring_extension(st.session_state["table"], "M")


def test_the_monitoring_screen_asks_and_shows_the_groups():
    at = AppTest.from_function(_monitoring, default_timeout=60)
    at.session_state["table"] = _two()
    at.run()
    shown = {m.label: m.value for m in at.metric}
    assert not at.exception and shown["Anomalies"] == "n/a" and shown["Not assessed for anomalies"] == "40"
    at.multiselect[0].set_value(["Rig"]).run()
    assert not at.exception and {m.label: m.value for m in at.metric}["Anomalies"] == "1"
    assert any("Rows" in d.value and list(d.value["Rows"]) == [20, 20] for d in at.dataframe)


def test_a_damaged_workbook_is_explained_without_library_words():
    from shoir_upgrade import read_uploaded_workbook
    import pytest
    with pytest.raises(ValueError) as caught:
        read_uploaded_workbook(b"this is not a workbook", "log.xlsx")
    assert "damaged" in str(caught.value) and "engine" not in str(caught.value) and "save a copy" in str(caught.value)
