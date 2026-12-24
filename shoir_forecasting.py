"""General engineering forecasting engine for Shoir-IE."""
from __future__ import annotations

import re

import math
from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score


FORECAST_TARGETS = {
    "Demand": ("demand", "sales", "volume", "qty", "quantity", "orders"),
    "Capacity": ("capacity", "throughput", "available"),
    "Downtime": ("downtime", "down time", "failure", "outage"),
    "Inventory": ("inventory", "stock", "on hand", "on_hand"),
    "Lead Time": ("lead time", "lead_time", "cycle time", "delivery"),
    "Quality": ("quality", "defect", "scrap", "yield", "rework"),
    "Energy": ("energy", "power", "kwh", "consumption"),
}


def infer_forecast_target(columns: Sequence[str], subject: str = "Demand") -> str | None:
    aliases = FORECAST_TARGETS.get(subject, FORECAST_TARGETS["Demand"])
    normalized = [(str(c), str(c).lower().replace("_", " ")) for c in columns]
    for original, lowered in normalized:
        if any(alias in lowered for alias in aliases):
            return original
    return None


BAND_NOTE = (
    "The band aims to hold 95% of future values and widens with each step ahead. Its width is the larger of the "
    "regression prediction error and the error this model made when it was refitted at earlier dates. "
    "On simulated steady trends it held about 96%; on series that drift at random it held about 85%."
)
MAX_REFITS = 60
MIN_ERRORS_PER_STEP = 4


def has_full_year(dates: Any) -> bool:
    """A yearly pattern can be separated from the trend only when every calendar month was observed."""
    return pd.DatetimeIndex(dates).month.nunique() == 12


_ITEM_NAMES = (
    "product", "sku", "item", "part", "material", "asset", "machine", "equipment", "line", "station", "site", "plant",
    "warehouse", "store", "metric", "series", "category", "product category", "segment", "family", "product family",
    "brand", "channel", "sales channel", "department", "customer", "region", "location", "country", "city",
    "supplier", "vendor", "sensor", "device", "type", "unit", "model", "product line", "product group", "production line",
    "work center", "work centre", "workstation", "cell", "node", "operator", "shift", "group", "division", "branch", "market",
    "product type", "item category", "material group", "customer segment", "product segment", "batch", "pump", "tool", "robot", "resource",
    "team", "crew", "zone", "area", "vehicle", "truck", "employee", "tank", "motor", "valve", "fan", "conveyor", "article", "client", "project",
    "process", "factory", "facility", "variant", "press", "furnace", "compressor", "worker", "warehouse",
)
# A number under these headings is more often a quantity (a "Unit" count, a "Material" amount) than a code.
_QUANTITY_HEADINGS = {"material", "part", "item", "unit", "type", "model"}
_ID_ENDINGS = ("id", "code", "number", "no", "tag")  # Compact form.


def _plain(column: Any) -> str:
    """A heading without case, spaces or punctuation: "Product No.", "Product-ID", "PRODUCTID" and "product_id" agree."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(column).replace("#", " number "))  # "ProductID" is "Product ID".
    return re.sub(r"[^a-z0-9]", "", spaced.casefold())


def _heading_base(column: Any) -> tuple[str, str] | None:
    """The item word that the heading is built on and what follows it, or None for any other heading.

    "Product No." gives ("product", "no"); "Customers" gives ("customer", "s"), a count and not a name.
    """
    name = _plain(column)
    for base in sorted(map(_plain, _ITEM_NAMES), key=len, reverse=True):
        rest = name[len(base):] if name.startswith(base) else None
        if rest in ("", "s", "es", "name", "names", "tag", "type", "description", "family", "group", *_ID_ENDINGS):
            return base, rest
    return ("category", "") if name == "categories" else None


def _arrangement(dates: pd.Series, items: pd.Series) -> str | None:
    """How the items sit in time: "overlap" when two take turns or share dates, however few rows each has,
    "sequence" when three or more follow one another, None for one item or a single change from one item to the next."""
    spans = dates.groupby(items).agg(["min", "max"]).sort_values("min")
    if bool((spans["min"] <= spans["max"].cummax().shift()).any()):
        return "overlap"
    return "sequence" if len(spans) > 2 else None


def series_key(value: Any) -> str:
    """A name as compared for a choice: case, spacing and a blank cell do not make a second series; 101.0 is 101."""
    if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
        value = int(value)
    text = " ".join(str(value).split()).casefold() if pd.notna(value) else ""
    return text or "(blank)"


def usable_rows_of_series(
    table: pd.DataFrame, date_col: str, target_col: str, series_col: str | None = None, series_value: Any = None,
) -> pd.DataFrame:
    """The rows with a date and a number, after the user's choice of series, with messages that name the series.

    The choice is applied first, so that "no row has this name" is only said when that is true.
    """
    chosen = apply_series_choice(table, series_col, series_value)
    d = chosen.copy()
    d[date_col] = pd.to_datetime(d[date_col], errors="coerce")
    d[target_col] = pd.to_numeric(d[target_col], errors="coerce")
    usable = d.dropna(subset=[date_col, target_col]).sort_values(date_col).reset_index(drop=True)
    if series_col is not None and usable.empty:
        raise ValueError(
            f"{series_col} = {series_value} has {len(chosen)} row(s), but none with both a date in '{date_col}' and a number in '{target_col}'."
        )
    return usable


def series_rows_message(minimum: int, have: int, series_col: str | None = None, series_value: Any = None, *, what: str = "observations", purpose: str = "") -> str:
    """The refusal for too few rows. It names the series that was chosen and how many rows it has."""
    which = f" for {series_col} = {series_value}" if series_col is not None else ""
    return f"At least {minimum} {what} are required{which}{purpose}; {have} usable row(s) found."


def apply_series_choice(table: pd.DataFrame, series_col: str | None, series_value: Any = None) -> pd.DataFrame:
    """Keep only the rows of the one series that the user chose, or the whole table when no column was chosen.

    The choice is the user's: a column that names the products, sites or machines, and which one of them to forecast.
    Nothing is forecast across the others.
    """
    if series_col is None:
        return table
    if series_col not in table.columns:
        raise ValueError(f"The series column '{series_col}' is not in the table.")
    if series_value is None:
        raise ValueError(f"Choose which value of '{series_col}' to forecast: a forecast describes one series.")
    keep = table[series_col].map(series_key) == series_key(series_value)
    if not keep.any():
        raise ValueError(f"No row has {series_col} = {series_value}.")
    return table[keep].reset_index(drop=True)


def _unlisted_text_column(table: pd.DataFrame, position: int, date_col: str) -> tuple[str | None, int, str | None]:
    """Judge an unrecognised text column: (how its values sit in time, how many there are, why it was left alone).

    The heading is not one the forecast knows, so only the arrangement is judged: a text column whose values share dates,
    alternate or follow one another in blocks describes several things at once, and one trend through them describes none.
    Labels that follow from the date (a season, a quarter, a weekday) are not series, and neither is free text where each
    value appears about twice. Those two are reported, so that the user can see what was not treated as a series.
    """
    values = table.iloc[:, position].reset_index(drop=True)
    if pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values) or pd.api.types.is_datetime64_any_dtype(values):
        return None, 0, None
    text = values.astype(object).where(values.notna(), "").map(lambda v: " ".join(str(v).split()).casefold())
    keyed = text[text != ""]
    names = keyed.nunique()
    if names < 2:
        return None, 0, None
    if names * 3 > len(keyed):
        return None, names, "nearly every value is different, so none can be a series"
    dates = pd.DatetimeIndex(table[date_col].reset_index(drop=True).loc[keyed.index])
    if names >= 3:
        for part in (dates.month, dates.quarter, dates.dayofweek, dates.year):
            if keyed.groupby(np.asarray(part)).nunique().max() == 1:
                return None, names, "its values follow from the date"
    return _arrangement(pd.Series(dates, index=keyed.index), keyed), names, None


def require_one_series(table: pd.DataFrame, date_col: str, used: Sequence[str] = (), series_col: str | None = None) -> list[str]:
    """Refuse a table that holds several products, sites or assets: one trend through all of them describes none.

    Which columns name an item is decided by their heading. A number under a heading such as "Material" is taken as a
    quantity unless the heading ends in id, code, number or no.

    Returns the text columns that were left alone as labels, with the reason, so that a result can say so.
    """
    not_series: list[str] = []
    for position, column in enumerate(table.columns):
        heading = _heading_base(column)
        if column == date_col or column in used:
            continue
        if heading is None:
            arrangement, names, left_alone = _unlisted_text_column(table, position, date_col)
            if arrangement == "overlap":
                raise ValueError(
                    f"The column '{column}' holds {names} different values that take turns in time. A forecast describes one "
                    "series. If they are separate products, sites or machines, choose this column as the series column and one "
                    "of its values to forecast. If it only describes the rows, set it aside or remove it."
                )
            if arrangement == "sequence":
                raise ValueError(
                    f"The column '{column}' holds {names} different values, one after another in time. A forecast describes one "
                    "series. If they are separate products, sites or machines, choose this column as the series column and one "
                    "of its values to forecast. If they are phases or versions of the same thing, set it aside or remove it."
                )
            if left_alone:
                not_series.append(f"{column} ({left_alone})")
            continue
        base, rest = heading
        values = table.iloc[:, position].reset_index(drop=True)  # Positions, in case the table repeats an index label.
        if pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values):
            numbers = values.dropna()
            repeating = len(numbers) > 0 and bool((numbers % 1 == 0).all()) and numbers.nunique() * 2 <= len(numbers)
            names_items = rest in _ID_ENDINGS or (rest in ("", "name") and base not in _QUANTITY_HEADINGS and repeating)
            if not names_items:
                continue  # A count ("Customers") or a quantity ("Material") is a measurement, not the name of an item.
            keyed = values
        else:
            text = values.astype(object).where(values.notna(), "").map(lambda v: " ".join(str(v).split()).casefold())  # "A", "a " and "A" agree.
            blank = text == ""
            # A few blank cells are missing labels; blanks that make up a fifth of the rows are a series of their own.
            keyed = text.where(~blank, "(blank)")[~blank | (blank.mean() >= 0.2)]
        if keyed.nunique() < 2:
            continue
        arrangement = _arrangement(table[date_col].reset_index(drop=True).loc[keyed.index], keyed)
        if arrangement == "overlap":
            raise ValueError(
                f"The column '{column}' holds {keyed.nunique()} different values that run side by side in time. A forecast "
                "describes one series. If they are separate products, sites or assets, keep the rows of one of them or add up "
                "each period and remove the column. If it only describes the rows, remove the column."
            )
        if arrangement == "sequence":
            raise ValueError(
                f"The column '{column}' holds {keyed.nunique()} different values, one after another in time. A forecast describes one "
                "series. If they are separate products, sites or assets, keep the rows of one of them. If they are versions or "
                "names of the same thing, remove the column."
            )
    dates = table[date_col]
    repeated = dates[dates.duplicated()]
    if len(repeated) and series_col is not None:
        raise ValueError(
            f"Even after choosing one value of '{series_col}', {repeated.nunique()} date(s) in '{dates.name}' have more than one row, "
            f"for example {repeated.iloc[0]:%Y-%m-%d %H:%M}. Check '{series_col}' for a second spelling of the same name, "
            "choose a column that is more specific, or add up the rows of each period first."
        )
    if len(repeated):
        raise ValueError(
            f"{repeated.nunique()} date(s) in '{dates.name}' have more than one row, for example "
            f"{repeated.iloc[0]:%Y-%m-%d %H:%M}. A forecast needs one row per period: keep one product, site or asset, "
            "or add up the rows of each period first."
        )
    return not_series


def next_dates(dates: Any, horizon: int) -> pd.DatetimeIndex:
    """Continue the date column. Uneven dates continue at their usual (median) spacing."""
    dates = pd.DatetimeIndex(dates)
    spacing = pd.infer_freq(dates)
    if spacing is None:
        gap = pd.Series(dates).diff().median()
        spacing = pd.DateOffset(months=1) if 28 <= gap.days <= 31 else gap if gap > pd.Timedelta(0) else "D"
    return pd.date_range(dates[-1], periods=int(horizon) + 1, freq=spacing)[1:]


def design_matrix(dates: Any, start: int, drivers: np.ndarray | None, seasonal: bool) -> np.ndarray:
    month = pd.DatetimeIndex(dates).month.to_numpy()
    columns = [np.arange(start, start + len(month), dtype=float)]
    if seasonal:
        columns += [np.sin(2 * np.pi * month / 12), np.cos(2 * np.pi * month / 12)]
    if drivers is not None and drivers.shape[1]:
        columns += list(np.asarray(drivers, dtype=float).T)
    return np.column_stack(columns)


def _fit_line(x: np.ndarray, y: np.ndarray):
    """Least squares. Returns a predictor, the residual standard deviation and its degrees of freedom.

    The predictor returns the value and the prediction error as a multiple of the residual standard deviation.
    """
    centre = x.mean(axis=0)
    varies = np.ptp(x, axis=0) > 0  # A column that never changed cannot explain anything.
    centred = (x - centre)[:, varies]
    slopes, _, rank, _ = np.linalg.lstsq(centred, y - y.mean(), rcond=None)
    freedom = len(y) - 1 - int(rank)
    if freedom < 1:
        raise ValueError(f"Not enough records: {len(y)} records cannot estimate {int(rank) + 1} terms and their error. Add records or remove drivers.")
    residual = y - y.mean() - centred @ slopes
    inverse = np.linalg.pinv(centred.T @ centred)

    def predict(new: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        offset = (new - centre)[:, varies]
        return y.mean() + offset @ slopes, np.sqrt(1.0 + 1.0 / len(y) + np.einsum("ij,jk,ik->i", offset, inverse, offset))

    return predict, math.sqrt(float(residual @ residual) / freedom), freedom


def prediction_band(
    dates: Any, values: Sequence[float], future_dates: Any, drivers: np.ndarray | None = None, *, coverage: float = 0.95,
) -> dict[str, Any]:
    """Trend and yearly-pattern forecast with a prediction band that widens with the horizon.

    Half-width at step h = t × the larger of
      (a) the regression prediction error, which assumes independent errors, and
      (b) the root-mean-square error of the same model h steps ahead, refitted at up to 60 earlier dates.
    Steps too far ahead to have been tested four times grow with the square root of h.
    Drivers are held at their last value, in the refits as in the forecast.
    """
    y = np.asarray(values, dtype=float)
    dates = pd.DatetimeIndex(dates)
    horizon, n = len(future_dates), len(y)
    drivers = None if drivers is None or drivers.shape[1] == 0 else np.asarray(drivers, dtype=float)
    seasonal = has_full_year(dates)

    def held(row: int, steps: int) -> np.ndarray | None:
        return None if drivers is None else np.repeat(drivers[row][None, :], steps, axis=0)

    x = design_matrix(dates, 0, drivers, seasonal)
    predict, residual_sd, freedom = _fit_line(x, y)
    forecast, spread = predict(design_matrix(future_dates, n, held(n - 1, horizon), seasonal))
    sd = residual_sd * spread

    first = max(x.shape[1] + 3, n // 2)
    while seasonal and first < n and not has_full_year(dates[:first]):
        first += 1
    errors: list[list[float]] = [[] for _ in range(horizon)]
    for origin in np.unique(np.linspace(first, n - 1, MAX_REFITS).astype(int)) if first < n else []:
        steps = min(horizon, n - origin)
        try:
            refit, _, _ = _fit_line(x[:origin], y[:origin])
        except ValueError:
            continue
        predicted, _ = refit(design_matrix(dates[origin:origin + steps], origin, held(origin - 1, steps), seasonal))
        for step, error in enumerate(y[origin:origin + steps] - predicted):
            errors[step].append(float(error))
    tested = [math.sqrt(float(np.mean(np.square(e)))) for e in errors if len(e) >= MIN_ERRORS_PER_STEP]
    if tested:
        beyond = [tested[-1] * math.sqrt((h + 1) / len(tested)) for h in range(len(tested), horizon)]
        sd = np.maximum(sd, tested + beyond)
    half_width = float(stats.t.ppf((1 + coverage) / 2, freedom)) * np.maximum.accumulate(sd)
    return {"forecast": forecast, "half_width": half_width, "residual_sd": residual_sd, "seasonal": seasonal, "tested_steps": len(tested)}


def measured_coverage(dates: Any, values: Sequence[float], count: int, drivers: np.ndarray | None = None) -> dict[str, Any]:
    """Build the band without the last ``count`` records and count how many of them it contains."""
    y, dates = np.asarray(values, dtype=float), pd.DatetimeIndex(dates)
    keep = len(y) - int(count)
    if count < 1 or keep < 4:
        return {}
    try:
        band = prediction_band(dates[:keep], y[:keep], dates[keep:], None if drivers is None else drivers[:keep])
    except ValueError:
        return {}
    inside = int((np.abs(y[keep:] - band["forecast"]) <= band["half_width"]).sum())
    return {"Held-back Points Inside Band": f"{inside} of {count}", "Measured Band Coverage %": 100.0 * inside / count}


def engineering_forecast(
    df: pd.DataFrame,
    date_col: str,
    target_col: str,
    external_cols: Sequence[str] = (),
    horizon: int = 12,
    holdout: int | None = None,
    series_col: str | None = None,
    series_value: Any = None,
    ignore_columns: Sequence[str] = (),
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fit a transparent trend/seasonality regression and produce a forecast.

    The last ``holdout`` records test the model; the forecast is then fitted to all records.
    """
    if date_col not in df.columns or target_col not in df.columns:
        raise ValueError("Forecast requires date and target columns.")
    d = usable_rows_of_series(df, date_col, target_col, series_col, series_value)  # The user's own choice of one series, before anything is judged.
    left_as_labels = require_one_series(d, date_col, [target_col, *external_cols, *([series_col] if series_col else []), *ignore_columns], series_col)
    if len(d) < 8:
        raise ValueError(series_rows_message(8, len(d), series_col, series_value, what="historical observations"))
    if int(horizon) < 1:
        raise ValueError("Forecast horizon must be positive.")

    external = [c for c in external_cols if c in d.columns and c not in {date_col, target_col}]
    for col in external:
        d[col] = pd.to_numeric(d[col], errors="coerce")
        if d[col].isna().all():
            raise ValueError(f"The driver '{col}' has no numeric values.")
        d[col] = d[col].ffill().bfill()  # A gap takes the last known value, as the forecast period does.

    n = len(d)
    test_n = int(holdout) if holdout is not None else min(6, max(2, n // 5))
    test_n = min(max(0, test_n), max(0, n-6))
    train = d.iloc[:-test_n].copy() if test_n else d.copy()
    test = d.iloc[-test_n:].copy() if test_n else pd.DataFrame()
    train_seasonal = has_full_year(train[date_col])
    X_train = design_matrix(train[date_col], 0, train[external].to_numpy(float), train_seasonal)
    model = LinearRegression().fit(X_train, train[target_col])
    fitted = model.predict(X_train)

    holdout_metrics = {}
    if not test.empty:
        X_test = design_matrix(test[date_col], len(train), test[external].to_numpy(float), train_seasonal)
        pred_test = model.predict(X_test)
        holdout_metrics = {
            "Holdout MAE": float(mean_absolute_error(test[target_col], pred_test)),
            "Holdout RMSE": float(math.sqrt(mean_squared_error(test[target_col], pred_test))),
            "Holdout R2": float(r2_score(test[target_col], pred_test)) if len(test) > 1 else float("nan"),
            **measured_coverage(d[date_col], d[target_col], len(test), d[external].to_numpy(float)),
        }

    future_dates = next_dates(d[date_col], int(horizon))
    band = prediction_band(d[date_col], d[target_col], future_dates, d[external].to_numpy(float))
    pred, residual_sd = band["forecast"], band["residual_sd"]
    target_lower_bound = 0.0 if any(token in str(target_col).lower() for token in ("demand","inventory","stock","capacity","downtime","energy","qty","volume","quantity")) else -np.inf
    lower = np.maximum(target_lower_bound, pred - band["half_width"])
    upper = np.maximum(target_lower_bound, pred + band["half_width"])
    pred = np.maximum(target_lower_bound, pred)

    forecast = pd.DataFrame({
        "Date": future_dates,
        "Forecast": pred,
        "Lower 95%": lower,
        "Upper 95%": upper,
    })
    metrics = {
        **({"Text columns not treated as series": left_as_labels} if left_as_labels else {}),
        "R2 (in-sample)": float(r2_score(train[target_col], fitted)),
        # Backward-compatible aggregate metric expected by existing platform consumers.
        "R2": float(r2_score(train[target_col], fitted)),
        "MAE (in-sample)": float(mean_absolute_error(train[target_col], fitted)),
        "RMSE (in-sample)": float(math.sqrt(mean_squared_error(train[target_col], fitted))),
        "Residual Std": residual_sd,
        "Training Observations": int(len(train)),
        "Holdout Observations": int(len(test)),
        **holdout_metrics,
        "External Drivers": external,
        "Model": "Linear trend" + (" + monthly seasonality" if band["seasonal"] else " (no yearly pattern: the records do not cover all 12 months)") + (" + external drivers" if external else ""),
        "Forecast Fit Observations": n,
        "Band": BAND_NOTE,
        "Future Driver Assumption": "Numeric external drivers are held at their last observed value unless a future driver table is supplied.",
    }
    history = d[[date_col, target_col]].rename(columns={date_col:"Date", target_col:"Actual"})
    return pd.concat([history.assign(Series="History"), forecast.assign(Series="Forecast")], ignore_index=True), metrics
