"""Control charts and Digital Twin alerts do not judge readings of different machines together."""
import io

import numpy as np
import pandas as pd
import pytest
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


def _by_machine(heading="Machine"):
    return pd.concat([_two().drop(index=4), pd.DataFrame({"Rig": ["A"], "Value": [50.0]})], ignore_index=True).rename(columns={"Rig": heading})


def test_every_data_profile_counts_outliers_within_a_machine_and_names_what_it_did_not_check():
    from industrial_platform import data_quality_report
    from industrial_platform_excellence import deep_data_quality
    from shoir_enterprise_layer import profile_data_intelligence
    from shoir_enterprise_ops import infer_data_intelligence
    from shoir_enterprise_services import data_intelligence_profile
    from shoir_series_identity import fenced_outliers
    known, unknown = _by_machine(), _by_machine("Col 7")
    assert fenced_outliers(known) == ({"Value": 1}, {}) and list(fenced_outliers(unknown)[1]) == ["Value"] and not fenced_outliers(unknown)[0]
    for profile in (profile_data_intelligence, data_intelligence_profile):
        assert profile(known)["outlier_counts"]["Value"] == 1 and profile(known)["outliers_not_checked"] == {}
        assert list(profile(unknown)["outliers_not_checked"]) == ["Value"]
    assert infer_data_intelligence(known).set_index("Column").loc["Value", "Outliers"] == 1
    assert pd.isna(infer_data_intelligence(unknown).set_index("Column").loc["Value", "Outliers"])
    for report in (data_quality_report, deep_data_quality):
        assert any("not checked in Value" in issue for issue in report(unknown)["issues"])
        assert not any("not checked" in issue for issue in report(known)["issues"])


def test_the_module_checks_do_not_pass_readings_that_were_not_checked():
    import shoir_module_parity as parity
    import shoir_unified_product as product
    unknown = _by_machine("Col 7")
    check = next(c for c in parity.validate_module_dataframe(unknown)["checks"] if c["Check"] == "Outliers")
    assert check["Status"] == "REVIEW" and "not checked in Value" in check["Detail"]
    scan = next(c for c in product.assess_data_readiness(unknown)["checks"] if c["name"] == "Outlier scan")
    assert scan["status"] is False and "not checked in Value" in scan["detail"]


def test_the_shared_outlier_count_agrees_with_a_direct_calculation():
    from shoir_series_identity import fenced_outliers
    rng = np.random.default_rng(5)
    frame = pd.DataFrame({"Machine": rng.choice(["A", "B", "C"], 300), "Speed": rng.standard_t(2, 300)})
    direct = 0
    for _, part in frame.groupby("Machine"):
        q1, q3 = np.percentile(part["Speed"], [25, 75])
        direct += int(((part["Speed"] < q1 - 1.5 * (q3 - q1)) | (part["Speed"] > q3 + 1.5 * (q3 - q1))).sum())
    assert direct > 0 and fenced_outliers(frame)[0] == {"Speed": direct}


def test_a_confirmation_ends_with_the_table_it_was_given_for():
    at = AppTest.from_function(_picker, default_timeout=60)
    at.session_state["table"] = _two()
    at.run()
    at.checkbox[0].check().run()
    assert at.text[0].value == "[] False"
    other = _two().replace({"Rig": {"A": "X", "B": "Y"}})
    other["Value"] *= np.where(other["Rig"] == "Y", 10, 0.25)
    at.session_state["table"] = other
    at.run()
    assert at.text[0].value == "[] True"
    more = _two(n=60)  # New readings of the machines that were confirmed do not ask again.
    at.session_state["table"] = more
    at.run()
    at.checkbox[0].check().run()
    at.session_state["table"] = pd.concat([more, _two(n=10)], ignore_index=True)
    at.run()
    assert at.text[0].value == "[] False"


def _pick_reading():
    import streamlit as st
    from shoir_series_identity import choose_split
    st.text(str(bool(choose_split(st.session_state["table"], "t", reading=st.session_state["reading"]).unsure)))


def test_a_confirmation_is_for_one_reading():
    at = AppTest.from_function(_pick_reading, default_timeout=60)
    at.session_state["table"] = _two("Flow").assign(Load=_two("Load", 40)["Load"] * 3)
    at.session_state["reading"] = "Flow"
    at.run()
    at.checkbox[0].check().run()
    assert at.text[0].value == "False"
    at.session_state["reading"] = "Load"
    at.run()
    assert at.text[0].value == "True"


def test_monitoring_reads_whole_numbers_with_blanks():
    from shoir_enterprise_ops import build_realtime_monitoring
    frame = pd.DataFrame({"Asset": "P1", "Value": pd.array([10, 11, None, 10, 12, 11, 10, 11, 12, 10, 11], dtype="Int64")})
    assert list(build_realtime_monitoring(frame)["Anomaly Status"]).count("Within range") == 10


def test_one_reading_per_machine_is_not_reported_as_no_outliers():
    from shoir_series_identity import fenced_outliers
    counts, unknown = fenced_outliers(pd.DataFrame({"Asset ID": list("ABCDEFGHI"), "Temp": [10, 11, 10, 12, 9, 10, 11, 10, 80.0]}))
    assert "Temp" not in counts and unknown == {"Temp": "9 of 9 machines or products have fewer than the 8 readings that are needed"}


def test_a_machine_with_few_readings_is_named_beside_the_count_of_the_others():
    import shoir_unified_product as product
    from shoir_series_identity import fenced_outliers
    frame = pd.DataFrame({"Machine": ["A"] * 20 + ["B"] * 5, "Temp": [*np.tile([20.0, 21, 22, 21], 5), 20, 21, 20, 900, 21]})
    counts, unknown = fenced_outliers(frame)
    assert counts == {"Temp": 0} and unknown["Temp"].startswith("1 of 2 machines")
    assert next(c for c in product.assess_data_readiness(frame)["checks"] if c["name"] == "Outlier scan")["status"] is False


def test_one_wild_reading_among_equal_ones_is_counted():
    from shoir_series_identity import fenced_outliers
    assert fenced_outliers(pd.DataFrame({"Temp": [5.0] * 19 + [900.0]}))[0] == {"Temp": 1}


def _profile_page():
    import streamlit as st
    import shoir_enterprise_ops as ops
    ops._render_universal_viz = lambda *a: None
    ops.render_data_intelligence_extension("M", st.session_state["table"])


def test_the_profile_names_the_column_says_what_to_do_and_claims_no_zero():
    at = AppTest.from_function(_profile_page, default_timeout=60)
    at.session_state["table"] = _by_machine("Col 7")
    at.run()
    assert not at.exception and {m.label: m.value for m in at.metric}["Total outliers"] == "n/a"
    assert "Col 7" in at.warning[0].value and "heading 'Machine'" in at.warning[0].value
    at.session_state["table"] = _by_machine("Machine")  # Doing what it says settles it.
    at.run()
    assert not at.warning and {m.label: m.value for m in at.metric}["Total outliers"] == "1"


def _main_line_and(heading, name, level, spread=1.0, usual=None):
    """300 readings: one row in twelve is of a second machine, at another level, and one of its readings is at the first one's."""
    rng = np.random.default_rng(12)
    second = np.arange(300) % 12 == 5
    temp = np.where(second, level + spread * rng.normal(0, 1, 300), 60 + rng.normal(0, 1, 300))
    temp[5] = 60.0  # The real fault of the second machine.
    return pd.DataFrame({heading: [name if s else usual for s in second], "Value": temp})


@pytest.mark.parametrize("frame", [
    _main_line_and("Rig", "Line B", 80), _main_line_and("Backup pump", "Yes", 80, usual="No"), _main_line_and("Backup pump", 1, 80, usual=0),
    _main_line_and("Remark", "Line B", 80), _main_line_and("Rig", "Line B", 63.5, 0.3), _main_line_and("Rig", "true", 80),
])
def test_a_second_machine_with_few_rows_is_asked_about_and_not_judged_with_the_first(frame):
    from shoir_enterprise_services import detect_twin_anomalies
    from shoir_series_identity import identify
    split = identify(frame)
    assert list(split.unsure) == ["Value"] and not split.flags
    alerts = detect_twin_anomalies(frame)["Alert"]
    assert set(alerts) == {"Series not identified"}  # Neither its usual readings nor its fault get a verdict.


def test_a_mark_is_said_in_the_register_and_under_the_chart():
    import shoir_excel_runtime as runtime
    values = 60 + np.random.default_rng(2).normal(0, 1, 120)
    values[[10, 50, 90]] = [95.0, 97.0, 99.0]
    frame = pd.DataFrame({"Temp": values, "Alarm": [v > 90 for v in values]})
    book = io.BytesIO()
    frame.to_excel(book, index=False)
    register = runtime.process_fast(book.getvalue(), "log.xlsx")["review_register"]
    assert any("Alarm" in str(item["Evidence"]) and "mark" in str(item["Evidence"]) for item in register)
    assert "Alarm" in str(visuals._control_chart_figure(frame, None, "Temp", "Temp").to_dict()["layout"])


@pytest.mark.parametrize("codes, others", [(["A", "B"], ["Machine", "Product"]), ([1.1, 1.2], []), (["A", "B"], [])])
def test_what_the_profile_advises_settles_the_question(codes, others):
    import re
    from shoir_series_identity import fenced_outliers
    frame = pd.DataFrame({"Rig": codes * 60, "Temp": [20.0, 80.0] * 60 + np.random.default_rng(4).normal(0, 1, 120)})
    for heading in others:
        frame[heading] = "one"
    advice = fenced_outliers(frame)[1]["Temp"]
    heading = re.search(r"heading '([^']+)'", advice)[1]
    assert heading not in frame.columns
    if "as text" in advice:
        frame["Rig"] = "M " + frame["Rig"].astype(str)
    counts, unknown = fenced_outliers(frame.rename(columns={"Rig": heading}))
    assert "Temp" in counts and not unknown


def test_the_profiles_read_repeated_headings_and_lists_in_cells():
    from shoir_enterprise_layer import profile_data_intelligence
    from shoir_enterprise_ops import infer_data_intelligence
    from shoir_module_parity import validate_module_dataframe
    frame = pd.DataFrame({"Rig": ["A", "B"] * 20, "Temp": np.arange(40.0), "Tags": [["x"], ["y"]] * 20})
    frame.insert(0, "Rig", ["P"] * 40, allow_duplicates=True)
    assert profile_data_intelligence(frame) and validate_module_dataframe(frame)
    table = infer_data_intelligence(frame)
    assert table["Column"].tolist() == ["Rig", "Rig", "Temp", "Tags"]
    assert table["Unique %"].tolist() == [2.5, 5.0, 100.0, 5.0]  # 1, 2, 40 and 2 different values in 40 rows.
