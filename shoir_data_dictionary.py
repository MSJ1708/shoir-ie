"""The shared industrial data dictionary: what a column means, in which unit, and how sure the match is.

One list replaces the three that used to disagree. A match compares whole words, so "Department" is not a "part". Source
columns are never changed: ``to_canonical`` adds normalised columns next to them. Industry packs are data in this file.
They add words, required fields and measures; they cannot change the general dictionary or another pack.

Version rule: adding a field or a word raises the second number. Renaming or removing a field, or changing its unit,
raises the first number and needs an entry in RENAMED so that older saved mappings can still be read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from numbers import Number
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo, available_timezones

import numpy as np
import pandas as pd

DICTIONARY_VERSION = "1.2.0"
UNMAPPED = "unmapped"
PREFIX = "canonical."
EXACT, WORDS, CHOSEN = 1.0, 0.85, "chosen"
RENAMED: dict[str, str] = {}
TIME_ZONES = tuple(dict.fromkeys(("UTC", "Asia/Riyadh", "Asia/Dubai", *sorted(name for name in available_timezones() if "/" in name and not name.startswith("Etc/")))))


@dataclass(frozen=True)
class Field:
    entity: str
    meaning: str
    words: tuple[str, ...]
    unit: str = ""  # The unit of the normalised column. Empty: the values are kept as they are.


FIELDS: dict[str, Field] = {
    "customer_id": Field("Customer", "Who the goods or service are for", ("customer", "client", "sold to")),
    "supplier": Field("Supplier", "Who supplies the item", ("supplier", "vendor")),
    "facility": Field("Site", "Plant, warehouse or other place", ("facility", "plant", "site", "warehouse", "dc", "distribution center", "distribution centre")),
    "sku": Field("Product", "The product or item", ("sku", "item", "product", "part")),
    "material": Field("Material", "Raw material or component", ("material", "raw material", "component")),
    "batch": Field("Material", "Batch or lot", ("batch", "lot")),
    "machine": Field("Asset", "Machine, line or other equipment", ("machine", "asset", "equipment", "work center", "workcenter", "work centre", "work cell", "work station", "line", "station")),
    "process": Field("Process", "Process step or operation", ("process", "operation", "process step", "step", "route", "activity")),
    "order_id": Field("Order", "Order or job number", ("order", "work order", "sales order", "purchase order", "production order", "job")),
    "operator": Field("Workforce", "Person or crew who does the work", ("operator", "employee", "worker", "technician", "staff", "crew", "workforce")),
    "labor_time": Field("Workforce", "Hours worked", ("labor", "labour", "labor hours", "labour hours", "hours worked"), "h"),
    "demand_qty": Field("Order", "Quantity asked for", ("demand", "qty", "quantity", "order qty", "order quantity", "ordered quantity")),
    "stock_qty": Field("Product", "Quantity in stock", ("stock", "inventory", "on hand", "stock qty", "inventory qty")),
    "defect_qty": Field("Quality", "Number of defective units", ("defect", "scrap", "reject", "rework", "defect qty", "scrap qty")),
    "quality_result": Field("Quality", "A quality result", ("quality", "yield", "inspection", "cpk", "ppk")),
    "failure": Field("Maintenance", "Failure, or a maintenance job", ("failure", "maintenance", "fault")),
    "downtime": Field("Maintenance", "Time the equipment did not run", ("downtime", "down time", "stoppage time"), "min"),
    "mtbf": Field("Maintenance", "Mean time between failures", ("mtbf",), "h"),
    "mttr": Field("Maintenance", "Mean time to repair", ("mttr",), "h"),
    "cycle_time": Field("Process", "Time for one unit or one cycle", ("cycle time", "cycle"), "s"),
    "lead_time": Field("Order", "Time from order to receipt", ("lead time",), "day"),
    "energy": Field("Energy", "Energy used", ("energy", "electricity", "energy use", "kwh", "mwh"), "kWh"),
    "power": Field("Energy", "Power drawn", ("power",), "kW"),
    "unit_cost": Field("Cost", "Cost or price of one unit", ("unit cost", "cost per unit", "unit price", "price", "price per unit")),
    "cost": Field("Cost", "Cost or other money amount", ("cost", "expense", "capex", "opex", "revenue")),
    "currency": Field("Cost", "Currency of the amounts", ("currency", "ccy")),
    "due_date": Field("Order", "When it is needed", ("due", "due date", "required date", "required by", "need by", "delivery date")),
    "timestamp": Field("Time", "When it happened", ("timestamp", "time", "datetime", "date time", "date", "event time")),
    "risk": Field("Risk", "Risk or its rating", ("risk", "severity", "occurrence", "detection", "safety")),
    "scenario": Field("Scenario", "Scenario or option", ("scenario", "alternative", "option", "variant")),
    "decision": Field("Decision", "Decision or approval", ("decision", "approval", "recommendation")),
    "outcome": Field("Outcome", "Measured result", ("outcome", "actual", "savings")),
}


@dataclass(frozen=True)
class Measure:
    """A ratio of two summed fields, or the mean of one field when ``below`` is empty."""

    name: str
    above: str
    below: str = ""
    unit: str = "%"
    complement: bool = False  # 100 % minus the ratio.

    @property
    def formula(self) -> str:
        if not self.below:
            return f"mean of {self.above}"
        ratio = f"sum of {self.above} ÷ sum of {self.below}"
        return f"100 % − {ratio}" if self.complement else ratio


@dataclass(frozen=True)
class Pack:
    version: str
    scope: str
    not_included: str
    words: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    fields: Mapping[str, Field] = field(default_factory=dict)
    required: tuple[str, ...] = ()
    measures: tuple[Measure, ...] = ()
    state: str = "PROTOTYPE"  # Annex H6 lifecycle. Tested with made-up data; no expert or customer has checked a pack.


PACKS: dict[str, Pack] = {
    "Discrete manufacturing": Pack(
        "0.1.0", "Orders, stations, output, defects and downtime of separate units", "Machine control, certified quality records",
        words={"machine": ("cell", "press"), "defect_qty": ("ng qty", "rework qty")},
        fields={"good_qty": Field("Product", "Units made, good and defective", ("units made", "output qty", "produced qty"))},
        required=("order_id", "machine", "good_qty", "defect_qty"),
        measures=(Measure("Defect rate", "defect_qty", "good_qty"),)),
    "Process and batch manufacturing": Pack(
        "0.1.0", "Batches, material used and material made", "Batch release, recipe approval, regulated records",
        words={"machine": ("reactor", "vessel", "mixer"), "batch": ("campaign",)},
        fields={"input_mass": Field("Material", "Material put in", ("charge", "input mass", "feed mass"), "kg"),
                "output_mass": Field("Product", "Material made", ("discharge", "output mass", "product mass"), "kg")},
        required=("batch", "input_mass", "output_mass"),
        measures=(Measure("Mass yield", "output_mass", "input_mass"),)),
    "Warehouse and logistics": Pack(
        "0.1.0", "Receipts, stock, picks and shipments", "Carrier booking, customs, warehouse control systems",
        words={"machine": ("dock", "forklift"), "facility": ("hub", "depot")},
        fields={"shipped_qty": Field("Order", "Quantity shipped", ("shipped", "shipped qty", "dispatched qty"))},
        required=("order_id", "sku", "demand_qty", "shipped_qty"),
        measures=(Measure("Fill rate by quantity", "shipped_qty", "demand_qty"),)),
    "Utilities and energy": Pack(
        "0.1.0", "Assets, outages, maintenance and meter readings", "Grid control, protection settings, safety decisions",
        words={"machine": ("transformer", "feeder", "pump", "turbine"), "downtime": ("outage", "outage time", "outage duration")},
        fields={"period_time": Field("Time", "Length of the period looked at", ("period", "period length", "planned time"), "min")},
        required=("machine", "downtime", "period_time"),
        measures=(Measure("Availability", "downtime", "period_time", complement=True),)),
    "Healthcare operations": Pack(
        "0.1.0", "Queues, rooms and staff capacity. Not for clinical use", "Diagnosis, treatment, triage and patient records",
        words={"machine": ("room", "bed", "clinic")},
        fields={"wait_time": Field("Process", "Time a person waited", ("wait", "wait time", "waiting time"), "min")},
        required=("machine", "timestamp", "wait_time"),
        measures=(Measure("Mean wait", "wait_time", unit="min"),)),
}

# Written unit -> (name the conversion engine knows, dimension). Case matters only for mW, which is not MW.
_UNITS = {
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), ("s", "time")),
    **dict.fromkeys(("min", "mins", "minute", "minutes"), ("min", "time")),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), ("h", "time")),
    **dict.fromkeys(("d", "day", "days"), ("day", "time")),
    "kwh": ("kWh", "energy"), "mwh": ("MWh", "energy"),
    "w": ("W", "power"), "kw": ("kW", "power"), "mw": ("MW", "power"),
    "g": ("g", "mass"), "kg": ("kg", "mass"), "lb": ("lb", "mass"), "lbs": ("lb", "mass"), "t": ("t", "mass"), "tonnes": ("t", "mass"),
}


@dataclass(frozen=True)
class Match:
    field: str
    confidence: float
    unit: str = ""
    note: str = ""


def _spaced(text: str) -> str:
    """Spaces between the words of MachineName and MachineID. kWh and SKUs stay whole."""
    return re.sub(r"(?<=[a-z]{2})(?=[A-Z])", " ", text)


_ENDINGS = ("id", "ids", "no", "num", "nr", "ref", "tag", "code", "name", "number", "key", "qty", "rate", "date", "cost", "price", "pct", "min", "kwh")


@lru_cache(maxsize=1)
def _written_together() -> dict[str, list[str]]:
    """Dictionary words as people write them in one piece: workorder, and with an ending or "total": orderno, totalcost."""
    words = [word.split() for item in FIELDS.values() for word in item.words]
    joined = {"".join(word): word for word in words}
    longer = {whole + end: [*word, end] for whole, word in joined.items() if len(whole) > 2 for end in _ENDINGS}
    longer |= {start + whole: [start, *word] for whole, word in joined.items() if len(whole) > 2 for start in ("total", "start", "end")}
    longer |= {start + "date": [start, "date"] for start in ("start", "end")}
    return {whole: word for whole, word in {**longer, **joined}.items() if len(word) > 1 and whole not in {part for one in words for part in one}}


def _tokens(name: Any) -> list[str]:
    known = _written_together()
    found = (_singular(token) for token in re.findall(r"[^\W_]+", _spaced(str(name)).lower()))
    return [part for token in found for part in known.get(token, [token])]


def _singular(token: str) -> str:
    plural = len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is"))
    return token[:-1] if plural or token == "skus" else token


def fields_of(pack: str = "") -> dict[str, Field]:
    """The dictionary with the words of a pack added. The general dictionary itself is not changed."""
    chosen = PACKS[pack] if pack else Pack("", "", "")
    merged = {**FIELDS, **chosen.fields}
    return {name: Field(item.entity, item.meaning, item.words + tuple(chosen.words.get(name, ())), item.unit) for name, item in merged.items()}


# In "Downtime per day", "Downtime/day" or "Downtime last day" the day is the period, not the unit of the values. So a loose
# last word is a unit only directly after the name of the field, or after one of these words.
_BEFORE_UNIT = {"in", "total", "time", "duration", "average", "avg", "mean", "consumption", "consumed", "used", "usage", "planned", "unplanned"}


def _unit_key(text: str) -> str:
    """The name under which a written unit is known, or the text itself. mW and mWh are thousandths, not MW and MWh."""
    return text if re.match(r"m[Ww]", text) and "W" in text else text.lower()


def _as_number(value: Any) -> Any:
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, np.bool_, complex, np.complexfloating, np.timedelta64)) or not isinstance(value, Number):
        return None
    try:
        return float(value)
    except (OverflowError, ValueError):
        return None


def numbers_in(values: pd.Series) -> pd.Series:
    """The values as finite numbers. Dates, durations and true/false are not numbers and become blank."""
    if values.dtype.kind in "mMb" or isinstance(values.dtype, (pd.DatetimeTZDtype, pd.PeriodDtype)):
        return pd.Series(float("nan"), index=values.index)
    if values.dtype.kind == "c":
        return pd.Series(float("nan"), index=values.index)
    if values.dtype.kind == "O":
        values = values.map(_as_number)
    found = pd.to_numeric(values, errors="coerce").astype("float64")
    return found.where(np.isfinite(found))


def _written_unit(name: Any) -> tuple[str, str]:
    """The column name without its bracket, and the text in the bracket."""
    text = str(name)
    start = max(text.rfind("("), text.rfind("["))
    inside = text[start + 1:].rstrip()
    if start >= 0 and inside[-1:] in {")", "]"} and not {")", "]"} & set(inside[:-1]) and inside[:-1].strip():
        return text[:start], inside[:-1].strip()
    return text, ""


def match_column(name: Any, pack: str = "") -> Match:
    """The field a column name points to. The last matching words decide: an "Item Cost" is a cost, not an item."""
    text, bracket = _written_unit(name)
    tokens, fields = _tokens(text), fields_of(pack)
    unit, words = _unit_key(bracket), re.findall(r"[^\W_]+", _spaced(text))
    last = _unit_key(words[-1]) if words else ""
    alone = not bracket and "/" not in text and last in _UNITS and (len(words) < 2 or _unit_key(words[-2]) not in _UNITS)
    if alone and len(tokens) > 1:
        before = _best(tokens[:-1], fields)
        if not before:
            alone = words[-2].lower() not in {"per", "by", "each", "every", "of", "over"}  # "Machine kWh", but not "Emissions per kWh".
        elif last in {"day", "hour", "minute"} and tokens[-2] != "in" and (last == "day" or tokens[-2] not in {_tokens(word)[-1] for word in fields[before[0]].words}):
            before, alone = None, False  # "Downtime average day" can be the downtime of an average day.
        elif tokens[-2] not in _BEFORE_UNIT | {_tokens(word)[-1] for word in fields[before[0]].words}:
            before, alone = None, False
        # "Stock min" is a minimum, not minutes, so a loose last word is a unit only when it suits the field.
        if before and fields[before[0]].unit and _UNITS[last][1] == _UNITS[fields[before[0]].unit.lower()][1]:
            tokens, unit = tokens[:-1], last
    best = _best(tokens, fields)
    if best and alone and not unit and fields[best[0]].unit and _UNITS[last][1] == _UNITS[fields[best[0]].unit.lower()][1]:
        unit = last  # A column named only "kWh".
    if not best:
        return Match(UNMAPPED, 0.0, bracket)
    wanted = fields[best[0]].unit
    if not wanted:
        return Match(best[0], best[1], bracket)
    if not unit:
        return Match(best[0], best[1], bracket, "Unit not known. The values are not converted." if bracket else "No unit in the column name. The values are not converted.")
    if unit not in _UNITS:
        return Match(best[0], best[1], bracket or unit, f"The unit '{bracket or unit}' is not known. The values are not converted.")
    if _UNITS[unit][1] != _UNITS[wanted.lower()][1]:
        return Match(best[0], best[1], bracket or unit, f"'{bracket or unit}' is not a unit of {_UNITS[wanted.lower()][1]}. The values are not converted.")
    return Match(best[0], best[1], _UNITS[unit][0])


def _head(tokens: list[str]) -> list[str]:
    for stop in ("of", "by"):  # "Date of order" is a date.
        if stop in tokens[1:]:
            tokens = tokens[:tokens.index(stop, 1)]
    return tokens


def _best(tokens: list[str], fields: Mapping[str, Field]) -> tuple[str, float] | None:
    if " ".join(tokens) not in {" ".join(_tokens(word)) for item in fields.values() for word in item.words}:
        tokens = _head(tokens)
    found = []
    for name, item in fields.items():
        for word in item.words:
            words = _tokens(word)
            for start in range(len(tokens) - len(words) + 1):
                if tokens[start:start + len(words)] == words:
                    exact = len(words) == len(tokens)
                    found.append((exact, start + len(words), len(words), name))
    if not found:
        return None
    exact, _, _, name = max(found, key=lambda row: row[:3])
    return name, EXACT if exact else WORDS


def map_columns(columns: Sequence[Any], pack: str = "", chosen: Mapping[str, str] | None = None) -> pd.DataFrame:
    """One row for each column: field, confidence, unit and a note. ``chosen`` holds the fields a person picked."""
    rows, fields, chosen = [], fields_of(pack), dict(chosen or {})
    unknown = sorted({RENAMED.get(value, value) for value in chosen.values()} - set(fields) - {UNMAPPED})
    if unknown:
        raise ValueError(f"These fields are not in the dictionary: {', '.join(unknown)}")
    for column in columns:
        match = match_column(column, pack)
        name, how, unit, note = match.field, match.confidence, match.unit, match.note
        if str(column) in chosen and RENAMED.get(chosen[str(column)], chosen[str(column)]) != name:
            name, how = RENAMED.get(chosen[str(column)], chosen[str(column)]), EXACT
            wanted = fields[name].unit if name != UNMAPPED else ""
            known = _UNITS.get(_unit_key(unit))
            note = "Chosen by you." + (" The values are not converted: the unit is missing or does not fit." if wanted and (not known or known[1] != _UNITS[wanted.lower()][1]) else "")
        rows.append({"Original Column": column, "Canonical Field": name, "Confidence": round(how, 2),
                     "Entity": fields[name].entity if name != UNMAPPED else "", "Source Unit": unit, "Note": note})
    table = pd.DataFrame(rows, columns=["Original Column", "Canonical Field", "Confidence", "Entity", "Source Unit", "Note"])
    for name, same in table[table["Canonical Field"] != UNMAPPED].groupby("Canonical Field"):
        if len(same) > 1:
            table.loc[same.index, "Note"] = (table.loc[same.index, "Note"] + f" {len(same)} columns point to {name}. Choose one.").str.strip()
    return table


_ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d{1,9})?)?\s?(Z|[+-]\d{2}:?\d{2})?")


def times_in_utc(values: pd.Series, zone: str) -> tuple[pd.Series, int]:
    """The times as text in UTC, and how many could not be used. A time without its own offset is read as local time of ``zone``.

    Only 2026-04-03 14:30 and its longer forms are read: in 03/04/2026 the day and the month cannot be told apart. A date
    without a time has no place in another zone. When the clocks change, an hour that comes twice or never is left out.
    """
    local = ZoneInfo(zone)
    stored = [pd.Timestamp(value) for value in values.dropna() if isinstance(value, (datetime, np.datetime64))]
    only_dates = bool(stored) and all(time == time.normalize() for time in stored)  # A column of dates that a file stores as midnight.

    def convert(value: Any) -> Any:
        if isinstance(value, str):
            found = _ISO_TIME.fullmatch(value.strip()[:60])
            if not found:
                return None
            value = value.strip().replace(",", ".")
        elif only_dates or not isinstance(value, (datetime, np.datetime64)):
            return None
        try:
            time = pd.Timestamp(value)
            if time.tzinfo is None:
                time = time.tz_localize(local, ambiguous="raise", nonexistent="raise")
            return None if pd.isna(time) else time.tz_convert("UTC").isoformat().replace("+00:00", "Z")
        except (ValueError, OverflowError):  # Also a time that the clock change makes unclear.
            return None

    result = values.astype(object).map(convert).astype(object)
    result = result.where(result.notna(), None)
    return result, int((result.isna() & values.notna()).sum())


def to_canonical(frame: pd.DataFrame, pack: str = "", chosen: Mapping[str, str] | None = None, time_zone: str = "") -> tuple[pd.DataFrame, pd.DataFrame]:
    """The table with normalised columns added, and the mapping with what was done to each.

    The source columns, their order and their values stay as they are. A field that several columns point to is left out
    until a person chooses, except when exactly one of them is an exact match. Times are copied as they are, or turned into
    UTC when a person says which ``time_zone`` the table uses.
    """
    from shoir_industrial_workbook import convert_units

    fields, mapping, result = fields_of(pack), map_columns(list(frame.columns), pack, chosen), frame.copy(deep=True)
    mapping["Normalised Column"], mapping["Rule"] = "", ""
    for name, same in mapping[mapping["Canonical Field"] != UNMAPPED].groupby("Canonical Field", sort=False):
        exact = same[same["Confidence"] == EXACT]
        if len(same) > 1 and len(exact) != 1:
            mapping.loc[same.index, "Rule"] = "Left out: several columns point to this field"
            continue
        row = (exact if len(same) > 1 else same).iloc[0]
        mapping.loc[same.index.difference([row.name]), "Rule"] = f"Left out: {row['Original Column']} is the exact match"
        source, target, wanted = frame.iloc[:, row.name], PREFIX + str(name), fields[str(name)].unit
        if target in frame.columns:
            mapping.loc[row.name, "Rule"] = f"Left out: the table already has a column {target}"
            continue
        rule = "Copied"
        if wanted:
            if "not converted" in str(row["Note"]):
                mapping.loc[row.name, "Rule"] = "Left out: the unit is not known"
                continue
            numbers = numbers_in(source)
            known = str(_UNITS[str(row["Source Unit"]).lower()][0])
            values = numbers * convert_units(1.0, known, wanted)
            unread = int((numbers.isna() & source.notna()).sum())
            rule = f"{known} to {wanted}" + (f"; {unread} values could not be read as numbers and are blank" if unread else "")
        elif name == "timestamp" and time_zone:
            values, unread = times_in_utc(source, time_zone)
            rule = f"{time_zone} to UTC" + (f"; {unread} values are blank: no time of day, an unclear way of writing, or an hour of the clock change" if unread else "")
        else:
            values = source.copy()
            rule += "; no time zone chosen" if name == "timestamp" else ""
        result[target] = values
        mapping.loc[row.name, ["Normalised Column", "Rule"]] = [target, rule]
    mapping["Dictionary"] = DICTIONARY_VERSION + (f" + {pack} {PACKS[pack].version}" if pack else "")
    return result, mapping


def pack_report(canonical: pd.DataFrame, pack: str) -> tuple[list[str], pd.DataFrame]:
    """The required fields that are missing, and the measures of a pack. A measure without its data has no value."""
    chosen = PACKS[pack]
    missing = [name for name in chosen.required if PREFIX + name not in canonical.columns]
    rows = []
    for measure in chosen.measures:
        columns = [PREFIX + name for name in (measure.above, measure.below) if name]
        value, reason, used = None, "", 0
        if any(column not in canonical.columns for column in columns):
            reason = "Missing: " + ", ".join(column.removeprefix(PREFIX) for column in columns if column not in canonical.columns)
        else:
            numbers = canonical[columns].apply(numbers_in).dropna()
            used = len(numbers)
            if numbers.empty:
                reason = "No row has all the numbers"
            elif (numbers < 0).any().any():
                reason = "Negative values"
            elif not measure.below:
                value = float(numbers.iloc[:, 0].mean())
            elif numbers.iloc[:, 1].sum() == 0:
                reason = f"The sum of {measure.below} is zero"
            else:
                ratio = 100.0 * float(numbers.iloc[:, 0].sum()) / float(numbers.iloc[:, 1].sum())
                value = 100.0 - ratio if measure.complement else ratio
                if measure.complement and (numbers.iloc[:, 0] > numbers.iloc[:, 1]).any():
                    value, reason = None, f"{measure.above} is larger than {measure.below} in at least one row"
        rows.append({"Measure": measure.name, "Value": value, "Unit": measure.unit, "Formula": measure.formula,
                     "Rows used": used, "Rows left out": len(canonical) - used, "Reason": reason})
    return missing, pd.DataFrame(rows)


def dictionary_frame(pack: str = "") -> pd.DataFrame:
    """The dictionary as a table that people can read."""
    return pd.DataFrame([{"Field": name, "Entity": item.entity, "Meaning": item.meaning, "Unit": item.unit or "as given", "Words": ", ".join(item.words)}
                         for name, item in fields_of(pack).items()])


def entity_of(name: Any, more: Mapping[str, Sequence[str]] | None = None) -> tuple[str, float]:
    """What a column is about, such as Asset or Order, and how sure that is. Empty when nothing fits.

    The dictionary decides. ``more`` holds further words by entity for a screen that needs them. Whole words are compared.
    """
    match = match_column(name)
    if match.field != UNMAPPED:
        return FIELDS[match.field].entity, match.confidence
    found = _best(_tokens(_written_unit(name)[0]), {entity: Field(entity, "", tuple(words)) for entity, words in (more or {}).items()})
    return found or ("", 0.0)


# Fields that name one thing each, so that a value in one table can point to a row of another, and what the screen calls them.
IDENTIFIERS = {"customer_id": "Customer", "supplier": "Supplier", "facility": "Site", "sku": "Product", "material": "Material",
               "machine": "Machine", "order_id": "Order", "operator": "Person"}
LINK_COLUMNS = ["About", "Column", "Compared with", "Rows", "Blank", "Rows not found there", "Values not found there", "Perhaps only written differently", "Examples", "Note"]
_OTHER_UNITS = {"%", "pcs", "m", "mm", "cm", "km", "m2", "m3", "l", "g", "kg", "t", "lb"}
_CODE_WORDS = {"id", "ids", "code", "no", "nos", "num", "number", "nr", "key"}
_SECOND_CODES = {"ref", "reference", "tag", "serial", "barcode", "badge", "label"}  # Beside an ID these are a second number of the thing.
_CODE_WORDS |= _SECOND_CODES
NOTHING_SHARED = "No value is on both sheets. The columns probably hold different things, such as a name and a number."


def _loosely(value: str) -> str:
    """The text without what often changes on the way through a spreadsheet: case, spaces, leading zeros, ".0" and midnight."""
    plain = " ".join(value.split()).casefold()
    plain = plain.removesuffix(" 00:00:00")
    whole, _, rest = plain.partition(".")
    return whole.lstrip("0") or "0" if whole.isdigit() and not rest.strip("0") else plain


def names_a_thing(name: Any, more: Sequence[str] = (), pack: str = "") -> bool:
    """Whether the values are names or numbers of things: "Machine", "Order No", but not "Machine Speed" or "Order Line".

    The last word decides. ``more`` holds further words for things that the dictionary does not have.
    """
    text, bracket = _written_unit(name)
    tokens = _head(_tokens(text))
    while len(tokens) > 1 and tokens[-1].isdigit():  # "Machine 2"
        tokens = tokens[:-1]
    if not tokens or _unit_key(bracket) in {*_UNITS, *_OTHER_UNITS}:
        return False
    if "line" in tokens[-1:] + (tokens[-2:-1] if tokens[-1] in _CODE_WORDS else []) and {"order", "item", "invoice", "product"} & set(tokens):
        return False  # A position on an order, or a family of products.
    field_name = match_column(name, pack).field
    if field_name != UNMAPPED and field_name not in {*IDENTIFIERS, "process", "batch"}:
        return False
    words = fields_of(pack)[field_name].words if field_name != UNMAPPED else tuple(more)
    last = {_tokens(word)[-1] for word in words}
    return tokens[-1] in last or (tokens[-1] in {*_CODE_WORDS, "name"} and bool(last & set(tokens)))


def _naming_columns(columns: Sequence[Any], pack: str) -> tuple[dict[str, int], list[str], dict[str, list[str]]]:
    """For each field that names a thing the place of its column; what is unclear; and columns that only seem to fit. A number is taken before a name, "SKU" before "SKU Name"."""
    found: dict[str, list[int]] = {}
    other: dict[str, list[str]] = {}
    for place, column in enumerate(columns):
        name = match_column(column, pack).field
        if name in IDENTIFIERS and names_a_thing(column, pack=pack):
            found.setdefault(name, []).append(place)
        elif name in IDENTIFIERS:
            other.setdefault(name, []).append(str(column)[:40])
    chosen, unclear = {}, []
    for name, places in found.items():
        codes = [place for place in places if _tokens(columns[place])[-1] in _CODE_WORDS and not _SECOND_CODES & set(_tokens(columns[place]))]
        exact = [place for place in places if match_column(columns[place], pack).confidence == EXACT]
        best = next((one for one in (places, codes, exact) if len(one) == 1), None)
        if best:
            chosen[name] = best[0]
        else:
            unclear.append(f"{len(places)} columns could name the {IDENTIFIERS[name].lower()}: {', '.join(str(columns[place])[:40] for place in places[:5])}")
    return chosen, unclear, {name: names for name, names in other.items() if name not in found}


def links_between(tables: Mapping[str, pd.DataFrame], pack: str = "") -> tuple[pd.DataFrame, list[str]]:
    """Compare the tables that name the same things, for example orders and the list of machines.

    Each pair is compared both ways, because the tables do not say which one is the complete list. The columns come from
    their names, so this finds rows to look at; it does not prove that a value is wrong. Nothing in the tables is changed.
    Returns the comparisons and the reasons why a column was left out.
    """
    from shoir_table_checks import _plain_value

    columns: dict[str, list[tuple[str, list[str | None]]]] = {}
    left_out: list[str] = []
    unused: list[tuple[str, str]] = []
    for sheet, frame in tables.items():
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        chosen, unclear, other = _naming_columns(list(frame.columns), pack)
        unused += [(name, f"{str(sheet)[:40]}: no column seems to name the {IDENTIFIERS[name].lower()}; not used: {', '.join(names[:5])}") for name, names in other.items()]
        left_out += [f"{str(sheet)[:40]}: {reason}" for reason in unclear]
        for name, place in chosen.items():
            plain = [_plain_value(value) for value in frame.iloc[:, place]]
            columns.setdefault(name, []).append((f"{str(sheet)[:60]} · {str(frame.columns[place])[:60]}", [None if value is None else str(value) for value in plain]))

    left_out += [reason for name, reason in unused if name in columns]  # Only where another sheet has something to compare with.
    rows = []
    for name, places in columns.items():
        known = [{value for value in values if value is not None} for _, values in places]
        loose = [{_loosely(value) for value in one} for one in known]
        for place, (label, values) in enumerate(places):
            for other, (other_label, _) in enumerate(places):
                if other == place:
                    continue
                missing = [value for value in values if value is not None and value not in known[other]]
                different = list(dict.fromkeys(missing))
                rows.append({"About": IDENTIFIERS[name], "Column": label, "Compared with": other_label, "Rows": len(values), "Blank": values.count(None),
                             "Rows not found there": len(missing), "Values not found there": len(different),
                             "Perhaps only written differently": sum(_loosely(value) in loose[other] for value in different),
                             "Examples": ", ".join(value[:40] for value in different[:5]),
                             "Note": NOTHING_SHARED if known[place] and known[other] and not loose[place] & loose[other] else ""})
    return pd.DataFrame(rows, columns=LINK_COLUMNS), left_out
