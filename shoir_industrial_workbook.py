"""Shoir-IE Industrial Workbook.

A first-class, Excel-like productivity layer that sits above the existing
engineering engines. It provides editable sheets, a safe engineering formula
engine, reusable query pipelines, instant analysis, template packs, semantic
mapping into the Digital Thread, deterministic Copilot edits, and a small
extension SDK.

This module deliberately does not claim to be a Microsoft Excel replacement.
It is an interoperable industrial workbook surface that can hand work into
Shoir-IE's existing Digital Thread, Copilot, Visualization, persistence,
optimization, forecasting and reporting layers.
"""
from __future__ import annotations

from shoir_plain_errors import plain_reason
import ast
import base64
import hashlib
import io
import json
import math
import re
import sqlite3
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Any, Callable, Mapping, MutableMapping, Sequence

import numpy as np
import pandas as pd
import plotly.express as px
from shoir_table_checks import duplicated_rows
from shoir_app_calculations import oee_from_rates
from shoir_records import connect_records
from shoir_safe_export import excel_writer, safe_csv
from shoir_table_editor import keeping_editor
import shoir_notices
from shoir_lineage import activate_dataset, table_fingerprint

DB_PATH = "enterprise_full_workspace.db"
WORKBOOK_STATE_KEY = "industrial_workbook"
FORMULA_STATE_KEY = "industrial_workbook_formulas"

CANONICAL_TYPES = [
    "Dataset", "Asset", "Process", "Product", "Material", "Order", "Workforce",
    "Quality", "Maintenance", "Energy", "Cost", "Scenario", "KPI", "Model",
    "Experiment", "Decision", "Outcome",
]

UNIT_DEFS: dict[str, tuple[str, float]] = {
    "m": ("length", 1.0), "meter": ("length", 1.0), "meters": ("length", 1.0),
    "cm": ("length", 0.01), "mm": ("length", 0.001), "km": ("length", 1000.0),
    "in": ("length", 0.0254), "ft": ("length", 0.3048),
    "kg": ("mass", 1.0), "g": ("mass", 0.001), "mg": ("mass", 0.000001),
    "t": ("mass", 1000.0), "lb": ("mass", 0.45359237),
    "s": ("time", 1.0), "sec": ("time", 1.0), "min": ("time", 60.0),
    "h": ("time", 3600.0), "hr": ("time", 3600.0), "day": ("time", 86400.0),
    "pa": ("pressure", 1.0), "kpa": ("pressure", 1000.0),
    "mpa": ("pressure", 1_000_000.0), "bar": ("pressure", 100_000.0),
    "psi": ("pressure", 6894.757293168),
    "j": ("energy", 1.0), "kj": ("energy", 1000.0),
    "mj": ("energy", 1_000_000.0), "wh": ("energy", 3600.0),
    "kwh": ("energy", 3_600_000.0), "mwh": ("energy", 3_600_000_000.0),
    "btu": ("energy", 1055.05585262),
    "w": ("power", 1.0), "kw": ("power", 1000.0), "mw": ("power", 1_000_000.0),
}
UNIT_ALIASES = {"°c": "c", "degc": "c", "celsius": "c", "°f": "f", "degf": "f",
                "fahrenheit": "f", "°k": "k", "kelvin": "k"}

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def _workspace() -> str:
    try:
        import streamlit as st
        return str(st.session_state.get("shoir_workspace_name") or st.session_state.get("workspace")
                   or st.session_state.get("active_workspace_name") or "default")
    except Exception:
        return "default"

def _actor() -> str:
    try:
        import streamlit as st
        return str(st.session_state.get("current_user") or "unknown")
    except Exception:
        return "unknown"

def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", str(value)).strip("_").lower() or "workbook"

def _excel_col(index_zero_based: int) -> str:
    n = int(index_zero_based) + 1
    result = ""
    while n:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result

def _excel_index(column: str) -> int:
    value = 0
    for ch in str(column).upper().strip():
        if not "A" <= ch <= "Z":
            raise ValueError(f"Invalid Excel column: {column}")
        value = value * 26 + (ord(ch) - 64)
    return value - 1

def _cell_parts(ref: str) -> tuple[int, int]:
    match = re.fullmatch(r"\$?([A-Za-z]{1,3})\$?(\d+)", str(ref).strip())
    if not match:
        raise ValueError(f"Invalid cell reference: {ref}")
    return _excel_index(match.group(1)), int(match.group(2)) - 1

def convert_units(value: float, from_unit: str, to_unit: str) -> float:
    from_u = UNIT_ALIASES.get(str(from_unit).strip().lower(), str(from_unit).strip().lower())
    to_u = UNIT_ALIASES.get(str(to_unit).strip().lower(), str(to_unit).strip().lower())
    if from_u == to_u:
        return float(value)
    if {from_u, to_u} <= {"c", "f", "k"}:
        x = float(value)
        k = x + 273.15 if from_u == "c" else (x - 32.0) * 5.0 / 9.0 + 273.15 if from_u == "f" else x
        return k - 273.15 if to_u == "c" else (k - 273.15) * 9.0 / 5.0 + 32.0 if to_u == "f" else k
    if from_u not in UNIT_DEFS or to_u not in UNIT_DEFS:
        raise ValueError(f"Unsupported unit conversion: {from_unit} → {to_unit}")
    from_dim, from_factor = UNIT_DEFS[from_u]
    to_dim, to_factor = UNIT_DEFS[to_u]
    if from_dim != to_dim:
        raise ValueError(f"Incompatible unit dimensions: {from_unit} and {to_unit}")
    return float(value) * from_factor / to_factor

def infer_units(column: str) -> list[str]:
    name = str(column).lower().replace("_", " ")
    if any(x in name for x in ("kwh", "energy")): return ["kWh", "MWh", "J", "MJ"]
    if any(x in name for x in ("power", "kw", "mw")): return ["kW", "MW", "W"]
    if any(x in name for x in ("pressure", "psi", "bar", "mpa")): return ["bar", "kPa", "MPa", "psi", "Pa"]
    if any(x in name for x in ("temperature", "temp")): return ["°C", "°F", "K"]
    if any(x in name for x in ("distance", "length", "travel", "height", "width")): return ["m", "cm", "mm", "ft", "in", "km"]
    if any(x in name for x in ("weight", "mass", "load")): return ["kg", "g", "t", "lb"]
    if any(x in name for x in ("time", "duration", "cycle", "lead")): return ["min", "h", "s", "day"]
    return []

def _flatten(values: Any) -> list[Any]:
    if isinstance(values, (list, tuple, np.ndarray, pd.Series)):
        out: list[Any] = []
        for item in list(values): out.extend(_flatten(item))
        return out
    return [values]

def _numeric(values: Any) -> list[float]:
    result = []
    for item in _flatten(values):
        if isinstance(item, (bool, np.bool_, _BlankCell)): continue
        try: number = float(item)
        except (TypeError, ValueError): continue
        if math.isfinite(number): result.append(number)
    return result

def _excel_aggregate(name: str, values: Any) -> float:
    nums = _numeric(values)
    if name == "SUM": return float(sum(nums))
    if name == "AVERAGE": return float(sum(nums) / len(nums)) if nums else math.nan
    if name == "MIN": return float(min(nums)) if nums else math.nan
    if name == "MAX": return float(max(nums)) if nums else math.nan
    if name == "COUNT": return float(len(nums))
    if name == "COUNTA": return float(sum(x not in (None, "") and not isinstance(x, _BlankCell) for x in _flatten(values)))
    raise ValueError(name)

class _BlankCell(float):
    """A single empty cell. It still adds as 0, as in Excel, but an engineering function refuses it."""

    def __new__(cls) -> "_BlankCell":
        return super().__new__(cls, 0.0)


def _blank_input_check(name: str, args: list[Any], free_from: int = 0) -> None:
    """Refuse a function that was given an empty cell as an input. Arguments before free_from are the only ones checked."""
    for position, value in enumerate(args[:free_from] if free_from else args, start=1):
        if isinstance(value, _BlankCell):
            raise ValueError(f"{name} input {position} is an empty cell. Enter a value; an empty cell is not read as 0 here.")


class CircularReference(ValueError):
    """A formula that needs its own result. As in Excel, IFERROR does not hide it."""


class FormulaTooDeep(CircularReference):
    """A formula with too many calculations inside each other. IFERROR does not hide it, or a right value would become the fallback."""


class _Needed(BaseException):
    """Stops the calculation of a formula until another cell is known. It is no error, so nothing may catch it as one."""

    def __init__(self, cell: tuple[str, str]) -> None:
        self.cell = cell


_LONGEST_FORMULA = 8_192  # Characters, as in Excel.
_LONGEST_TEXT = 32_767  # Characters in one cell, as in Excel.


def _arithmetic(operator: ast.operator, left: Any, right: Any) -> Any:
    """One calculation of a formula. 9^99999999 as a whole number would keep the app busy for all customers, so large results are decimals."""
    # A number from a table has 64 bits and would turn over to a wrong one without a word.
    left, right = (value.item() if isinstance(value, np.generic) else value for value in (left, right))
    if isinstance(operator, ast.Add):
        result = left + right
        if isinstance(result, (str, list, tuple)) and len(result) > _LONGEST_TEXT:
            raise ValueError("The text is longer than a cell can hold.")
        return result
    if isinstance(operator, ast.Sub): return left - right
    if isinstance(operator, ast.Div): return left / right
    if any(isinstance(value, (str, bytes, list, tuple)) for value in (left, right)):
        raise ValueError("This calculation needs numbers, not text.")
    whole = [isinstance(value, int) for value in (left, right)]
    if isinstance(operator, ast.Mod): return left % right
    if isinstance(operator, ast.Mult):
        result = float(left) * float(right) if all(whole) and left.bit_length() + right.bit_length() > 1_000 else left * right
        if isinstance(result, float) and math.isinf(result) and all(math.isfinite(value) for value in (left, right)):
            raise ValueError("The result is too large.")
        return result
    if all(whole) and (right < 0 or left.bit_length() * right > 1_000):
        left = float(left)
    result = left ** right
    if isinstance(result, complex):
        raise ValueError("This power has no real result.")
    return result


def _excel_round(value: Any, places: Any = 0) -> float:
    """ROUND as Excel does it: a half goes away from zero (2.5 gives 3, -2.5 gives -3)."""
    number, digits = float(value), int(places)
    if not math.isfinite(number): raise ValueError("ROUND does not accept NaN or infinite values.")
    return float(Decimal(f"{number:.15g}").quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP))


def _formula_number(value: Any, name: str) -> float:
    if isinstance(value, _BlankCell):
        raise ValueError(f"{name} is an empty cell. Enter a value; an empty cell is not read as 0 here.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} requires numeric inputs.")
    if not math.isfinite(number):
        raise ValueError(f"{name} does not accept NaN or infinite values.")
    return number


def oee_fraction(availability: float, performance: float, quality: float) -> float:
    """OEE as a fraction, from three fractions or three percentages; a mixture is refused.

    Performance can exceed 100% when the ideal cycle time is set too slow, so it is read
    as a fraction up to 2 (200%). Zero reads the same either way.
    """
    if availability <= 1 and quality <= 1 and performance <= 2 and min(availability, performance, quality) >= 0:
        return oee_from_rates(availability * 100, performance * 100, quality * 100) / 100
    if all(v == 0 or 1 < v <= 100 for v in (availability, quality)) and (performance == 0 or performance > 2):
        return oee_from_rates(availability, performance, quality) / 100
    raise ValueError("OEE needs all three values as fractions (0.90) or all three as percentages (90). Availability and quality cannot exceed 100%.")


def _engineering_formula(name: str, args: list[Any]) -> Any:
    """Scalar/series industrial functions exposed through the safe workbook evaluator."""
    def nums(value: Any) -> list[float]:
        return _numeric(value)

    if name == "OEE":
        if len(args) != 3: raise ValueError("OEE requires Availability, Performance and Quality.")
        return oee_fraction(*[_formula_number(x, "OEE") for x in args])
    if name == "TAKT_TIME":
        if len(args) != 2: raise ValueError("TAKT_TIME requires available time and demand.")
        demand = _formula_number(args[1], "Demand")
        if demand <= 0: raise ValueError("TAKT_TIME demand must be greater than zero.")
        return _formula_number(args[0], "Available time") / demand
    if name == "LITTLE_LAW":
        if len(args) != 2: raise ValueError("LITTLE_LAW requires arrival/throughput rate and flow time.")
        return _formula_number(args[0], "Rate") * _formula_number(args[1], "Flow time")
    if name == "CPK":
        if len(args) != 4: raise ValueError("CPK requires mean, standard deviation, LSL and USL.")
        mean, sigma, lsl, usl = [_formula_number(x, "Cpk input") for x in args]
        if sigma <= 0: raise ValueError("CPK standard deviation must be greater than zero.")
        if lsl >= usl: raise ValueError("CPK needs the lower limit below the upper limit.")
        return min((usl - mean) / (3.0 * sigma), (mean - lsl) / (3.0 * sigma))
    if name == "EOQ":
        if len(args) != 3: raise ValueError("EOQ requires annual demand, ordering cost and holding cost.")
        demand, ordering, holding = [_formula_number(x, "EOQ input") for x in args]
        if demand < 0 or ordering < 0 or holding <= 0: raise ValueError("EOQ requires non-negative demand/order cost and positive holding cost.")
        return math.sqrt((2.0 * demand * ordering) / holding)
    if name == "SERVICE_LEVEL":
        if len(args) != 2: raise ValueError("SERVICE_LEVEL requires on-time count and total count.")
        total = _formula_number(args[1], "Total count")
        if total <= 0: raise ValueError("SERVICE_LEVEL total count must be greater than zero.")
        return _formula_number(args[0], "On-time count") / total
    if name == "CO2E":
        if len(args) != 2: raise ValueError("CO2E requires activity and emission factor.")
        return _formula_number(args[0], "Activity") * _formula_number(args[1], "Emission factor")
    if name == "CONVERT":
        if len(args) != 3: raise ValueError("CONVERT requires value, source unit and target unit.")
        return convert_units(_formula_number(args[0], "Value"), str(args[1]), str(args[2]))
    if name == "NPV":
        if len(args) < 2: raise ValueError("NPV requires discount rate and at least one cash-flow.")
        rate = _formula_number(args[0], "Discount rate")
        # Text is refused: skipping it would move every later cash flow one period earlier.
        cashflows = [0.0 if x in (None, "") or isinstance(x, _BlankCell) else _formula_number(x, "NPV cash flow") for x in _flatten(args[1:])]
        if rate <= -1.0: raise ValueError("NPV discount rate must be greater than -100%.")
        # Excel convention: the first value falls at the end of period 1.
        return sum(cf / ((1.0 + rate) ** period) for period, cf in enumerate(cashflows, start=1))
    if name == "CAPEX_NPV":
        if len(args) < 3: raise ValueError("CAPEX_NPV requires capex, discount rate and cash-flow values.")
        capex = _formula_number(args[0], "CAPEX")
        if capex < 0: raise ValueError("CAPEX_NPV takes the investment as a positive amount paid now.")
        result = _engineering_formula("NPV", args[1:])
        return result - capex
    if name == "FORECAST_DEMAND":
        if not args: raise ValueError("FORECAST_DEMAND requires historical demand values.")
        periods = 1
        history_args = list(args)
        ranges = [isinstance(x, (list, tuple)) for x in args]
        if len(args) == 2 and ranges == [True, False]:
            # Only a single value after a range is a horizon; a list of single values is all history.
            tail_n = _formula_number(args[1], "FORECAST_DEMAND periods")
            if not tail_n.is_integer() or not 1 <= tail_n <= 24:
                raise ValueError("FORECAST_DEMAND periods must be a whole number from 1 to 24.")
            periods, history_args = int(tail_n), history_args[:1]
        elif any(ranges) and not all(ranges):
            raise ValueError("FORECAST_DEMAND takes the history as one range, then the number of periods.")
        if any(x is None or x == "" for x in _flatten(history_args)):
            raise ValueError("FORECAST_DEMAND needs a value for every period. Enter 0 where there was no demand.")
        history = nums(history_args)
        if len(history) < 2: raise ValueError("FORECAST_DEMAND needs at least two historical observations.")
        x = np.arange(1, len(history) + 1, dtype=float)
        coef = np.polyfit(x, np.asarray(history, dtype=float), 1)
        future_x = np.arange(len(history) + 1, len(history) + periods + 1, dtype=float)
        forecast = np.polyval(coef, future_x)
        return float(forecast[0]) if periods == 1 else forecast.tolist()
    if name == "CAPACITY_GAP":
        if len(args) != 2: raise ValueError("CAPACITY_GAP requires capacity and demand.")
        return _formula_number(args[0], "Capacity") - _formula_number(args[1], "Demand")
    raise ValueError(f"Engineering function is not implemented: {name}")


_ALLOWED_FUNCS = {"ABS","AVERAGE","COUNT","COUNTA","IF","IFERROR","MAX","MIN",
                  "MOD","NOT","OR","AND","POWER","ROUND","SQRT","SUM",
                  "OEE","TAKT_TIME","LITTLE_LAW","TAKTTIME","LITTLELAW","CPK","PPK","EOQ","SAFETYSTOCK","SERVICE_LEVEL",
                  "CO2E","CONVERT","NPV","CAPEX_NPV","FORECAST_DEMAND","CAPACITY_GAP","MTBF","MTTR","UTILIZATION","FPY",
                  "DPMO","PERCENTCHANGE","CAPACITY","YIELD"}

class _ExcelPowers(ast.NodeTransformer):
    """Read powers as Excel does: -2^2 is 4 and 2^3^2 is 64. Brackets still decide."""

    def __init__(self, source: str) -> None:
        self._source = source.encode("utf-8")

    def _bracketed(self, start: int, node: ast.expr) -> bool:
        return b"(" in self._source[start:node.col_offset]

    def _is_open_power(self, start: int, node: ast.expr) -> bool:
        return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and not self._bracketed(start, node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        start, operand = node.col_offset, node.operand
        self.generic_visit(node)
        if isinstance(node.op, ast.USub) and self._is_open_power(start, operand):
            power = node.operand
            chain = [power]
            while isinstance(chain[-1].left, ast.BinOp) and getattr(chain[-1].left, "_open", False):
                chain.append(chain[-1].left)
            chain[-1].left = ast.copy_location(ast.UnaryOp(op=ast.USub(), operand=chain[-1].left), node)
            return ast.copy_location(power, node)
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        joined = isinstance(node.op, ast.Pow) and node.left.end_col_offset is not None
        start = node.left.end_col_offset if joined else 0
        self.generic_visit(node)
        if joined and self._is_open_power(start, node.right):
            # a ^ (b ^ c ...) without brackets: hang the first base on the innermost left end.
            top = innermost = node.right
            while isinstance(innermost.left, ast.BinOp) and getattr(innermost.left, "_open", False):
                innermost = innermost.left
            innermost.left = ast.copy_location(ast.BinOp(left=node.left, op=ast.Pow(), right=innermost.left), node)
            innermost.left._open = True
            return ast.copy_location(top, node)
        return node


class SafeFormulaEngine:
    def __init__(
        self,
        workbook: Mapping[str, pd.DataFrame],
        formulas: Mapping[str, Mapping[str, str]] | None = None,
        variables: Mapping[str, Any] | None = None,
    ):
        self.workbook = workbook
        self.formulas = formulas or {}
        self.variables = {
            str(k).strip(): (v.get("value") if isinstance(v, Mapping) and "value" in v else v)
            for k, v in (variables or {}).items()
            if str(k).strip()
        }
        self._parsed: dict[str, ast.expr] = {}
        # Results of formula cells. Without them A3=A2+A2, A2=A1+A1 and so on doubles the work with every row.
        self._known: dict[tuple[str, str], tuple[Any, Exception | None]] = {}
        self._places: dict[str, dict[tuple[int, int], str]] = {}  # Row and column of each formula cell of a sheet.
        self._columns: dict[tuple[str, int], list[Any]] = {}
        self._open: dict[tuple[str, int, int, int, int], list[Any]] = {}  # Ranges that wait for one of their cells.
        self._lists: dict[tuple[str, int, int, int, int], list[Any]] = {}
        self._kept = 0
        # What is already calculated of the formula at work, by the place in its tree. A formula that starts again goes on from there.
        self._done: dict[int, Any] = {}
        self._current_sheet = ""

    def evaluate(self, expression: str, sheet: str) -> Any:
        if not str(expression or "").strip(): return ""
        return self._settled(lambda: self._value(expression, sheet))

    def value_of(self, node: ast.AST, sheet: str) -> Any:
        """The value of one part of a formula."""
        return self._settled(lambda: self._eval_node(node, sheet))

    def _value(self, expression: str, sheet: str) -> Any:
        try:
            value = self._eval_node(self.parse(expression), sheet)
        except RecursionError:
            raise FormulaTooDeep("The formula has too many calculations inside each other.") from None
        # A list inside a list could double with every row until the memory is full.
        if isinstance(value, (list, tuple)) and (len(value) > 1_000 or any(isinstance(x, (list, tuple)) for x in value)
                                                 or sum(len(x) for x in value if isinstance(x, str)) > _LONGEST_TEXT):
            raise ValueError("The result is a table and does not fit in one cell. Use a function such as SUM.")
        return list(value) if isinstance(value, list) else value

    def _settled(self, calculate: Any) -> Any:
        """Calculate. Each time another cell turns out to be needed, that cell comes first and the calculation starts again.

        So cells are never calculated inside each other: a chain can be of any length, the order in which formulas were
        entered does not matter, and a branch of IF that is not used is not calculated.
        """
        done: dict[int, Any] = {}
        while True:
            self._done = done
            try:
                return calculate()
            except _Needed as stop:
                cell = stop.cell
            self._solve(cell)

    def _solve(self, first: tuple[str, str]) -> None:
        order, waiting = [first], {first}
        done: dict[tuple[str, str], dict[int, Any]] = {}
        while order:
            cell = order[-1]
            outcome: tuple[Any, Exception | None]
            self._done = done.setdefault(cell, {})
            try:
                outcome = (self._value(self.formulas[cell[0]][cell[1]], cell[0]), None)
            except _Needed as stop:
                if stop.cell not in waiting:
                    order.append(stop.cell)
                    waiting.add(stop.cell)
                    continue
                outcome = (None, CircularReference(f"Circular formula reference detected at {stop.cell[0]}!{stop.cell[1]}"))
            except Exception as exc:
                outcome = (None, exc)
            self._known[cell] = outcome
            waiting.discard(order.pop())
            del done[cell]

    def _result(self, cell: tuple[str, str]) -> Any:
        if cell not in self._known:
            raise _Needed(cell)
        value, error = self._known[cell]
        if error is not None:
            raise error.with_traceback(None)
        return value

    def _formula_cells(self, sheet: str) -> dict[tuple[int, int], str]:
        if sheet not in self._places:
            entries = self.formulas.get(sheet, {})
            named = [str(ref) for ref, formula in entries.items() if re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,8}", str(ref)) and str(formula or "").strip().startswith("=")]
            self._places[sheet] = dict(sorted((_cell_parts(ref)[::-1], ref) for ref in named))
        return self._places[sheet]

    def parse(self, expression: str) -> ast.expr:
        if expression not in self._parsed:
            if len(str(expression)) > _LONGEST_FORMULA:
                raise ValueError(f"The formula is longer than {_LONGEST_FORMULA:,} characters.")
            self._parsed[expression] = self._parse(expression)
        return self._parsed[expression]

    def _parse(self, expression: str) -> ast.expr:
        raw = str(expression).strip()
        if raw.startswith("="): raw = raw[1:].strip()
        raw = " ".join(raw.replace("^", "**").replace("<>", "!=").replace(";", ",").splitlines())
        source = self._replace_refs(raw)
        return _ExcelPowers(source).visit(ast.parse(source, mode="eval")).body

    def _replace_refs(self, expression: str) -> str:
        placeholders: dict[str, str] = {}
        counter = 0
        def save(token: str) -> str:
            nonlocal counter
            key = f"__REF_{counter}__"; counter += 1; placeholders[key] = token; return key
        def cross(match: re.Match[str]) -> str:
            sheet_name = match.group(1)
            start = f"{match.group(2)}{match.group(3)}"
            end = f"{match.group(4)}{match.group(5)}" if match.group(4) else None
            ref = start if not end else start + ":" + end
            call = f"_RANGE({sheet_name!r},{ref!r})" if end else f"_CELL({sheet_name!r},{start!r})"
            return save(call)
        expression = re.sub(r"'([^']+)'!\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?", cross, expression)
        def cross_unquoted(match: re.Match[str]) -> str:
            sheet_name = match.group(1)
            start = f"{match.group(2)}{match.group(3)}"
            end = f"{match.group(4)}{match.group(5)}" if match.group(4) else None
            ref = start if not end else start + ":" + end
            call = f"_RANGE({sheet_name!r},{ref!r})" if end else f"_CELL({sheet_name!r},{start!r})"
            return save(call)
        expression = re.sub(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)!\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?", cross_unquoted, expression)
        expression = re.sub(r"(?<![A-Za-z_])\$?([A-Za-z]{1,3})\$?(\d+):\$?([A-Za-z]{1,3})\$?(\d+)",
                             lambda m: save(f"_RANGE(None,{(m.group(1)+m.group(2)+':'+m.group(3)+m.group(4))!r})"), expression)
        expression = re.sub(r"(?<![A-Za-z0-9_])\$?([A-Za-z]{1,3})\$?(\d+)",
                             lambda m: save(f"_CELL(None,{(m.group(1)+m.group(2))!r})"), expression)
        return re.sub(r"__REF_[0-9]{1,9}__", lambda m: placeholders.get(m[0], m[0]), expression)

    def _cell(self, sheet: str | None, ref: str, blank: Any = 0) -> Any:
        """Value of one cell. As in Excel, a blank reads as 0 on its own and is skipped inside a range."""
        target = str(sheet or self._current_sheet)
        if target not in self.workbook: raise KeyError(f"Unknown worksheet: {target}")
        df = self.workbook[target]
        col, row = _cell_parts(ref)
        if not (0 <= row < len(df) and 0 <= col < len(df.columns)): return 0
        if (row, col) in self._formula_cells(target):
            return self._result((target, ref.upper()))
        value = df.iloc[row, col]
        if pd.isna(value):
            return _BlankCell() if blank == 0 else blank
        return value

    def _range(self, sheet: str | None, ref_range: str) -> list[Any]:
        target = str(sheet or self._current_sheet)
        start, end = str(ref_range).split(":", 1) if ":" in str(ref_range) else (str(ref_range), str(ref_range))
        c1, r1 = _cell_parts(start); c2, r2 = _cell_parts(end)
        df = self.workbook.get(target)
        if df is None: raise KeyError(f"Unknown worksheet: {target}")
        rows = range(max(0, min(r1, r2)), min(len(df), max(r1, r2) + 1))
        columns = range(max(0, min(c1, c2)), min(len(df.columns), max(c1, c2) + 1))
        area = (target, rows.start, rows.stop, columns.start, columns.stop)
        if area in self._lists:
            return self._lists[area]
        places = self._formula_cells(target)
        if len(rows) * len(columns) < len(places):
            inside = (places[row, col] for row in rows for col in columns if (row, col) in places)
        else:
            inside = (ref for (row, col), ref in places.items() if row in rows and col in columns)
        # Where the search stopped is kept, so a range that waits for many cells is not searched from its start each time.
        search = self._open.setdefault(area, [inside, None])
        while (ref := search[1] or next(search[0], None)) is not None:
            search[1] = ref
            self._result((target, ref))
            search[1] = None
        del self._open[area]
        plain = [self._column(target, df, col) for col in columns]
        values = [self._known[target, places[row, col]][0] if (row, col) in places else plain[place][row]
                  for row in rows for place, col in enumerate(columns)]
        if self._kept + len(values) <= 1_000_000:
            self._kept += len(values)
            self._lists[area] = values
        return values

    def _arguments(self, node: ast.Call, sheet: str) -> list[Any]:
        """The values of all arguments. Those that are known stay known while the formula waits for the next one."""
        values = self._done.setdefault(-id(node), [])
        for argument in node.args[len(values):]:
            values.append(self._eval_node(argument, sheet))
        return list(values)

    def _column(self, sheet: str, df: pd.DataFrame, col: int) -> list[Any]:
        """The values of a column. As in Excel, a blank is skipped inside a range, so it is None here."""
        if (sheet, col) not in self._columns:
            self._columns[sheet, col] = [None if pd.isna(value) is True else value for value in df.iloc[:, col].tolist()]
        return self._columns[sheet, col]

    def _eval_node(self, node: ast.AST, sheet: str) -> Any:
        self._current_sheet = sheet
        if isinstance(node, ast.Constant): return node.value
        if isinstance(node, ast.List): return [self._eval_node(x, sheet) for x in node.elts]
        if isinstance(node, ast.Tuple): return tuple(self._eval_node(x, sheet) for x in node.elts)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub, ast.Not)):
            value = self._eval_node(node.operand, sheet)
            return +value if isinstance(node.op, ast.UAdd) else -value if isinstance(node.op, ast.USub) else not bool(value)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow)):
            left, right = self._eval_node(node.left, sheet), self._eval_node(node.right, sheet)
            return _arithmetic(node.op, left, right)
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            if isinstance(node.op, ast.And):
                value = True
                for child in node.values:
                    value = self._eval_node(child, sheet)
                    if not bool(value): return value
                return value
            for child in node.values:
                value = self._eval_node(child, sheet)
                if bool(value): return value
            return False
        if isinstance(node, ast.Compare):
            left = self._eval_node(node.left, sheet)
            for op, comp in zip(node.ops, node.comparators):
                right = self._eval_node(comp, sheet)
                if isinstance(op, ast.Eq): passed = left == right
                elif isinstance(op, ast.NotEq): passed = left != right
                elif isinstance(op, ast.Lt): passed = left < right
                elif isinstance(op, ast.LtE): passed = left <= right
                elif isinstance(op, ast.Gt): passed = left > right
                elif isinstance(op, ast.GtE): passed = left >= right
                elif isinstance(op, ast.In): passed = left in right
                elif isinstance(op, ast.NotIn): passed = left not in right
                else: raise ValueError(f"Unsupported comparison operator: {type(op).__name__}")
                if not passed: return False
                left = right
            return True
        if isinstance(node, ast.Name):
            if node.id.upper() == "PI": return math.pi
            if node.id in self.variables:
                return self.variables[node.id]
            target = next((k for k in self.variables if k.upper() == node.id.upper()), None)
            if target is not None:
                return self.variables[target]
            raise ValueError(f"Unknown name in formula: {node.id}")
        if isinstance(node, ast.Call):
            if id(node) not in self._done:
                self._done[id(node)] = self._call(node, sheet)
                # The parts are not needed once the whole is known. They can be long lists.
                self._done.pop(-id(node), None)
                for part in node.args:
                    self._done.pop(id(part), None)
            return self._done[id(node)]
        raise ValueError(f"Unsupported formula expression: {ast.dump(node, include_attributes=False)}")

    def _call(self, node: ast.Call, sheet: str) -> Any:
        if not isinstance(node.func, ast.Name): raise ValueError("Only named functions are allowed.")
        name = node.func.id.upper()
        if name == "_CELL":
            s = self._eval_node(node.args[0], sheet); ref = str(self._eval_node(node.args[1], sheet))
            return self._cell(None if s is None or s == "None" else str(s), ref)
        if name == "_RANGE":
            s = self._eval_node(node.args[0], sheet); ref = str(self._eval_node(node.args[1], sheet))
            return self._range(None if s is None or s == "None" else str(s), ref)
        if name not in _ALLOWED_FUNCS: raise ValueError(f"Function is not allowed: {name}")
        shared_names = {"TAKTTIME","LITTLELAW","PPK","EOQ","SAFETYSTOCK","CO2E","CONVERT","MTBF","MTTR","UTILIZATION","FPY","DPMO","PERCENTCHANGE","CAPACITY","YIELD"}
        if name == "CPK" and len(node.args) == 3:
            shared_names.add("CPK")
        if name in shared_names:
            args = self._arguments(node, sheet)
            _blank_input_check(name, args)
            from shoir_adoption_engine import evaluate_engineering_function
            return evaluate_engineering_function(name, args)
        if name in {"OEE","TAKT_TIME","LITTLE_LAW","CPK","EOQ","SERVICE_LEVEL","CO2E","CONVERT","NPV","CAPEX_NPV","FORECAST_DEMAND","CAPACITY_GAP"}:
            args = self._arguments(node, sheet)
            # NPV: only the rate must be filled; an empty cash-flow cell is a period with no cash flow.
            _blank_input_check(name, args, free_from={"NPV": 1, "CAPEX_NPV": 2}.get(name, 0))
            return _engineering_formula(name, args)
        if name == "IF":
            if len(node.args) < 2: raise ValueError("IF requires a condition and true value.")
            condition = self._eval_node(node.args[0], sheet)
            return self._eval_node(node.args[1] if bool(condition) else (node.args[2] if len(node.args)>2 else ast.Constant(value=False)), sheet)
        if name == "IFERROR":
            if len(node.args) < 2: raise ValueError("IFERROR requires a value and fallback.")
            try: return self._eval_node(node.args[0], sheet)
            except (CircularReference, RecursionError): raise
            except Exception: return self._eval_node(node.args[1], sheet)
        args = self._arguments(node, sheet)
        if name in {"SUM","AVERAGE","MIN","MAX","COUNT","COUNTA"}: return _excel_aggregate(name, args)
        if name == "ABS": return abs(float(args[0]))
        if name == "SQRT": return math.sqrt(float(args[0]))
        if name == "POWER": return float(args[0]) ** float(args[1])
        if name == "ROUND": return _excel_round(args[0], args[1] if len(args)>1 else 0)
        if name == "MOD": return float(args[0]) % float(args[1])
        if name == "NOT": return not bool(args[0])
        if name == "AND": return all(bool(x) for x in args)
        if name == "OR": return any(bool(x) for x in args)
        raise ValueError(f"Unsupported formula expression: {ast.dump(node, include_attributes=False)}")

def evaluate_workbook_formulas(
    workbook: Mapping[str,pd.DataFrame],
    formulas: Mapping[str,Mapping[str,str]],
    variables: Mapping[str,Any] | None = None,
) -> tuple[dict[str,pd.DataFrame],pd.DataFrame]:
    result = {sheet: frame.copy(deep=True) for sheet,frame in workbook.items()}
    engine = SafeFormulaEngine(result, formulas, variables=variables)
    audit = []
    for sheet, sheet_formulas in formulas.items():
        if sheet not in result: continue
        for ref, formula in sheet_formulas.items():
            try:
                col, row = _cell_parts(ref)
                if row >= len(result[sheet]) or col >= len(result[sheet].columns):
                    audit.append({"Sheet":sheet,"Cell":ref,"Formula":formula,"Status":"Error","Detail":"Cell is outside the current sheet range."})
                    continue
                engine._current_sheet = sheet
                value = engine.evaluate(formula, sheet)
                result[sheet].iat[row,col] = value
                audit.append({"Sheet":sheet,"Cell":ref,"Formula":formula,"Status":"Calculated","Detail":str(value)})
            except Exception as exc:
                audit.append({"Sheet":sheet,"Cell":ref,"Formula":formula,"Status":"Error","Detail":f"{type(exc).__name__}: {exc}"})
    return result, pd.DataFrame(audit)

def infer_semantic_roles(df: pd.DataFrame) -> pd.DataFrame:
    """A proposal for each column: what it is about, in the words of the Digital Thread. No match is "Dataset" with 0."""
    from shoir_digital_thread import thread_type
    rows=[]
    for column in df.columns:
        role,sure=thread_type(column)
        rows.append({"Column":str(column),"Suggested Role":role or "Dataset","Confidence":sure,
                     "Unit Hints":", ".join(infer_units(str(column)))})
    return pd.DataFrame(rows,columns=["Column","Suggested Role","Confidence","Unit Hints"])

def semantic_relationships(mapping_df: pd.DataFrame, sheet: str) -> pd.DataFrame:
    if mapping_df.empty: return pd.DataFrame(columns=["Source","Source Type","Relation","Target","Target Type"])
    return pd.DataFrame([{"Source":f"{sheet}.{row['Column']}","Source Type":"Dataset","Relation":"semantic column",
                          "Target":str(row["Suggested Role"]),"Target Type":str(row["Suggested Role"])}
                         for row in mapping_df.to_dict("records") if str(row.get("Suggested Role","")) in CANONICAL_TYPES])

def validate_workbook(workbook: Mapping[str,pd.DataFrame]) -> dict[str,Any]:
    sheets=[]; total_rows=total_cells=missing_cells=duplicate_columns=duplicate_rows=0
    for name,df in workbook.items():
        if not isinstance(df,pd.DataFrame):
            sheets.append({"Sheet":name,"Status":"Error","Rows":0,"Columns":0,"Missing":0,"Duplicates":0}); continue
        missing=int(df.isna().sum().sum()); dup_rows=int(duplicated_rows(df).sum()) if len(df) else 0
        dup_cols=int(df.columns.duplicated().sum()); total_rows+=len(df); total_cells+=int(df.size)
        missing_cells+=missing; duplicate_columns+=dup_cols; duplicate_rows+=dup_rows
        sheets.append({"Sheet":str(name),"Status":"Ready" if len(df) else "Empty","Rows":int(len(df)),
                       "Columns":int(len(df.columns)),"Missing":missing,"Duplicates":dup_rows})
    health=max(0.0,min(100.0,100.0-100.0*missing_cells/max(1,total_cells)-10.0*duplicate_columns-5.0*duplicate_rows/max(1,total_rows)))
    return {"sheets":len(workbook),"rows":total_rows,"cells":total_cells,"missing_cells":missing_cells,
            "duplicate_rows":duplicate_rows,"duplicate_columns":duplicate_columns,"health":round(health,1),
            "sheet_summary":pd.DataFrame(sheets)}

def instant_analyze(df: pd.DataFrame) -> dict[str,Any]:
    if not isinstance(df,pd.DataFrame) or df.empty: return {"profile":pd.DataFrame(),"recommendations":["Load a table first."],"figure":None}
    numeric=[str(c) for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    categorical=[str(c) for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    profile=[]
    for col in df.columns:
        s=df[col]; profile.append({"Column":str(col),"Type":str(s.dtype),"Non-null":int(s.notna().sum()),
                                   "Missing %":round(float(s.isna().mean()*100),2),"Unique":int(s.nunique(dropna=True)),
                                   "Sample":str(s.dropna().iloc[0])[:80] if s.notna().any() else ""})
    recommendations=[]; figure=None
    if numeric:
        metric=numeric[0]
        if categorical:
            category=categorical[0]; recommendations.append(f"Compare {metric} by {category}.")
            work=df[[category,metric]].dropna().copy()
            if not work.empty:
                grouped=work.groupby(category,as_index=False)[metric].mean().sort_values(metric,ascending=False).head(25)
                figure=px.bar(grouped,x=category,y=metric,title=f"Instant Analyze · {metric} by {category}")
        else:
            recommendations.append(f"Inspect the distribution of {metric}.")
            figure=px.histogram(df,x=metric,nbins=30,title=f"Instant Analyze · {metric}")
        if len(numeric)>=2: recommendations.append(f"Check the relationship between {numeric[0]} and {numeric[1]}.")
        recommendations.append("Run validation before using the table as decision evidence.")
    else:
        recommendations.append("Profile categorical structure and map columns into the Digital Thread.")
    return {"profile":pd.DataFrame(profile),"recommendations":recommendations[:5],"figure":figure}

def apply_query_pipeline(df:pd.DataFrame, steps:Sequence[Mapping[str,Any]])->pd.DataFrame:
    work=df.copy(deep=True)
    for step in steps:
        kind=str(step.get("type","")).strip()
        if kind=="select":
            cols=[c for c in step.get("columns",[]) if c in work.columns]; work=work[cols].copy()
        elif kind=="rename":
            source,target=str(step.get("source","")),str(step.get("target",""))
            if source not in work.columns: raise KeyError(f"Column not found: {source}")
            if not target: raise ValueError("A target column name is required.")
            work=work.rename(columns={source:target})
        elif kind=="drop_duplicates":
            subset=[c for c in step.get("columns",[]) if c in work.columns] or None
            work=work.drop_duplicates(subset=subset).reset_index(drop=True)
        elif kind=="fill_missing":
            col=str(step.get("column","")); 
            if col not in work.columns: raise KeyError(f"Column not found: {col}")
            value=step.get("value",""); work[col]=work[col].fillna(value)
        elif kind=="cast_numeric":
            col=str(step.get("column","")); 
            if col not in work.columns: raise KeyError(f"Column not found: {col}")
            work[col]=pd.to_numeric(work[col],errors="coerce")
        elif kind=="sort":
            col=str(step.get("column",""))
            if col not in work.columns: raise KeyError(f"Column not found: {col}")
            work=work.sort_values(col,ascending=not bool(step.get("descending",False)),kind="stable").reset_index(drop=True)
        elif kind=="filter":
            col,op=str(step.get("column","")),str(step.get("op","==")); raw=step.get("value","")
            if col not in work.columns: raise KeyError(f"Column not found: {col}")
            s_num=pd.to_numeric(work[col],errors="coerce")
            try: rhs=float(raw); left=s_num
            except (TypeError,ValueError): rhs=str(raw); left=work[col].astype("string")
            if op=="==": mask=left==rhs
            elif op=="!=": mask=left!=rhs
            elif op==">": mask=left>rhs
            elif op==">=": mask=left>=rhs
            elif op=="<": mask=left<rhs
            elif op=="<=": mask=left<=rhs
            elif op=="contains": mask=left.astype("string").str.contains(str(rhs),case=False,na=False,regex=False)
            else: raise ValueError(f"Unsupported filter operator: {op}")
            work=work.loc[mask].copy()
        elif kind=="groupby":
            groups=[c for c in step.get("columns",[]) if c in work.columns]; value_col=str(step.get("value_column",""))
            agg=str(step.get("aggregation","sum")).lower()
            if not groups or value_col not in work.columns: raise ValueError("Group By requires grouping columns and a value column.")
            metric=pd.to_numeric(work[value_col],errors="coerce")
            grouped=work.assign(__value=metric).groupby(groups,dropna=False)["__value"]
            out={"mean":grouped.mean(),"count":grouped.size(),"min":grouped.min(),"max":grouped.max(),"median":grouped.median(),"std":grouped.std(ddof=1)}.get(agg,grouped.sum())
            work=out.reset_index(name=f"{agg.title()} {value_col}")
        elif kind=="pivot":
            from shoir_adoption_engine import industrial_pivot
            work=industrial_pivot(
                work,
                index=step.get("index", step.get("rows", [])),
                columns=step.get("columns") or None,
                values=step.get("values", step.get("value_column", "")),
                aggfunc=step.get("aggregation", "sum"),
                fill_value=step.get("fill_value"),
            )
        elif kind=="add_formula":
            target,expression=str(step.get("target","")),str(step.get("expression",""))
            if not target or not expression: raise ValueError("Add Formula requires a target and expression.")
            work[target]=[_evaluate_row_expression(expression,row) for row in work.to_dict("records")]
        else:
            raise ValueError(f"Unknown query step: {kind}")
    return work

def _evaluate_row_expression(expression:str,row:Mapping[str,Any])->Any:
    expr=str(expression).strip(); expr=expr[1:].strip() if expr.startswith("=") else expr
    expr=expr.replace("^","**").replace("<>","!="); tree=ast.parse(expr,mode="eval")
    def walk(node:ast.AST)->Any:
        if isinstance(node,ast.Constant): return node.value
        if isinstance(node,ast.Name):
            if node.id in row: return row[node.id]
            if node.id.upper()=="PI": return math.pi
            raise ValueError(f"Unknown column in expression: {node.id}")
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub,ast.Not)):
            value=walk(node.operand); return +value if isinstance(node.op,ast.UAdd) else -value if isinstance(node.op,ast.USub) else not bool(value)
        if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult,ast.Div,ast.Mod,ast.Pow)):
            a,b=walk(node.left),walk(node.right)
            return _arithmetic(node.op,a,b)
        if isinstance(node,ast.Compare):
            a=walk(node.left)
            for op,comp in zip(node.ops,node.comparators):
                b=walk(comp)
                if isinstance(op, ast.Eq): ok = a == b
                elif isinstance(op, ast.NotEq): ok = a != b
                elif isinstance(op, ast.Lt): ok = a < b
                elif isinstance(op, ast.LtE): ok = a <= b
                elif isinstance(op, ast.Gt): ok = a > b
                elif isinstance(op, ast.GtE): ok = a >= b
                else: raise ValueError("Unsupported comparison")
                if not ok: return False
                a=b
            return True
        if isinstance(node,ast.BoolOp) and isinstance(node.op,(ast.And,ast.Or)):
            vals=[walk(x) for x in node.values]; return all(vals) if isinstance(node.op,ast.And) else any(vals)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
            name=node.func.id.upper(); args=[walk(x) for x in node.args]
            if name=="ABS": return abs(float(args[0]))
            if name=="SQRT": return math.sqrt(float(args[0]))
            if name=="POWER": return float(args[0])**float(args[1])
            if name=="ROUND": return _excel_round(args[0], args[1] if len(args)>1 else 0)
            if name=="MIN": return min(_numeric(args)) if _numeric(args) else math.nan
            if name=="MAX": return max(_numeric(args)) if _numeric(args) else math.nan
            if name=="SUM": return sum(_numeric(args))
            if name=="AVERAGE":
                nums=_numeric(args); return sum(nums)/len(nums) if nums else math.nan
            if name=="IF": return args[1] if bool(args[0]) else (args[2] if len(args)>2 else False)
            raise ValueError(f"Unsupported function: {name}")
        raise ValueError(f"Unsupported expression node: {ast.dump(node,include_attributes=False)}")
    return walk(tree.body)

@dataclass(frozen=True)
class WorkbookExtension:
    name:str; version:str; category:str; description:str
    transform:Callable[[pd.DataFrame],pd.DataFrame]|None=None

_EXTENSION_REGISTRY:dict[str,WorkbookExtension]={}

def register_workbook_extension(extension:WorkbookExtension)->None:
    if not extension.name.strip(): raise ValueError("Extension name is required.")
    _EXTENSION_REGISTRY[extension.name]=extension
    # Reuse Shoir-IE's existing plugin registry rather than creating a second
    # extension catalog. The adapter remains metadata-only unless a transform
    # function is explicitly installed.
    try:
        from plugin_registry import PluginSpec, register_plugin
        register_plugin(
            PluginSpec(
                name="Workbook Extension · " + extension.name,
                category="Workbook",
                version=extension.version,
                description=extension.description,
            ),
            handler=(lambda df, _name=extension.name: run_workbook_extension(_name, df))
                if extension.transform is not None else None,
        )
    except Exception:
        pass

def list_workbook_extensions()->list[WorkbookExtension]:
    return list(_EXTENSION_REGISTRY.values())

def run_workbook_extension(name:str,df:pd.DataFrame)->pd.DataFrame:
    ext=_EXTENSION_REGISTRY.get(name)
    if ext is None: raise KeyError(f"Unknown workbook extension: {name}")
    if ext.transform is None: raise RuntimeError(f"Extension '{name}' is metadata-only until a transform is installed.")
    result=ext.transform(df.copy(deep=True))
    if not isinstance(result,pd.DataFrame): raise TypeError("Workbook extension must return a pandas DataFrame.")
    return result

def _starter_templates()->dict[str,dict[str,Any]]:
    return {
        "OEE Starter":{"category":"Operations","description":"Availability, performance and quality inputs for an OEE study.",
                       "data":pd.DataFrame({"Asset":["Line-01","Line-02","Line-03"],"Availability":[0.92,0.88,0.95],"Performance":[0.90,0.84,0.93],"Quality":[0.98,0.97,0.99]})},
        "Quality Pareto":{"category":"Quality","description":"Defect categories and counts ready for Pareto analysis.",
                          "data":pd.DataFrame({"Defect":["Scratch","Void","Crack","Dimension","Other"],"Count":[42,27,18,12,7]})},
        "Inventory Reorder":{"category":"Inventory","description":"SKU demand, lead time and reorder-point inputs.",
                             "data":pd.DataFrame({"SKU":["SKU-001","SKU-002","SKU-003"],"DailyDemand":[120,80,55],"LeadTimeDays":[5,8,4],"SafetyStock":[150,120,75]})},
        "Capacity Plan":{"category":"Planning","description":"Demand, capacity and utilization inputs for a finite-capacity study.",
                          "data":pd.DataFrame({"Workcenter":["WC-01","WC-02","WC-03"],"AvailableHours":[160,180,150],"RequiredHours":[144,171,132],"Utilization":[0.90,0.95,0.88]})},
        "Maintenance Risk":{"category":"Maintenance","description":"Asset telemetry columns suitable for existing predictive maintenance workflows.",
                            "data":pd.DataFrame({"Asset":["CNC-01","Press-02","Pump-04"],"Temperature":[62,71,58],"Vibration":[1.2,2.5,1.0],"RuntimeHours":[7200,9600,4800]})},
        "DOE Results":{"category":"Research","description":"A compact experiment-results table ready for statistical analysis.",
                       "data":pd.DataFrame({"Run":[1,2,3,4,5,6],"Factor_A":[0,0,0,1,1,1],"Factor_B":[0,1,1,0,0,1],"Response":[41,45,44,52,50,55]})},
        "Six Sigma DMAIC":{"category":"Quality","description":"Define, Measure, Analyze, Improve and Control starter workspace.",
                           "data":pd.DataFrame({"Project":["Project-01"],"CTQ":["Cycle Time"],"Baseline":[12.4],"Target":[10.0],"Owner":["Engineering"],"Status":["Measure"]})},
        "SPC Control Plan":{"category":"Quality","description":"Control-chart-ready observations with specification limits.",
                            "data":pd.DataFrame({"Timestamp":pd.date_range("2026-01-01",periods=8),"Measurement":[10.1,9.9,10.0,10.2,9.8,10.1,10.0,9.9],"LSL":[9.5]*8,"USL":[10.5]*8})},
        "Line Balancing":{"category":"Operations","description":"Station work content and takt inputs for balancing.",
                          "data":pd.DataFrame({"Station":["S1","S2","S3","S4"],"WorkSeconds":[42,55,38,48],"TaktSeconds":[50]*4,"Operators":[1,1,1,1]})},
        "S&OP Planner":{"category":"Planning","description":"Demand, supply and inventory planning baseline.",
                          "data":pd.DataFrame({"Month":["Jan","Feb","Mar","Apr"],"Demand":[1000,1100,1150,1200],"Supply":[980,1080,1200,1180],"OpeningInventory":[300,280,260,310]})},
        "Warehouse ABC":{"category":"Supply Chain","description":"Inventory value classification starter table.",
                           "data":pd.DataFrame({"SKU":["SKU-A","SKU-B","SKU-C","SKU-D"],"AnnualUsage":[5000,2400,1200,500],"UnitCost":[10,18,6,4],"ServiceLevel":[0.98,0.97,0.95,0.92]})},
        "Production Schedule":{"category":"Operations","description":"Order sequence and planned execution times.",
                              "data":pd.DataFrame({"Order":["ORD-001","ORD-002","ORD-003"],"Product":["P1","P2","P3"],"Quantity":[400,250,300],"Start":["08:00","10:00","13:00"],"DurationHours":[2,2.5,3]})},
        "CAPEX Evaluation":{"category":"Economics","description":"Investment cash-flow starter for engineering economics.",
                            "data":pd.DataFrame({"Year":[0,1,2,3,4,5],"CashFlow":[-500000,140000,160000,180000,180000,160000],"DiscountRate":[0.10]*6})},
        "Carbon Accounting":{"category":"Sustainability","description":"Activity and emission-factor starter.",
                             "data":pd.DataFrame({"Source":["Electricity","Natural Gas","Transport"],"Activity":[10000,5000,1200],"EmissionFactor":[0.42,0.20,0.62],"Unit":["kWh","m3","tkm"]})},
        "Monte Carlo Risk":{"category":"Research","description":"Scenario inputs for stochastic analysis.",
                           "data":pd.DataFrame({"Scenario":["Base","Upside","Downside"],"Probability":[0.5,0.2,0.3],"Impact":[100000,160000,-80000]})},
        "FMEA Starter":{"category":"Quality","description":"Failure mode, severity, occurrence and detection starter table.",
                        "data":pd.DataFrame({"Process":["Assembly","Inspection","Packaging"],"FailureMode":["Loose fastener","Missed defect","Label error"],"Severity":[8,7,5],"Occurrence":[4,3,3],"Detection":[5,6,4]})},
        "Research Study":{"category":"Research","description":"Protocol-aligned evidence workspace starter.",
                         "data":pd.DataFrame({"Run":[1,2,3,4],"Condition":["Baseline","A","B","A+B"],"Response":[0.12,0.14,0.18,0.21],"Replicate":[1,1,1,1]})},
    }

STARTER_WORKBOOK_SOURCE = "Industrial Workbook starter rows"


def starter_rows() -> pd.DataFrame:
    """The four invented rows that a new workbook shows."""
    return pd.DataFrame({"Item": ["A", "B", "C", "D"], "Quantity": [10, 14, 8, 16], "Unit Cost": [12.5, 9.5, 14.0, 11.0],
                         "Total Cost": [125.0, 133.0, 112.0, 176.0]})


@lru_cache(maxsize=1)
def _built_in_tables() -> tuple[tuple[str, pd.DataFrame], ...]:
    """The tables that come with the workbook, each with the name to record for it. They are read and never changed."""
    return ((STARTER_WORKBOOK_SOURCE, starter_rows()),
            *((f"Industrial Workbook template: {name}", template["data"]) for name, template in _starter_templates().items()))


def built_in_source(table: Any) -> str | None:
    """The name to record for a sheet that holds only invented rows of the workbook (starter rows or a template), or None."""
    if not isinstance(table, pd.DataFrame):
        return None
    for source, rows in _built_in_tables():
        # Shape and columns first: a customer's large table is not turned into lists to compare it with a few rows.
        if table.shape == rows.shape and list(table.columns) == list(rows.columns) and table.to_dict("list") == rows.to_dict("list"):
            return source
    return None


def built_in_rows(table: Any) -> int:
    """How many rows of a sheet are still example rows of the workbook, whatever was sorted, deleted or added around them."""
    if not isinstance(table, pd.DataFrame):
        return 0
    def plain(name: Any) -> str:  # "Unit Cost", "unit_cost" and "UnitCost" name one column.
        return "".join(ch for ch in str(name).casefold() if ch.isalnum())

    held: dict[str, Any] = {}
    for name in table.columns:
        held.setdefault(plain(name), name)
    table = table.loc[:, ~table.columns.duplicated()]
    found: set[int] = set()
    for _, rows in _built_in_tables():
        columns = [held.get(plain(name)) for name in rows.columns]
        if None in columns or len(set(columns)) != len(columns):
            continue
        examples = set(rows.itertuples(index=False, name=None))
        for position, row in enumerate(table[columns].itertuples(index=False, name=None)):
            try:
                if row in examples:
                    found.add(position)
            except TypeError:  # A cell that holds a list is nobody's example row.
                continue
    return len(found)


def example_rows_note(table: Any) -> str:
    """What to say beside a sheet that still holds example rows, or an empty text."""
    count = built_in_rows(table)
    return f"{count} example row(s) of the workbook are in this sheet. Their numbers are invented." if count else ""


_FILE_OF_WORKBOOK = "_shoir_workbook_file"


def remember_workbook_file(state: MutableMapping[str, Any], name: str, file_hash: str, sheets: Mapping[str, pd.DataFrame]) -> None:
    """Record which file the sheets of the workbook came from, and how each of them looked then."""
    state[_FILE_OF_WORKBOOK] = (name, file_hash, {str(sheet): table_fingerprint(table) for sheet, table in sheets.items()})


def workbook_file_of(state: Mapping[str, Any], sheet: str, table: pd.DataFrame) -> tuple[str, str]:
    """The name and hash of the file behind a sheet. A sheet that no longer holds what the file gave names no file.

    A template, a saved workbook, an earlier version, undo or an edit can put other rows under the same sheet name.
    """
    name, file_hash, marks = state.get(_FILE_OF_WORKBOOK) or ("", "", {})
    if sheet in marks and marks[sheet] == table_fingerprint(table):
        return name, file_hash
    return "Industrial Workbook", ""


def ensure_workbook_db(path:str=DB_PATH)->None:
    with connect_records(path,timeout=30) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS industrial_workbooks(
            workbook_id TEXT PRIMARY KEY,workspace TEXT NOT NULL,owner TEXT NOT NULL,name TEXT NOT NULL,
            payload_b64 TEXT NOT NULL,formulas_json TEXT NOT NULL,semantic_map_json TEXT,
            variables_json TEXT NOT NULL DEFAULT '{}',sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL)""")
        try:
            conn.execute("ALTER TABLE industrial_workbooks ADD COLUMN variables_json TEXT NOT NULL DEFAULT '{}'")
        except sqlite3.OperationalError:
            pass
        conn.execute("""CREATE TABLE IF NOT EXISTS industrial_workbook_templates(
            template_id TEXT PRIMARY KEY,workspace TEXT NOT NULL,owner TEXT NOT NULL,name TEXT NOT NULL,
            category TEXT NOT NULL,description TEXT,payload_b64 TEXT NOT NULL,builtin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS industrial_workbook_queries(
            pipeline_id TEXT PRIMARY KEY,workspace TEXT NOT NULL,owner TEXT NOT NULL,name TEXT NOT NULL,
            source_sheet TEXT NOT NULL,steps_json TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS industrial_workbook_audit(
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,workbook_id TEXT,workspace TEXT,owner TEXT,
            action TEXT,details TEXT,created_at TEXT)""")

        conn.execute("""CREATE TABLE IF NOT EXISTS industrial_workbook_versions(
            version_id INTEGER PRIMARY KEY AUTOINCREMENT,workbook_id TEXT NOT NULL,workspace TEXT NOT NULL,
            owner TEXT NOT NULL,version_no INTEGER NOT NULL,label TEXT,variables_json TEXT NOT NULL DEFAULT '{}',
            payload_b64 TEXT NOT NULL,formulas_json TEXT NOT NULL,semantic_map_json TEXT,sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL,UNIQUE(workbook_id,workspace,version_no))""")
        try:
            conn.execute("ALTER TABLE industrial_workbook_versions ADD COLUMN label TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            conn.execute("ALTER TABLE industrial_workbook_versions ADD COLUMN variables_json TEXT NOT NULL DEFAULT '{}'")
        except sqlite3.OperationalError:
            pass
        conn.execute("""CREATE TABLE IF NOT EXISTS industrial_workbook_comments(
            comment_id INTEGER PRIMARY KEY AUTOINCREMENT,workbook_id TEXT NOT NULL,workspace TEXT NOT NULL,
            owner TEXT NOT NULL,sheet_name TEXT,cell_ref TEXT,comment TEXT NOT NULL,created_at TEXT NOT NULL)""")
        conn.commit()

# Formulas in the exported workbook. Title, row count and column names stand above the data there.
_EXPORT_DATA_ROW = 3
_EXCEL_OPERATORS = {ast.Add:"+",ast.Sub:"-",ast.Mult:"*",ast.Div:"/",ast.Pow:"^",ast.UAdd:"+",ast.USub:"-",
                    ast.Eq:"=",ast.NotEq:"<>",ast.Lt:"<",ast.LtE:"<=",ast.Gt:">",ast.GtE:">="}
_EXCEL_AGGREGATES = {"SUM","AVERAGE","MIN","MAX","COUNT","COUNTA"}
_EXCEL_LOGIC = {"IF":(2,3),"IFERROR":(2,2),"NOT":(1,1),"AND":(1,255),"OR":(1,255)}
_EXCEL_MATHS = {"ABS":(1,1),"SQRT":(1,1),"POWER":(2,2),"ROUND":(2,2),"MOD":(2,2)}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool) and math.isfinite(value)


def _excel_formula(formula: str, sheet: str, engine: SafeFormulaEngine, sheet_names: Mapping[str, str], variable_cells: Mapping[str, str]) -> str:
    """The Excel text of a workbook formula. Raises ValueError where Excel would not give the same result.

    Excel counts the rows above the data and the workbook does not, so every reference moves down.
    The text is built from the parsed formula: only what is listed here can reach the file.
    """
    def cells(target: str | None, ref: str) -> list[Any]:
        name = sheet if target is None else target
        (c1, r1), (c2, r2) = _cell_parts(ref.split(":")[0]), _cell_parts(ref.split(":")[-1])
        block = engine.workbook[name].iloc[min(r1,r2):max(r1,r2)+1, min(c1,c2):max(c1,c2)+1]
        return block.to_numpy(dtype=object).ravel().tolist()

    def address(target: str | None, ref: str) -> str:
        prefix = "" if target is None else "'" + sheet_names[target].replace("'", "''") + "'!"
        parts = [_cell_parts(part) for part in ref.split(":")]
        if not all(0 <= row < 1_048_576 - _EXPORT_DATA_ROW and col < 16_384 for col, row in parts):
            raise ValueError("a reference is outside an Excel sheet")
        return prefix + ":".join(f"{_excel_col(col)}{row + 1 + _EXPORT_DATA_ROW}" for col, row in parts)

    def reference(node: ast.AST) -> tuple[str | None, str] | None:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"_CELL","_RANGE"}:
            return node.args[0].value, node.args[1].value
        return None

    def aggregate_argument(node: ast.AST) -> str:
        found = reference(node)
        if found:
            # The workbook counts an empty cell as 0 and a number typed as text as a number. Excel skips both.
            values = cells(*found)
            if not all(_is_number(value) for value in values) or (not values and ":" not in found[1]):
                raise ValueError("a cell in the range is empty or text")
            return address(*found)
        logic = isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.upper() in _EXCEL_LOGIC
        if logic or isinstance(node, ast.Compare) or (isinstance(node, ast.Constant) and not _is_number(node.value)):
            raise ValueError("Excel totals this argument in another way")
        return text(node)

    def text(node: ast.AST) -> str:
        found = reference(node)
        if found:
            if ":" in found[1]: raise ValueError("a range is used outside a total")
            if not all(_is_number(value) or pd.isna(value) for value in cells(*found)): raise ValueError("it calculates with a cell that is not a number")
            return address(*found)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool): return str(node.value).upper()
            if _is_number(node.value): return repr(node.value)
            if isinstance(node.value, str) and len(node.value) <= 255: return '"' + node.value.replace('"', '""') + '"'
        if isinstance(node, ast.Name):
            if node.id.upper() == "PI": return "PI()"
            name = node.id if node.id in engine.variables else next((k for k in engine.variables if k.upper() == node.id.upper()), None)
            if name is None or not _is_number(engine.variables[name]): raise ValueError(f"{node.id} is not a number")
            return variable_cells[name]
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not): return f"NOT({text(node.operand)})"
            return f"({_EXCEL_OPERATORS[type(node.op)]}{text(node.operand)})"
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Mod): return f"MOD({text(node.left)},{text(node.right)})"
            return f"({text(node.left)}{_EXCEL_OPERATORS[type(node.op)]}{text(node.right)})"
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _EXCEL_OPERATORS:
            return f"({text(node.left)}{_EXCEL_OPERATORS[type(node.ops[0])]}{text(node.comparators[0])})"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            name = node.func.id.upper()
            if name in _EXCEL_AGGREGATES and node.args:
                return f"{name}({','.join(aggregate_argument(arg) for arg in node.args)})"
            least, most = {**_EXCEL_LOGIC, **_EXCEL_MATHS}.get(name, (0, -1))
            if least <= len(node.args) <= most:
                if name == "ROUND": same_rounding(*node.args)
                return f"{name}({','.join(text(arg) for arg in node.args)})"
            raise ValueError(f"{name} is a workbook function that Excel does not have" if name in _ALLOWED_FUNCS else f"{name} is not allowed")
        raise ValueError("Excel has no equal for a part of it")

    def same_rounding(number: ast.AST, digits: ast.AST) -> None:
        value, places = float(engine.value_of(number, sheet)), int(engine.value_of(digits, sheet))
        excel = Decimal(f"{value:.15g}").quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
        if float(excel) != _excel_round(value, places): raise ValueError("Excel and the workbook round this differently")

    body = engine.parse(formula)
    found = reference(body)
    written = address(*found) if found and ":" not in found[1] else text(body)
    if len(written) > 8000: raise ValueError("it is too long for Excel")
    return "=" + written


def _write_workbook_formulas(ws: Any, sheet: str, entries: Mapping[str, str], engine: SafeFormulaEngine,
                             sheet_names: Mapping[str, str], variable_cells: Mapping[str, str]) -> dict[str, str]:
    """Write the formulas that the user registered as Excel formulas. Return what happened to each cell."""
    frame, outcome = engine.workbook[sheet], {}
    for ref, formula in entries.items():
        try:
            col, row = _cell_parts(ref)
            if not (0 <= row < len(frame) and col < len(frame.columns)): raise ValueError("the cell is outside the sheet")
            engine._current_sheet = sheet
            value = engine.evaluate(formula, sheet)
            if not (_is_number(value) or isinstance(value, (str, bool, np.bool_))): raise ValueError("the result is not a number or text")
            written = _excel_formula(formula, sheet, engine, sheet_names, variable_cells)
            ws.write_formula(row + _EXPORT_DATA_ROW, col, written, None, value.item() if isinstance(value, np.generic) else value)
            outcome[ref] = f"Formula in {_excel_col(col)}{row + 1 + _EXPORT_DATA_ROW}"
        except Exception as exc:
            outcome[ref] = f"Value only: {exc}"
    return outcome


def _serialize_workbook(
    workbook:Mapping[str,pd.DataFrame],
    formulas:Mapping[str,Mapping[str,str]]|None=None,
    semantic_map:Mapping[str,Any]|None=None,
    variables:Mapping[str,Any]|None=None,
)->bytes:
    """Create a presentation-ready, auditable XLSX without losing workbook data.

    Cells in ``formulas`` are Excel formulas in the file. All other text stays text, whatever it starts with.
    """
    formulas=formulas or {}
    semantic_map=semantic_map or {}
    variables=variables or {}
    payload=io.BytesIO()
    with excel_writer(payload) as writer:
        book=writer.book
        title_fmt=book.add_format({"bold":True,"font_size":16,"font_color":"1E3A8A"})
        meta_fmt=book.add_format({"italic":True,"font_color":"64748B"})
        header_fmt=book.add_format({"bold":True,"bg_color":"1E3A8A","font_color":"white","border":1})
        used=set(); sheet_names={}; engine=SafeFormulaEngine(workbook,formulas,variables); formula_outcome={}
        for raw_sheet in workbook:
            sheet=re.sub(r"[:\\/?*\[\]]+","",str(raw_sheet)).strip()[:31] or "Sheet1"
            base=sheet; idx=2
            while sheet in used:
                suffix=f" ({idx})"; sheet=(base[:31-len(suffix)]+suffix)[:31]; idx+=1
            used.add(sheet); sheet_names[raw_sheet]=sheet

        def system_sheet(preferred: str) -> str:
            base=re.sub(r"[:\\/?*\[\]]+","",preferred)[:31] or "SYSTEM"
            name=base; idx=2
            while name in used:
                suffix=f" ({idx})"; name=(base[:31-len(suffix)]+suffix)[:31]; idx+=1
            used.add(name)
            return name

        guide_name,formula_name,semantic_name,variable_name=[system_sheet(n) for n in ("WORKBOOK GUIDE","FORMULA REGISTER","SEMANTIC MAP","VARIABLES")]
        variable_cells={str(name).strip():f"'{variable_name}'!$B${row}" for row,name in enumerate(variables,2)}
        for raw_sheet,df in workbook.items():
            sheet=sheet_names[raw_sheet]
            safe=df.copy(deep=True)
            safe.to_excel(writer,index=False,sheet_name=sheet,startrow=2)
            ws=writer.sheets[sheet]
            ws.write(0,0,str(raw_sheet),title_fmt)
            note=example_rows_note(safe)
            ws.write(1,0,f"{len(safe):,} rows × {len(safe.columns):,} columns"+(f" · {note}" if note else ""),meta_fmt)
            for j,col in enumerate(safe.columns):
                ws.write(2,j,str(col),header_fmt)
                series=safe.iloc[:,j] if len(safe) else pd.Series(dtype=object)
                width=min(36,max(10,max([len(str(col))]+[len(str(v)) for v in series.head(200).tolist()])+2))
                ws.set_column(j,j,width)
            if len(safe.columns) and len(safe):
                ws.autofilter(2,0,2+len(safe),len(safe.columns)-1)
            ws.freeze_panes(3,0)
            formula_outcome[raw_sheet]=_write_workbook_formulas(ws,raw_sheet,formulas.get(raw_sheet,{}),engine,sheet_names,variable_cells)

        guide=book.add_worksheet(guide_name)
        guide.write(0,0,"Shoir-IE Industrial Workbook",title_fmt)
        guide.write(2,0,"Purpose",header_fmt); guide.write(2,1,"Editable workbook with formulas, repeatable query pipelines, semantic mapping and governed persistence.")
        guide.write(3,0,"Sheets",header_fmt); guide.write(3,1,len(workbook))
        guide.write(4,0,"Rows",header_fmt); guide.write(4,1,sum(len(df) for df in workbook.values()))
        guide.write(5,0,"Formula cells",header_fmt); guide.write(5,1,sum(len(v) for v in formulas.values()))
        guide.write(6,0,"Semantic mappings",header_fmt); guide.write(6,1,sum(len(v) for v in semantic_map.values() if isinstance(v,dict)))
        guide.set_column(0,0,22); guide.set_column(1,1,72)

        formula_rows=[{"Sheet":sh,"Cell":cell,"Formula":formula,"In this file":formula_outcome.get(sh,{}).get(cell,"Value only: the sheet does not exist")}
                      for sh,entries in formulas.items() for cell,formula in entries.items()]
        pd.DataFrame(formula_rows or [{"Sheet":"","Cell":"","Formula":"","In this file":""}]).to_excel(writer,index=False,sheet_name=formula_name)
        writer.sheets[formula_name].freeze_panes(1,0)

        semantic_rows=[{"Sheet":sh,"Column":col,"Role":role} for sh,entries in semantic_map.items() for col,role in (entries.items() if isinstance(entries,dict) else [])]
        pd.DataFrame(semantic_rows or [{"Sheet":"","Column":"","Role":""}]).to_excel(writer,index=False,sheet_name=semantic_name)
        writer.sheets[semantic_name].freeze_panes(1,0)

        variable_rows=[{"Name":name,"Value":v.get("value",v) if isinstance(v,dict) else v,"Unit":v.get("unit","") if isinstance(v,dict) else "","Description":v.get("description","") if isinstance(v,dict) else ""} for name,v in variables.items()]
        pd.DataFrame(variable_rows or [{"Name":"","Value":"","Unit":"","Description":""}]).to_excel(writer,index=False,sheet_name=variable_name)
        writer.sheets[variable_name].freeze_panes(1,0)
    return payload.getvalue()


def _build_workbook_evidence_bundle(
    workbook:Mapping[str,pd.DataFrame],
    formulas:Mapping[str,Mapping[str,str]],
    semantic_map:Mapping[str,Any],
    variables:Mapping[str,Any],
)->bytes:
    xlsx=_serialize_workbook(workbook,formulas,semantic_map,variables)
    validation=validate_workbook(workbook)
    bundle=io.BytesIO()
    with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("industrial_workbook.xlsx",xlsx)
        archive.writestr("validation.json",json.dumps({
            "generated_utc":_now(),"health":validation["health"],"sheets":validation["sheets"],
            "rows":validation["rows"],"cells":validation["cells"],"missing_cells":validation["missing_cells"],
            "duplicate_rows":validation["duplicate_rows"],"duplicate_columns":validation["duplicate_columns"],
            "example_rows_with_invented_numbers":{str(name):built_in_rows(table) for name,table in workbook.items() if built_in_rows(table)},
        },indent=2,default=str))
        archive.writestr("formula_register.csv",safe_csv(pd.DataFrame([
            {"Sheet":sh,"Cell":cell,"Formula":formula} for sh,entries in formulas.items() for cell,formula in entries.items()
        ]), index=False))
        archive.writestr("semantic_map.json",json.dumps(semantic_map,indent=2,default=str))
        archive.writestr("variables.json",json.dumps(variables,indent=2,default=str))
    return bundle.getvalue()


def _serialize_persistence_workbook(workbook:Mapping[str,pd.DataFrame])->bytes:
    """Stable internal format for DB persistence; do not couple it to presentation exports."""
    payload=io.BytesIO()
    with excel_writer(payload) as writer:
        used=set()
        for raw_sheet,df in workbook.items():
            sheet=re.sub(r"[:\\/?*\[\]]+","",str(raw_sheet)).strip()[:31] or "Sheet1"
            base=sheet; idx=2
            while sheet in used:
                suffix=f" ({idx})"
                sheet=(base[:31-len(suffix)]+suffix)[:31]
                idx+=1
            used.add(sheet)
            df.copy(deep=True).to_excel(writer,index=False,sheet_name=sheet)
    return payload.getvalue()


def _deserialize_workbook(payload:bytes)->dict[str,pd.DataFrame]:
    book=pd.ExcelFile(io.BytesIO(payload))
    return {sheet:pd.read_excel(io.BytesIO(payload),sheet_name=sheet) for sheet in book.sheet_names}

def save_workbook(workbook:Mapping[str,pd.DataFrame],formulas:Mapping[str,Mapping[str,str]]|None=None,
                  semantic_map:Mapping[str,Any]|None=None,name:str="Industrial Workbook",workbook_id:str|None=None,
                  path:str=DB_PATH,variables:Mapping[str,Any]|None=None,version_label:str="Autosave")->str:
    ensure_workbook_db(path)
    formulas=formulas or {}
    variables=variables or {}
    # Keep DB round-trip format stable; rich presentation formatting belongs to exports.
    payload=_serialize_persistence_workbook(workbook)
    digest=hashlib.sha256(payload).hexdigest()
    wid=str(workbook_id or ("WB-"+uuid.uuid4().hex[:12].upper()))
    now=_now()
    workspace,owner=_workspace(),_actor()
    formula_json=json.dumps({str(k):dict(v) for k,v in formulas.items()},default=str,sort_keys=True)
    semantic_json=json.dumps(dict(semantic_map or {}),default=str,sort_keys=True)
    variables_json=json.dumps(dict(variables),default=str,sort_keys=True)
    with connect_records(path,timeout=30) as conn:
        # Workbook IDs are global primary keys; do not let a stale/session-supplied
        # ID transfer an existing workbook across owners or workspaces.
        existing_identity=conn.execute(
            "SELECT owner,workspace FROM industrial_workbooks WHERE workbook_id=?",
            (wid,),
        ).fetchone()
        if existing_identity and (
            str(existing_identity[0]) != owner or str(existing_identity[1]) != workspace
        ):
            raise PermissionError("Workbook ID belongs to a different owner or workspace.")
        existing=conn.execute(
            "SELECT sha256,formulas_json,semantic_map_json,COALESCE(variables_json,'{}') "
            "FROM industrial_workbooks WHERE workbook_id=? AND workspace=? AND owner=?",
            (wid,workspace,owner),
        ).fetchone()
        write_cursor=conn.execute(
            """INSERT INTO industrial_workbooks(
                workbook_id,workspace,owner,name,payload_b64,formulas_json,semantic_map_json,
                variables_json,sha256,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(workbook_id) DO UPDATE SET
                workspace=excluded.workspace,owner=excluded.owner,name=excluded.name,
                payload_b64=excluded.payload_b64,formulas_json=excluded.formulas_json,
                semantic_map_json=excluded.semantic_map_json,variables_json=excluded.variables_json,
                sha256=excluded.sha256,updated_at=excluded.updated_at
            WHERE industrial_workbooks.workspace=excluded.workspace
              AND industrial_workbooks.owner=excluded.owner""",
            (
                wid,workspace,owner,str(name)[:160],base64.b64encode(payload).decode("ascii"),
                formula_json,semantic_json,variables_json,digest,now,now,
            ),
        )
        if write_cursor.rowcount == 0:
            raise PermissionError("Workbook ID belongs to a different owner or workspace.")
        conn.execute(
            "INSERT INTO industrial_workbook_audit(workbook_id,workspace,owner,action,details,created_at) VALUES(?,?,?,?,?,?)",
            (wid,workspace,owner,"save",
             f"{name} | {len(workbook)} sheet(s) | {len(payload):,} bytes | sha256={digest}",now),
        )
        latest=conn.execute(
            """SELECT sha256,formulas_json,semantic_map_json,COALESCE(variables_json,'{}'),version_no
               FROM industrial_workbook_versions
               WHERE workbook_id=? AND workspace=? AND owner=?
               ORDER BY version_no DESC LIMIT 1""",
            (wid,workspace,owner),
        ).fetchone()
        unchanged=bool(
            latest
            and str(latest[0])==digest
            and str(latest[1] or "{}")==formula_json
            and str(latest[2] or "{}")==semantic_json
            and str(latest[3] or "{}")==variables_json
        )
        if not unchanged:
            next_version=int(latest[4])+1 if latest else 1
            conn.execute(
                """INSERT INTO industrial_workbook_versions(
                    workbook_id,workspace,owner,version_no,label,variables_json,
                    payload_b64,formulas_json,semantic_map_json,sha256,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    wid,workspace,owner,next_version,str(version_label or "Autosave")[:120],variables_json,
                    base64.b64encode(payload).decode("ascii"),formula_json,semantic_json,digest,now,
                ),
            )
            conn.execute(
                "INSERT INTO industrial_workbook_audit(workbook_id,workspace,owner,action,details,created_at) VALUES(?,?,?,?,?,?)",
                (wid,workspace,owner,"version",
                 f"Version {next_version} recorded · label={str(version_label or 'Autosave')[:120]} | sha256={digest}",now),
            )
        conn.commit()
    return wid

def list_workbook_versions(workbook_id:str|None=None,path:str=DB_PATH)->pd.DataFrame:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        if workbook_id:
            return pd.read_sql(
                """SELECT version_id AS ID,version_no AS Version,COALESCE(label,'Autosave') AS Label,
                          created_at AS Created,sha256 AS SHA256,owner AS Owner
                   FROM industrial_workbook_versions
                   WHERE workbook_id=? AND workspace=? AND owner=?
                   ORDER BY version_no DESC""",
                conn,params=(workbook_id,_workspace(),_actor())
            )
        return pd.read_sql(
            """SELECT version_id AS ID,workbook_id AS Workbook,version_no AS Version,
                      COALESCE(label,'Autosave') AS Label,created_at AS Created,sha256 AS SHA256,owner AS Owner
               FROM industrial_workbook_versions
               WHERE workspace=? AND owner=?
               ORDER BY created_at DESC,version_no DESC""",
            conn,params=(_workspace(),_actor())
        )

def load_workbook_version(
    workbook_id_or_version_id:str,
    version_no:int|None=None,
    path:str=DB_PATH,
):
    """Load a workbook version with backward-compatible and version-ID APIs.

    Two-argument form returns the historical three-value tuple used by the
    existing workbook UI. One-argument form accepts the version row ID and
    returns workbook, formulas, semantic map and variables.
    """
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        if version_no is None:
            row=conn.execute(
                """SELECT payload_b64,formulas_json,semantic_map_json,COALESCE(variables_json,'{}')
                   FROM industrial_workbook_versions
                   WHERE version_id=? AND workspace=? AND owner=?""",
                (int(workbook_id_or_version_id),_workspace(),_actor())
            ).fetchone()
            if not row:
                raise KeyError("Workbook version not found in the current workspace.")
            return (
                _deserialize_workbook(base64.b64decode(row[0])),
                json.loads(row[1] or "{}"),
                json.loads(row[2] or "{}"),
                json.loads(row[3] or "{}"),
            )
        row=conn.execute(
            """SELECT payload_b64,formulas_json,semantic_map_json
               FROM industrial_workbook_versions
               WHERE workbook_id=? AND workspace=? AND owner=? AND version_no=?""",
            (workbook_id_or_version_id,_workspace(),_actor(),int(version_no))
        ).fetchone()
    if not row:
        raise KeyError("Workbook version not found in the current workspace.")
    return _deserialize_workbook(base64.b64decode(row[0])),json.loads(row[1] or "{}"),json.loads(row[2] or "{}")

def load_workbook_version_variables(workbook_id:str,version_no:int,path:str=DB_PATH)->dict[str,Any]:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        row=conn.execute(
            """SELECT COALESCE(variables_json,'{}') FROM industrial_workbook_versions
               WHERE workbook_id=? AND workspace=? AND owner=? AND version_no=?""",
            (workbook_id,_workspace(),_actor(),int(version_no))
        ).fetchone()
    if not row: raise KeyError("Workbook version not found in the current workspace.")
    return json.loads(row[0] or "{}")

def save_workbook_comment(workbook_id:str,sheet_name:str,cell_ref:str,comment:str,path:str=DB_PATH)->int:
    if not str(comment).strip(): raise ValueError("Comment text is required.")
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        workbook_exists=conn.execute(
            "SELECT 1 FROM industrial_workbooks WHERE workbook_id=? AND workspace=? AND owner=?",
            (workbook_id,_workspace(),_actor()),
        ).fetchone()
        if not workbook_exists:
            raise KeyError("Workbook not found for the current owner and workspace.")
        cur=conn.execute(
            "INSERT INTO industrial_workbook_comments(workbook_id,workspace,owner,sheet_name,cell_ref,comment,created_at) VALUES(?,?,?,?,?,?,?)",
            (workbook_id,_workspace(),_actor(),str(sheet_name)[:160],str(cell_ref).upper()[:20],str(comment).strip()[:2000],_now())
        )
        conn.commit()
        return int(cur.lastrowid)

def list_workbook_comments(workbook_id:str,path:str=DB_PATH)->pd.DataFrame:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        return pd.read_sql(
            "SELECT comment_id AS ID,sheet_name AS Sheet,cell_ref AS Cell,comment AS Comment,owner AS Author,created_at AS Created "
            "FROM industrial_workbook_comments WHERE workbook_id=? AND workspace=? AND owner=? ORDER BY comment_id DESC",
            conn,params=(workbook_id,_workspace(),_actor())
        )

def load_workbook(workbook_id:str,path:str=DB_PATH)->tuple[dict[str,pd.DataFrame],dict[str,dict[str,str]],dict[str,Any]]:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        row=conn.execute(
            "SELECT payload_b64,formulas_json,semantic_map_json FROM industrial_workbooks WHERE workbook_id=? AND workspace=? AND owner=?",
            (workbook_id,_workspace(),_actor())).fetchone()
    if not row: raise KeyError("Workbook not found in the current workspace.")
    return _deserialize_workbook(base64.b64decode(row[0])),json.loads(row[1] or "{}"),json.loads(row[2] or "{}")

def list_saved_workbooks(path:str=DB_PATH)->pd.DataFrame:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        return pd.read_sql(
            "SELECT workbook_id AS ID,name AS Name,owner AS Owner,updated_at AS Updated,sha256 AS SHA256 "
            "FROM industrial_workbooks WHERE workspace=? AND owner=? ORDER BY updated_at DESC",
            conn,params=(_workspace(),_actor())
        )

def load_workbook_variables(workbook_id:str,path:str=DB_PATH)->dict[str,Any]:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        row=conn.execute(
            "SELECT COALESCE(variables_json,'{}') FROM industrial_workbooks WHERE workbook_id=? AND workspace=? AND owner=?",
            (workbook_id,_workspace(),_actor())).fetchone()
    if not row: raise KeyError("Workbook not found in the current workspace.")
    return json.loads(row[0] or "{}")

def save_template(name:str,category:str,description:str,workbook:Mapping[str,pd.DataFrame],path:str=DB_PATH)->str:
    ensure_workbook_db(path); payload=_serialize_workbook(workbook); tid="TPL-"+uuid.uuid4().hex[:10].upper()
    with connect_records(path,timeout=30) as conn:
        conn.execute("INSERT INTO industrial_workbook_templates(template_id,workspace,owner,name,category,description,payload_b64,builtin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (tid,_workspace(),_actor(),str(name)[:160],str(category)[:80],str(description)[:500],
                      base64.b64encode(payload).decode("ascii"),0,_now(),_now())); conn.commit()
    return tid

def list_templates(path:str=DB_PATH)->pd.DataFrame:
    ensure_workbook_db(path)
    built=[{"ID":"builtin:"+_slug(n),"Name":n,"Category":d["category"],"Description":d["description"],"Source":"Shoir-IE built-in"} for n,d in _starter_templates().items()]
    with connect_records(path,timeout=30) as conn:
        try:
            custom=pd.read_sql("SELECT template_id AS ID,name AS Name,category AS Category,description AS Description,'Workspace library' AS Source FROM industrial_workbook_templates WHERE workspace=? AND owner=? ORDER BY updated_at DESC",
                               conn,params=(_workspace(),_actor()))
        except Exception: custom=pd.DataFrame()
    frames=[pd.DataFrame(built)]; 
    if not custom.empty: frames.append(custom)
    return pd.concat(frames,ignore_index=True)

def load_template(template_id:str,path:str=DB_PATH)->tuple[str,dict[str,pd.DataFrame]]:
    if str(template_id).startswith("builtin:"):
        target=str(template_id).split(":",1)[1]
        for name,data in _starter_templates().items():
            if _slug(name)==target: return name,{"Sheet1":data["data"].copy(deep=True)}
        raise KeyError("Built-in template not found.")
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        row=conn.execute("SELECT name,payload_b64 FROM industrial_workbook_templates WHERE template_id=? AND workspace=? AND owner=?",(template_id,_workspace(),_actor())).fetchone()
    if not row: raise KeyError("Template not found.")
    return str(row[0]),_deserialize_workbook(base64.b64decode(row[1]))

def save_query_pipeline(name:str,source_sheet:str,steps:Sequence[Mapping[str,Any]],path:str=DB_PATH)->str:
    ensure_workbook_db(path); pid="Q-"+uuid.uuid4().hex[:10].upper()
    with connect_records(path,timeout=30) as conn:
        conn.execute("INSERT INTO industrial_workbook_queries(pipeline_id,workspace,owner,name,source_sheet,steps_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                     (pid,_workspace(),_actor(),str(name)[:160],str(source_sheet)[:160],json.dumps(list(steps),default=str),_now(),_now())); conn.commit()
    return pid

def list_query_pipelines(path:str=DB_PATH)->pd.DataFrame:
    ensure_workbook_db(path)
    with connect_records(path,timeout=30) as conn:
        return pd.read_sql("SELECT pipeline_id AS ID,name AS Name,source_sheet AS Source,updated_at AS Updated FROM industrial_workbook_queries WHERE workspace=? AND owner=? ORDER BY updated_at DESC",
                           conn,params=(_workspace(),_actor()))

def stream_profile_csv(raw: bytes, chunksize: int = 50_000) -> dict[str, Any]:
    """Profile a CSV in chunks without materializing the whole table."""
    if not raw: raise ValueError("The CSV payload is empty.")
    total_rows=total_missing=0; columns=[]; numeric_min={}; numeric_max={}
    for chunk in pd.read_csv(io.BytesIO(raw), chunksize=max(1,int(chunksize))):
        if not columns: columns=[str(x) for x in chunk.columns]
        total_rows += int(len(chunk)); total_missing += int(chunk.isna().sum().sum())
        for col in chunk.select_dtypes(include=np.number).columns:
            vals=pd.to_numeric(chunk[col],errors="coerce").dropna()
            if vals.empty: continue
            name=str(col); numeric_min[name]=min(numeric_min.get(name,float(vals.min())),float(vals.min()))
            numeric_max[name]=max(numeric_max.get(name,float(vals.max())),float(vals.max()))
    return {"mode":"streaming","rows":total_rows,"columns":len(columns),"missing_cells":total_missing,
            "columns_sample":columns[:80],"numeric_min":numeric_min,"numeric_max":numeric_max}

def stream_query_csv(raw: bytes, steps: Sequence[Mapping[str, Any]], chunksize: int = 50_000) -> pd.DataFrame:
    """Apply safe query steps chunk-by-chunk and concatenate results."""
    outputs=[apply_query_pipeline(chunk,steps) for chunk in pd.read_csv(io.BytesIO(raw),chunksize=max(1,int(chunksize)))]
    return pd.concat(outputs,ignore_index=True) if outputs else pd.DataFrame()

def instant_runtime_profile(df:pd.DataFrame)->dict[str,Any]:
    cells=int(df.size)
    mode="interactive" if cells<=250_000 else "vectorized" if cells<=2_000_000 else "large-table"
    return {"mode":mode,"rows":int(len(df)),"columns":int(len(df.columns)),"cells":cells,
            "memory_mb":round(float(df.memory_usage(deep=True).sum())/(1024*1024),2),
            "execution_note":"Use vectorized pandas operations and query pipelines for large tables; keep cell-level formula editing for interactive workbooks."}

def _copilot_edit(prompt:str,workbook:dict[str,pd.DataFrame],sheet:str)->tuple[dict[str,pd.DataFrame],str]:
    text=str(prompt or "")[:1001].strip()
    if not text: raise ValueError("Describe the workbook edit.")
    if len(str(prompt))>1000: raise ValueError("Describe the edit in at most 1,000 characters.")
    if re.search(r"\s{12}",text): raise ValueError("The text has a very long gap. Remove the extra spaces.")  # It would keep the patterns below busy.
    df=workbook[sheet].copy(deep=True)
    patterns=[
        (r"rename\s+(?:column\s+)?['\"]?([^'\"]+?)['\"]?\s+(?:to|as)\s+['\"]?([^'\"]+)['\"]?$","rename"),
        (r"(?:drop|delete|remove)\s+(?:column\s+)?['\"]?([^'\"]+?)['\"]?$","drop"),
        (r"sort\s+by\s+['\"]?([^'\"]+?)['\"]?(?:\s+(ascending|descending))?$","sort"),
        (r"fill\s+missing\s+(?:in\s+)?['\"]?([^'\"]+?)['\"]?\s+with\s+(.+)$","fill"),
        (r"filter\s+['\"]?([^'\"]+?)['\"]?\s*(==|!=|>=|<=|>|<|contains)\s*(.+)$","filter"),
        (r"add\s+(?:a\s+)?column\s+['\"]?([^'\"]+?)['\"]?\s*(?:=|with)\s*(.+)$","add"),
    ]
    for pattern,kind in patterns:
        m=re.search(pattern,text,re.I)
        if not m: continue
        if kind=="rename" and m.group(1).strip() in df.columns:
            src,dst=m.group(1).strip(),m.group(2).strip(); workbook[sheet]=df.rename(columns={src:dst}); return workbook,f"Renamed column {src} → {dst}."
        if kind=="drop" and m.group(1).strip() in df.columns:
            col=m.group(1).strip(); workbook[sheet]=df.drop(columns=[col]); return workbook,f"Removed column {col}."
        if kind=="sort" and m.group(1).strip() in df.columns:
            col=m.group(1).strip(); desc=str(m.group(2) or "").lower()=="descending"; workbook[sheet]=df.sort_values(col,ascending=not desc,kind="stable").reset_index(drop=True); return workbook,f"Sorted {col} {'descending' if desc else 'ascending'}."
        if kind=="fill" and m.group(1).strip() in df.columns:
            col=m.group(1).strip(); raw=m.group(2).strip().strip("'\"")
            try: value=float(raw) if any(ch in raw for ch in ".0123456789") and re.fullmatch(r"-?\d+(?:\.\d+)?",raw) else raw
            except Exception: value=raw
            df[col]=df[col].fillna(value); workbook[sheet]=df; return workbook,f"Filled missing values in {col}."
        if kind=="filter" and m.group(1).strip() in df.columns:
            result=apply_query_pipeline(df,[{"type":"filter","column":m.group(1).strip(),"op":m.group(2),"value":m.group(3).strip().strip("'\"")}])
            workbook[sheet]=result; return workbook,f"Filtered {m.group(1).strip()} using {m.group(2)}."
        if kind=="add":
            target,expr=m.group(1).strip(),m.group(2).strip()
            workbook[sheet]=apply_query_pipeline(df,[{"type":"add_formula","target":target,"expression":expr}]); return workbook,f"Added column {target} from a safe row expression."
    raise ValueError("Supported direct edits: rename, remove, sort, fill missing, filter, or add a formula column.")

def render_industrial_workbook(tier:str="Starter",username:str="unknown")->None:
    import streamlit as st
    ensure_workbook_db()
    st.session_state.setdefault(WORKBOOK_STATE_KEY,{"Sheet1":starter_rows()})
    st.session_state.setdefault(FORMULA_STATE_KEY,{"Sheet1":{}})
    st.session_state.setdefault("industrial_workbook_id",None)
    st.session_state.setdefault("industrial_workbook_undo",[])
    st.session_state.setdefault("industrial_workbook_redo",[])
    st.session_state.setdefault("industrial_workbook_query_steps",[])
    st.session_state.setdefault("industrial_workbook_semantic_map",{})
    st.session_state.setdefault("industrial_workbook_variables",{})
    st.session_state.setdefault("industrial_workbook_query_result_df",pd.DataFrame())
    st.session_state.setdefault("industrial_workbook_analysis_df",pd.DataFrame())
    st.session_state.setdefault("industrial_workbook_formula_audit_df",pd.DataFrame())
    wb:dict[str,pd.DataFrame]=st.session_state[WORKBOOK_STATE_KEY]
    formulas:dict[str,dict[str,str]]=st.session_state[FORMULA_STATE_KEY]
    variables:dict[str,Any]=st.session_state["industrial_workbook_variables"]
    st.markdown("""<style>
    .iw-hero{padding:26px 28px;border-radius:22px;background:linear-gradient(135deg,#081526,#1d3c7a 52%,#0f766e);color:#fff;box-shadow:0 18px 50px rgba(15,23,42,.14);margin-bottom:14px}
    .iw-title{font-size:30px;font-weight:900;line-height:1.08}.iw-copy{font-size:13px;color:#dbeafe;margin-top:6px}.iw-chip{display:inline-block;padding:5px 9px;margin:6px 6px 0 0;border-radius:999px;background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.12);font-size:11px}
    @media (max-width:800px){.iw-title{font-size:23px}.block-container{padding-left:1rem;padding-right:1rem}.iw-copy{font-size:12px}}
    </style><div class="iw-hero"><div class="iw-chip">INDUSTRIAL WORKBOOK</div><div class="iw-chip">EXCEL INTEROPERABLE</div><div class="iw-chip">DIGITAL THREAD AWARE</div><div class="iw-title">Work the way engineers already work.</div><div class="iw-copy">Editable sheets → formulas → data preparation → instant analysis → engineering workflows → governed evidence.</div></div>""",unsafe_allow_html=True)

    current_sheet=st.selectbox("Sheet",list(wb.keys()),key="industrial_workbook_sheet")
    st.caption("Excel/CSV import is optional — the workbook tools are available immediately with the built-in workspace.")
    c1,c2,c3,c4,c5,c6=st.columns(6)
    uploaded=c1.file_uploader(
        "Import raw workbook / data",
        type=["xlsx","xlsm","xls","csv","tsv","txt"],
        key="industrial_workbook_upload_v2",
        help="Imports are passed through the governed Excel Intelligence cleaning + structure pipeline before entering the workbook."
    )
    if c2.button("➕ Sheet",width="stretch"):
        name=f"Sheet{len(wb)+1}"; wb[name]=pd.DataFrame({"Value":[None]}); formulas[name]={}; st.rerun()
    if c3.button("↶ Undo",disabled=not st.session_state["industrial_workbook_undo"],width="stretch"):
        snap=st.session_state["industrial_workbook_undo"].pop(); st.session_state["industrial_workbook_redo"].append({k:v.copy(deep=True) for k,v in wb.items()})
        wb.clear(); wb.update({k:v.copy(deep=True) for k,v in snap.items()}); st.rerun()
    if c4.button("↷ Redo",disabled=not st.session_state["industrial_workbook_redo"],width="stretch"):
        snap=st.session_state["industrial_workbook_redo"].pop(); st.session_state["industrial_workbook_undo"].append({k:v.copy(deep=True) for k,v in wb.items()})
        wb.clear(); wb.update({k:v.copy(deep=True) for k,v in snap.items()}); st.rerun()
    if c5.button("💾 Save",type="primary",width="stretch"):
        try:
            wid=save_workbook(wb,formulas,st.session_state.get("industrial_workbook_semantic_map",{}),f"Shoir-IE Workbook · {current_sheet}",st.session_state.get("industrial_workbook_id"),variables=variables)
            st.session_state["industrial_workbook_id"]=wid; st.success(f"Saved workbook {wid}.")
        except Exception as exc: st.error(f"Workbook save failed: {exc}")
    saved=list_saved_workbooks()
    if c6.button("📂 Load saved",width="stretch"): st.session_state["industrial_workbook_show_saved"]=True

    if uploaded is not None:
        try:
            upload_sig = hashlib.sha256(uploaded.getvalue()).hexdigest()
            if upload_sig != st.session_state.get("industrial_workbook_last_upload_signature"):
                from shoir_excel_studio import import_notes, process_uploaded_workbook
                processed=process_uploaded_workbook(uploaded.getvalue(),uploaded.name,make_files=False)
                loaded=processed.get("cleaned_sheets") or processed.get("raw_sheets") or {}
                if not loaded:
                    raise ValueError("The imported file contained no usable tables.")
                st.session_state["industrial_workbook_undo"].append({k: v.copy(deep=True) for k,v in wb.items()})
                st.session_state["industrial_workbook_undo"]=st.session_state["industrial_workbook_undo"][-20:]
                wb.clear(); wb.update({k: v.copy(deep=True) for k,v in loaded.items()})
                first_sheet=next((name for name,frame in wb.items() if not frame.empty),next(iter(wb)))
                remember_workbook_file(st.session_state,str(uploaded.name),upload_sig,wb)
                activate_dataset(st.session_state,wb[first_sheet],source=str(uploaded.name),sheet=str(first_sheet),file_hash=upload_sig,source_key="upload")
                st.session_state[FORMULA_STATE_KEY]={k:{} for k in wb}
                st.session_state["industrial_workbook_redo"].clear()
                st.session_state["industrial_workbook_last_upload_signature"]=upload_sig
                st.session_state["industrial_workbook_import_notes"]=[f"{sheet}: {line}" for sheet,steps in (processed.get("audits") or {}).items() for line in import_notes(steps)]
                st.rerun()
        except Exception as exc: st.error(f"Excel import failed: {exc}")
        for line in st.session_state.get("industrial_workbook_import_notes") or []: st.warning(line)

    if st.session_state.pop("industrial_workbook_show_saved",False):
        st.markdown("### Saved workbooks in this workspace")
        if saved.empty: st.info("No saved workbooks yet.")
        else:
            labels=saved["ID"].tolist(); choice=st.selectbox("Saved workbook",labels,format_func=lambda x:saved.loc[saved["ID"].eq(x),"Name"].iloc[0],key="industrial_workbook_saved_choice")
            if st.button("Open saved workbook",type="primary",key="industrial_workbook_open_saved"):
                try:
                    loaded_wb,loaded_formulas,semantic=load_workbook(choice); loaded_variables=load_workbook_variables(choice); st.session_state[WORKBOOK_STATE_KEY]=loaded_wb; st.session_state[FORMULA_STATE_KEY]=loaded_formulas
                    st.session_state["industrial_workbook_semantic_map"]=semantic; st.session_state["industrial_workbook_variables"]=loaded_variables; st.session_state["industrial_workbook_id"]=choice; shoir_notices.success("Workbook loaded."); st.rerun()
                except Exception as exc: st.error(f"Workbook load failed: {exc}")

    wb=st.session_state[WORKBOOK_STATE_KEY]; formulas=st.session_state[FORMULA_STATE_KEY]
    current_sheet=st.selectbox("Active sheet",list(wb.keys()),index=min(list(wb.keys()).index(current_sheet),len(wb)-1),key="industrial_workbook_active_sheet")
    current=wb[current_sheet]
    if note:=example_rows_note(current):
        st.warning(f"Sample data: {note} Replace them before you use a result.")
    workbook_health=validate_workbook(wb)
    formula_count=sum(len(v) for v in formulas.values())
    semantic_count=sum(len(v) for v in st.session_state.get("industrial_workbook_semantic_map",{}).values() if isinstance(v,dict))
    k1,k2,k3,k4,k5=st.columns(5)
    k1.metric("Sheets",f"{len(wb):,}"); k2.metric("Rows",f"{workbook_health['rows']:,}"); k3.metric("Data health",f"{workbook_health['health']:.1f}%")
    k4.metric("Formula cells",f"{formula_count:,}"); k5.metric("Semantic mappings",f"{semantic_count:,}")
    a1,a2,a3,a4=st.columns(4)
    if a1.button("✅ Validate & recalculate",type="primary",width="stretch",key="iw_validate_recalculate"):
        try:
            recalculated,audit=evaluate_workbook_formulas(wb,formulas,variables=variables)
            st.session_state[WORKBOOK_STATE_KEY]=recalculated
            st.session_state["industrial_workbook_formula_audit_df"]=audit
            shoir_notices.success("Workbook recalculated and validation refreshed.")
            st.rerun()
        except Exception as exc:
            st.error(f"Workbook recalculation failed: {exc}")
    if a2.button("💾 Save checkpoint",width="stretch",key="iw_save_checkpoint"):
        try:
            wid=save_workbook(wb,formulas,st.session_state.get("industrial_workbook_semantic_map",{}),f"Shoir-IE Workbook · {current_sheet}",st.session_state.get("industrial_workbook_id"),variables=variables,version_label="Checkpoint")
            st.session_state["industrial_workbook_id"]=wid
            st.success(f"Checkpoint saved · {wid}")
        except Exception as exc:
            st.error(f"Checkpoint failed: {exc}")
    verified_xlsx=_serialize_workbook(wb,formulas,st.session_state.get("industrial_workbook_semantic_map",{}),variables)
    verified_bundle=_build_workbook_evidence_bundle(wb,formulas,st.session_state.get("industrial_workbook_semantic_map",{}),variables)
    a3.download_button("📥 Verified Excel",verified_xlsx,file_name=f"shoir_ie_{_slug(current_sheet)}_workbook.xlsx",mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",width="stretch",key="iw_verified_xlsx")
    a4.download_button("📦 Evidence ZIP",verified_bundle,file_name=f"shoir_ie_{_slug(current_sheet)}_evidence.zip",mime="application/zip",width="stretch",key="iw_verified_zip")
    if len(wb)>1:
        with st.expander("🔗 Links between sheets"):
            st.caption("Compares the sheets that name the same machines, products, orders, suppliers, customers, sites, materials or persons. Each pair is compared both ways: a machine on the orders that is missing on the machine list is worth a look, a machine without an order may be normal. The columns are recognised by their names, and nothing is changed. Press the button again after a change.")
            if st.button("Compare the sheets",key="iw_compare_sheets"):
                from shoir_data_dictionary import links_between
                links,left_out=links_between(wb)
                if len(links): st.dataframe(links,width="stretch",hide_index=True)
                else: st.info("No two sheets could be compared.")
                if left_out: st.text("Not compared:\n"+"\n".join(left_out[:20]))
    tabs=st.tabs(["📊 Workbook","⚡ Instant Analyze","🔧 Query Studio","🧰 Templates","🧬 Semantic Thread","🤖 Copilot Edit","🎓 Learn & Extend"])

    with tabs[0]:
        st.caption(f"{current_sheet} · {len(current):,} rows × {len(current.columns):,} columns")
        edited=keeping_editor(current,num_rows="dynamic",width="stretch",hide_index=True,key=f"industrial_workbook_editor_{_slug(current_sheet)}")
        if not edited.equals(current):
            st.session_state["industrial_workbook_undo"].append({k:v.copy(deep=True) for k,v in wb.items()}); st.session_state["industrial_workbook_redo"].clear(); wb[current_sheet]=edited.copy(deep=True)
        f1,f2,f3=st.columns([1,4,1]); formula_cell=f1.text_input("Cell",value="E2",key="industrial_workbook_formula_cell")
        formula_value=f2.text_input("Formula",placeholder="=B2*C2  |  =SUM(D2:D5)  |  ='Sheet 2'!A2",key="industrial_workbook_formula_value")
        if f3.button("Apply formula",type="primary",key="industrial_workbook_apply_formula"):
            try:
                _cell_parts(formula_cell); formulas.setdefault(current_sheet,{})[formula_cell.upper()]=formula_value
                recalculated,audit=evaluate_workbook_formulas(wb,formulas,variables=variables); st.session_state[WORKBOOK_STATE_KEY]=recalculated; wb=recalculated
                st.session_state["industrial_workbook_formula_audit_df"]=audit; st.success(f"Formula applied to {current_sheet}!{formula_cell.upper()}.")
            except Exception as exc: st.error(f"Formula error: {plain_reason(exc)}")
        if formulas.get(current_sheet):
            with st.expander("Formula register"):
                st.dataframe(pd.DataFrame([{"Cell":c,"Formula":v} for c,v in formulas[current_sheet].items()]),width="stretch",hide_index=True)
        with st.expander("💬 Cell comments & version history", expanded=False):
            cc1,cc2,cc3=st.columns([1,1,2])
            comment_cell=cc1.text_input("Cell", value="A2", key="iw_comment_cell")
            with cc2:
                st.caption("Comments are workspace-scoped and retained with the workbook history.")
            comment_text=cc3.text_input("Comment", key="iw_comment_text", placeholder="Explain an assumption, review note, or decision context…")
            if st.button("➕ Add comment", key="iw_add_comment"):
                try:
                    if not st.session_state.get("industrial_workbook_id"):
                        raise ValueError("Save the workbook once before attaching comments.")
                    save_workbook_comment(st.session_state["industrial_workbook_id"],current_sheet,comment_cell,comment_text)
                    st.success("Comment added.")
                except Exception as exc:
                    st.warning(f"Comment could not be added: {exc}")
            wid=st.session_state.get("industrial_workbook_id")
            if wid:
                comments=list_workbook_comments(wid)
                versions=list_workbook_versions(wid)
                if not comments.empty:
                    st.markdown("#### Comments")
                    st.dataframe(comments,width="stretch",hide_index=True)
                if not versions.empty:
                    st.markdown("#### Version history")
                    st.dataframe(versions,width="stretch",hide_index=True)
                    version_options=[int(v) for v in versions["Version"].tolist()]
                    selected_version=st.selectbox("Version to restore",version_options,key="iw_version_restore_select")
                    if st.button("↩ Restore selected version as new current version",key="iw_restore_version"):
                        try:
                            restored_wb,restored_formulas,restored_semantic=load_workbook_version(wid,selected_version)
                            restored_variables=load_workbook_version_variables(wid,selected_version)
                            st.session_state[WORKBOOK_STATE_KEY]=restored_wb
                            st.session_state[FORMULA_STATE_KEY]=restored_formulas
                            st.session_state["industrial_workbook_semantic_map"]=restored_semantic
                            st.session_state["industrial_workbook_variables"]=restored_variables
                            save_workbook(
                                restored_wb,
                                restored_formulas,
                                restored_semantic,
                                f"Shoir-IE Workbook · restored v{selected_version}",
                                wid,
                                variables=restored_variables,
                                version_label=f"Restored from v{selected_version}",
                            )
                            shoir_notices.success(f"Version {selected_version} restored as the new current workbook state.")
                            st.rerun()
                        except Exception as exc:
                            st.warning(f"Version restore failed: {exc}")
                st.markdown("#### Scenario branch")
                branch_name=st.text_input("Branch name",placeholder="e.g. Demand +5%",key="iw_branch_name")
                if st.button("🌿 Create scenario branch",key="iw_branch_create"):
                    try:
                        from shoir_adoption_engine import create_scenario_branch
                        branch_id=create_scenario_branch(st.session_state["industrial_workbook_id"],branch_name)
                        shoir_notices.success(f"Scenario branch created: {branch_id}")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Scenario branch could not be created: {plain_reason(exc)}")
        u1,u2,u3,u4=st.columns(4); value=u1.number_input("Convert value",value=1.0,key="iw_unit_value"); fr=u2.text_input("From unit",value="min",key="iw_unit_from"); to=u3.text_input("To unit",value="h",key="iw_unit_to")
        if u4.button("Convert",key="iw_convert_unit"):
            try: st.metric("Converted",f"{convert_units(value,fr,to):,.6g} {to}")
            except Exception as exc: st.warning(f"Unit conversion not available: {exc}")
        if not st.session_state["industrial_workbook_formula_audit_df"].empty: st.dataframe(st.session_state["industrial_workbook_formula_audit_df"],width="stretch",hide_index=True)
        with st.expander("📐 Named engineering variables", expanded=False):
            variable_editor=st.data_editor(
                pd.DataFrame([
                    {
                        "Name": k,
                        "Value": v.get("value", v) if isinstance(v, dict) else v,
                        "Unit": v.get("unit", "") if isinstance(v, dict) else "",
                        "Description": v.get("description", "") if isinstance(v, dict) else "",
                    }
                    for k,v in variables.items()
                ]),
                num_rows="dynamic",
                width="stretch",
                hide_index=True,
                key="iw_variables_editor",
            )
            if st.button("💾 Save named variables",key="iw_variables_save"):
                updated_variables={}
                for rec in variable_editor.fillna("").to_dict("records"):
                    name=str(rec.get("Name","")).strip()
                    if not name:
                        continue
                    raw_value=rec.get("Value")
                    try:
                        value=float(raw_value)
                    except (TypeError,ValueError):
                        value=raw_value
                    updated_variables[name]={
                        "value": value,
                        "unit": str(rec.get("Unit","")),
                        "description": str(rec.get("Description",""))[:300],
                    }
                variables.clear()
                variables.update(updated_variables)
                st.session_state["industrial_workbook_variables"]=variables
                st.success(f"Saved {len(variables):,} named variable(s). They can be referenced directly in formulas.")

    with tabs[1]:
        profile=instant_analyze(current); health=validate_workbook({current_sheet:current}); runtime=instant_runtime_profile(current)
        a1,a2,a3,a4=st.columns(4); a1.metric("Rows",f"{len(current):,}"); a2.metric("Columns",f"{len(current.columns):,}"); a3.metric("Data health",f"{health['health']:.1f}%"); a4.metric("Execution mode",runtime["mode"])
        st.dataframe(profile["profile"],width="stretch",hide_index=True); st.markdown("#### What to analyze next")
        for item in profile["recommendations"]: st.write("✓ "+item)
        if profile["figure"] is not None: st.plotly_chart(profile["figure"],width="stretch",config={"displayModeBar":False})
        numeric_cols=[str(col) for col in current.columns if pd.api.types.is_numeric_dtype(current[col])]
        if numeric_cols:
            with st.expander("🎨 Conditional formatting", expanded=False):
                cf_col=st.selectbox("Metric",numeric_cols,key=f"iw_cf_col_{_slug(current_sheet)}")
                low_col,high_col=st.columns(2)
                low_enabled=low_col.checkbox("Flag below",key=f"iw_cf_low_enabled_{_slug(current_sheet)}")
                high_enabled=high_col.checkbox("Flag above",key=f"iw_cf_high_enabled_{_slug(current_sheet)}")
                low=low_col.number_input("Lower threshold",value=0.0,key=f"iw_cf_low_{_slug(current_sheet)}") if low_enabled else None
                high=high_col.number_input("Upper threshold",value=100.0,key=f"iw_cf_high_{_slug(current_sheet)}") if high_enabled else None
                try:
                    from shoir_adoption_engine import conditional_format_dataframe
                    st.dataframe(conditional_format_dataframe(current,cf_col,low,high),width="stretch",hide_index=True)
                    st.caption("Formatting is a presentation layer; source values remain unchanged.")
                except Exception as exc:
                    st.warning(f"Conditional formatting preview unavailable: {plain_reason(exc)}")
        st.session_state["industrial_workbook_analysis_df"]=profile["profile"]

    with tabs[2]:
        st.markdown("### Power Query-style pipeline"); st.caption("Build a repeatable sequence: select → rename → filter → clean → calculate → group → sort.")
        cols=list(map(str,current.columns)); step_type=st.selectbox("Add step",["select","rename","filter","fill_missing","cast_numeric","drop_duplicates","sort","add_formula","groupby","pivot"],key="iw_query_type"); params:dict[str,Any]={}
        if step_type=="select": params["columns"]=st.multiselect("Columns",cols,default=cols,key="iw_query_select")
        elif step_type=="rename":
            q1,q2=st.columns(2); params["source"]=q1.selectbox("Source",cols,key="iw_query_rename_source"); params["target"]=q2.text_input("Target",key="iw_query_rename_target")
        elif step_type=="filter":
            q1,q2,q3=st.columns(3); params["column"]=q1.selectbox("Column",cols,key="iw_query_filter_col"); params["op"]=q2.selectbox("Operator",["==","!=",">=", "<=",">","<","contains"],key="iw_query_filter_op"); params["value"]=q3.text_input("Value",key="iw_query_filter_value")
        elif step_type in {"fill_missing","cast_numeric","sort"}:
            params["column"]=st.selectbox("Column",cols,key=f"iw_query_{step_type}_col")
            if step_type=="fill_missing": params["value"]=st.text_input("Fill with",value="0",key="iw_query_fill")
            if step_type=="sort": params["descending"]=st.checkbox("Descending",key="iw_query_desc")
        elif step_type=="drop_duplicates": params["columns"]=st.multiselect("Duplicate key columns (blank = all)",cols,key="iw_query_dupes")
        elif step_type=="add_formula":
            q1,q2=st.columns(2); params["target"]=q1.text_input("New column",key="iw_query_formula_target"); params["expression"]=q2.text_input("Expression",placeholder="Quantity * UnitCost",key="iw_query_formula_expr")
        elif step_type=="groupby":
            q1,q2,q3=st.columns(3); params["columns"]=q1.multiselect("Group columns",cols,key="iw_query_group_cols"); params["value_column"]=q2.selectbox("Value",cols,key="iw_query_group_value"); params["aggregation"]=q3.selectbox("Aggregation",["sum","mean","median","count","min","max","std"],key="iw_query_group_agg")
        elif step_type=="pivot":
            q1,q2,q3=st.columns(3)
            params["index"]=q1.multiselect("Pivot rows",cols,default=cols[:1],key="iw_query_pivot_index")
            pivot_col=q2.selectbox("Pivot columns",["(none)"]+cols,key="iw_query_pivot_columns")
            params["columns"]=None if pivot_col=="(none)" else pivot_col
            params["values"]=q3.selectbox("Pivot values",cols,key="iw_query_pivot_values")
            params["aggregation"]=st.selectbox("Pivot aggregation",["sum","mean","median","count","min","max","std"],key="iw_query_pivot_agg")
        b1,b2,b3=st.columns(3)
        if b1.button("➕ Add step",type="primary",key="iw_query_add_step"):
            try: apply_query_pipeline(current,[params|{"type":step_type}]); st.session_state["industrial_workbook_query_steps"].append(params|{"type":step_type}); st.success("Step added.")
            except Exception as exc: st.error(f"Step rejected: {exc}")
        if b2.button("▶ Run pipeline",key="iw_query_run"):
            try:
                result=apply_query_pipeline(current,st.session_state["industrial_workbook_query_steps"]); st.session_state["industrial_workbook_query_result_df"]=result; st.success(f"Pipeline produced {len(result):,} row(s) × {len(result.columns):,} column(s).")
            except Exception as exc: st.error(f"Pipeline execution failed: {exc}")
        if b3.button("🧹 Clear steps",key="iw_query_clear"): st.session_state["industrial_workbook_query_steps"]=[]; st.session_state["industrial_workbook_query_result_df"]=pd.DataFrame()
        if st.session_state["industrial_workbook_query_steps"]: st.dataframe(pd.DataFrame(st.session_state["industrial_workbook_query_steps"]),width="stretch",hide_index=True)
        result=st.session_state["industrial_workbook_query_result_df"]
        if not result.empty:
            st.dataframe(result,width="stretch",hide_index=True)
            nums=[c for c in result.columns if pd.api.types.is_numeric_dtype(result[c])]
            if nums: st.plotly_chart(px.histogram(result,x=nums[0],title=f"Query Result · {nums[0]}"),width="stretch",config={"displayModeBar":False})
            qa,qb,qc=st.columns(3)
            if qa.button("↪ Apply result to current sheet",type="primary",width="stretch",key="iw_query_apply_result"):
                prior={k:v.copy(deep=True) for k,v in wb.items()}
                st.session_state["industrial_workbook_undo"].append(prior)
                st.session_state["industrial_workbook_redo"].clear()
                wb[current_sheet]=result.copy(deep=True)
                st.session_state[WORKBOOK_STATE_KEY]=wb
                shoir_notices.success(f"Applied pipeline result to {current_sheet}."); st.rerun()
            if qb.button("➕ Add result as new sheet",width="stretch",key="iw_query_add_sheet"):
                prior={k:v.copy(deep=True) for k,v in wb.items()}
                st.session_state["industrial_workbook_undo"].append(prior)
                st.session_state["industrial_workbook_redo"].clear()
                name=f"Query Result {len(wb)+1}"
                wb[name]=result.copy(deep=True); formulas[name]={}
                st.session_state[WORKBOOK_STATE_KEY]=wb
                shoir_notices.success(f"Created {name}."); st.rerun()
            if qc.button("💾 Save pipeline",key="iw_query_save"):
                try: pid=save_query_pipeline("Industrial Query Pipeline",current_sheet,st.session_state["industrial_workbook_query_steps"]); st.success(f"Saved pipeline {pid}.")
                except Exception as exc: st.error(f"Pipeline save failed: {exc}")

    with tabs[3]:
        st.markdown("### Template Marketplace"); templates=list_templates()
        if not templates.empty:
            choice=st.selectbox("Template",templates["ID"].tolist(),format_func=lambda x:templates.loc[templates["ID"].eq(x),"Name"].iloc[0],key="iw_template_choice"); chosen=templates.loc[templates["ID"].eq(choice)].iloc[0]
            st.caption(f"{chosen['Category']} · {chosen['Description']}")
            if st.button("Use template in current workbook",type="primary",key="iw_template_use"):
                try:
                    name,template_wb=load_template(choice); st.session_state["industrial_workbook_undo"].append({k:v.copy(deep=True) for k,v in wb.items()})
                    st.session_state[WORKBOOK_STATE_KEY]=template_wb; st.session_state[FORMULA_STATE_KEY]={k:{} for k in template_wb}; shoir_notices.success(f"Loaded {name}."); st.rerun()
                except Exception as exc: st.error(f"Template load failed: {exc}")
        st.markdown("#### Publish a reusable workspace template"); p1,p2=st.columns(2); template_name=p1.text_input("Template name",key="iw_template_name"); template_category=p2.text_input("Category",value="Engineering",key="iw_template_category")
        desc=st.text_input("Description",key="iw_template_desc")
        if st.button("Publish to workspace library",key="iw_template_publish"):
            try:
                if not template_name.strip(): raise ValueError("Template name is required.")
                tid=save_template(template_name,template_category,desc,wb); st.success(f"Template {tid} published to this workspace's library.")
            except Exception as exc: st.error(f"Template publication failed: {exc}")
        st.info("The workspace library is persistent per configured Shoir-IE workspace. A shared/public marketplace requires the durable backend and explicit publication controls.")

    with tabs[4]:
        st.markdown("### Industrial Semantic / Ontology Layer")
        st.caption("This reuses the Digital Thread vocabulary; it does not create a second ontology.")
        inferred=infer_semantic_roles(current)
        st.dataframe(inferred,width="stretch",hide_index=True)
        overrides=st.session_state.get("industrial_workbook_semantic_map",{}).get(current_sheet,{})
        selected_roles={}
        for col in current.columns:
            suggested=str(inferred.loc[inferred["Column"].eq(str(col)),"Suggested Role"].iloc[0])
            default=overrides.get(str(col),suggested)
            selected_roles[str(col)]=st.selectbox(
                str(col),CANONICAL_TYPES,
                index=CANONICAL_TYPES.index(default) if default in CANONICAL_TYPES else 0,
                key=f"iw_sem_{_slug(current_sheet)}_{_slug(str(col))}",
            )
        if st.button("💾 Apply semantic mapping",key="iw_semantic_apply"):
            st.session_state["industrial_workbook_semantic_map"][current_sheet]=selected_roles
            st.session_state["industrial_workbook_semantic_map_df"]=pd.DataFrame([
                {"Sheet":current_sheet,"Column":col,"Role":role} for col,role in selected_roles.items()
            ])
            try:
                st.session_state["industrial_workbook_current_df"]=current.copy(deep=True)
                from shoir_digital_thread import sync_workspace_to_thread
                sync_workspace_to_thread(username,active_module="Industrial Workbook")
                st.success("Semantic mapping saved and sent through the existing Digital Thread synchronization path.")
            except Exception as exc:
                st.warning(f"Semantic mapping saved locally; Digital Thread synchronization needs attention: {exc}")
        semantic_df=st.session_state.get("industrial_workbook_semantic_map_df",pd.DataFrame())
        if isinstance(semantic_df,pd.DataFrame) and not semantic_df.empty:
            st.dataframe(semantic_df,width="stretch",hide_index=True)
            rel=semantic_relationships(semantic_df.rename(columns={"Role":"Suggested Role"}),current_sheet)
            if not rel.empty:
                st.markdown("#### Traceability relationships")
                st.dataframe(rel,width="stretch",hide_index=True)

    with tabs[5]:
        st.markdown("### Copilot direct editing")
        st.caption("Edits are deterministic and transparent. The governed Copilot remains responsible for planning and approval-gated actions.")
        prompt=st.text_input("Tell the workbook what to change",placeholder="Add column Total = Quantity * UnitCost",key="iw_copilot_edit_prompt")
        if st.button("✨ Apply safe edit",type="primary",key="iw_copilot_apply"):
            try:
                prior={k:v.copy(deep=True) for k,v in wb.items()}
                updated,message=_copilot_edit(prompt,wb,current_sheet)
                st.session_state["industrial_workbook_undo"].append(prior)
                st.session_state["industrial_workbook_undo"]=st.session_state["industrial_workbook_undo"][-20:]
                st.session_state["industrial_workbook_redo"].clear()
                st.session_state[WORKBOOK_STATE_KEY]=updated
                shoir_notices.success(message)
                st.rerun()
            except Exception as exc:
                st.error(f"Copilot edit was not applied: {exc}")
        st.caption("Examples: rename column Unit Cost to UnitCost · sort by Total Cost descending · fill missing Quantity with 0 · filter Quantity > 10 · add column ExtendedCost = Quantity * Unit Cost.")
        st.info("Multi-step analytical requests continue through the existing governed Advanced Engineering Copilot and its approval gates.")

    with tabs[6]:
        st.markdown("### Learn & Extend")
        st.dataframe(pd.DataFrame([
            {"Topic":"Workbook basics","What to do":"Import, edit, save, and export an engineering workbook."},
            {"Topic":"Formula engine","What to do":"Use =B2*C2, =SUM(D2:D10), =IF(B2>0,1,0), and cross-sheet references."},
            {"Topic":"Units","What to do":"Convert common engineering units with explicit from/to units before mixing measurements."},
            {"Topic":"Query Studio","What to do":"Build a repeatable data-preparation and aggregation pipeline."},
            {"Topic":"Semantic mapping","What to do":"Map columns into the same canonical vocabulary used by the Digital Thread."},
            {"Topic":"Templates","What to do":"Start from a reusable engineering pattern and publish it to the workspace library."},
            {"Topic":"Extensions","What to do":"Register a WorkbookExtension through the existing Shoir-IE plugin registry."},
            {"Topic":"Industrial formulas","What to do":"Use the shared OEE, TAKTTIME, LITTLELAW, CPK, PPK, EOQ, SAFETYSTOCK, NPV, CO2E, CONVERT, MTBF, MTTR, UTILIZATION, FPY, DPMO, PERCENTCHANGE, CAPACITY and YIELD functions."},
            {"Topic":"Industrial Pivot","What to do":"Summarize plant, line, machine, product or order measures using a multi-dimensional pivot view."},
            {"Topic":"Shoir Script","What to do":"Use deterministic workbook automation from Industrial Home; executable Python is not accepted."},
            {"Topic":"Trust & Explain","What to do":"Use the dependency graph and Explain This Number workflow to trace formulas and assumptions."},
        ]),width="stretch",hide_index=True)
        st.markdown("### Formula reference")
        st.dataframe(pd.DataFrame([
            {"Function":"SUM","Example":"=SUM(D2:D10)","Purpose":"Total"},
            {"Function":"AVERAGE","Example":"=AVERAGE(B2:B10)","Purpose":"Mean"},
            {"Function":"IF","Example":'=IF(B2>10,"High","Low")',"Purpose":"Conditional logic"},
            {"Function":"ROUND","Example":"=ROUND(B2,2)","Purpose":"Rounding"},
            {"Function":"ABS","Example":"=ABS(B2)","Purpose":"Absolute value"},
            {"Function":"SQRT","Example":"=SQRT(B2)","Purpose":"Square root"},
            {"Function":"POWER","Example":"=POWER(B2,2)","Purpose":"Exponentiation"},
            {"Function":"OEE","Example":"=OEE(B2,C2,D2)","Purpose":"Availability × Performance × Quality, as a fraction. Enter all three as fractions or all three as percentages"},
            {"Function":"TAKT_TIME","Example":"=TAKT_TIME(B2,C2)","Purpose":"Available time ÷ demand"},
            {"Function":"LITTLE_LAW","Example":"=LITTLE_LAW(B2,C2)","Purpose":"Flow rate × flow time"},
            {"Function":"CPK","Example":"=CPK(B2,C2,D2,E2)","Purpose":"Capability from mean, standard deviation, LSL and USL. Use the within-subgroup standard deviation; the overall one gives Ppk"},
            {"Function":"EOQ","Example":"=EOQ(B2,C2,D2)","Purpose":"Economic order quantity"},
            {"Function":"SERVICE_LEVEL","Example":"=SERVICE_LEVEL(B2,C2)","Purpose":"On-time ÷ total"},
            {"Function":"CO2E","Example":"=CO2E(B2,C2)","Purpose":"Activity × emission factor"},
            {"Function":"CONVERT","Example":'=CONVERT(B2,"min","h")',"Purpose":"Dimension-checked unit conversion"},
            {"Function":"NPV","Example":"=NPV(B2,C2:C6)","Purpose":"Present value, as in Excel: the first cash flow is one period from now. Add an amount paid today separately"},
            {"Function":"CAPEX_NPV","Example":"=CAPEX_NPV(B2,C2,C3:C7)","Purpose":"NPV of the later cash flows minus the CAPEX paid today"},
            {"Function":"FORECAST_DEMAND","Example":"=FORECAST_DEMAND(B2:B13,1)","Purpose":"Straight-line trend forecast. The second value is the number of periods ahead (1 to 24)"},
            {"Function":"CAPACITY_GAP","Example":"=CAPACITY_GAP(B2,C2)","Purpose":"Capacity minus demand"},
        ]),width="stretch",hide_index=True)
        try:
            from shoir_adoption_engine import formula_library_frame
            st.markdown("### Shared industrial formula library")
            st.dataframe(formula_library_frame(),width="stretch",hide_index=True)
        except Exception as exc:
            st.caption(f"Engineering formula library metadata unavailable: {type(exc).__name__}: {exc}")
        st.markdown("### Safe automation reference")
        st.code('load("Sheet1")\nadd_column("Extended Cost","Quantity * Unit Cost")\nanalyze()', language="text")
        exts=list_workbook_extensions()
        st.markdown("### Developer extension SDK")
        st.dataframe(pd.DataFrame([
            {"Name":x.name,"Version":x.version,"Category":x.category,"Description":x.description,"Executable":bool(x.transform)}
            for x in exts
        ]) if exts else pd.DataFrame([{"Name":"No extensions installed","Executable":False}]),
        width="stretch",hide_index=True)
        st.markdown("### Excel interoperability & product shell")
        st.write("Import/export uses the existing Shoir-IE Excel pipeline. The responsive workbook UI is browser-first, and the companion Office add-in scaffold in excel_addin/ can connect to a configured Shoir-IE API host.")
        st.caption("Large-data mode is explicit: interactive cell editing remains in-memory, while vectorized and chunked CSV primitives provide a path for larger datasets without changing the workbook contract.")

    st.session_state["industrial_workbook_current_df"]=wb[current_sheet].copy(deep=True)
    st.session_state["industrial_workbook_query_result_df"]=st.session_state.get("industrial_workbook_query_result_df",pd.DataFrame())
    with st.expander("🔎 Workbook health & readiness",expanded=False):
        st.dataframe(workbook_health["sheet_summary"],width="stretch",hide_index=True)
        if workbook_health["health"] < 90:
            st.warning("Review missing or duplicate data before using this workbook as decision evidence.")
        else:
            st.success("Workbook structure is currently ready for governed analysis.")
    try:
        export_payload=_serialize_workbook(wb,formulas,st.session_state.get("industrial_workbook_semantic_map",{}),variables)
        st.download_button("⬇️ Export current workbook (.xlsx)",data=export_payload,
                           file_name=f"{_slug('Shoir-IE-' + current_sheet)}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           width="stretch",key="industrial_workbook_export_xlsx")
    except Exception as exc:
        st.warning(f"Workbook export is temporarily unavailable: {exc}")
    try:
        fingerprint_payload=json.dumps({
            "sheets":{str(k):hashlib.sha256(v.to_csv(index=False).encode("utf-8")).hexdigest() for k,v in wb.items()},
            "formulas":formulas,"semantic":st.session_state.get("industrial_workbook_semantic_map",{}),"variables":variables
        },sort_keys=True,default=str).encode("utf-8")
        fingerprint=hashlib.sha256(fingerprint_payload).hexdigest()
        if fingerprint != st.session_state.get("industrial_workbook_last_autosave_fingerprint"):
            wid=save_workbook(wb,formulas,st.session_state.get("industrial_workbook_semantic_map",{}),
                              f"Shoir-IE Workbook · {current_sheet}",st.session_state.get("industrial_workbook_id"),variables=variables)
            st.session_state["industrial_workbook_id"]=wid
            st.session_state["industrial_workbook_last_autosave_fingerprint"]=fingerprint
    except Exception:
        pass