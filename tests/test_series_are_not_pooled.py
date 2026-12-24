"""Readings of different machines, products or units are never judged or forecast as one series."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from shoir_engine_studio import forecast_series
from shoir_enterprise_ops import build_realtime_monitoring
from shoir_enterprise_services import detect_twin_anomalies
from shoir_forecasting import engineering_forecast
from shoir_live_visuals import _make_figure

STEADY = [20.0, 20.1, 19.9, 20.2, 19.8, 20.0, 20.1, 19.9, 20.0]


def readings(name: str, values, column: str = "Asset") -> pd.DataFrame:
    return pd.DataFrame({column: name, "Metric": "Temperature", "Value": values})


def alerts(table: pd.DataFrame, **options) -> dict:
    result = detect_twin_anomalies(table, **options)
    return dict(zip(result["Value"], result["Alert"]))


def test_a_jump_on_one_machine_is_not_hidden_by_another_machine():
    pump = readings("Pump", STEADY + [40.0])
    oven = readings("Oven", [v + 60 for v in STEADY] + [80.1])
    alone = detect_twin_anomalies(pump)
    together = detect_twin_anomalies(pd.concat([pump, oven], ignore_index=True))
    flagged = together[together["Alert"] == "Investigate"]
    assert flagged[["Asset", "Value"]].values.tolist() == [["Pump", 40.0]]
    pd.testing.assert_frame_equal(together.iloc[: len(pump)], alone)


def test_a_flat_signal_that_jumps_is_flagged():
    assert alerts(readings("Pump", [20.0] * 9 + [500.0])) == {20.0: "Normal", 500.0: "Investigate"}


def test_a_constant_signal_is_not_flagged_because_of_rounding():
    assert set(detect_twin_anomalies(readings("Pump", [0.1] * 30))["Alert"]) == {"Normal"}


@pytest.mark.parametrize("missing", [None, "n/a", np.inf])
def test_missing_or_too_few_readings_are_never_called_normal(missing):
    result = detect_twin_anomalies(readings("Pump", STEADY + [20.0, missing]))
    assert result["Alert"].tolist() == ["Normal"] * 10 + ["No reading"]
    assert set(detect_twin_anomalies(readings("Pump", STEADY))["Alert"]) == {"Not enough readings"}


def test_the_verdict_does_not_depend_on_the_unit_of_measure():
    celsius = readings("Pump", STEADY + [23.0])
    fahrenheit = celsius.assign(Value=celsius["Value"] * 9 / 5 + 32)
    assert detect_twin_anomalies(celsius)["Alert"].tolist() == detect_twin_anomalies(fahrenheit)["Alert"].tolist()


@pytest.mark.parametrize("threshold", [0, -1, float("nan"), float("inf")])
def test_a_threshold_that_cannot_be_used_is_refused(threshold):
    with pytest.raises(ValueError, match="positive number"):
        detect_twin_anomalies(readings("Pump", STEADY + [20.0]), threshold)


@pytest.mark.parametrize("column", ["Asset", "Station", "Workstation ID", "Line", "Site", "Unit"])
def test_monitoring_separates_series_by_every_identifying_column(column):
    table = pd.concat(
        [readings("A", [10.0, 11.0] * 5 + [10.0, 30.0], column), readings("B", [100.0, 101.0] * 6, column)],
        ignore_index=True,
    )
    result = build_realtime_monitoring(table)
    assert result.loc[result["Anomaly"], [column, "Value"]].values.tolist() == [["A", 30.0]]


def test_a_quantity_column_named_units_is_still_a_reading():
    result = build_realtime_monitoring(pd.DataFrame({"Asset": "A", "Units": [10, 11] * 5 + [10, 90]}))
    assert result.loc[result["Anomaly"], "Units"].tolist() == [90]


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_forecast_of_two_products_in_one_table_is_refused(forecast):
    months = pd.date_range("2025-01-01", periods=12, freq="MS")
    # "Colourway" is not an item heading the check knows ("Variant" now is, on purpose): its values sharing dates is what refuses it.
    a = pd.DataFrame({"Date": months, "Colourway": "A", "Demand": 100.0})
    b = pd.DataFrame({"Date": months, "Colourway": "B", "Demand": 1000.0})
    with pytest.raises(ValueError, match="take turns in time"):
        forecast(pd.concat([a, b]), "Date", "Demand")
    result, _ = forecast(a, "Date", "Demand", horizon=2)
    future = result[result["Forecast"].notna() & (pd.to_datetime(result["Date"]) > months[-1])]
    assert np.allclose(future["Forecast"], 100.0)
    assert pd.to_datetime(future["Date"]).dt.strftime("%Y-%m-%d").tolist() == ["2026-01-01", "2026-02-01"]


def lines(figure) -> dict:
    return {trace.name: np.asarray(trace.y, dtype=float) for trace in figure.data}


def test_control_limits_come_from_the_moving_range_in_time_order():
    values = [10.0, 12.0, 11.0, 13.0, 9.0]
    table = pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=5), "Width": values})
    # Moving ranges 2, 1, 2, 4: mean 2.25. Published factor for individuals limits: 3 / 1.128 = 2.6596.
    drawn = lines(_make_figure(table.sample(frac=1, random_state=3), "SPC", "Date", "Width", None, ""))
    assert drawn["Width"].tolist() == values
    assert drawn["UCL"][0] == pytest.approx(11 + 2.6596 * 2.25, abs=1e-3)
    assert drawn["LCL"][0] == pytest.approx(11 - 2.6596 * 2.25, abs=1e-3)


def test_each_machine_has_its_own_control_limits():
    table = pd.DataFrame({"Machine": ["M1"] * 11 + ["M2"] * 10, "Size": [10.0, 10.2] * 5 + [20.0] + [20.0, 20.2] * 5})
    drawn = lines(_make_figure(table, "Control Chart", None, "Size", None, ""))
    assert drawn["M1 · Size"][-1] > drawn["M1 · UCL"][-1]
    assert (drawn["M2 · Size"] <= drawn["M2 · UCL"]).all()


def test_limits_that_the_table_already_holds_are_drawn_unchanged():
    table = pd.DataFrame({"Share": [0.1, 0.2, 0.1, 0.3], "UCL": [0.4, 0.5, 0.4, 0.6], "LCL": 0.0})
    drawn = lines(_make_figure(table, "Control Chart", None, "Share", None, ""))
    assert drawn["UCL"].tolist() == [0.4, 0.5, 0.4, 0.6]
    assert drawn["LCL"].tolist() == [0.0] * 4


@pytest.mark.parametrize("values", [[5.0, 5.0, 5.0, 5.0], [5.0, 6.0]])
def test_without_usable_limits_the_chart_shows_the_readings_and_says_why(values):
    figure = _make_figure(pd.DataFrame({"Size": values}), "SPC", None, "Size", None, "")
    assert list(lines(figure)) == ["Size"]
    assert "no limits" in figure.layout.title.text


def test_control_limits_use_every_reading_of_a_large_table():
    values = np.where(np.arange(40_000) % 2, 12.0, 10.0)
    figure = _make_figure(pd.DataFrame({"Size": values}), "SPC", None, "Size", None, "")
    assert lines(figure)["UCL"][0] == pytest.approx(11 + 3 * 2 / 1.128, abs=1e-6)
    assert len(figure.data[0].y) < 40_000


# --- Found by the independent review of the first version ---

MACHINES = pd.DataFrame({"Machine": ["M1"] * 11 + ["M2"] * 10, "Size": [10.0, 10.2] * 5 + [20.0] + [20.0, 20.2] * 5})


@pytest.mark.parametrize("column", ["Asset", "Metric", "Line", "Unit"])
@pytest.mark.parametrize("blank", [None, "", " "])
def test_a_row_with_a_blank_name_is_kept_and_does_not_crash(column, blank):
    table = pd.concat([readings("P", STEADY + [20.0]).assign(Line="L", Unit="C")] * 2, ignore_index=True)
    table.loc[len(table) - 1, column] = blank
    for result in (detect_twin_anomalies(table), build_realtime_monitoring(table)):
        assert len(result) == 20
    assert detect_twin_anomalies(table)["Alert"].tolist() == ["Normal"] * 19 + ["Not enough readings"]


def test_a_chart_draws_the_readings_of_a_machine_without_a_name():
    figure = _make_figure(MACHINES.replace("M2", None), "SPC", None, "Size", None, "")
    assert sum(len(trace.y) for trace in figure.data if trace.name.endswith("Size")) == 21
    unnamed = _make_figure(MACHINES.assign(Machine=None), "SPC", None, "Size", None, "")
    assert len(unnamed.data[0].y) == 21


def test_machines_stay_apart_when_the_machine_is_the_x_axis():
    assert lines(_make_figure(MACHINES, "SPC", "Machine", "Size", None, ""))["M2 · UCL"][0] == pytest.approx(
        20.1 + 3 * 0.2 / 1.128, abs=1e-6
    )


@pytest.mark.parametrize("dtype", ["str", object])
@pytest.mark.parametrize("days", [["2026-01-04", "2026-01-01", "2026-01-05", "2026-01-02", "2026-01-06", "2026-01-03"],
                                  ["22/01/2026", "03/01/2026", "25/01/2026", "14/01/2026", "28/01/2026", "15/01/2026"]])
def test_dates_stored_as_text_are_put_in_time_order(days, dtype):
    table = pd.DataFrame({"Date": pd.Series(days, dtype=dtype), "Width": [20.0, 10.0, 20.0, 10.0, 20.0, 10.0]})
    drawn = lines(_make_figure(table, "SPC", "Date", "Width", None, ""))
    # In time order the widths are 10, 10, 10, 20, 20, 20: one moving range of 10 in five, mean 2.
    assert drawn["Width"].tolist() == [10.0] * 3 + [20.0] * 3
    assert drawn["UCL"][0] == pytest.approx(15 + 3 * 2 / 1.128, abs=1e-6)


def test_rows_with_an_unreadable_date_are_drawn_and_named():
    table = pd.DataFrame({"Date": ["2026-01-01", "2026-01-02", "soon", "2026-01-04"], "Width": [1.0, 2.0, 3.0, 5.0]})
    figure = _make_figure(table, "SPC", "Date", "Width", None, "")
    assert len(figure.data[0].y) == 4
    assert "1 date(s) could not be read" in figure.layout.title.text


def test_the_replay_screen_keeps_machine_and_unit_and_missing_readings(monkeypatch):
    import shoir_enterprise_services as services

    table = pd.DataFrame({
        "Machine": ["P"] * 11 + ["Q"] * 10, "Metric": "Temp", "Units": 1,
        "Unit": ["C"] * 11 + ["F"] * 10, "Value": STEADY + [40.0, None] + [v + 60 for v in STEADY] + [80.0],
    })
    monkeypatch.setattr(services.st, "session_state", {"twin_tel": table})
    result = detect_twin_anomalies(services.replay_twin_frame())
    assert result.loc[result["Alert"] == "Investigate", ["Asset", "Unit", "Value"]].values.tolist() == [["P", "C", 40.0]]
    assert (result["Alert"] == "No reading").sum() == 1


def test_control_chart_tables_plot_the_readings_and_not_the_sample_number():
    from industrial_platform_excellence import control_chart, proportion_chart

    individuals = control_chart([10, 12, 11, 13, 9, 30])
    drawn = lines(_make_figure(individuals, "Control Chart", None, "Observation", None, ""))
    assert drawn["Value"].tolist() == [10, 12, 11, 13, 9, 30]
    share = lines(_make_figure(proportion_chart([3, 5, 4], [50, 60, 50]), "Control Chart", None, "Sample", None, ""))
    assert share["Rate"] == pytest.approx([3 / 50, 5 / 60, 4 / 50])


def test_one_sided_and_unit_labelled_limits_are_used_and_blank_ones_are_not():
    table = pd.DataFrame({"Size": [1.0, 2.0, 4.0, 3.0], "UCL (mm)": 5.0})
    drawn = lines(_make_figure(table, "SPC", None, "Size", None, ""))
    assert set(drawn) == {"Size", "UCL"} and drawn["UCL"].tolist() == [5.0] * 4
    blank = lines(_make_figure(table.assign(**{"UCL (mm)": np.nan}), "SPC", None, "Size", None, ""))
    # Moving ranges 1, 2, 1: mean 4/3.
    assert blank["UCL"][0] == pytest.approx(2.5 + 4 / 1.128, abs=1e-6)


@pytest.mark.parametrize("serials", [range(1, 13), [f"U-{n}" for n in range(1, 13)], [f"U-{n // 2}" for n in range(12)]])
def test_a_serial_number_called_unit_does_not_split_the_series(serials):
    table = pd.DataFrame({"Unit": serials, "Value": STEADY + [20.1, 19.9, 40.0]})
    assert build_realtime_monitoring(table)["Anomaly"].tolist() == [False] * 11 + [True]
    assert len(_make_figure(table, "SPC", None, "Value", None, "").data) == 4


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_products_with_different_dates_are_not_forecast_together(forecast):
    a = pd.DataFrame({"Date": pd.date_range("2025-01-01", periods=12, freq="MS"), "Product_ID": "A", "Demand": 100.0})
    b = a.assign(Date=a["Date"] + pd.Timedelta(days=1), Product_ID="B", Demand=1000.0)
    with pytest.raises(ValueError, match="'Product_ID' holds 2 different values"):
        forecast(pd.concat([a, b]), "Date", "Demand")


def test_a_reading_outside_the_limits_is_drawn_from_a_large_table():
    values = np.where(np.arange(40_000) % 2, 12.0, 10.0)
    values[12_346] = 500.0
    assert max(_make_figure(pd.DataFrame({"Size": values}), "SPC", None, "Size", None, "").data[0].y) == 500.0


def test_two_columns_with_the_same_name_do_not_crash():
    table = pd.DataFrame([["L1", "a", v] for v in STEADY + [40.0]], columns=["Line", "Line", "Value"])
    assert detect_twin_anomalies(table)["Alert"].tolist() == ["Normal"] * 9 + ["Investigate"]
    assert _make_figure(table, "SPC", None, "Value", None, "") is not None


def test_sample_numbers_out_of_order_are_put_in_order():
    table = pd.DataFrame({"Sample": [3, 1, 2, 4], "Size": [3.0, 1.0, 2.0, 4.0]})
    assert lines(_make_figure(table, "SPC", "Sample", "Size", None, ""))["Size"].tolist() == [1, 2, 3, 4]


# --- Found by the second review, in the fixes for the first ---


def test_a_table_with_one_row_of_limits_is_drawn():
    from industrial_platform import spc_limits

    drawn = lines(_make_figure(pd.DataFrame({"Mean": [10.0], "UCL": [12.0], "LCL": [8.0]}), "SPC", None, "Mean", None, ""))
    assert (drawn["UCL"][0], drawn["LCL"][0]) == (12.0, 8.0)
    assert _make_figure(pd.DataFrame([spc_limits([10, 12, 11, 13, 9])]), "Control Chart", None, None, None, "") is not None


def test_numbered_plant_units_are_judged_apart():
    table = pd.DataFrame({"Unit": [1] * 10 + [2] * 10, "Metric": "Temp", "Value": STEADY + [40.0] + [v + 60 for v in STEADY] + [80.0]})
    for result in (detect_twin_anomalies(table)["Alert"] == "Investigate", build_realtime_monitoring(table)["Anomaly"]):
        assert result.tolist() == [False] * 9 + [True] + [False] * 10


def test_text_dates_on_both_sides_of_a_clock_change_are_put_in_order():
    stamps = ["2026-03-30T00:00:00+02:00", "2026-03-28T00:00:00+01:00", "2026-03-29T00:00:00+01:00", "2026-03-31T00:00:00+02:00"]
    table = pd.DataFrame({"Time": pd.Series(stamps, dtype="str"), "Size": [3.0, 1.0, 2.0, 4.0]})
    assert lines(_make_figure(table, "SPC", "Time", "Size", None, ""))["Size"].tolist() == [1, 2, 3, 4]


def test_limits_of_another_column_are_never_drawn():
    from industrial_platform_excellence import control_chart

    table = pd.DataFrame({"Mean": [10.0, 10.2, 9.9, 10.1], "Range": [1.0, 1.2, 0.8, 1.0], "UCL (Mean)": 10.6, "LCL (Mean)": 9.4, "UCL (Range)": 2.1})
    # Moving ranges of Range: 0.2, 0.4, 0.2.
    assert lines(_make_figure(table, "SPC", None, "Range", None, ""))["UCL"][0] == pytest.approx(1.0 + 3 * (0.8 / 3) / 1.128)
    figure = _make_figure(control_chart([10, 12, 11, 13, 9, 30]), "SPC", None, "Z", None, "")
    assert len(figure.data) == 1 and "do not fit Z" in figure.layout.title.text
    flags = pd.DataFrame({"Size": [1.0, 2.0, 4.0, 3.0], "UCL exceeded": [False] * 4})
    assert lines(_make_figure(flags, "SPC", None, "Size", None, ""))["UCL"][0] == pytest.approx(2.5 + 4 / 1.128)


@pytest.mark.parametrize("codes", [["M3", "M1", "M2", "M4"], ["1201", "1101", "1301", "1001"]])
def test_codes_are_not_taken_for_dates(codes):
    table = pd.DataFrame({"Batch": pd.Series(codes, dtype="str"), "Size": [3.0, 1.0, 2.0, 4.0]})
    figure = _make_figure(table, "SPC", "Batch", "Size", None, "")
    assert lines(figure)["Size"].tolist() == [3, 1, 2, 4] and list(figure.data[0].x) == codes


def test_day_first_dates_that_are_already_in_order_stay_in_order():
    days = ["10/01/2026", "11/01/2026", "12/01/2026", "01/02/2026", "02/02/2026", "03/02/2026"]
    table = pd.DataFrame({"Date": days, "Size": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]})
    assert lines(_make_figure(table, "SPC", "Date", "Size", None, ""))["Size"].tolist() == [1, 2, 3, 4, 5, 6]


def test_the_column_the_user_chose_is_the_one_drawn():
    table = pd.DataFrame({"Cost": [1.0, 2.0, 3.0], "Order": [100.0, 130.0, 110.0]})
    assert lines(_make_figure(table, "SPC", None, "Order", None, ""))["Order"].tolist() == [100, 130, 110]


@pytest.mark.parametrize("extra", [
    {"Material": [5.0, 7.5, 6.1, 8.2, 5.5, 7.1, 6.6, 8.8, 5.9, 7.7, 6.3, 8.1]}, {"Item": list(range(1, 13))},
    {"Line": ["L1"] * 6 + ["L2"] * 6},  # One changeover of line is still one series; "Supplier" taking turns is not (see below).
])
@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_one_series_with_a_descriptive_column_is_still_forecast(forecast, extra):
    months = pd.date_range("2025-01-01", periods=12, freq="MS")
    forecast(pd.DataFrame({"Date": months, "Demand": np.arange(100.0, 112.0), **extra}), "Date", "Demand")


@pytest.mark.parametrize("other", ["Sensor", "Asset Type"])
def test_the_replay_screen_uses_the_asset_column_whatever_stands_before_it(monkeypatch, other):
    import shoir_enterprise_services as services

    table = pd.DataFrame({other: "S", "Asset": ["P"] * 10 + ["Q"] * 10, "Metric": "Temp", "Value": STEADY + [40.0] + [v + 60 for v in STEADY] + [80.0]})
    monkeypatch.setattr(services.st, "session_state", {"twin_tel": table})
    result = detect_twin_anomalies(services.replay_twin_frame())
    assert result.loc[result["Alert"] == "Investigate", ["Asset", "Value"]].values.tolist() == [["P", 40.0]]


# --- Found by the third review ---


@pytest.mark.parametrize("clock", ["", " 06:00:00"])
def test_year_first_dates_are_never_read_day_first(clock):
    days = ["2026-02-01", "2026-02-02", "2026-01-03", "2026-01-04", "2026-01-05"]
    figure = _make_figure(pd.DataFrame({"Date": [d + clock for d in days], "Size": [4.0, 5.0, 1.0, 2.0, 3.0]}), "SPC", "Date", "Size", None, "")
    assert lines(figure)["Size"].tolist() == [1, 2, 3, 4, 5] and "month/day" not in figure.layout.title.text


def test_limits_stay_when_most_readings_breach_them():
    table = pd.DataFrame({"Width": [10.0, 10.1, 9.9, 10.0] + [15.0] * 6, "UCL": 10.5, "LCL": 9.5})
    assert lines(_make_figure(table, "SPC", None, "Width", None, ""))["UCL"].tolist() == [10.5] * 10


def test_a_limit_with_a_unit_in_its_name_is_used_and_two_of_a_kind_are_explained():
    table = pd.DataFrame({"Size": [1.0, 2.0, 4.0, 3.0], "UCL_mm": 12.0})
    assert lines(_make_figure(table, "SPC", None, "Size", None, ""))["UCL"].tolist() == [12.0] * 4
    two = table.assign(**{"UCL (Range)": 2.0})
    assert "several UCL columns" in _make_figure(two, "SPC", None, "Size", None, "").layout.title.text


def test_the_date_column_orders_the_readings_when_x_is_the_machine():
    table = pd.DataFrame({"Machine": "M1", "Date": ["2026-01-04", "2026-01-01", "2026-01-05", "2026-01-02", "2026-01-06", "2026-01-03"],
                          "Width": [20.0, 10.0, 20.0, 10.0, 20.0, 10.0]})
    assert lines(_make_figure(table, "SPC", "Machine", "Width", None, ""))["UCL"][0] == pytest.approx(15 + 3 * 2 / 1.128, abs=1e-6)


@pytest.mark.parametrize("extra", [{"Material": [5, 6] * 6}])
@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_one_row_a_month_with_an_alternating_description_is_one_series(forecast, extra):
    months = pd.date_range("2025-01-01", periods=12, freq="MS")
    forecast(pd.DataFrame({"Date": months, "Demand": np.arange(100.0, 112.0), **extra}), "Date", "Demand")


# --- Found by the last review ---


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_products_that_take_turns_on_even_dates_are_not_forecast_together(forecast):
    table = pd.DataFrame({"Date": pd.date_range("2025-01-01", periods=24), "Product": ["A", "B"] * 12, "Demand": [100.0, 1000.0] * 12})
    with pytest.raises(ValueError, match="'Product' holds 2 different values"):
        forecast(table, "Date", "Demand")


def test_the_moving_range_is_not_drawn_against_the_limits_of_the_readings():
    from industrial_platform_excellence import control_chart

    figure = _make_figure(control_chart([10, 12, 11, 13, 9, 30]), "SPC", None, "MovingRange", None, "")
    assert len(figure.data) == 1 and "do not fit MovingRange" in figure.layout.title.text


def test_readings_stored_as_text_are_drawn_with_the_limits_of_the_table():
    table = pd.DataFrame({"Size": ["10", "11", "12", "11"], "UCL": 13.0, "LCL": 9.0})
    drawn = lines(_make_figure(table, "SPC", None, "Size", None, ""))
    assert drawn["Size"].tolist() == [10, 11, 12, 11] and drawn["UCL"].tolist() == [13.0] * 4


# --- Category columns ---


@pytest.mark.parametrize("name", ["Category", "Product Category", "Segment", "Family", "Brand", "Channel", "Region", "customer"])
@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("dates", [
    pd.date_range("2025-01-01", periods=24, freq="MS"),  # Two rows a month: both series on the same dates.
    pd.date_range("2025-01-01", periods=24, freq="15D"),  # Turns on the 1st and 15th (and the like): staggered.
])
def test_a_table_of_several_categories_is_refused_whether_their_dates_coincide_or_not(forecast, name, dates):
    table = pd.DataFrame({"Date": dates, name: ["A", "B"] * 12, "Demand": [100.0, 1000.0] * 12})
    if len(set(dates.day)) == 1:  # The same dates twice over, in place of turns.
        table = pd.DataFrame({"Date": dates.repeat(2)[:24], name: ["A", "B"] * 12, "Demand": [100.0, 1000.0] * 12})
    with pytest.raises(ValueError, match="different values"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_one_category_over_time_is_still_forecast(forecast):
    months = pd.date_range("2025-01-01", periods=12, freq="MS")
    forecast(pd.DataFrame({"Date": months, "Category": "Fasteners", "Demand": np.arange(100.0, 112.0)}), "Date", "Demand")
    forecast(pd.DataFrame({"Date": months, "Category": ["Fasteners"] * 6 + ["Bearings"] * 6, "Demand": np.arange(100.0, 112.0)}), "Date", "Demand")


# --- Found by the fourth review ---

import time


def _months(n, start="2025-01-01"):
    return pd.date_range(start, periods=n, freq="MS")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("name", ["ProductID", "Sales Channel", "Product ID", "StoreCode", "Line", "Category"])
def test_headings_with_an_id_or_two_words_are_recognised_as_items(forecast, name):
    table = pd.DataFrame({"Date": _months(12), name: ["A", "B"] * 6, "Demand": [100.0, 1000.0] * 6})
    with pytest.raises(ValueError, match=f"'{name}' holds 2 different values that run side by side"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_missing_month_with_a_quantity_column_is_still_one_series(forecast):
    months = _months(13).delete(5)
    forecast(pd.DataFrame({"Date": months, "Demand": np.arange(100.0, 112.0), "Material": [5, 6] * 6}), "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_two_columns_with_the_same_item_heading_do_not_crash(forecast):
    table = pd.DataFrame([[d, "North", "North", v] for d, v in zip(_months(12), np.arange(100.0, 112.0))], columns=["Date", "Region", "Region", "Demand"])
    forecast(table, "Date", "Demand")


@pytest.mark.parametrize("heading", ["Machine Name", "Asset Tag", "Product", "SKU", "ProductID", "machine_id"])
def test_common_machine_and_product_headings_keep_series_apart(heading):
    # P holds 9 readings near 20 and one at 40; Q holds 9 near 80 and one at 100. Pooled, neither would stand out as Q does here.
    table = pd.DataFrame({heading: ["P"] * 10 + ["Q"] * 10, "Metric": "Temp", "Value": STEADY + [40.0] + [v + 60 for v in STEADY] + [100.0]})
    assert detect_twin_anomalies(table)["Alert"].tolist() == ["Normal"] * 9 + ["Investigate"] + ["Normal"] * 9 + ["Investigate"]
    assert lines(_make_figure(table.assign(**{heading: table[heading]}), "SPC", None, "Value", None, "")).keys() >= {f"P · Value", "Q · Value"}


def test_a_limit_column_of_dates_is_not_drawn_and_unreadable_limits_are_explained():
    table = pd.DataFrame({"Size": [1.0, 2.0, 4.0, 3.0], "UCL Date": pd.date_range("2026-01-01", periods=4)})
    assert "UCL" not in lines(_make_figure(table, "SPC", None, "Size", None, "")) or lines(_make_figure(table, "SPC", None, "Size", None, ""))["UCL"][0] < 100
    text = _make_figure(pd.DataFrame({"Size": [1.0, 2.0, 4.0, 3.0], "UCL": ["1,000"] * 4}), "SPC", None, "Size", None, "").layout.title.text
    assert "UCL column holds no numbers" in text


def test_readings_that_are_not_numbers_are_counted_in_the_chart_note():
    table = pd.DataFrame({"Size": ["1", "2", "x", "4", "", "3"]})
    figure = _make_figure(table, "SPC", None, "Size", None, "")
    assert len(figure.data[0].y) == 4 and "2 blank or non-numeric reading(s) left out" in figure.layout.title.text


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("name", ["Supplier", "Vendor", "Sensor", "Device", "Type", "Model", "Product Line", "Product Group", "Production Line", "Product-ID", "Product No.", "PRODUCTID", "Products"])
def test_more_item_headings_are_recognised_whatever_their_spelling(forecast, name):
    table = pd.DataFrame({"Date": _months(12), name: ["A", "B"] * 6, "Demand": [100.0, 1000.0] * 6})
    with pytest.raises(ValueError, match="different values that run side by side"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("name", ["Product", "SKU", "Machine", "Store", "Line", "Category"])
def test_numeric_codes_under_an_item_heading_are_items(forecast, name):
    table = pd.DataFrame({"Date": _months(12), name: [101, 102] * 6, "Demand": [100.0, 1000.0] * 6})
    with pytest.raises(ValueError, match="different values that run side by side"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_blank_name_taking_turns_with_a_product_is_a_second_series(forecast):
    table = pd.DataFrame({"Date": _months(12), "Product": ["A", None] * 6, "Demand": [100.0, 1000.0] * 6})
    with pytest.raises(ValueError, match="different values that run side by side"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("products", [["A"] * 10 + ["B"] * 2, ["A", "A", "B", "B", "C", "C", "D", "D", "E", "E", "F", "F"]])
def test_products_with_only_a_few_rows_each_are_still_several_series(forecast, products):
    table = pd.DataFrame({"Date": _months(12), "Product": products, "Demand": np.arange(100.0, 112.0)})
    if products[0] == "A" and products[-1] == "B" and products.count("B") == 2:
        table.loc[3, "Product"] = "B"  # One B inside the run of A: it overlaps, so the rows are not one series.
    with pytest.raises(ValueError, match="different values"):
        forecast(table, "Date", "Demand")


# --- Found by the confirmation review: counts, spelling and succession are not several series ---


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("extra", [
    {"Customers": [50, 51, 52, 53] * 3}, {"Machines": [5, 6] * 6}, {"Stores": [3, 4, 5, 6] * 3}, {"Products": [7, 8] * 6},
    {"Product": ["A"] * 5 + [None] + ["A"] * 6}, {"Product": ["A"] * 5 + ["a "] + ["A"] * 6}, {"Unit": ["pcs", "PCS"] * 6},
])
def test_a_count_a_stray_blank_or_a_different_spelling_is_still_one_series(forecast, extra):
    forecast(pd.DataFrame({"Date": _months(12), "Demand": np.arange(100.0, 112.0), **extra}), "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_versions_one_after_another_are_refused_with_a_message_that_says_so(forecast):
    table = pd.DataFrame({"Date": _months(12), "Model": ["v1"] * 4 + ["v2"] * 4 + ["v3"] * 4, "Demand": np.arange(100.0, 112.0)})
    with pytest.raises(ValueError, match="one after another") as shown:
        forecast(table, "Date", "Demand")
    assert "side by side" not in str(shown.value)


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
@pytest.mark.parametrize("name", ["Product Type", "Item Category", "Material Group", "Customer Segment", "Group", "Division", "Branch", "Market", "Operator", "Shift"])
def test_further_item_headings(forecast, name):
    table = pd.DataFrame({"Date": _months(12), name: ["A", "B"] * 6, "Demand": [100.0, 1000.0] * 6})
    with pytest.raises(ValueError, match="different values"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_twelve_different_product_codes_are_twelve_series(forecast):
    table = pd.DataFrame({"Date": _months(12), "Product ID": range(101, 113), "Demand": np.arange(100.0, 112.0)})
    with pytest.raises(ValueError, match="different values"):
        forecast(table, "Date", "Demand")


# --- The user's own choice of the series column (V11-15) ---

from shoir_enterprise_ops import detected_series_columns, series_label
from shoir_forecasting import require_one_series
from shoir_series_choice import series_candidates, series_names


def _two_rigs():
    """Two rigs under a heading that no list knows ("Rig"): 12 months of 100 and of 1000, two rows a month."""
    months = _months(12)
    return pd.DataFrame({"Date": list(months) * 2, "Rig": ["A"] * 12 + ["B"] * 12, "Demand": [100.0 + i for i in range(12)] + [1000.0 + i for i in range(12)]})


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_an_unlisted_heading_is_still_refused_without_a_choice_and_forecast_per_series_with_one(forecast):
    table = _two_rigs()
    with pytest.raises(ValueError, match="'Rig' holds 2 different values that take turns in time"):
        forecast(table, "Date", "Demand")
    result, _ = forecast(table, "Date", "Demand", horizon=2, series_col="Rig", series_value="B")
    future = result[result["Forecast"].notna() & (pd.to_datetime(result["Date"]) > _months(12)[-1])]
    assert 1000 < future["Forecast"].min() < 1030  # B alone: 1000 to 1011 and rising; A (100) is not in it.


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_choice_without_a_value_or_with_an_unknown_one_is_refused(forecast):
    with pytest.raises(ValueError, match="Choose which value of 'Rig'"):
        forecast(_two_rigs(), "Date", "Demand", series_col="Rig")
    with pytest.raises(ValueError, match="No row has Rig = C"):
        forecast(_two_rigs(), "Date", "Demand", series_col="Rig", series_value="C")
    with pytest.raises(ValueError, match="'Nope' is not in the table"):
        forecast(_two_rigs(), "Date", "Demand", series_col="Nope", series_value="A")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_column_that_only_describes_the_rows_can_be_set_aside_by_the_user(forecast):
    months = _months(12)
    table = pd.DataFrame({"Date": months, "Shift": ["Day", "Night"] * 6, "Demand": np.arange(100.0, 112.0)})
    with pytest.raises(ValueError, match="side by side"):
        forecast(table, "Date", "Demand")
    forecast(table, "Date", "Demand", ignore_columns=["Shift"])


def test_the_choice_compares_names_by_case_spacing_and_whole_numbers():
    table = pd.DataFrame({"Date": _months(12), "Rig": ["a "] * 6 + ["A"] * 6, "Code": [101.0] * 12, "Demand": np.arange(100.0, 112.0)})
    result, _ = engineering_forecast(table, "Date", "Demand", series_col="Rig", series_value="A")
    assert result["Actual"].notna().sum() == 12  # "a " and "A" are one rig: all twelve rows.
    engineering_forecast(table, "Date", "Demand", series_col="Code", series_value="101")


def test_an_explicit_series_choice_replaces_the_guess_from_the_headings():
    table = pd.DataFrame({"Rig": ["A", "B"] * 6, "Shift": ["Day"] * 6 + ["Night"] * 6, "Value": np.arange(12.0)})
    assert series_label(table, by=["Rig"]).tolist() == ["A", "B"] * 6
    assert series_label(table, by=["Rig", "Shift"]).iloc[0] == "A · Day"
    assert series_label(table, by=[]) is None  # An empty choice says that the whole table is one series.
    assert detected_series_columns(table) == ["Shift"]  # Only the heading it knows; "Rig" is the user's to name.


def test_monitoring_follows_the_users_choice_of_series_column():
    STEADY_12 = STEADY + [20.1, 19.9, 20.0]
    table = pd.DataFrame({"Rig": ["A"] * 12 + ["B"] * 12, "Metric": "Temp", "Value": STEADY_12 + [v + 500 for v in STEADY_12[:11]] + [900.0]})
    pooled = build_realtime_monitoring(table)
    apart = build_realtime_monitoring(table, series_by=["Rig"])
    # Pooled, rig A's spread hides the fault in rig B; apart, only B's last reading (900) stands out.
    assert pooled["Anomaly"].sum() == 0 and apart["Anomaly"].tolist() == [False] * 23 + [True]
    assert build_realtime_monitoring(table, series_by=[])["Anomaly"].tolist() == pooled["Anomaly"].tolist()


def test_candidates_for_a_choice_are_names_and_whole_codes_not_readings_dates_or_row_identifiers():
    table = pd.DataFrame({
        "Date": _months(12), "Rig": ["A", "B"] * 6, "Code": [1, 2, 3] * 4, "Reading": np.linspace(1.5, 9.5, 12),
        "Serial": [f"S{i}" for i in range(12)] * 1, "Flag": [True, False] * 6,
    })
    assert series_candidates(table, exclude=["Serial"]) == ["Rig", "Code", "Flag"]  # Yes/no can name two machines, so the user may choose it.


def test_the_names_offered_for_a_choice_are_as_written_and_one_per_series():
    assert series_names(pd.Series(["Rig 2", "rig  2", "A ", "a", None, 101.0, 101])) == ["(blank)", "101", "A", "Rig 2"]


# --- After the independent review of the chooser (finding numbers are the reviewer's) ---------------------------------


def _days_with(column: str, names, demand):
    return pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=len(demand), freq="D"), column: names, "Demand": demand})


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_an_unlisted_heading_whose_values_take_turns_is_refused_even_when_no_date_repeats(forecast):
    # Finding 3a. Rig alternates A/B on 24 different days: 100 and 5000 pooled would be forecast near their mean (about 2,600).
    table = _days_with("Rig", ["A", "B"] * 12, [100.0, 5000.0] * 12)
    with pytest.raises(ValueError, match="'Rig' holds 2 different values that take turns in time"):
        forecast(table, "Date", "Demand")
    result, _ = forecast(table, "Date", "Demand", horizon=2, series_col="Rig", series_value="A")
    assert np.allclose(result["Forecast"].dropna(), 100.0)


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_second_unlisted_column_that_takes_turns_is_still_refused_after_a_choice(forecast):
    # Finding 3b. Rig = A is chosen, but Colour alternates 100/5000 inside it.
    table = _days_with("Rig", ["A"] * 24, [100.0, 5000.0] * 12).assign(Colour=["red", "blue"] * 12)
    with pytest.raises(ValueError, match="'Colour' holds 2 different values"):
        forecast(table, "Date", "Demand", series_col="Rig", series_value="A")
    result, _ = forecast(table, "Date", "Demand", horizon=2, series_col="Rig", series_value="A", ignore_columns=["Colour"])
    assert result["Forecast"].notna().sum() >= 2  # Set aside by the user, so it no longer decides.


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_text_that_follows_from_the_date_or_is_free_is_not_taken_for_a_series(forecast):
    months = pd.date_range("2024-01-01", periods=36, freq="MS")
    season = pd.Series(months.quarter).map({1: "Winter", 2: "Spring", 3: "Summer", 4: "Autumn"})
    table = pd.DataFrame({"Date": months, "Season": season, "Note": [f"entry {i}" for i in range(36)], "Demand": np.linspace(100.0, 135.0, 36)})
    result, _ = forecast(table, "Date", "Demand", horizon=2)  # Neither is refused.
    assert result["Forecast"].notna().sum() >= 2


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_plain_repeated_dates_are_still_refused_with_no_text_column_to_blame(forecast):
    table = pd.DataFrame({"Date": list(pd.date_range("2026-01-01", periods=12, freq="D")) * 2, "Demand": np.arange(24.0)})
    with pytest.raises(ValueError, match="one row per period"):
        forecast(table, "Date", "Demand")


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_the_refusals_after_a_choice_name_the_series_and_its_rows(forecast):
    # Finding 8. Rig B has 7 usable rows of 12; rig C has rows but no number; the duplicate-date message no longer tells the user to choose.
    months = _months(12)
    table = pd.DataFrame({"Date": list(months) * 2 + list(months[:3]), "Rig": ["A"] * 12 + ["B"] * 12 + ["C"] * 3,
                          "Demand": list(np.arange(12.0)) + [1000.0] * 7 + [None] * 5 + [None] * 3})
    with pytest.raises(ValueError, match=r"for Rig = B.*7 usable row"):
        forecast(table, "Date", "Demand", series_col="Rig", series_value="B")
    with pytest.raises(ValueError, match=r"Rig = C has 3 row\(s\), but none with both a date"):
        forecast(table, "Date", "Demand", series_col="Rig", series_value="C")
    with pytest.raises(ValueError, match="No row has Rig = Z"):
        forecast(table, "Date", "Demand", series_col="Rig", series_value="Z")
    doubled = pd.concat([table[table["Rig"] == "A"]] * 2)
    with pytest.raises(ValueError, match="Even after choosing one value of 'Rig'"):
        forecast(doubled, "Date", "Demand", series_col="Rig", series_value="A")


def test_a_chosen_column_that_is_not_in_the_table_is_refused_and_not_pooled():
    # Finding 6. A heading that is not text ("7") is offered as it is, and a column that cannot be found is an error, not "one series".
    table = pd.DataFrame({7: ["P"] * 10 + ["Q"] * 10, "Metric": "Temp", "Value": STEADY + [40.0] + [v + 60 for v in STEADY] + [80.0]})
    assert series_candidates(table) == [7]
    assert series_label(table, exclude=["Value"], by=[7]).nunique() == 2
    # P's 40 stands out from P's readings near 20; Q's last 80.0 is ordinary among Q's readings near 80.
    assert build_realtime_monitoring(table, series_by=[7])["Anomaly"].tolist() == [False] * 9 + [True] + [False] * 10
    assert build_realtime_monitoring(table, series_by=[])["Anomaly"].sum() == 0  # Pooled, the 40 hides between the two levels.
    with pytest.raises(ValueError, match="'8' is not in the table"):
        series_label(table, by=[8])


def test_a_heading_that_appears_twice_names_the_series_by_both_columns():
    table = pd.DataFrame([["P", "x", 1.0], ["Q", "y", 2.0]] * 6, columns=["Machine", "Machine", "Value"])
    assert sorted(series_label(table, exclude=["Value"], by=["Machine"]).unique()) == ["P · x", "Q · y"]


def test_many_names_that_come_back_are_offered_but_a_name_per_row_is_not():
    # A plant can have more than 500 machines: a user who is told to choose the column must find it in the list.
    many = pd.DataFrame({"Rig": [f"R{i}" for i in range(501)] * 2})
    serial = pd.DataFrame({"Serial": [f"S{i}" for i in range(1002)]})
    assert series_candidates(many) == ["Rig"] and series_candidates(serial) == []


def _codes(kinds, low_high, n=60, seed=2):
    """A number under an unknown heading, in random order, and a demand that goes with it."""
    rng = np.random.default_rng(seed)
    code = rng.choice(kinds, n)
    level = dict(zip(kinds, low_high))
    return pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=n), "Rig": code, "Demand": [level[c] + rng.normal(0, 5) for c in code]})


@pytest.mark.parametrize("kinds, levels", [([101, 102, 103], [100, 5000, 100]), ([1.5, 2.5], [100, 5000])])
def test_codes_in_irregular_order_that_hold_the_demand_apart_are_refused(kinds, levels):
    with pytest.raises(ValueError, match="'Rig'.*'Demand' differs with them.*choose this column"):
        require_one_series(_codes(kinds, levels), "Date", ["Demand"], target_col="Demand")


def test_codes_that_do_not_go_with_the_demand_are_named_and_not_refused():
    left = require_one_series(_codes([101, 102, 103], [100, 100, 100]), "Date", ["Demand"], target_col="Demand")
    assert left == ["Rig (numbers in no fixed order: taken as a measurement)"]


def test_machines_with_one_reading_each_are_not_judged_against_one_another():
    # Review finding 7. Twelve machines, one reading each: every one has too few readings to be judged, and none is called an anomaly.
    table = pd.DataFrame({"Machine": [f"M{i}" for i in range(12)], "Metric": "Temp", "Value": STEADY + [20.0, 20.1, 90.0]})
    result = build_realtime_monitoring(table)
    assert set(result["Anomaly Status"].str.slice(0, 17)) == {"Insufficient data"} and not result["Anomaly"].any()
    # A "Batch" with a different code on every row is a sample label of one process, and stays one series.
    batches = pd.DataFrame({"Batch": [f"B{i}" for i in range(12)], "Metric": "Temp", "Value": STEADY + [20.0, 20.1, 90.0]})
    assert build_realtime_monitoring(batches)["Anomaly"].tolist() == [False] * 11 + [True]


# --- After the second independent review ------------------------------------------------------------------------------


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_three_or_more_blocks_of_an_unlisted_text_column_are_refused_but_one_change_is_not(forecast):
    days = pd.date_range("2026-01-01", periods=36, freq="D")
    three = pd.DataFrame({"Date": days, "Rig": ["A"] * 12 + ["B"] * 12 + ["C"] * 12, "Demand": [100.0] * 12 + [3000.0] * 12 + [9000.0] * 12})
    with pytest.raises(ValueError, match="'Rig' holds 3 different values, one after another in time"):
        forecast(three, "Date", "Demand")
    result, _ = forecast(three, "Date", "Demand", horizon=2, series_col="Rig", series_value="B")
    assert np.allclose(result["Forecast"].dropna(), 3000.0)
    one_change = three.assign(Rig=["A"] * 18 + ["B"] * 18)  # A single change from one to the next is allowed, as for the known headings.
    one_change["Demand"] = 200.0
    result, _ = forecast(one_change, "Date", "Demand", horizon=2)
    future = result[pd.to_datetime(result["Date"]) > days[-1]]
    assert np.allclose(future["Forecast"], 200.0) and len(future) == 2  # One steady series: the forecast is its level.


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_labels_that_follow_from_the_date_are_reported_not_hidden(forecast):
    months = pd.date_range("2024-01-01", periods=36, freq="MS")
    season = pd.Series(months.quarter).map({1: "Winter", 2: "Spring", 3: "Summer", 4: "Autumn"})
    table = pd.DataFrame({"Date": months, "Season": season, "Note": [f"entry {i}" for i in range(36)], "Demand": np.linspace(100.0, 135.0, 36)})
    _, metrics = forecast(table, "Date", "Demand", horizon=2)
    assert metrics["Text columns not treated as series"] == [
        "Season (its values follow from the date)", "Note (nearly every value is different, so none can be a series)",
    ]
    plain = pd.DataFrame({"Date": months, "Demand": np.linspace(100.0, 135.0, 36)})
    assert "Text columns not treated as series" not in forecast(plain, "Date", "Demand", horizon=2)[1]


@pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])
def test_a_weekday_name_is_a_label_of_the_date_and_a_value_every_few_rows_is_a_series(forecast):
    days = pd.date_range("2026-01-05", periods=70, freq="D")
    labelled = pd.DataFrame({"Date": days, "Day": days.day_name(), "Demand": np.linspace(100.0, 170.0, 70)})
    forecast(labelled, "Date", "Demand", horizon=2)  # Seven names, each a function of the date: not refused.
    short = pd.DataFrame({"Date": days[:12], "Rig": list("ABCDE") * 2 + list("AB"), "Demand": [100.0, 5000.0] * 6})
    with pytest.raises(ValueError, match="'Rig' holds 5 different values that take turns"):
        forecast(short, "Date", "Demand", horizon=2)  # Two or three rows each, but the names come back: five rigs in turn.
    longer = pd.DataFrame({"Date": days[:15], "Rig": list("ABCDE") * 3, "Demand": [100.0, 5000.0, 100.0, 5000.0, 100.0] * 3})
    with pytest.raises(ValueError, match="'Rig' holds 5 different values that take turns"):
        forecast(longer, "Date", "Demand")  # Three rows each: now each could be a series.


@pytest.mark.parametrize("heading", ["Fan", "Tank", "Motor", "Pump", "Machine", "Station", "Equipment", "Sensor"])
def test_whole_numbers_under_an_equipment_heading_that_never_repeat_stay_one_series(heading):
    # Second review, finding 3: rpm or level readings in an equipment-headed column must not split the table into one-reading series.
    from shoir_excel_studio import _enhanced_profile_dataframe, _excel_extended_outlier_findings

    values = [20.0, 20.1, 19.9, 20.2, 19.8, 20.0, 20.1, 19.9, 20.0, 20.1, 19.9, 90.0]
    table = pd.DataFrame({heading: range(1446, 1458), "Metric": "Temp", "Value": values})
    assert build_realtime_monitoring(table)["Anomaly"].tolist() == [False] * 11 + [True]
    assert detect_twin_anomalies(table)["Alert"].tolist() == ["Normal"] * 11 + ["Investigate"]
    assert "Value" in [f["Field"] for f in _excel_extended_outlier_findings(table, "S")]
    profile = _enhanced_profile_dataframe(table)
    assert (profile["Potential outliers"], profile["Series in the table"]) == (1, 1)


@pytest.mark.parametrize("heading", ["Machine", "Asset", "Equipment", "Sensor", "Pump", "Station Name", "Machines"])
def test_text_names_under_a_plain_equipment_heading_with_one_reading_each_are_not_judged_together(heading):
    table = pd.DataFrame({heading: [f"M{i}" for i in range(12)], "Metric": "Temp", "Value": STEADY + [20.0, 20.1, 90.0]})
    result = build_realtime_monitoring(table)
    assert not result["Anomaly"].any() and set(result["Anomaly Status"].str.slice(0, 17)) == {"Insufficient data"}


@pytest.mark.parametrize("heading", ["Machine Description", "Sensor Type", "Press Type", "Asset Description"])
def test_other_headings_with_a_different_value_on_every_row_stay_one_series(heading):
    # Only the name or id of equipment or of a site splits; a description or a type that differs on every row is a label of the row.
    table = pd.DataFrame({heading: [f"x{i}" for i in range(12)], "Metric": "Temp", "Value": STEADY + [20.0, 20.1, 90.0]})
    assert build_realtime_monitoring(table)["Anomaly"].tolist() == [False] * 11 + [True]


def test_the_excel_profile_says_how_many_series_were_too_short_to_check():
    from shoir_excel_studio import _enhanced_profile_dataframe

    one_each = pd.DataFrame({"Machine": [f"M{i}" for i in range(12)], "Value": STEADY + [20.0, 20.1, 90.0]})
    profile = _enhanced_profile_dataframe(one_each)
    assert (profile["Potential outliers"], profile["Series too short to check for outliers"], profile["Series in the table"]) == (0, 12, 12)
    one_machine = pd.DataFrame({"Value": STEADY * 2 + [90.0]})
    profile = _enhanced_profile_dataframe(one_machine)
    assert (profile["Potential outliers"], profile["Series too short to check for outliers"], profile["Series in the table"]) == (1, 0, 1)


# --- After the third independent review (N1 to N11) ------------------------------------------------------------------

LEFT_ALONE = "Text columns not treated as series"
both_engines = pytest.mark.parametrize("forecast", [engineering_forecast, forecast_series])


@both_engines
def test_one_rig_per_month_or_per_year_is_not_a_label_of_the_date(forecast):
    # N1. A in January, B in February, C in March: each month holds one rig, but no rig ever comes back.
    days = pd.date_range("2026-01-01", "2026-03-31")
    monthly = pd.DataFrame({"Date": days, "Rig": days.month.map({1: "A", 2: "B", 3: "C"}), "Demand": days.month.map({1: 100.0, 2: 3000.0, 3: 9000.0})})
    with pytest.raises(ValueError, match="'Rig' holds 3 different values, one after another in time"):
        forecast(monthly, "Date", "Demand")
    months = pd.date_range("2022-01-01", periods=48, freq="MS")
    yearly = pd.DataFrame({"Date": months, "Rig": months.year.map({2022: "A", 2023: "B", 2024: "C", 2025: "D"}), "Demand": (months.year - 2021) * 3000.0})
    with pytest.raises(ValueError, match="'Rig' holds 4 different values, one after another in time"):
        forecast(yearly, "Date", "Demand")


@both_engines
def test_rigs_that_only_seem_to_follow_the_calendar_are_refused(forecast):
    # A rig that works from December into January is seen in two years, but in one winter only.
    days = pd.date_range("2025-12-01", "2026-03-31")
    winter = pd.DataFrame({"Date": days, "Rig": days.month.map({12: "A", 1: "A", 2: "B", 3: "C"}), "Demand": np.arange(len(days)) + 100.0})
    with pytest.raises(ValueError, match="'Rig' holds 3 different values, one after another"):
        forecast(winter, "Date", "Demand")
    # Three rigs in turn, a month each, for two years: every January is A, but so are April, July and October. A season is one stretch.
    turns = pd.DataFrame({"Date": _months(24), "Rig": list("ABC") * 8, "Demand": [100.0, 3000.0, 9000.0] * 8})
    with pytest.raises(ValueError, match="'Rig' holds 3 different values that take turns"):
        forecast(turns, "Date", "Demand")


@both_engines
@pytest.mark.parametrize("label", ["season", "winter from December", "quarter", "quarter number", "month", "month number", "weekday", "year number"])
def test_calendar_labels_over_two_cycles_are_still_forecast(forecast, label):
    dates = pd.date_range("2025-01-06", periods=14) if label == "weekday" else _months(24)
    seasons = {12: "Winter", 1: "Winter", 2: "Winter", 3: "Spring", 4: "Spring", 5: "Spring", 6: "Summer", 7: "Summer", 8: "Summer"}
    values = {
        "season": dates.quarter.map({1: "Winter", 2: "Spring", 3: "Summer", 4: "Autumn"}),
        "winter from December": [seasons.get(m, "Autumn") for m in dates.month],
        "quarter": [f"Q{q}" for q in dates.quarter], "quarter number": dates.quarter,
        "month": dates.month_name(), "month number": dates.month, "weekday": dates.day_name(), "year number": dates.year,
    }[label]
    result, _ = forecast(pd.DataFrame({"Date": dates, "Label": values, "Demand": np.linspace(100.0, 123.0, len(dates))}), "Date", "Demand", horizon=2)
    assert result["Forecast"].notna().sum() >= 2


@both_engines
@pytest.mark.parametrize("rigs, demand", [(list("ABCDE") * 2 + list("AB"), [100.0, 5000.0] * 6), (list("ABCDEF") * 2, [100.0, 5000.0] * 6)])
def test_names_with_two_rows_each_that_take_turns_are_refused(forecast, rigs, demand):
    # N2. Five rigs over 12 rows are not "nearly every value is different".
    with pytest.raises(ValueError, match=r"'Rig' holds \d different values that take turns.*choose this column as the series column"):
        forecast(_days_with("Rig", rigs, demand), "Date", "Demand")


@both_engines
@pytest.mark.parametrize("codes", [
    [101, 102] * 12, [101.0, 102.0] * 12, [101, 102, 103] * 8, [101, 101, 102, 102] * 6, [101] * 8 + [102] * 8 + [103] * 8, [101] * 8 + [102] * 8 + [101] * 8,
    ([101, 102] * 13)[:9] + ([101, 102] * 13)[10:25], [101.0, None] * 12,
], ids=["alternate", "as decimals", "three in turn", "two days each", "three blocks", "a block that returns", "one row missing", "one code and blanks"])
def test_whole_number_codes_that_rotate_or_run_in_blocks_are_refused(forecast, codes):
    # N7a. The heading is not one that the forecast knows, so only the way the codes sit in time can tell.
    demand = [100.5 if c == 101 else 5000.5 for c in codes]
    with pytest.raises(ValueError, match="'Rig' holds [23] different values.*choose this column as the series column"):
        forecast(_days_with("Rig", codes, demand), "Date", "Demand")
    result, _ = forecast(_days_with("Rig", codes, demand), "Date", "Demand", horizon=2, ignore_columns=["Rig"])
    assert result["Forecast"].notna().sum() >= 2  # The user can say that the column only describes the rows.


@both_engines
@pytest.mark.parametrize("measure", [
    [3, 7, 1, 10, 4, 4, 8, 2, 6, 9, 5, 3, 1, 7, 10, 2, 2, 5, 8, 6, 4, 9, 3, 7],
    [5, 6, 5, 5, 7, 6, 5, 7, 7, 6, 5, 6, 6, 7, 5, 7, 6, 6, 5, 5, 6, 7, 5, 6],
    [0, 0, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0],  # Defects: mostly none.
    [0, 0, 1, 0] * 6,  # A promotion flag, as in the sample table of the forecasting screen.
    list(range(50, 74)),
], ids=["units 1 to 10", "few values", "rare events", "flag", "never repeats"])
def test_whole_number_measures_are_not_taken_for_codes(forecast, measure):
    result, _ = forecast(_days_with("Handled", measure, np.linspace(100.0, 123.0, 24)), "Date", "Demand", horizon=2)
    assert result["Forecast"].notna().sum() >= 2


def test_random_whole_number_measures_are_rarely_refused():
    # 200 tables of 24 random counts from 1 to 10, and 200 from 1 to 4: no pattern, so a refusal can only be a coincidence.
    rng = np.random.default_rng(11)
    for top in (10, 4):
        refused = 0
        for _ in range(200):
            try:
                engineering_forecast(_days_with("Handled", rng.integers(1, top + 1, 24), np.linspace(100.0, 123.0, 24)), "Date", "Demand", horizon=1)
            except ValueError:
                refused += 1
        assert refused <= 2


@both_engines
def test_a_blank_that_takes_turns_with_one_unlisted_name_is_a_second_series(forecast):
    # N7b. The same rule as under a heading that is known: blanks in a fifth of the rows or more are a name.
    with pytest.raises(ValueError, match="'Rig' holds 2 different values that take turns.*[Bb]lank cells"):
        forecast(_days_with("Rig", ["A", ""] * 12, [100.5, 5000.5] * 12), "Date", "Demand")
    stray = ["A"] * 10 + [None] + ["A"] * 13
    forecast(_days_with("Rig", stray, np.arange(24.0)), "Date", "Demand")  # One missing label is not a series.


@both_engines
@pytest.mark.parametrize("rigs", [["A"] * 12 + ["B"] * 12, [101] * 12 + [102] * 12])
def test_one_change_of_an_unlisted_name_is_forecast_and_reported(forecast, rigs):
    # N7c.
    _, metrics = forecast(_days_with("Rig", rigs, np.linspace(100.0, 123.0, 24)), "Date", "Demand", horizon=2)
    assert metrics[LEFT_ALONE] == ["Rig (two values, one after the other: taken as one change within a single series)"]


@both_engines
def test_the_result_names_the_columns_that_the_user_set_aside(forecast):
    table = _days_with("Rig", ["A", "B"] * 12, np.linspace(100.0, 123.0, 24))
    assert forecast(table, "Date", "Demand", ignore_columns=["Rig"])[1]["Columns set aside by you"] == ["Rig"]
    assert "Columns set aside by you" not in forecast(table.drop(columns="Rig"), "Date", "Demand")[1]


RPM = [1446, 1447, 1448, 1449, 1450, 1451, 1452, 1453, 1454, 1455, 1446, 1447]  # Ten different numbers in twelve rows.


@pytest.mark.parametrize("heading", ["Fan", "Pump", "Motor", "Machine", "Machine ID", "Site"])
def test_whole_numbers_that_seldom_repeat_do_not_name_the_series(heading):
    # N8. Taken as names they left every "machine" with one or two readings, and the fault at 90 was not assessed.
    table = pd.DataFrame({heading: RPM, "Temp": STEADY + [20.1, 19.9, 90.0]})
    assert detected_series_columns(table, ["Temp"]) == []
    result = build_realtime_monitoring(table)
    assert result["Anomaly"].tolist() == [False] * 11 + [True]  # And the measure is Temp, not the numbers under the heading.


@pytest.mark.parametrize("heading", ["Fan", "Machine ID", "Site"])
def test_whole_numbers_that_repeat_like_codes_name_the_series(heading):
    table = pd.DataFrame({heading: [1, 2, 3] * 4, "Temp": STEADY + [20.1, 19.9, 90.0]})
    assert detected_series_columns(table, ["Temp"]) == [heading]


@pytest.mark.parametrize("heading", ["Machine ID", "Asset Tag", "Sensor Code", "Pump No.", "sensor_id", "Site", "Plant", "Site Name"])
def test_text_ids_with_one_reading_each_are_not_judged_together(heading):
    # N9. Eleven motors near 20 and a hammer mill at 90, one reading each: no one of them can be judged.
    table = pd.DataFrame({heading: [f"M{i}" for i in range(12)], "Metric": "Temp", "Value": STEADY + [20.0, 20.1, 90.0]})
    assert detected_series_columns(table, ["Value"]) == [heading]
    result = build_realtime_monitoring(table)
    assert not result["Anomaly"].any() and set(result["Anomaly Status"].str.slice(0, 17)) == {"Insufficient data"}


@pytest.mark.parametrize("heading", ["Batch", "Batch ID", "Sample", "Serial", "Serial No", "Lot", "Lot Number"])
def test_batch_sample_serial_and_lot_labels_stay_labels_of_the_row(heading):
    table = pd.DataFrame({heading: [f"x{i}" for i in range(12)], "Metric": "Temp", "Value": STEADY + [20.0, 20.1, 90.0]})
    assert build_realtime_monitoring(table)["Anomaly"].tolist() == [False] * 11 + [True]


def test_two_spellings_of_one_machine_are_one_series():
    # N11. Six readings under each spelling: apart, both were "Insufficient data" and the fault at 90 was hidden.
    values = STEADY + [20.1, 19.9, 90.0]
    table = pd.DataFrame({"Machine": ["Pump A", "pump  a"] * 6 + ["Oven"] * 12, "Value": values + [v + 500 for v in STEADY + [20.1, 19.9, 20.0]]})
    assert series_label(table, exclude=["Value"]).unique().tolist() == ["Pump A", "Oven"]  # The first spelling is shown.
    assert build_realtime_monitoring(table)["Anomaly"].tolist() == [False] * 11 + [True] + [False] * 12
    codes = pd.DataFrame({"Machine": pd.Series([101, 101.0, "101", "102"], dtype=object)})
    assert series_label(codes).tolist() == ["101", "101", "101", "102"]


def test_the_excel_profile_counts_readings_and_not_rows():
    # N10. Machine A has 12 rows but 3 Temp readings; B has all 12. Every Pressure reading is there.
    from shoir_excel_studio import _enhanced_profile_dataframe

    table = pd.DataFrame({"Machine": ["A"] * 12 + ["B"] * 12, "Pressure": np.arange(24.0), "Temp": [1.0, 2.0, 3.0] + [None] * 9 + list(np.arange(12.0))})
    profile = _enhanced_profile_dataframe(table)
    assert (profile["Series too short to check for outliers"], profile["Series in the table"]) == (1, 2)
    assert _enhanced_profile_dataframe(table.drop(columns="Temp"))["Series too short to check for outliers"] == 0


def test_zero_and_one_that_take_turns_are_two_series_and_a_flag_is_not():
    days = pd.date_range("2026-01-01", periods=24)
    table = pd.DataFrame({"Date": days, "Rig": [0, 1] * 12, "Demand": [10.0, 90.0] * 12})
    with pytest.raises(ValueError, match="take turns on every row"):
        engineering_forecast(table, "Date", "Demand", horizon=2)
    engineering_forecast(table, "Date", "Demand", horizon=2, series_col="Rig", series_value="1")
    flag = pd.DataFrame({"Date": days, "Promotion": [0, 0, 1, 0] * 6, "Demand": [float(i) for i in range(24)]})
    assert "flag" in str(engineering_forecast(flag, "Date", "Demand", horizon=2)[1]["Text columns not treated as series"])


def test_one_change_of_a_named_machine_is_reported():
    table = pd.DataFrame({"Date": pd.date_range("2026-01-01", periods=24), "Machine": ["A"] * 12 + ["B"] * 12, "Demand": [float(i) for i in range(24)]})
    assert "Machine (two values" in str(engineering_forecast(table, "Date", "Demand", horizon=2)[1]["Text columns not treated as series"])


def test_many_codes_in_irregular_order_are_refused_but_a_count_that_drives_the_demand_is_not():
    rng = np.random.default_rng(6)
    code = rng.integers(101, 126, 250)
    level = {c: (100 if rng.random() < 0.5 else 5000) for c in range(101, 126)}
    dates = pd.date_range("2026-01-01", periods=250)
    with pytest.raises(ValueError, match="25 different numbers"):
        require_one_series(pd.DataFrame({"Date": dates, "Rig": code, "Demand": [level[c] + rng.normal(0, 5) for c in code]}), "Date", ["Demand"], target_col="Demand")
    visitors = rng.integers(40, 80, 250)
    left = require_one_series(pd.DataFrame({"Date": dates, "Visitors": visitors, "Demand": visitors * 3.0 + rng.normal(0, 1, 250)}), "Date", ["Demand"], target_col="Demand")
    assert left == ["Visitors (numbers in no fixed order: taken as a measurement)"]
