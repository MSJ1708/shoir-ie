"""Production days in the plant's own time, and planned time from its shifts.

A production day begins at a clock time the plant chooses and ends when the next one begins. Lengths are real time: on the
day the clocks change, a night shift is an hour shorter or longer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Collection, Sequence
from zoneinfo import ZoneInfo

import pandas as pd

MIDNIGHT = time(0)
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
LONGEST = 3_660  # Days in one period, about ten years.


@dataclass(frozen=True)
class Shift:
    start: time
    end: time
    pause: float = 0.0  # Minutes without production.


def _moment(day: date, clock: time, zone: str) -> pd.Timestamp:
    """A clock time as a moment in UTC. A time that comes twice means the first one; one that never comes means the moment of the change."""
    local = datetime.combine(day, clock, ZoneInfo(zone))  # fold=0: the first of two.
    moment = local.astimezone(timezone.utc)
    if moment.astimezone(local.tzinfo).replace(tzinfo=None) != local.replace(tzinfo=None):
        before, after = local.replace(fold=1).astimezone(timezone.utc), moment  # The clocks change between these two.
        offset = before.astimezone(local.tzinfo).utcoffset()
        while after - before > timedelta(seconds=1):
            middle = before + timedelta(seconds=int((after - before).total_seconds()) // 2)
            before, after = (middle, after) if middle.astimezone(local.tzinfo).utcoffset() == offset else (before, middle)
        moment = after
    return pd.Timestamp(moment)


def period(first: date, last: date, zone: str = "UTC", begins: time = MIDNIGHT) -> tuple[pd.Timestamp, pd.Timestamp]:
    """From the start of the production day ``first`` to the end of ``last``, in UTC."""
    if first > last:
        raise ValueError("The period must end after it starts.")
    return _moment(first, begins, zone), _moment(last + timedelta(days=1), begins, zone)


def production_day(moment: pd.Timestamp, zone: str = "UTC", begins: time = MIDNIGHT) -> date:
    """The production day a moment belongs to."""
    day = moment.tz_convert(ZoneInfo(zone)).date()
    return day if moment >= _moment(day, begins, zone) else day - timedelta(days=1)


def read_shifts(text: str) -> list[Shift]:
    """Shifts written as ``06:00-14:00/30, 22:00-06:00/45``: start, end and the minutes of breaks."""
    shifts = []
    for part in filter(None, (piece.strip() for piece in re.split(r"[,;\n]", text))):
        found = re.fullmatch(r"(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})(?:\s*/\s*(\d{1,3}))?", part)
        try:
            if not found:
                raise ValueError
            a, b, c, d = (int(value) for value in found.groups()[:4])
            shifts.append(Shift(time(a, b), time(0) if (c, d) == (24, 0) else time(c, d), float(found[5] or 0)))
        except ValueError:
            raise ValueError(f"'{part}' is not a shift. Write it as 06:00-14:00/30: start, end, minutes of breaks.") from None
    if not shifts:
        raise ValueError("Enter at least one shift, for example 06:00-14:00/30.")
    return shifts


def shift_times(first: date, last: date, shifts: Sequence[Shift], weekdays: Collection[int], days_off: Collection[date] = (), zone: str = "UTC", begins: time = MIDNIGHT) -> tuple[list[tuple[pd.Timestamp, pd.Timestamp]], float]:
    """Start and end of every shift, in UTC, and their minutes without breaks.

    A shift counts for the production day in which it begins; Monday is 0.
    """
    if first > last or (last - first).days >= LONGEST:
        raise ValueError("The period must end after it starts and be shorter than ten years.")
    if not shifts or not weekdays:
        raise ValueError("Choose the working days and enter at least one shift.")
    for shift in shifts:
        if shift.pause >= ((shift.end.hour - shift.start.hour) * 60 + shift.end.minute - shift.start.minute - 1) % 1440 + 1:
            raise ValueError(f"The breaks of the shift from {shift.start:%H:%M} are as long as the shift.")
    total, day, every = 0.0, first, []
    while day <= last:
        if day.weekday() in weekdays and day not in days_off:
            finish = _moment(day + timedelta(days=1), begins, zone)
            spans = []
            for shift in shifts:
                own = day if shift.start >= begins else day + timedelta(days=1)
                start, end = _moment(own, shift.start, zone), _moment(own if shift.end > shift.start else own + timedelta(days=1), shift.end, zone)
                if end > finish:
                    raise ValueError(f"The shift from {shift.start:%H:%M} to {shift.end:%H:%M} runs into the next production day. Let the production day begin when a shift begins.")
                spans.append((start, end))
                total += max(0.0, (end - start).total_seconds() / 60 - shift.pause)  # A shift inside the hour that is skipped does not take place.
            spans.sort()
            if any(later[0] < earlier[1] for earlier, later in zip(spans, spans[1:])):
                raise ValueError("Two shifts overlap, so their time would be counted twice.")
            every += spans
        day += timedelta(days=1)
    return every, total
