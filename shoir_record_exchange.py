"""Records from other systems: published contracts, controlled runs, quarantine and reconciliation.

The rows come from the active dataset, so a file and a connector read take the same path. A run is looked at first and
stored afterwards, whole or not at all. A row that breaks its contract is kept aside with its original values, never
changed silently. Records of two systems never overwrite each other: the system is part of the key. Nothing is written
back to any other system.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from numbers import Number
from typing import Any, Mapping

import numpy as np
import pandas as pd

from shoir_data_dictionary import _UNITS, _unit_key, match_column, times_in_utc
from shoir_lineage import table_fingerprint
from shoir_numbers import short
from shoir_records import connect_records

DB = "enterprise_full_workspace.db"
MAX_ROWS = 20_000
TEXT, DECIMAL, DAY, TIME, CODE = "text", "decimal", "date", "time", "code"
DATE_ORDERS = {"Year first (2026-04-03 or 20260403)": "", "Day first (03.04.2026 is 3 April)": "dmy", "Month first (03/04/2026 is 4 March)": "mdy"}
ENVIRONMENTS = ("Test", "Production")
CHANGED_AT = "changed_at"


@dataclass(frozen=True)
class Item:
    name: str
    kind: str
    meaning: str
    required: bool = False
    unit: str = ""
    lowest: float | None = 0.0  # Only for decimals.
    codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Contract:
    version: str
    title: str
    keys: tuple[str, ...]
    items: tuple[Item, ...]
    order: tuple[tuple[str, str, str], ...] = ()  # (smaller, larger, message)
    uses: str = ""

    def item(self, name: str) -> Item:
        return next(item for item in self.items if item.name == name)


_CHANGED = Item(CHANGED_AT, TIME, "When the record was last changed in its own system. With it, an older extract never overwrites newer data")
_SKU = Item("sku", TEXT, "The product or item", True)
_UOM = Item("unit_of_measure", TEXT, "Unit of the quantities, as the system writes it", True)
_CURRENCY = Item("currency", TEXT, "Three letters, such as SAR")

CONTRACTS: dict[str, Contract] = {
    "purchase_order_line": Contract("1.0", "Purchase order lines", ("order_id", "line"), (
        Item("order_id", TEXT, "Order number", True), Item("line", TEXT, "Line of the order", True), _SKU, Item("supplier", TEXT, "Who supplies the item", True),
        Item("ordered_qty", DECIMAL, "Quantity ordered", True), Item("received_qty", DECIMAL, "Quantity received"), Item("accepted_qty", DECIMAL, "Quantity that passed inspection and can be used"), _UOM,
        Item("order_date", DAY, "When it was ordered"), Item("promised_date", DAY, "When the supplier promised it"), Item("received_date", DAY, "When it arrived"),
        Item("unit_price", DECIMAL, "Price of one unit"), _CURRENCY, _CHANGED),
        (("accepted_qty", "received_qty", "More was accepted than received"), ("order_date", "received_date", "It arrived before it was ordered")), "Supplier performance, lead time, usable stock"),
    "stock_balance": Contract("1.0", "Stock balances", ("facility", "location", "sku", "batch"), (
        Item("facility", TEXT, "Plant or warehouse", True), Item("location", TEXT, "Place inside the facility"), _SKU, Item("batch", TEXT, "Batch or lot"),
        Item("on_hand_qty", DECIMAL, "Quantity in the books. Systems can hold a negative one", True, lowest=None), Item("usable_qty", DECIMAL, "Quantity free to use"), _UOM,
        Item("counted_at", TIME, "When the balance was taken"), _CHANGED), (), "Replenishment, safety stock, slotting"),
    "production_confirmation": Contract("1.0", "Production confirmations", ("confirmation_id",), (
        Item("confirmation_id", TEXT, "Number of the confirmation", True), Item("order_id", TEXT, "Production order", True), Item("operation", TEXT, "Operation of the routing"),
        Item("machine", TEXT, "Machine or work centre"), _SKU, Item("good_qty", DECIMAL, "Good units", True), Item("scrap_qty", DECIMAL, "Scrapped units"), _UOM,
        Item("started_at", TIME, "Start"), Item("ended_at", TIME, "End"), _CHANGED), (("started_at", "ended_at", "It ends before it starts"),), "OEE, throughput, yield"),
    "downtime_event": Contract("1.0", "Downtime events", ("event_id",), (
        Item("event_id", TEXT, "Number of the event", True), Item("machine", TEXT, "Machine or line", True), Item("started_at", TIME, "Start"), Item("ended_at", TIME, "End"),
        Item("downtime", DECIMAL, "Time the equipment did not run", True, "min"), Item("reason", TEXT, "Reason, as recorded"), Item("planned", CODE, "Was the stop planned", codes=("yes", "no")), _CHANGED),
        (("started_at", "ended_at", "It ends before it starts"),), "OEE, loss tree, reliability"),
    "inspection_result": Contract("1.0", "Inspection results", ("inspection_id", "characteristic"), (
        Item("inspection_id", TEXT, "Number of the inspection", True), Item("characteristic", TEXT, "What was measured or checked", True), _SKU, Item("batch", TEXT, "Batch or lot"), Item("machine", TEXT, "Machine or line"),
        Item("measured_value", DECIMAL, "Measured value", lowest=None), Item("value_unit", TEXT, "Unit of the measured value"), Item("result", CODE, "Result of the check", codes=("pass", "fail")),
        Item("sample_qty", DECIMAL, "Units checked"), Item("defect_qty", DECIMAL, "Defective units"), Item("inspected_at", TIME, "When it was checked"), _CHANGED),
        (("defect_qty", "sample_qty", "More defective units than checked units"),), "Control charts, capability, Pareto"),
    "maintenance_order": Contract("1.0", "Maintenance orders", ("job_id",), (
        Item("job_id", TEXT, "Number of the job", True), Item("machine", TEXT, "Machine or asset", True), Item("kind", CODE, "Kind of maintenance", True, codes=("corrective", "preventive", "condition")),
        Item("failure_code", TEXT, "Failure code, as recorded"), Item("started_at", TIME, "Start"), Item("ended_at", TIME, "End"), Item("repair_time", DECIMAL, "Time to repair", unit="h"), _CHANGED),
        (("started_at", "ended_at", "It ends before it starts"),), "MTBF, MTTR, failure analysis"),
    "item": Contract("1.0", "Items", ("sku",), (
        _SKU, Item("description", TEXT, "Name of the item"), _UOM, Item("lead_time", DECIMAL, "Time from order to receipt", unit="day"), Item("minimum_order_qty", DECIMAL, "Smallest quantity to order"),
        Item("pack_qty", DECIMAL, "Units in one pack"), Item("unit_cost", DECIMAL, "Cost of one unit"), _CURRENCY, _CHANGED), (), "Order quantity, reorder point"),
    "routing_step": Contract("1.0", "Routing steps", ("sku", "step"), (
        _SKU, Item("step", TEXT, "Number of the step. A higher number comes later", True), Item("work_centre", TEXT, "Machine group or work centre that does it", True), _UOM,
        Item("run_time", DECIMAL, "Time for one unit", True, "min"), Item("setup_time", DECIMAL, "Time to set up one lot", unit="min"), Item("lot_qty", DECIMAL, "Units made with one set-up"),
        Item("yield_pct", DECIMAL, "Good units out of this step, in percent (0 to 100)"), _CHANGED), (), "Capacity, bottleneck"),
    "demand": Contract("1.0", "Demand", ("demand_id",), (
        Item("demand_id", TEXT, "Number of the order or forecast line", True), _SKU, Item("demand_qty", DECIMAL, "Good units needed", True), _UOM, Item("due_date", DAY, "When they are needed", True), _CHANGED), (), "Capacity, bottleneck"),
    "equipment": Contract("1.0", "Equipment", ("facility", "machine"), (
        Item("facility", TEXT, "Plant or site", True), Item("area", TEXT, "Area or department inside the site"), Item("line", TEXT, "Line or cell inside the area"),
        Item("machine", TEXT, "Machine, with the name that the other records use", True), Item("description", TEXT, "Name of the machine"), _CHANGED), (), "Lost time by site, area and line"),
}

_DDL = (
    "CREATE TABLE IF NOT EXISTS exchange_sources(workspace TEXT, source TEXT, product TEXT, environment TEXT, steward TEXT, every_hours REAL, paused INTEGER DEFAULT 0, leads_json TEXT DEFAULT '[]', created_by TEXT, created_at TEXT, PRIMARY KEY(workspace, source))",
    "CREATE TABLE IF NOT EXISTS exchange_runs(run_id TEXT PRIMARY KEY, workspace TEXT, contract TEXT, contract_version TEXT, source TEXT, correlation_id TEXT, parent_run_id TEXT, status TEXT, actor TEXT, started_at TEXT, ended_at TEXT, table_sha256 TEXT, settings_json TEXT, counts_json TEXT, totals_json TEXT, newest_change TEXT, message TEXT)",
    "CREATE TABLE IF NOT EXISTS exchange_records(workspace TEXT, contract TEXT, source TEXT, record_key TEXT, values_json TEXT, original_json TEXT, source_changed_at TEXT, first_run_id TEXT, last_run_id TEXT, missing_since_run TEXT DEFAULT '', PRIMARY KEY(workspace, contract, source, record_key))",
    "CREATE TABLE IF NOT EXISTS exchange_changes(run_id TEXT, workspace TEXT, contract TEXT, source TEXT, record_key TEXT, before_json TEXT, after_json TEXT, PRIMARY KEY(run_id, record_key))",
    "CREATE TABLE IF NOT EXISTS exchange_rejects(run_id TEXT, row_no INTEGER, workspace TEXT, original_json TEXT, reason TEXT, state TEXT, closed_by TEXT DEFAULT '', closed_note TEXT DEFAULT '', PRIMARY KEY(run_id, row_no))",
)


class ExchangeError(ValueError):
    """A run that cannot go on, with a reason for the user."""


def ensure_exchange_schema(db_path: str = DB) -> None:
    with connect_records(db_path) as conn:
        for statement in _DDL:
            conn.execute(statement)
        conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# --- contracts as documents ----------------------------------------------------

def field_matrix() -> pd.DataFrame:
    """Every field of every contract, for the person who prepares an extract."""
    return pd.DataFrame([
        {"Contract": name, "Version": contract.version, "Field": item.name, "Part of the key": "Yes" if item.name in contract.keys else "", "Needed": "Yes" if item.required else "",
         "Kind": item.kind, "Unit": item.unit, "Smallest": item.lowest if item.kind == DECIMAL else None, "Allowed": ", ".join(item.codes), "Meaning": item.meaning}
        for name, contract in CONTRACTS.items() for item in contract.items])


def json_schema(name: str) -> dict[str, Any]:
    """The normalised record as JSON Schema (draft 2020-12)."""
    contract, properties = CONTRACTS[name], {}
    for item in contract.items:
        kind: dict[str, Any] = {"type": "number"} if item.kind == DECIMAL else {"type": "string"}
        if item.kind == DECIMAL and item.lowest is not None:
            kind["minimum"] = item.lowest
        if item.kind in (DAY, TIME):
            kind["format"] = "date" if item.kind == DAY else "date-time"
        if item.codes:
            kind["enum"] = list(item.codes)
        if item.kind == TEXT and item.required:
            kind["minLength"] = 1
        if item.name == "currency":
            kind["pattern"] = "^[A-Z]{3}$"
        properties[item.name] = {**kind, "description": item.meaning + (f" ({item.unit})" if item.unit else "")}
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": contract.title, "version": contract.version, "type": "object",
            "properties": properties, "required": [item.name for item in contract.items if item.required], "additionalProperties": False}


def units_for(item: Item) -> list[str]:
    """The units a source may use for a field."""
    dimension = _UNITS[item.unit.lower()][1]
    return list(dict.fromkeys(unit for unit, kind in _UNITS.values() if kind == dimension))


def suggest(name: str, columns: list[str]) -> tuple[dict[str, str], dict[str, str]]:
    """A column and a unit for each field. Same names come first, then the shared dictionary. A person decides."""
    contract, chosen, units = CONTRACTS[name], {}, {}
    plain = {re.sub(r"[^a-z0-9]+", "_", re.sub(r"[(\[].*", "", str(column).lower())).strip("_"): column for column in reversed(columns)}
    matches = {column: match_column(column) for column in columns}
    for item in contract.items:
        column = plain.get(item.name)
        if column is None:
            same = [c for c in columns if matches[c].field == item.name and c not in chosen.values()]
            column = same[0] if len(same) == 1 else None
        if column is not None and column not in chosen.values():
            chosen[item.name] = column
            unit = _UNITS.get(_unit_key(matches[column].unit))
            if item.unit and unit and unit[1] == _UNITS[item.unit.lower()][1]:
                units[item.name] = unit[0]
    return chosen, units


# --- reading one value ---------------------------------------------------------

@dataclass(frozen=True)
class Settings:
    """How a person said the table is to be read. Stored with the run, so a corrected row is read the same way."""

    columns: Mapping[str, str]
    units: Mapping[str, str] = field(default_factory=dict)
    codes: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    decimal_mark: str = "."
    date_order: str = ""
    time_zone: str = "UTC"
    whole: bool = False  # The table holds every record of the system, so a record that is not in it is missing.

    def as_dict(self) -> dict[str, Any]:
        return {"columns": dict(self.columns), "units": dict(self.units), "codes": {k: dict(v) for k, v in self.codes.items()}, "decimal_mark": self.decimal_mark,
                "date_order": self.date_order, "time_zone": self.time_zone, "whole": self.whole}


def _blank(value: Any) -> bool:
    return value is None or value is pd.NA or value is pd.NaT or (isinstance(value, float) and math.isnan(value)) or (isinstance(value, str) and not _INVISIBLE.sub("", value).strip())


def _text(value: Any) -> str:
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, (float, np.floating)):
        if not math.isfinite(value):
            raise ExchangeError("is not a finite number")
        if abs(value) >= 1e15:
            raise ExchangeError("has more digits than a number column keeps. Import it as text")
        return str(int(value)) if float(value).is_integer() else repr(float(value))
    if isinstance(value, (datetime, np.datetime64)):
        return pd.Timestamp(value).isoformat()
    text = unicodedata.normalize("NFC", _INVISIBLE.sub("", " ".join(str(value).split())))
    if text != _storable(text):
        raise ExchangeError("holds characters that cannot be stored")
    return text


_INVISIBLE = re.compile("[\u200b\u2060\ufeff]")  # Marks without width that copying leaves behind. They would make two records of one.


def _storable(text: str) -> str:
    return text.encode("utf-8", "replace").decode("utf-8")


def _code_text(value: Any) -> str:
    return re.sub(r"^([-+]?\d+)\.0+$", r"\1", " ".join(str(value).split()).casefold())  # A blank cell in the column makes 1.0 of 1.


_NUMBER = {".": re.compile(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)?(?:\.\d+)?"), ",": re.compile(r"[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+)?(?:,\d+)?")}


def _decimal(value: Any, mark: str) -> float:
    if isinstance(value, (bool, np.bool_)):
        raise ExchangeError("is not a number")
    if isinstance(value, Number):
        try:
            found = float(value)
        except OverflowError:
            raise ExchangeError("has more digits than a number column keeps") from None
    else:
        text = str(value).strip().replace("\u00a0", "").replace("\u2212", "-")
        if text.endswith("-") and text[:1] not in "+-":
            text = "-" + text[:-1]  # Some business systems write the sign behind the number.
        if not re.search(r"[0-9]", text) or not text.isascii() or not _NUMBER[mark].fullmatch(text):
            raise ExchangeError(f"is not a number with '{mark}' as its decimal sign")
        found = float(text.replace("," if mark == "." else ".", "").replace(",", "."))
    if not math.isfinite(found):
        raise ExchangeError("is not a finite number")
    if abs(found) >= 1e15:
        raise ExchangeError("has more digits than a number column keeps")
    return found


def _day(value: Any, order: str) -> str:
    if isinstance(value, (datetime, np.datetime64)):
        time = pd.Timestamp(value)
        if time != time.normalize():
            raise ExchangeError("has a time of day, but only a date is expected")
        return time.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = _text(value)
    try:
        if re.fullmatch(r"\d{8}", text):
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ]00:00(?::00)?)?", text):
            return date.fromisoformat(text[:10]).isoformat()
        parts = re.fullmatch(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})", text)
        if order and parts:
            first, second, year = int(parts[1]), int(parts[3]), int(parts[4])
            return (date(year, second, first) if order == "dmy" else date(year, first, second)).isoformat()
    except ValueError:
        raise ExchangeError("is not a date that exists") from None
    raise ExchangeError("is not a date in the chosen form")


def _original(value: Any) -> Any:
    if _blank(value):
        return None
    if isinstance(value, (datetime, date, np.datetime64)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value if isinstance(value, (str, int, float, bool)) else str(value)


# --- looking at a table --------------------------------------------------------

@dataclass
class Plan:
    contract: str
    source: str
    settings: Settings
    read: int = 0
    created: list[dict[str, Any]] = field(default_factory=list)
    updated: list[dict[str, Any]] = field(default_factory=list)
    unchanged: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    back: int = 0
    known: int = 0
    notes: list[str] = field(default_factory=list)
    totals: list[dict[str, Any]] = field(default_factory=list)
    newest_change: str = ""

    def token(self) -> str:
        """The same for the same outcome, so a store that changed since the preview is noticed."""
        rows = [[row["key"], row["values"], row.get("before")] for row in (*self.created, *self.updated)]
        return json.dumps([rows, self.counts, sorted(self.missing), [(row["row"], row["reason"]) for row in self.rejected]], sort_keys=True)


def _check_settings(contract: Contract, table: pd.DataFrame, settings: Settings) -> None:
    if table.columns.duplicated().any():
        raise ExchangeError("Two columns of the table have the same name.")
    if table.empty:
        raise ExchangeError("The table has no rows. An empty extract changes nothing.")
    if len(table) > MAX_ROWS:
        raise ExchangeError(f"The table has {len(table):,} rows. One run takes at most {MAX_ROWS:,}. Send it in parts, not marked as a whole extract.")
    known = {item.name for item in contract.items}
    if set(settings.columns) - known:
        raise ExchangeError(f"Not in the contract: {', '.join(sorted(set(settings.columns) - known))}.")
    absent = [str(column) for column in settings.columns.values() if column not in table.columns]
    if absent:
        raise ExchangeError(f"The table has no column {', '.join(absent)}.")
    twice = [str(column) for column, count in Counter(settings.columns.values()).items() if count > 1]
    if twice:
        raise ExchangeError(f"One column cannot fill two fields: {', '.join(twice)}.")
    needed = [item.name for item in contract.items if item.required and item.name not in settings.columns]
    if needed:
        raise ExchangeError(f"Choose a column for: {', '.join(needed)}.")
    for item in contract.items:
        if item.unit and item.name in settings.columns and settings.units.get(item.name) not in units_for(item):
            raise ExchangeError(f"Choose the unit of {item.name}. It is never guessed.")
    if settings.decimal_mark not in _NUMBER or settings.date_order not in DATE_ORDERS.values():
        raise ExchangeError("Choose how numbers and dates are written.")


def _read_rows(contract: Contract, table: pd.DataFrame, settings: Settings) -> tuple[list[dict[str, Any]], dict[str, float]]:
    from shoir_industrial_workbook import convert_units

    times = {item.name: times_in_utc(table[settings.columns[item.name]].reset_index(drop=True).map(lambda v: None if _blank(v) else v), settings.time_zone)[0]
             for item in contract.items if item.kind == TIME and item.name in settings.columns}
    codes = {name: {_code_text(key): value for key, value in pairs.items()} for name, pairs in settings.codes.items()}
    columns = {name: table[column].tolist() for name, column in settings.columns.items()}
    originals = {str(column): table[column].tolist() for column in table.columns}
    rows, control = [], {item.name: 0.0 for item in contract.items if item.kind == DECIMAL and item.name in columns}
    for at in range(len(table)):
        values, wrong = {}, []
        for item in contract.items:
            raw = columns[item.name][at] if item.name in columns else None
            if _blank(raw) or (item.kind == DAY and str(raw).strip() in {"00000000", "0"}):  # Zeros: how some systems write "no date".
                if item.required:
                    wrong.append(f"{item.name} is blank")
                continue
            shown = _storable(str(raw)[:40])
            try:
                if item.kind == DECIMAL:
                    found = _decimal(raw, settings.decimal_mark)
                    if item.unit:
                        found = convert_units(found, settings.units[item.name], item.unit)
                    found = short(found)
                    control[item.name] += found
                    if item.lowest is not None and found < item.lowest:
                        raise ExchangeError(f"is below {item.lowest:g}")
                elif item.kind == DAY:
                    found = _day(raw, settings.date_order)
                elif item.kind == TIME:
                    found = times[item.name].iloc[at]
                    if found is None or _blank(found):
                        raise ExchangeError("is not a clear time. Write 2026-04-03 14:30")
                elif item.kind == CODE:
                    text = _code_text(raw)  # As the table shows it: "True" means what the person chose, not "yes".
                    found = codes.get(item.name, {}).get(text, text)
                    if found not in item.codes:
                        raise ExchangeError(f"is not translated to one of: {', '.join(item.codes)}")
                else:
                    if isinstance(raw, (datetime, date, np.datetime64)) or re.fullmatch(r"\d{4}-\d\d-\d\dT00:00:00", str(raw)):
                        raise ExchangeError("is a date, not a text. A spreadsheet may have changed it")
                    found = _text(raw)
                    if item.name == "currency":
                        found = found.upper()
                        if not re.fullmatch(r"[A-Z]{3}", found):
                            raise ExchangeError("is not a currency of three letters")
                values[item.name] = found
            except ExchangeError as exc:
                wrong.append(f"{item.name} '{shown}' {exc}")
        if CHANGED_AT in values and _time_value(values[CHANGED_AT]) > pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=1):
            wrong.append("The time of change is in the future, so no later change could ever win")
        for small, large, message in contract.order:
            if small in values and large in values and (_time_value(values[small]) > _time_value(values[large]) if contract.item(small).kind == TIME else values[small] > values[large]):
                wrong.append(message)
        if "currency" in {item.name for item in contract.items} and "currency" not in values and ({"unit_price", "unit_cost"} & set(values)):
            wrong.append("A price needs its currency")
        key_known = all(name in values or not contract.item(name).required for name in contract.keys)
        rows.append({"row": at + 1, "values": values, "wrong": wrong, "key": json.dumps([values.get(name, "") for name in contract.keys], ensure_ascii=False) if key_known else "",
                     "original": {name: _original(cells[at]) for name, cells in originals.items()}})
    return rows, control


def _stored(conn: Any, workspace: str, contract: str, source: str) -> dict[str, dict[str, Any]]:
    rows = conn.execute("SELECT record_key, values_json, source_changed_at, last_run_id, missing_since_run FROM exchange_records WHERE workspace=? AND contract=? AND source=?", (workspace, contract, source))
    return {key: {"values": json.loads(values), "changed": changed or "", "run": run, "missing": missing or ""} for key, values, changed, run, missing in rows}


def _time_value(text: str) -> pd.Timestamp:
    return pd.Timestamp(text)


def _runs_after(conn: Any, workspace: str, contract: str, source: str, first_run: str) -> set[str]:
    """Runs with newer data than a run. Corrected rows are as old as the extract that they come from, whenever they were sent again."""
    rows = conn.execute("SELECT run_id, correlation_id FROM exchange_runs WHERE workspace=? AND contract=? AND source=? ORDER BY started_at, rowid", (workspace, contract, source)).fetchall()
    place = {row[0]: at for at, row in enumerate(rows)}
    return {run for run, origin in rows if place.get(origin, place[run]) > place[first_run]} if first_run in place else set()


def _plan(conn: Any, workspace: str, name: str, source: str, table: pd.DataFrame, settings: Settings, first_run: str = "") -> Plan:
    """``first_run`` is the run that corrected rows come from. Their data is as old as that run."""
    contract = CONTRACTS[name]
    _check_settings(contract, table, settings)
    rows, control = _read_rows(contract, table, settings)
    stored = _stored(conn, workspace, name, source)
    plan = Plan(name, source, settings, read=len(rows), known=sum(not item["missing"] for item in stored.values()))
    groups: dict[str, list[dict[str, Any]]] = {}
    seen, unreadable, same, replaced, older, undecided, timeless = set(), 0, 0, 0, 0, 0, 0
    later = _runs_after(conn, workspace, name, source, first_run) if first_run else set()
    swept = bool(later) and any(run in later and json.loads(how or "{}").get("whole") for run, how in conn.execute(
        "SELECT run_id, settings_json FROM exchange_runs WHERE workspace=? AND contract=? AND source=? AND (status LIKE 'Complete%' OR status='Nothing accepted')", (workspace, name, source)))

    def reject(row: dict[str, Any], reason: str) -> None:
        plan.rejected.append({"row": row["row"], "reason": reason, "original": row["original"]})

    for row in rows:
        seen.add(row["key"])
        unreadable += not row["key"]
        if row["wrong"]:
            reject(row, "; ".join(row["wrong"]))
        else:
            groups.setdefault(row["key"], []).append(row)
    spoiled = {row["key"] for row in rows if row["wrong"] and row["key"]}
    for key, group in groups.items():
        if key in spoiled:  # Another row of the same record cannot be read: nobody knows which one is right.
            for row in group:
                reject(row, "Another row with the same key is wrong")
            continue
        distinct: list[dict[str, Any]] = []
        for row in group:
            if any(row["values"] == other["values"] for other in distinct):
                same += 1
            else:
                distinct.append(row)
        if len(distinct) > 1:
            changed = [row["values"].get(CHANGED_AT, "") for row in distinct]
            newest = max((_time_value(text) for text in changed if text), default=None)
            if not all(changed) or sum(_time_value(text) == newest for text in changed) > 1:
                for row in distinct:
                    reject(row, "The same key has different values in several rows, and no time of change tells which is the newest")
                continue
            replaced += len(distinct) - 1
            distinct = [row for row in distinct if _time_value(row["values"][CHANGED_AT]) == newest]
        row, before = distinct[0], stored.get(key)
        if (before is None and swept) or (before is not None and (before["missing"] in later or (swept and before["missing"]))):
            reject(row, "A later whole extract does not hold this record or refused it, so this older row does not count")
            continue
        entry = {"key": key, "values": row["values"], "original": row["original"], "row": row["row"]}
        if before is None:
            plan.created.append(entry)
            continue
        now_changed = row["values"].get(CHANGED_AT, "")
        if before["changed"] and not now_changed:
            timeless += 1
            reject(row, "The stored record has a time of change and this row has none, so nobody can tell which is newer")
            continue
        if before["changed"] and _time_value(now_changed) < _time_value(before["changed"]):
            if before["missing"]:
                reject(row, "The stored record is marked as missing and this row is older, so nobody can tell which is newer")
            else:
                older += 1
            continue
        same_time = bool(now_changed and before["changed"]) and _time_value(now_changed) == _time_value(before["changed"])
        if before["values"] != row["values"]:
            if before["run"] in later and (same_time or not now_changed):
                reject(row, "A later run already stored other values, so nobody can tell which is newer")
                continue
            undecided += same_time
        entry["before"] = before["values"]
        entry["run"] = before["run"] if before["run"] in later and before["values"] == row["values"] else ""  # The same values from an older extract do not make the record older.
        plan.back += bool(before["missing"])
        (plan.unchanged if before["values"] == row["values"] else plan.updated).append(entry)
    plan.rejected.sort(key=lambda row: row["row"])
    if settings.whole:
        if unreadable:
            plan.notes.append(f"{unreadable:,} rows have no readable key, so missing records cannot be told and none is marked.")
        elif older:
            plan.notes.append(f"{older:,} rows are older than the stored records, so this extract was made before an earlier one. No missing record is marked.")
        else:
            newest = max((_time_value(row["values"][CHANGED_AT]) for row in rows if CHANGED_AT in row["values"]), default=None)
            gone = [key for key, item in stored.items() if key not in seen and not item["missing"]]
            plan.missing = [key for key in gone if not stored[key]["changed"] or (newest is not None and _time_value(stored[key]["changed"]) <= newest)]
            if len(gone) > len(plan.missing):
                plan.notes.append(f"{len(gone) - len(plan.missing):,} stored records are not in this extract, but " + ("they changed after its newest row" if newest is not None else "they have a time of change and the extract has none") + ". The extract may be older, so they are not marked as missing.")
    if undecided:
        plan.notes.append(f"{undecided:,} rows have the same time of change as the stored record but other values. The values of this table are taken.")
    if lost := sorted({field for entry in plan.updated for field in entry["before"] if field not in settings.columns}):
        plan.notes.append(f"Stored records hold {', '.join(lost)}, and no column is chosen for it now. Those values are removed.")
    for field in contract.keys:
        if not contract.item(field).required and plan.created and stored:
            at = contract.keys.index(field)
            if any(json.loads(key)[at] for key in stored) != any(json.loads(entry["key"])[at] for entry in plan.created):
                plan.notes.append(f"{field} is part of the key. Either the stored records or the new ones have none, so one thing can be stored twice. Compare the new records with the stored ones.")
    plan.counts = {"read": plan.read, "created": len(plan.created), "updated": len(plan.updated), "unchanged": len(plan.unchanged), "same row twice": same,
                   "replaced by a newer row": replaced, "older than stored": older, "rejected": len(plan.rejected), "missing": len(plan.missing), "back again": plan.back}
    taken = (*plan.created, *plan.updated, *plan.unchanged)
    for item in contract.items:
        if item.kind == DECIMAL and item.name in control:
            kept = math.fsum(row["values"].get(item.name, 0.0) for row in taken)
            plan.totals.append({"Field": item.name, "Unit": item.unit, "Sum of the table": short(control[item.name]), "Sum of the accepted records": short(kept), "Difference": short(round(control[item.name] - kept, 9))})
    plan.newest_change = max((row["values"].get(CHANGED_AT, "") for row in taken), key=lambda text: _time_value(text) if text else pd.Timestamp(0, tz="UTC"), default="")
    return plan


def preview(workspace: str, contract: str, source: str, table: pd.DataFrame, settings: Settings, *, db_path: str = DB) -> Plan:
    """What a run would do. Nothing is stored."""
    with connect_records(db_path) as conn:
        _source_row(conn, workspace, source)
        return _plan(conn, workspace, contract, source, table, settings)


def balanced(counts: Mapping[str, int]) -> bool:
    """Every row that was read is in exactly one group."""
    return counts["read"] == sum(counts[name] for name in ("created", "updated", "unchanged", "same row twice", "replaced by a newer row", "older than stored", "rejected"))


# --- storing -------------------------------------------------------------------

def _source_row(conn: Any, workspace: str, source: str) -> dict[str, Any]:
    cursor = conn.execute("SELECT * FROM exchange_sources WHERE workspace=? AND source=?", (workspace, source))
    row = cursor.fetchone()
    if row is None:
        raise ExchangeError("Register the system first.")
    return dict(zip([column[0] for column in cursor.description], tuple(row)))


def run(workspace: str, contract: str, source: str, table: pd.DataFrame, settings: Settings, actor: str, *, expected: Plan | None = None,
        accept_missing: bool = False, parent: str = "", db_path: str = DB) -> str:
    """Store what ``preview`` showed, in one transaction. Returns the ID of the run."""
    run_id, started = "RUN-" + uuid.uuid4().hex[:12].upper(), _now()
    head = [run_id, workspace, contract, CONTRACTS[contract].version, source]
    conn = connect_records(db_path)
    try:
        correlation = run_id
        if parent:
            found = conn.execute("SELECT correlation_id FROM exchange_runs WHERE run_id=? AND workspace=?", (parent, workspace)).fetchone()
            correlation = found[0] if found else run_id
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        try:
            if _source_row(conn, workspace, source)["paused"]:
                raise ExchangeError(f"{source} is paused. Resume it first.")
            plan = _plan(conn, workspace, contract, source, table, settings, correlation if parent else "")
            if expected is not None and expected.token() != plan.token():
                raise ExchangeError("The stored records changed since you looked. Look at the run again.")
            if len(plan.missing) * 2 > plan.known and not accept_missing:
                raise ExchangeError(f"{len(plan.missing):,} of {plan.known:,} stored records are not in this extract. It may be incomplete. Confirm it, or do not mark it as whole.")
            for entry in plan.created:
                conn.execute("INSERT INTO exchange_records(workspace,contract,source,record_key,values_json,original_json,source_changed_at,first_run_id,last_run_id) VALUES(?,?,?,?,?,?,?,?,?)",
                             (workspace, contract, source, entry["key"], _json(entry["values"]), _json(entry["original"]), entry["values"].get(CHANGED_AT, ""), run_id, run_id))
            for entry in plan.updated:
                conn.execute("INSERT INTO exchange_changes(run_id,workspace,contract,source,record_key,before_json,after_json) VALUES(?,?,?,?,?,?,?)",
                             (run_id, workspace, contract, source, entry["key"], _json(entry["before"]), _json(entry["values"])))
            for entry in (*plan.updated, *plan.unchanged):
                conn.execute("UPDATE exchange_records SET values_json=?, original_json=?, source_changed_at=?, last_run_id=?, missing_since_run='' WHERE workspace=? AND contract=? AND source=? AND record_key=?",
                             (_json(entry["values"]), _json(entry["original"]), entry["values"].get(CHANGED_AT, ""), entry["run"] or run_id, workspace, contract, source, entry["key"]))
            for key in plan.missing:
                conn.execute("UPDATE exchange_records SET missing_since_run=? WHERE workspace=? AND contract=? AND source=? AND record_key=?", (run_id, workspace, contract, source, key))
            for row in plan.rejected:
                conn.execute("INSERT INTO exchange_rejects(run_id,row_no,workspace,original_json,reason,state) VALUES(?,?,?,?,?,'Open')", (run_id, row["row"], workspace, _json(row["original"]), row["reason"][:1000]))
            status = "Complete" if not plan.rejected else "Nothing accepted" if len(plan.rejected) == plan.read else "Complete with rejected rows"
            conn.execute("INSERT INTO exchange_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (*head, correlation, parent, status, actor, started, _now(), table_fingerprint(table), _json(settings.as_dict()), _json(plan.counts), _json(plan.totals), plan.newest_change, " ".join(plan.notes)))
            conn.commit()
        except ExchangeError:  # Refused before anything was written: the user reads why, and no run took place.
            conn.rollback()
            raise
        except Exception as exc:
            conn.rollback()
            message = f"Stopped by an error ({type(exc).__name__}). Nothing was stored."
            conn.execute("INSERT INTO exchange_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (*head, correlation, parent, "Failed", actor, started, _now(), table_fingerprint(table), _json(settings.as_dict()), "{}", "[]", "", message[:1000]))
            conn.commit()
            raise
    finally:
        conn.close()
    return run_id


def _json(value: Any) -> str:
    return _storable(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _settings(text: str) -> Settings:
    return Settings(**json.loads(text))


def replay(workspace: str, run_id: str, corrected: pd.DataFrame, actor: str, note: str, *, db_path: str = DB) -> str:
    """Send corrected rows of the quarantine again, read as in their own run. ``corrected`` has the row numbers as its index."""
    if not note.strip():
        raise ExchangeError("Say what was corrected.")
    with connect_records(db_path) as conn:
        found = conn.execute("SELECT contract, source, settings_json FROM exchange_runs WHERE run_id=? AND workspace=?", (run_id, workspace)).fetchone()
        waiting = {row[0] for row in conn.execute("SELECT row_no FROM exchange_rejects WHERE run_id=? AND workspace=? AND state='Open'", (run_id, workspace))}
    numbers = [int(number) for number in corrected.index]
    if found is None or not numbers or not set(numbers) <= waiting:
        raise ExchangeError("These rows are no longer waiting. Open the list again.")
    settings = _settings(found[2])
    new = run(workspace, found[0], found[1], corrected.reset_index(drop=True), Settings(**{**settings.as_dict(), "whole": False}), actor, parent=run_id, db_path=db_path)
    _close(workspace, run_id, numbers, f"Sent again in {new}", actor, note, db_path)
    return new


def dismiss(workspace: str, run_id: str, rows: list[int], actor: str, note: str, *, db_path: str = DB) -> None:
    """Close rows without using them. They stay on record with the reason."""
    if not note.strip():
        raise ExchangeError("Give the reason.")
    _close(workspace, run_id, rows, "Not used", actor, note, db_path)


def _close(workspace: str, run_id: str, rows: list[int], state: str, actor: str, note: str, db_path: str) -> None:
    with connect_records(db_path) as conn:
        conn.executemany("UPDATE exchange_rejects SET state=?, closed_by=?, closed_note=? WHERE run_id=? AND row_no=? AND workspace=? AND state='Open'", [(state, actor, note.strip()[:1000], run_id, int(row), workspace) for row in rows])
        conn.commit()


# --- systems -------------------------------------------------------------------

def register_source(workspace: str, source: str, product: str, environment: str, steward: str, every_hours: float, actor: str, *, db_path: str = DB) -> None:
    source = " ".join(source.split())[:80]
    if not source or not steward.strip() or not product.strip():
        raise ExchangeError("Enter the name, the product with its version, and the person who answers for the data.")
    if environment not in ENVIRONMENTS or not (math.isfinite(every_hours) and every_hours >= 0):
        raise ExchangeError("Choose test or production, and the hours between two extracts.")
    with connect_records(db_path) as conn:
        if any(row[0].casefold() == source.casefold() for row in conn.execute("SELECT source FROM exchange_sources WHERE workspace=?", (workspace,))):
            raise ExchangeError(f"{source} is already registered.")
        conn.execute("INSERT INTO exchange_sources(workspace,source,product,environment,steward,every_hours,created_by,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (workspace, source, product.strip()[:120], environment, steward.strip()[:120], float(every_hours), actor, _now()))
        conn.commit()


def set_paused(workspace: str, source: str, paused: bool, *, db_path: str = DB) -> None:
    with connect_records(db_path) as conn:
        _source_row(conn, workspace, source)
        conn.execute("UPDATE exchange_sources SET paused=? WHERE workspace=? AND source=?", (int(paused), workspace, source))
        conn.commit()


def set_leading(workspace: str, contract: str, source: str, *, db_path: str = DB) -> None:
    """Name the one system whose records count for a contract."""
    with connect_records(db_path) as conn:
        _source_row(conn, workspace, source)
        for name, leads in conn.execute("SELECT source, leads_json FROM exchange_sources WHERE workspace=?", (workspace,)).fetchall():
            kept = [item for item in json.loads(leads or "[]") if item != contract] + ([contract] if name == source else [])
            conn.execute("UPDATE exchange_sources SET leads_json=? WHERE workspace=? AND source=?", (_json(kept), workspace, name))
        conn.commit()


def state_of(row: Mapping[str, Any], runs: pd.DataFrame, open_rows: int, now: datetime | None = None) -> str:
    """Can the records of a system be trusted to be up to date? ``runs`` are its runs, newest first. Each kind of record is judged on its own extracts."""
    again = runs[runs["parent_run_id"].fillna("") != ""]
    mended = set(again.loc[again["status"].isin(["Complete", "Complete with rejected rows"]), "correlation_id"])  # Some of its rows were accepted after a correction.
    runs = runs[runs["parent_run_id"].fillna("") == ""]  # Corrected rows are not a new extract.
    if row["paused"]:
        return "Paused"
    if runs.empty:
        return "No run yet"
    newest = runs.drop_duplicates("contract")
    failed = newest[newest["status"].isin(["Failed", "Nothing accepted"]) & ~newest["run_id"].isin(mended)]
    if len(failed):
        return "Last run failed: " + ", ".join(CONTRACTS[name].title for name in failed["contract"] if name in CONTRACTS)
    limit = (now or datetime.now(timezone.utc)) - timedelta(hours=float(row["every_hours"]))
    late = [CONTRACTS[item.contract].title for item in newest.itertuples() if row["every_hours"] and item.contract in CONTRACTS and datetime.fromisoformat(str(item.ended_at).replace("Z", "+00:00")) < limit]
    if late:
        return "Late: " + ", ".join(late)
    return "Rows are waiting" if open_rows else "Up to date" if row["every_hours"] else "No interval set"


def _frame(sql: str, values: tuple, db_path: str) -> pd.DataFrame:
    with connect_records(db_path) as conn:
        return pd.read_sql(sql, conn, params=values)


def sources(workspace: str, *, db_path: str = DB) -> pd.DataFrame:
    return _frame("SELECT * FROM exchange_sources WHERE workspace=? ORDER BY source", (workspace,), db_path)


def runs(workspace: str, *, db_path: str = DB) -> pd.DataFrame:
    return _frame("SELECT * FROM exchange_runs WHERE workspace=? ORDER BY started_at DESC, rowid DESC", (workspace,), db_path)


def waiting(workspace: str, *, db_path: str = DB) -> pd.DataFrame:
    return _frame("SELECT r.run_id, r.row_no, r.reason, r.original_json, e.contract, e.source FROM exchange_rejects r JOIN exchange_runs e ON e.run_id=r.run_id WHERE r.workspace=? AND r.state='Open' ORDER BY e.started_at, r.row_no", (workspace,), db_path)


def next_extract(workspace: str, contract: str, source: str, *, overlap_hours: float = 24, db_path: str = DB) -> tuple[str, str]:
    """(column, time) from which the next extract should ask for changes, or ("", ""). The overlap catches rows that arrive late: a repeated row changes nothing."""
    every = runs(workspace, db_path=db_path)
    own = every[(every["contract"] == contract) & (every["source"] == source) & (every["newest_change"].fillna("") != "")]
    if own.empty:
        return "", ""
    newest = max(_time_value(text) for text in own["newest_change"]) - pd.Timedelta(hours=overlap_hours)
    return json.loads(own.iloc[0]["settings_json"])["columns"][CHANGED_AT], newest.floor("s").isoformat().replace("+00:00", "Z")


def records(workspace: str, contract: str, source: str, *, db_path: str = DB) -> pd.DataFrame:
    """The accepted records under the names of the contract, units in the headings. Records that disappeared are marked, not removed."""
    rows = _frame("SELECT values_json, missing_since_run, last_run_id FROM exchange_records WHERE workspace=? AND contract=? AND source=? ORDER BY record_key", (workspace, contract, source), db_path)
    names = {item.name: f"{item.name} ({item.unit})" if item.unit else item.name for item in CONTRACTS[contract].items}
    table = pd.DataFrame([json.loads(text) for text in rows["values_json"]], columns=list(names)).rename(columns=names)
    table = table.dropna(axis=1, how="all") if len(table) else table
    table["Missing in the last whole extract"] = ["Yes" if run else "" for run in rows["missing_since_run"]]
    table["Last run"] = rows["last_run_id"].to_numpy()
    return table


def stored_values(workspace: str, contract: str, source: str, *, db_path: str = DB) -> list[tuple[dict[str, Any], str, str]]:
    """(values, run since which the record is missing or "", last run) of each record."""
    with connect_records(db_path) as conn:
        rows = conn.execute("SELECT values_json, missing_since_run, last_run_id FROM exchange_records WHERE workspace=? AND contract=? AND source=? ORDER BY record_key", (workspace, contract, source)).fetchall()
    return [(json.loads(values), missing or "", run) for values, missing, run in rows]


def two_systems(workspace: str, contract: str, *, db_path: str = DB) -> pd.DataFrame:
    """Records that two or more systems hold under the same key with different values. Neither overwrites the other."""
    rows = _frame("SELECT source, record_key, values_json FROM exchange_records WHERE workspace=? AND contract=? ORDER BY record_key, source", (workspace, contract), db_path)
    found = []
    for key, group in rows.groupby("record_key", sort=True):
        if len(group) < 2:
            continue
        values = {source: json.loads(text) for source, text in zip(group["source"], group["values_json"])}
        for item in CONTRACTS[contract].items:
            held = {source: record[item.name] for source, record in values.items() if item.name in record and item.name != CHANGED_AT}
            if len({str(value) for value in held.values()}) > 1:
                found.append({"Key": " / ".join(json.loads(str(key))), "Field": item.name, "Values": "; ".join(f"{source}: {value}" for source, value in held.items())})
    return pd.DataFrame(found, columns=["Key", "Field", "Values"])


# Only these fixed words leave with the diagnostics, never the value that stands beside them.
_REASONS = ("is blank", "is not a number with", "is not a finite number", "is below", "is not a date", "is not a clear time", "is not translated", "is not a currency", "has more digits", "characters that cannot be stored", "is a date, not a text", "A later run already stored", "is marked as missing", "A price needs its currency",
            "Another row with the same key is wrong", "The same key has different values", "nobody can tell which is newer", "More was accepted", "It arrived before", "It ends before", "More defective units")


def diagnostics(workspace: str, source: str, *, db_path: str = DB) -> dict[str, Any]:
    """What support needs to know about a system: settings, counts and states. No record values except the newest time of change, no names of people."""
    with connect_records(db_path) as conn:
        row = _source_row(conn, workspace, source)
    own = runs(workspace, db_path=db_path)
    own = own[own["source"] == source]
    kinds: Counter[str] = Counter()
    left = waiting(workspace, db_path=db_path).query("source == @source")
    for reason in left["reason"]:
        kinds.update(phrase for phrase in _REASONS if phrase in str(reason))
    return {"product": row["product"], "environment": row["environment"], "paused": bool(row["paused"]), "every_hours": row["every_hours"], "state": state_of(row, own, len(left)),
            "runs": [{"run_id": item.run_id, "correlation_id": item.correlation_id, "contract": item.contract, "contract_version": item.contract_version, "status": item.status, "started_at": item.started_at,
                      "ended_at": item.ended_at, "newest_change": item.newest_change, "counts": json.loads(item.counts_json)} for item in own.head(50).itertuples()],
            "waiting_rows_by_reason": dict(kinds)}
