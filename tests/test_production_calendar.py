"""Production days and shift time, worked out by hand."""
from datetime import date, time

import pandas as pd
import pytest

from shoir_production_calendar import Shift, period, production_day, read_shifts, shift_times

EVERY_DAY = set(range(7))
THREE = read_shifts("06:00-14:00/30, 14:00-22:00/30\n22:00-06:00/45")


def planned_minutes(*how, **more):
    return shift_times(*how, **more)[1]


def utc(text):
    return pd.Timestamp(text, tz="UTC")


def test_a_day_in_the_time_of_the_plant():
    # Riyadh is 3 hours ahead of UTC all year.
    assert period(date(2026, 4, 3), date(2026, 4, 4), "Asia/Riyadh", time(6)) == (utc("2026-04-03 03:00"), utc("2026-04-05 03:00"))
    assert period(date(2026, 4, 3), date(2026, 4, 3)) == (utc("2026-04-03"), utc("2026-04-04"))
    # Berlin goes from UTC+1 to UTC+2 on 29 March 2026, so that day has 23 hours; 25 October has 25.
    for day, hours in ((date(2026, 3, 29), 23), (date(2026, 10, 25), 25), (date(2026, 4, 3), 24)):
        start, end = period(day, day, "Europe/Berlin")
        assert (end - start).total_seconds() / 3600 == hours
    # On 25 October 02:30 comes twice. The first one is at 00:30 UTC.
    assert period(date(2026, 10, 25), date(2026, 10, 25), "Europe/Berlin", time(2, 30))[0] == utc("2026-10-25 00:30")
    with pytest.raises(ValueError, match="end after"):
        period(date(2026, 4, 4), date(2026, 4, 3))


@pytest.mark.parametrize("moment, begins, day", [("2026-04-03 02:59", time(6), 2), ("2026-04-03 03:00", time(6), 3), ("2026-04-03 21:30", time(6), 3), ("2026-04-03 21:30", time(0), 4), ("2026-04-03 20:59", time(0), 3)])
def test_the_production_day_of_a_moment(moment, begins, day):
    assert production_day(utc(moment), "Asia/Riyadh", begins) == date(2026, 4, day)


def test_every_moment_of_a_period_belongs_to_its_day():
    for day in (date(2026, 3, 28), date(2026, 3, 29), date(2026, 10, 24), date(2026, 10, 25)):
        for begins in (time(0), time(2, 30), time(6)):
            start, end = period(day, day, "Europe/Berlin", begins)
            assert {production_day(start + pd.Timedelta(minutes=step), "Europe/Berlin", begins) for step in range(0, int((end - start).total_seconds() // 60), 30)} == {day}


def test_planned_time_by_hand():
    # One full day: 450 + 450 + 435 = 1,335 min.
    assert planned_minutes(date(2026, 4, 3), date(2026, 4, 3), THREE, EVERY_DAY, begins=time(6)) == 1335
    # 1 to 14 April 2026 begins on a Wednesday. Sunday to Thursday: 1, 2, 5 to 9, 12, 13, 14, so 10 days; one is closed.
    assert planned_minutes(date(2026, 4, 1), date(2026, 4, 14), THREE, {6, 0, 1, 2, 3}, {date(2026, 4, 6), date(2026, 4, 10)}, "Asia/Riyadh", time(6)) == 9 * 1335
    assert planned_minutes(date(2026, 4, 3), date(2026, 4, 3), THREE, {0}, begins=time(6)) == 0


def test_the_night_shift_when_the_clocks_change():
    night = [Shift(time(22), time(6), 30)]
    # The night that begins on 28 March 2026 in Berlin has 7 hours, the one of 24 October 9.
    assert [planned_minutes(day, day, night, EVERY_DAY, zone="Europe/Berlin", begins=time(6)) for day in (date(2026, 3, 27), date(2026, 3, 28), date(2026, 10, 24))] == [450, 390, 510]


def test_a_shift_after_midnight_belongs_to_the_day_that_began_before():
    # With a day from 06:00, the shift 00:00 to 06:00 of Friday 3 April is on the next calendar day, a Saturday.
    assert planned_minutes(date(2026, 4, 3), date(2026, 4, 3), [Shift(time(0), time(6))], {4}, begins=time(6)) == 360
    # The production day 28 March 2026 in Berlin holds the night in which an hour is lost: 5 hours from 00:00 to 06:00.
    assert planned_minutes(date(2026, 3, 28), date(2026, 3, 28), [Shift(time(0), time(6))], EVERY_DAY, zone="Europe/Berlin", begins=time(6)) == 300
    assert read_shifts("16:00 - 24:00") == [Shift(time(16), time(0), 0.0)]
    assert planned_minutes(date(2026, 4, 3), date(2026, 4, 3), read_shifts("16:00-24:00"), {4}) == 480


@pytest.mark.parametrize("shifts, begins, message", [
    ("06:00-14:00, 13:00-20:00", time(6), "overlap"), ("22:00-06:00", time(0), "next production day"), ("06:00-07:00/60", time(6), "as long as"),
])
def test_shifts_that_do_not_fit_are_refused(shifts, begins, message):
    with pytest.raises(ValueError, match=message):
        planned_minutes(date(2026, 4, 3), date(2026, 4, 3), read_shifts(shifts), EVERY_DAY, begins=begins)


@pytest.mark.parametrize("text", ["", "6-14", "25:00-26:00", "06:00", "06:00-14:00/x", "06:61-14:00"])
def test_text_that_is_no_shift_is_refused(text):
    with pytest.raises(ValueError, match="shift"):
        read_shifts(text)


def test_nothing_is_assumed():
    for shifts, days in (([], EVERY_DAY), (THREE, set())):
        with pytest.raises(ValueError, match="working days"):
            planned_minutes(date(2026, 4, 3), date(2026, 4, 3), shifts, days, begins=time(6))
    with pytest.raises(ValueError, match="ten years"):
        planned_minutes(date(2026, 4, 3), date(2126, 4, 3), THREE, EVERY_DAY, begins=time(6))


def test_a_clock_time_that_is_skipped_means_the_moment_of_the_change():
    # New York skips 02:00 to 03:00 on 8 March 2026, at 07:00 UTC. Lord Howe skips only half an hour: 02:00 to 02:30 on 4 October 2026, at 15:30 UTC on the 3rd.
    day = date(2026, 3, 8)
    assert period(day, day, "America/New_York", time(2, 30))[0] == period(day, day, "America/New_York", time(2))[0] == utc("2026-03-08 07:00")
    assert period(date(2026, 10, 4), date(2026, 10, 4), "Australia/Lord_Howe", time(2, 15))[0] == utc("2026-10-03 15:30")
    # 20:00 to 02:00 before the change in Anchorage is 6 hours.
    assert planned_minutes(date(2026, 3, 7), date(2026, 3, 7), [Shift(time(20), time(2))], EVERY_DAY, zone="America/Anchorage", begins=time(6)) == 360
    # A shift inside the skipped hour does not take place; the days around it have it.
    assert planned_minutes(date(2026, 3, 7), date(2026, 3, 9), [Shift(time(2), time(3), 10)], EVERY_DAY, zone="America/New_York") == 100


def test_the_times_of_the_shifts():
    times, _ = shift_times(date(2026, 4, 3), date(2026, 4, 3), THREE, EVERY_DAY, (), "Asia/Riyadh", time(6))
    assert times == [(utc("2026-04-03 03:00"), utc("2026-04-03 11:00")), (utc("2026-04-03 11:00"), utc("2026-04-03 19:00")), (utc("2026-04-03 19:00"), utc("2026-04-04 03:00"))]
