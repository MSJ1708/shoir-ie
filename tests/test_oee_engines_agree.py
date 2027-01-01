"""Every OEE calculation in the app gives the same answer for the same shift (ARC-05)."""
import pandas as pd
import pytest

import shoir_app_calculations as calc
from industrial_platform import calculate_oee as from_percentages
from industrial_platform import oee_from_events
from shoir_adoption_engine import evaluate_engineering_function
from shoir_industrial_workbook import oee_fraction
from shoir_target_engines import calculate_oee as from_counts

# The worked example that is common in OEE guides: a shift of 480 minutes with 60 minutes of breaks leaves 420 planned minutes;
# 47 minutes of stops; ideal cycle 1.0 s; 19,271 pieces, of which 423 are rejected.
# By hand: good pieces x ideal cycle / planned time = 18,848 s / 25,200 s = 74.79%.
PLANNED, DOWN, TOTAL, GOOD = 420.0, 47.0, 19271, 18848
AVAILABILITY, PERFORMANCE, QUALITY = 373 / 420, 19271 / (373 * 60), 18848 / 19271
OEE = 18848 / 25200


def test_every_engine_gives_the_oee_of_the_worked_example():
    assert round(OEE * 100, 2) == 74.79
    percent = (AVAILABILITY * 100, PERFORMANCE * 100, QUALITY * 100)
    assert from_percentages(*percent)["OEE %"] == pytest.approx(OEE * 100)
    assert calc.oee_from_rates(*percent) == pytest.approx(OEE * 100)
    assert oee_fraction(*percent) == pytest.approx(OEE) and oee_fraction(AVAILABILITY, PERFORMANCE, QUALITY) == pytest.approx(OEE)
    assert evaluate_engineering_function("OEE", percent) == pytest.approx(OEE)
    shift = pd.DataFrame([{"PlannedMin": PLANNED, "DowntimeMin": DOWN, "IdealCycleSec": 1.0, "TotalCount": TOTAL, "GoodCount": GOOD}])
    assert oee_from_events(shift)["OEE %"] == pytest.approx(OEE * 100)
    assert from_counts(PLANNED, DOWN, 1 / 60, TOTAL, GOOD, time_unit="min")["oee_pct"] == pytest.approx(OEE * 100)


def test_performance_above_100_percent_is_kept_by_every_engine():
    # A line that ran faster than its ideal cycle: 0.90 x 1.10 x 0.95 = 0.9405. One screen used to refuse it.
    assert calc.oee_from_rates(90, 110, 95) == pytest.approx(94.05)
    assert from_percentages(90, 110, 95)["OEE %"] == pytest.approx(94.05)
    assert oee_fraction(0.90, 1.10, 0.95) == pytest.approx(0.9405) and oee_fraction(90, 110, 95) == pytest.approx(0.9405)
    for engine in (calc.oee_from_rates, from_percentages):
        for wrong in ((90, -1, 95), (101, 90, 95), (90, 90, 101), (90, float("inf"), 95), (float("nan"), 90, 95)):
            with pytest.raises(ValueError):
                engine(*wrong)
