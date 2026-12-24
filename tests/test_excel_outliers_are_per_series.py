"""The extended outlier review of an Excel sheet compares the readings of one machine only with each other."""
import time

import numpy as np
import pandas as pd
import pytest

from shoir_enterprise_ops import series_label
from shoir_excel_studio import _excel_extended_outlier_findings as review, _potential_outlier_count

STEADY = [10.0, 10.2, 9.8, 10.1, 9.9, 10.2, 9.8, 10.1, 9.9, 10.0, 10.2, 9.8]  # Median 10.0, median absolute deviation 0.15.


def fields(frame):
    return [(f["Field"], f.get("Series")) for f in review(frame, "Sheet1")]


def test_a_machine_that_runs_at_a_very_different_level_is_not_flagged_against_another():
    # Pooled, the 8 readings near 1000 are 6,000 robust standard deviations from the median of 10: all wrongly flagged.
    frame = pd.DataFrame({"Machine": ["M1"] * 40 + ["M2"] * 8, "Weight": STEADY * 3 + STEADY[:4] + [1000.0, 1001.0, 999.0, 1000.5, 1000.0, 999.5, 1001.0, 1000.0]})
    assert review(frame, "S") == []


def test_an_outlier_inside_one_machine_is_found_although_another_machine_is_noisy():
    # Pooled, the 14 lies within the spread of the two machines together (median about 55, deviation about 45).
    noisy = [100.0, 40.0, 160.0, 70.0, 130.0, 50.0, 150.0, 90.0, 110.0, 60.0, 140.0, 80.0]
    frame = pd.DataFrame({"Machine": ["M1"] * 12 + ["M2"] * 12, "Weight": STEADY[:11] + [14.0] + noisy})
    found = review(frame, "S")
    assert [(f["Field"], f["Series"]) for f in found] == [("Weight", "M1")]
    assert found[0]["Evidence"].startswith("Series M1: Robust-z=1,") and "z>3=1" in found[0]["Evidence"]


def test_a_series_with_fewer_than_eight_readings_is_not_assessed():
    frame = pd.DataFrame({"Machine": ["M1"] * 12 + ["M2"] * 7, "Weight": STEADY[:11] + [14.0] + [10.0, 10.2, 9.8, 10.1, 9.9, 10.2, 99.0]})
    found = review(frame, "Sheet1")
    assert [(f["Field"], f.get("Series")) for f in found if f["Issue"] != "Series not assessed"] == [("Weight", "M1")]
    assert any(f["Issue"] == "Series not assessed" and "1 of 2 series" in f["Evidence"] for f in found)  # M2 is said to be skipped.


def test_rows_without_a_machine_name_are_a_series_of_their_own():
    frame = pd.DataFrame({"Machine": ["M1"] * 12 + [None] * 12, "Weight": STEADY + STEADY[:11] + [14.0]})
    assert fields(frame) == [("Weight", "(blank)")]


def test_a_sheet_of_one_machine_has_no_series_column_and_still_finds_its_outlier():
    found = review(pd.DataFrame({"Machine": "M1", "Weight": STEADY[:11] + [14.0]}), "S")
    assert len(found) == 1 and "Series" not in found[0] and found[0]["Field"] == "Weight"
    assert review(pd.DataFrame({"Weight": STEADY[:11] + [14.0]}), "S")[0]["Evidence"].startswith("Robust-z=1")


def test_the_machine_column_itself_and_text_columns_are_not_reviewed():
    frame = pd.DataFrame({"Machine": [1, 2] * 12, "Note": ["a"] * 24, "Weight": STEADY * 2})
    assert review(frame, "S") == []


def test_two_columns_with_the_same_name_do_not_crash():
    frame = pd.DataFrame([["M1", v, 1.0] for v in STEADY[:11] + [14.0]], columns=["Machine", "Weight", "Weight"])
    assert [f["Field"] for f in review(frame, "S")] == ["Weight"]


# --- The profile, quality register and field intelligence use the same rule ---

from shoir_excel_studio import _field_intelligence_rows, _potential_outlier_count, _quality_review_register

TWO_LEVELS = pd.DataFrame({"Machine": ["M1"] * 40 + ["M2"] * 8, "Weight": STEADY * 3 + STEADY[:4] + [1000.0, 1001.0, 999.0, 1000.5, 1000.0, 999.5, 1001.0, 1000.0]})


def test_the_outlier_count_never_compares_machines():
    assert _potential_outlier_count(TWO_LEVELS["Weight"]) == 8  # One pool: the eight readings near 1000 lie beyond the fence.
    assert _potential_outlier_count(TWO_LEVELS["Weight"], TWO_LEVELS["Machine"]) == 0


def test_the_outlier_count_of_one_series_is_unchanged():
    # Sorted: 9.8 9.8 9.9 9.9 10.0 10.0 10.1 10.1 10.2 10.2 10.2 14.0. Q1 9.9, Q3 10.2, fence 10.65 and 9.45: only the 14.
    assert _potential_outlier_count(pd.Series(STEADY[:11] + [14.0])) == 1
    assert _potential_outlier_count(pd.Series(STEADY[:11] + [14.0]), pd.Series(["M1"] * 12)) == 1


def test_the_quality_register_and_field_intelligence_do_not_report_the_other_machines_readings():
    assert not [r for r in _quality_review_register(TWO_LEVELS, "S") if "outside" in str(r.get("Evidence", "")) or "outlier" in str(r.get("Issue", "")).lower()]
    row = next(r for r in _field_intelligence_rows(TWO_LEVELS, "S") if r["Field"] == "Weight")
    assert not any(value == 8 for key, value in row.items() if "utlier" in key)


def test_two_thousand_machines_are_counted_in_seconds_and_the_review_stays_compact():
    rng = np.random.default_rng(5)
    frame = pd.DataFrame({"Machine": np.repeat([f"M{i}" for i in range(2000)], 50), "Weight": rng.normal(10, 1, 100_000)})
    started = time.perf_counter()
    count = _potential_outlier_count(frame["Weight"], frame["Machine"])
    found = review(frame, "S")
    assert time.perf_counter() - started < 15
    assert count >= 0
    assert len(found) == 2 and found[0]["Series"].endswith("more series")
    assert found[1]["Issue"] == "Series not reviewed" and "first 200 of 2,000 series" in found[1]["Evidence"]


@pytest.mark.parametrize("heading", ["Machine Name", "Asset Tag", "Product", "SKU", "ProductID"])
def test_common_headings_name_the_series_in_the_review(heading):
    frame = pd.DataFrame({heading: ["P"] * 12 + ["Q"] * 12, "Weight": STEADY[:11] + [14.0] + [100.0, 40.0, 160.0, 70.0, 130.0, 50.0, 150.0, 90.0, 110.0, 60.0, 140.0, 80.0]})
    assert [(f["Field"], f["Series"]) for f in review(frame, "S")] == [("Weight", "P")]


def test_a_numeric_machine_column_is_not_itself_reviewed_as_a_reading():
    assert review(pd.DataFrame({"Machine": [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3] * 2, "Weight": STEADY * 2}), "S") == []


# --- Found by the fifth review ---

HEADINGS = ["Machine No.", "Machine #", "Machine-ID", "MACHINEID", "Machines", "Line No", "Line Name", "Station Name", "Site Name",
            "Work Center", "Item", "Part", "Material", "Supplier", "Category", "Product Line", "Device", "Model"]


@pytest.mark.parametrize("heading", HEADINGS)
def test_a_machine_heading_in_any_of_its_usual_spellings_keeps_machines_apart(heading):
    frame = pd.DataFrame({heading: ["M1"] * 40 + ["M2"] * 8, "Weight": [10.0 + 0.1 * (i % 3) for i in range(40)] + [1000.0 + i for i in range(8)]})
    assert fields(frame) == []  # Each machine is steady on its own; pooled, all eight of M2 would be flagged.


def test_a_reading_column_called_sensor_is_still_tested():
    found = review(pd.DataFrame({"Sensor": STEADY + [500.0] + STEADY[:5]}), "S")
    assert [f["Field"] for f in found] == ["Sensor"]


def test_a_sheet_whose_only_numbers_look_like_codes_says_that_nothing_was_tested():
    found = review(pd.DataFrame({"Sensor": [1, 1, 1, 1, 2, 2, 2, 2, 3, 3]}), "S")
    assert [f["Issue"] for f in found] == ["Column not tested for outliers"]


def test_a_machine_column_of_numbers_is_a_name_and_needs_no_note():
    assert review(pd.DataFrame({"Machine": [1] * 8 + [2] * 8 + [3] * 8, "Weight": STEADY + STEADY}), "S") == []


def test_whole_number_sensor_readings_that_repeat_are_taken_as_codes_and_say_so():
    """Never pooled: a Sensor of 1 and 2 beside readings splits them; a Sensor of 10 and 500 alone is named in a note, not tested."""
    found = review(pd.DataFrame({"Sensor": [10, 10, 10, 10, 10, 10, 10, 10, 10, 500]}), "S")
    assert [(f["Issue"], f["Field"]) for f in found] == [("Column not tested for outliers", "Sensor")]


def test_a_unique_number_on_every_row_is_not_taken_for_a_series_name():
    frame = pd.DataFrame({"Product No": range(1, 25), "Weight": STEADY + STEADY[:11] + [14.0]})
    assert fields(frame) == [("Weight", None)]


def test_one_machine_with_many_readings_is_judged_alone_when_many_others_have_one_each():
    """Machines were pooled again as soon as more than half of the names were different."""
    frame = pd.DataFrame({"Machine": ["M1"] * 12 + [f"X{i}" for i in range(13)], "Weight": STEADY + [1000.0 + i for i in range(13)]})
    assert review(frame, "S") and not [f for f in review(frame, "S") if f.get("Series") and "M1" in f["Series"]]  # M1 is steady alone.
    assert any(f["Issue"] == "Series not assessed" and "13 of 14 series" in f["Evidence"] for f in review(frame, "S"))
    assert _potential_outlier_count(frame["Weight"], series_label(frame)) == 0


@pytest.mark.parametrize("heading", ["Warehouse", "Operator", "Department", "Shift", "Batch", "Pump", "Tool", "Robot", "Resource"])
def test_more_machine_like_headings(heading):
    frame = pd.DataFrame({heading: ["M1"] * 40 + ["M2"] * 8, "Weight": [10.0 + 0.1 * (i % 3) for i in range(40)] + [1000.0 + i for i in range(8)]})
    assert fields(frame) == []


@pytest.mark.parametrize("heading", ["Parts", "Items", "Customers", "Units"])
def test_whole_number_readings_under_a_count_or_sensor_heading_are_still_tested(heading):
    frame = pd.DataFrame({"Machine": ["A"] * 12 + ["B"] * 12, heading: [98, 99, 100, 101, 102, 100, 99, 101, 100, 100, 99, 900] * 2})
    assert sorted(f["Field"] for f in review(frame, "S")) == [heading]
    assert _potential_outlier_count(frame[heading], series_label(frame)) == 2


def test_whole_number_readings_do_not_split_another_column_into_false_series():
    frame = pd.DataFrame({"Parts": [99, 100, 101] * 8, "Weight": STEADY * 2})
    assert series_label(frame) is None


# --- The monitoring screen never pools machines either (found by the second confirmation review) ---

from shoir_enterprise_ops import build_realtime_monitoring


def _alarms(frame):
    return int(build_realtime_monitoring(frame)["Anomaly"].sum())


def test_a_machine_with_few_readings_beside_many_one_reading_machines_raises_no_alarm():
    frame = pd.DataFrame({"Machine": ["M1"] * 7 + [f"X{i}" for i in range(13)], "Metric": "Temp", "Value": STEADY[:7] + [1000.0 + i for i in range(13)]})
    assert _alarms(frame) == 0


@pytest.mark.parametrize("heading", ["Machine", "Machine ID"])
def test_numeric_machine_codes_with_many_machines_raise_no_alarm(heading):
    frame = pd.DataFrame({heading: [1] * 12 + list(range(2, 15)), "Metric": "Temp", "Value": STEADY + [1000.0 + i for i in range(13)]})
    assert _alarms(frame) == 0


def test_numeric_sensor_codes_raise_no_alarm():
    frame = pd.DataFrame({"Sensor": [1] * 40 + [2] * 12, "Metric": "Temp", "Value": [10.0 + 0.1 * (i % 3) for i in range(40)] + [1000.0 + i for i in range(12)]})
    assert _alarms(frame) == 0


@pytest.mark.parametrize("heading", ["Sensor", "Shift", "Operator", "Batch", "Part", "Item", "Department", "Region", "Customer"])
def test_numeric_codes_under_an_unclear_heading_keep_machines_apart_in_the_excel_review(heading):
    frame = pd.DataFrame({heading: [1] * 40 + [2] * 8, "Weight": [10.0 + 0.1 * (i % 3) for i in range(40)] + [1000.0 + i for i in range(8)]})
    found = review(frame, "S")
    assert [f["Field"] for f in found if f["Issue"] != "Column not tested for outliers"] == []  # Weight: each machine is steady alone.
    assert [f["Field"] for f in found if f["Issue"] == "Column not tested for outliers"] == [heading]  # And the column is named, not skipped in silence.
