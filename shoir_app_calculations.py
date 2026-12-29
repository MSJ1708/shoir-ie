"""Formulas used by the screens in app.py.

Pure functions only: no Streamlit, no files, no network and no clock. Each function returns a
number it can stand behind or raises ValueError with a message that can be shown to the user.
A method that already has an engine (shoir_target_engines.py, shoir_optimization.py) is called
from there, so there is one copy of each formula.
"""
from __future__ import annotations

import bisect
import ast
import hashlib
import json
import math
import re
from statistics import NormalDist
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import pulp
from scipy import optimize, stats

from shoir_optimization import pareto_mask
from shoir_target_engines import (
    _finite_number,
    _solver_outcome,
    IRR_SEARCH_PCT,
    PAYBACK_PRECISION_NOTE,
    analyze_engineering_economics,
    calculate_carbon_emissions,
    optimize_supply_chain_network,
    payback_is_within_rounding,
    plan_inventory_policy,
    score_supplier_performance,
)

EARTH_RADIUS_KM = 6371.0


def _percent(value: Any, field: str) -> float:
    number = _finite_number(value, field)
    if not 0 <= number <= 100:
        raise ValueError(f"{field} must be between 0 and 100 percent.")
    return number


def _whole(value: Any, field: str, low: int, high: int) -> int:
    number = _finite_number(value, field)
    if not number.is_integer() or not low <= number <= high:
        raise ValueError(f"{field} must be a whole number from {low} to {high}.")
    return int(number)


# ----------------------------------------------------------------------------- lean and quality

def oee_from_rates(availability_pct: float, performance_pct: float, quality_pct: float) -> float:
    """OEE in percent from the three rates in percent. Every other OEE function that starts from rates uses this one.

    Performance above 100% is kept: it means that the ideal cycle time is set too slow.
    """
    availability = _percent(availability_pct, "Availability")
    performance = _finite_number(performance_pct, "Performance")
    if performance < 0:
        raise ValueError("Performance must be zero or more.")
    quality = _percent(quality_pct, "Quality")
    return availability * performance * quality / 10_000.0


def process_cycle_efficiency(value_added_seconds: float, lead_time_days: float, hours_per_day: float) -> float:
    """Value-added time as a percentage of total lead time, both in working time."""
    value_added = _finite_number(value_added_seconds, "Value-added time")
    days = _finite_number(lead_time_days, "Lead time")
    hours = _finite_number(hours_per_day, "Working hours per day")
    if value_added < 0:
        raise ValueError("Value-added time cannot be negative.")
    if days <= 0:
        raise ValueError("Lead time must be greater than zero.")
    if not 0 < hours <= 24:
        raise ValueError("Working hours per day must be more than 0 and at most 24.")
    lead_seconds = days * hours * 3600.0
    if value_added > lead_seconds:
        raise ValueError("Value-added time is longer than the lead time. Check the table.")
    return 100.0 * value_added / lead_seconds


# Control-chart factors for subgroup sizes 2 to 10 (ASTM Manual on Presentation of Data and
# Control Chart Analysis; also in Montgomery, Introduction to Statistical Quality Control).
XBAR_R_FACTORS: dict[int, tuple[float, float, float]] = {
    2: (1.880, 0.0, 3.267),
    3: (1.023, 0.0, 2.574),
    4: (0.729, 0.0, 2.282),
    5: (0.577, 0.0, 2.114),
    6: (0.483, 0.0, 2.004),
    7: (0.419, 0.076, 1.924),
    8: (0.373, 0.136, 1.864),
    9: (0.337, 0.184, 1.816),
    10: (0.308, 0.223, 1.777),
}


def xbar_r_limits(means: Sequence[float], ranges: Sequence[float], subgroup_size: int) -> dict[str, Any]:
    """X-bar and R chart limits from A2, D3 and D4, with the points outside them."""
    size = _whole(subgroup_size, "Subgroup size", 2, 10)
    x = [_finite_number(value, "Subgroup mean") for value in means]
    r = [_finite_number(value, "Subgroup range") for value in ranges]
    if len(x) != len(r):
        raise ValueError("Every subgroup needs both a mean and a range.")
    if len(x) < 2:
        raise ValueError("Provide at least two subgroups.")
    if any(value < 0 for value in r):
        raise ValueError("A subgroup range cannot be negative.")
    a2, d3, d4 = XBAR_R_FACTORS[size]
    grand_mean, mean_range = sum(x) / len(x), sum(r) / len(r)
    if mean_range <= 0:
        raise ValueError("Every range is zero, so control limits cannot be calculated.")
    xbar_ucl, xbar_lcl = grand_mean + a2 * mean_range, grand_mean - a2 * mean_range
    range_ucl, range_lcl = d4 * mean_range, d3 * mean_range
    return {
        "subgroup_size": size,
        "grand_mean": grand_mean,
        "mean_range": mean_range,
        "xbar_ucl": xbar_ucl,
        "xbar_lcl": xbar_lcl,
        "range_ucl": range_ucl,
        "range_lcl": range_lcl,
        "xbar_signals": [i for i, value in enumerate(x) if value > xbar_ucl or value < xbar_lcl],
        "range_signals": [i for i, value in enumerate(r) if value > range_ucl or value < range_lcl],
    }


def capability_from_parameters(mean: float, standard_deviation: float, lsl: float, usl: float) -> dict[str, float]:
    """Capability indices and expected fallout for a stable, normal process with these parameters."""
    mu = _finite_number(mean, "Process mean")
    sigma = _finite_number(standard_deviation, "Process standard deviation")
    lower = _finite_number(lsl, "Lower specification limit")
    upper = _finite_number(usl, "Upper specification limit")
    if sigma <= 0:
        raise ValueError("Process standard deviation must be greater than zero.")
    if lower >= upper:
        raise ValueError("The lower specification limit must be below the upper limit.")
    above, below = (upper - mu) / sigma, (mu - lower) / sigma
    standard = NormalDist()
    return {
        "cp": (upper - lower) / (6.0 * sigma),
        "cpk": min(above, below) / 3.0,
        "expected_ppm": 1e6 * (standard.cdf(-above) + standard.cdf(-below)),
    }


def murrell_rest_minutes_per_hour(work_kcal_min: float, limit_kcal_min: float) -> float:
    """Murrell's rest allowance, R = 60 (E - S) / (E - 1.5): the rest that brings the average down to S.

    E is the energy spent while working, S the average that is acceptable, and 1.5 kcal/min the rate at rest.
    """
    work, limit = _finite_number(work_kcal_min, "Energy expenditure"), _finite_number(limit_kcal_min, "Acceptable average")
    if limit <= 1.5:
        raise ValueError("The acceptable average must be above 1.5 kcal/min, the rate at rest.")
    if work <= 0:
        raise ValueError("Energy expenditure must be greater than zero.")
    return 0.0 if work <= limit else 60.0 * (work - limit) / (work - 1.5)


def kanban_cards(daily_demand: float, lead_time_days: float, safety_fraction: float, container_units: float) -> int:
    """Whole cards that cover demand during the lead time plus the safety share."""
    demand, lead = _finite_number(daily_demand, "Daily demand"), _finite_number(lead_time_days, "Lead time")
    safety, container = _finite_number(safety_fraction, "Safety share"), _finite_number(container_units, "Container size")
    if min(demand, lead, safety) < 0 or container <= 0:
        raise ValueError("Demand, lead time and safety share cannot be negative, and the container must hold at least one unit.")
    # Without the small allowance, a result that is exactly whole can gain a card from rounding in the computer.
    return math.ceil(demand * lead * (1 + safety) / container - 1e-9)


def rank_biserial(u_first: float, n_first: int, n_second: int) -> float:
    """Rank-biserial correlation from the Mann-Whitney U of the first group.

    Positive when values in the first group tend to be larger.
    """
    u = _finite_number(u_first, "U statistic")
    n1, n2 = _whole(n_first, "First sample size", 1, 10**9), _whole(n_second, "Second sample size", 1, 10**9)
    if not 0 <= u <= n1 * n2:
        raise ValueError("U must be between 0 and the product of the sample sizes.")
    return 2.0 * u / (n1 * n2) - 1.0


def ordinary_least_squares(predictors: pd.DataFrame, response: Sequence[float], *, confidence_pct: float = 95.0) -> dict[str, Any]:
    """Least-squares fit with an intercept, and the usual tests and intervals.

    Solved by QR on centred, scaled columns, which keeps strongly correlated data accurate.
    Checked against the NIST certified values for the Norris and Longley data sets.
    """
    names = [str(name) for name in predictors.columns]
    x = predictors.to_numpy(dtype=float)
    y = np.asarray(response, dtype=float)
    if not names or x.shape[0] != y.shape[0]:
        raise ValueError("Choose at least one predictor with one value for every row.")
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError("Every row needs a number in each chosen column.")
    rows, terms = x.shape
    freedom = rows - terms - 1
    if freedom < 1:
        raise ValueError(f"This model has {terms + 1} coefficients, so it needs at least {terms + 2} complete rows. There are {rows}.")
    confidence = _finite_number(confidence_pct, "Confidence level")
    if not 50 <= confidence < 100:
        raise ValueError("Confidence level must be at least 50% and below 100%.")

    mean_x, mean_y = x.mean(axis=0), float(y.mean())
    centred, centred_y = x - mean_x, y - mean_y
    length = np.linalg.norm(centred, axis=0)
    fixed = [name for name, size, scale in zip(names, length, np.abs(x).max(axis=0)) if size <= 1e-12 * max(scale, 1e-300) * math.sqrt(rows)]
    if fixed:
        raise ValueError(f"{', '.join(fixed)} has the same value in every row. Remove it.")
    total_ss = float(centred_y @ centred_y)
    if total_ss <= (1e-12 * max(abs(mean_y), 1e-300)) ** 2 * rows:
        raise ValueError("The dependent variable has the same value in every row, so there is nothing to explain.")
    q, r = np.linalg.qr(centred / length)
    singular = np.linalg.svd(r, compute_uv=False)
    if singular[-1] <= 1e-10 * singular[0]:
        raise ValueError("One predictor is an exact combination of the others. Remove one of them.")
    inverse_r = np.linalg.inv(r)
    slopes = inverse_r @ (q.T @ centred_y) / length
    fitted = mean_y + centred @ slopes
    residuals = y - fitted
    residual_ss = float(residuals @ residuals)
    variance = residual_ss / freedom
    scaled_inverse = inverse_r @ inverse_r.T
    unscaled = scaled_inverse / np.outer(length, length)
    beta = np.concatenate(([mean_y - mean_x @ slopes], slopes))
    errors = np.sqrt(variance * np.concatenate(([1.0 / rows + mean_x @ unscaled @ mean_x], np.diag(unscaled))))
    with np.errstate(divide="ignore", invalid="ignore"):
        t_values = beta / errors
        f_value = float(np.float64((total_ss - residual_ss) / terms) / variance)
    half = float(stats.t.ppf(0.5 + confidence / 200.0, freedom)) * errors
    r_squared = 1.0 - residual_ss / total_ss
    fit_term = rows * (math.log(2 * math.pi) + math.log(residual_ss / rows) + 1) if residual_ss > 0 else -math.inf
    return {
        "coefficients": pd.DataFrame({
            "Coefficient": beta, "Std Error": errors, "t-value": t_values,
            "P-Value": 2 * stats.t.sf(np.abs(t_values), freedom),
            f"Lower {confidence:g}%": beta - half, f"Upper {confidence:g}%": beta + half,
        }, index=pd.Index(["Intercept", *names], name="Term")),
        "r_squared": r_squared, "adjusted_r_squared": 1.0 - (1.0 - r_squared) * (rows - 1) / freedom,
        "f_statistic": f_value, "f_p_value": float(stats.f.sf(f_value, terms, freedom)),
        "residual_sd": math.sqrt(variance), "rows": rows, "residual_df": freedom,
        "aic": fit_term + 2 * (terms + 1), "bic": fit_term + math.log(rows) * (terms + 1),
        # Columns are centred with unit length, so this diagonal is each predictor's 1 / (1 - R squared on the rest).
        "vif": pd.DataFrame({"Variable": names, "VIF": np.diag(scaled_inverse)}),
        "points": pd.DataFrame({"Actual": y, "Predicted": fitted, "Residuals": residuals}),
    }


# ----------------------------------------------------------------------------- economics

# IRS Publication 946, Table A-1 (general depreciation system, half-year convention), percent.
MACRS_HALF_YEAR_PCT: dict[int, tuple[float, ...]] = {
    3: (33.33, 44.45, 14.81, 7.41),
    5: (20.00, 32.00, 19.20, 11.52, 11.52, 5.76),
    7: (14.29, 24.49, 17.49, 12.49, 8.93, 8.92, 8.93, 4.46),
    10: (10.00, 18.00, 14.40, 11.52, 9.22, 7.37, 6.55, 6.55, 6.56, 6.55, 3.28),
    15: (5.00, 9.50, 8.55, 7.70, 6.93, 6.23, 5.90, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 5.90, 5.91, 2.95),
    20: (3.750, 7.219, 6.677, 6.177, 5.713, 5.285, 4.888, 4.522, 4.462, 4.461, 4.462, 4.461, 4.462, 4.461,
         4.462, 4.461, 4.462, 4.461, 4.462, 4.461, 2.231),
}


def macrs_schedule(cost_basis: float, recovery_class: int) -> list[float]:
    """Yearly MACRS deduction for one property class. An N-year class spans N + 1 tax years."""
    basis = _finite_number(cost_basis, "Cost basis")
    if basis <= 0:
        raise ValueError("Cost basis must be greater than zero.")
    if recovery_class not in MACRS_HALF_YEAR_PCT:
        raise ValueError("MACRS has tables for 3, 5, 7, 10, 15 and 20-year property only.")
    return [basis * rate / 100.0 for rate in MACRS_HALF_YEAR_PCT[recovery_class]]


def yearly_cash_flows(rows: Sequence[Mapping[str, Any]]) -> list[float]:
    """Cash flows by year from 0 to the last year. A year with no entry counts as zero."""
    flows: dict[int, float] = {}
    for row in rows:
        year = _whole(row.get("year"), "Year", 0, 100)
        if year in flows:
            raise ValueError(f"Year {year} is entered twice.")
        flows[year] = _finite_number(row.get("cash_flow"), f"Cash flow for year {year}")
    if len(flows) < 2:
        raise ValueError("Enter at least two years of cash flow.")
    return [flows.get(year, 0.0) for year in range(max(flows) + 1)]


def discounted_payback_result(cash_flows: Sequence[float], rate_pct: float) -> tuple[float | None, str]:
    """Years until the discounted cash flows have repaid the investment and stay repaid, and why there is none.

    The status is CALCULATED, NOT_PAID_BACK, or PRECISION_LIMIT when the figures are too large, or differ in size so much
    that rounding could hide a shortfall (R2-35): a number would then be a guess, so none is given.
    """
    flows = [_finite_number(value, "Cash flow") for value in cash_flows]
    rate = _finite_number(rate_pct, "Discount rate") / 100.0
    if rate <= -1:
        raise ValueError("Discount rate must be greater than -100 percent.")
    if not flows or flows[0] >= 0:
        raise ValueError("Payback needs an investment: the year 0 cash flow must be negative.")
    try:
        values = [flow / (1.0 + rate) ** year for year, flow in enumerate(flows)]
        # A balance of exactly zero can be left a hair away from it by rounding. The slack is a few unit roundings of the
        # sum of the sizes: 16 here, because each discounted value also carries the error of a power and a division.
        slack = 16 * 2.0 ** -52 * math.fsum(abs(value) for value in values)
        balances = [math.fsum(values[:year + 1]) for year in range(len(values))]
    except (OverflowError, ZeroDivisionError):
        return None, "PRECISION_LIMIT"
    if not math.isfinite(slack) or payback_is_within_rounding(balances, slack, values[0]):
        return None, "PRECISION_LIMIT"
    total, payback = 0.0, None
    for year, discounted in enumerate(values):
        if total < -slack and total + discounted >= -slack:
            payback = (year - 1) + min(1.0, -total / discounted)
        total += discounted
        if total < -slack:
            payback = None
    return payback, "CALCULATED" if payback is not None else "NOT_PAID_BACK"


def discounted_payback(cash_flows: Sequence[float], rate_pct: float) -> float | None:
    """Years until the discounted cash flows have repaid the investment and stay repaid; None when there is none."""
    return discounted_payback_result(cash_flows, rate_pct)[0]


def modified_irr(cash_flows: Sequence[float], finance_rate_pct: float, reinvest_rate_pct: float) -> float | None:
    """MIRR in percent, or None unless there is both money out and money in."""
    flows = [_finite_number(value, "Cash flow") for value in cash_flows]
    finance = _finite_number(finance_rate_pct, "Finance rate") / 100.0
    reinvest = _finite_number(reinvest_rate_pct, "Reinvestment rate") / 100.0
    if finance <= -1 or reinvest <= -1:
        raise ValueError("Rates must be greater than -100 percent.")
    last = len(flows) - 1
    paid = -sum(flow / (1.0 + finance) ** year for year, flow in enumerate(flows) if flow < 0)
    received = sum(flow * (1.0 + reinvest) ** (last - year) for year, flow in enumerate(flows) if flow > 0)
    if last < 1 or paid <= 0 or received <= 0:
        return None
    return 100.0 * ((received / paid) ** (1.0 / last) - 1.0)


def investment_measures(rows: Sequence[Mapping[str, Any]], rate_pct: float) -> dict[str, Any]:
    """NPV, IRR, MIRR and discounted payback, with the reason whenever one is not defined."""
    flows = yearly_cash_flows(rows)
    result = analyze_engineering_economics(flows, rate_pct, currency="USD")
    irr, changes = result["irr_pct"], result["sign_changes_in_nonzero_cash_flows"]
    if irr is not None:
        irr_note = ""
    elif changes == 0:
        irr_note = "IRR is not defined: the cash flows never change sign."
    elif flows[0] >= 0:
        irr_note = "IRR is not calculated: year 0 is not an investment (a negative cash flow)."
    elif changes > 1:
        irr_note = f"IRR is not calculated: the cash flows change sign {changes} times, so more than one rate can fit. Use NPV."
    else:
        irr_note = f"IRR is not calculated: it lies outside {IRR_SEARCH_PCT[0]:,.0f}% to {IRR_SEARCH_PCT[1]:,.0f}%."
    payback, payback_note = None, ""
    if flows[0] >= 0:
        payback_note = "Payback needs an investment: the year 0 cash flow must be negative."
    else:
        payback, payback_status = discounted_payback_result(flows, rate_pct)
        if payback_status == "PRECISION_LIMIT":
            payback_note = PAYBACK_PRECISION_NOTE
        elif payback is None:
            payback_note = "At this discount rate the investment is not paid back within the years entered."
    return {
        "npv": result["npv"], "irr_pct": irr, "irr_note": irr_note,
        "mirr_pct": modified_irr(flows, rate_pct, rate_pct),
        "discounted_payback_years": payback, "payback_note": payback_note,
    }


def break_even_units(fixed_costs: float, margin_per_unit: float) -> float | None:
    """Units that cover the fixed costs, or None when the margin per unit is not positive."""
    fixed = _finite_number(fixed_costs, "Fixed costs")
    margin = _finite_number(margin_per_unit, "Contribution margin per unit")
    if fixed < 0:
        raise ValueError("Fixed costs cannot be negative.")
    return fixed / margin if margin > 0 else None


def cost_sensitivity(components: Sequence[Mapping[str, Any]], demand_swing_pct: float) -> pd.DataFrame:
    """Change in total cost when one driver moves at a time and the rest stay at baseline.

    Each component has an annual cost, its own swing, and the share of it that moves with volume.
    """
    demand_swing = _finite_number(demand_swing_pct, "Demand swing")
    if demand_swing < 0:
        raise ValueError("Demand swing cannot be negative.")
    rows, volume_cost = [], 0.0
    for item in components:
        name = str(item.get("Cost component") or "").strip()
        if not name:
            raise ValueError("Every cost component needs a name.")
        cost = _finite_number(item.get("Annual cost ($)"), f"Annual cost for {name}")
        swing = _finite_number(item.get("Swing (+/- %)"), f"Swing for {name}")
        share = _percent(item.get("Moves with volume (%)"), f"Share of {name} that moves with volume")
        if cost < 0 or swing < 0:
            raise ValueError(f"Annual cost and swing for {name} cannot be negative.")
        volume_cost += cost * share / 100.0
        rows.append({"Driver": name, "Swing (+/- %)": swing, "Cost change ($)": cost * swing / 100.0})
    if not rows:
        raise ValueError("Enter at least one cost component.")
    rows.append({"Driver": "Demand volume", "Swing (+/- %)": demand_swing, "Cost change ($)": volume_cost * demand_swing / 100.0})
    return pd.DataFrame(rows).sort_values("Cost change ($)", kind="stable").reset_index(drop=True)


# ----------------------------------------------------------------------------- inventory and planning

def service_factor(service_level_pct: float) -> float:
    """Normal z value for a cycle service level."""
    level = _finite_number(service_level_pct, "Service level")
    if not 50 <= level < 100:
        raise ValueError("Service level must be at least 50% and below 100%.")
    return NormalDist().inv_cdf(level / 100.0)


def safety_stock(demand_sd_per_period: float, lead_time_periods: float, service_level_pct: float) -> float:
    """z x sigma x sqrt(L) from the inventory-policy engine. SD and lead time share one time unit."""
    # The engine also returns EOQ and the reorder point. Mean demand, order cost and holding cost
    # only affect those, so any positive value leaves the safety stock unchanged.
    return plan_inventory_policy(
        1.0, demand_sd_per_period, lead_time_periods, 1.0, 1.0,
        service_factor_z=service_factor(service_level_pct),
    )["safety_stock_units"]


def lead_time_demand_level(mean_per_period: float, sd_per_period: float, lead_time_periods: float,
                           service_level_pct: float) -> float:
    """Demand over the lead time that is not exceeded with the given probability (reorder point)."""
    mean = _finite_number(mean_per_period, "Mean demand")
    lead = _finite_number(lead_time_periods, "Lead time")
    if mean < 0:
        raise ValueError("Mean demand cannot be negative.")
    return mean * lead + safety_stock(sd_per_period, lead, service_level_pct)


def simulate_lead_time_demand(mean_per_period: float, sd_per_period: float, lead_time_periods: float,
                              trials: int, seed: int) -> np.ndarray:
    """Seeded draws of total demand over the lead time, for independent normal daily demand."""
    mean = _finite_number(mean_per_period, "Mean demand")
    sd = _finite_number(sd_per_period, "Demand standard deviation")
    lead = _finite_number(lead_time_periods, "Lead time")
    count = _whole(trials, "Trials", 100, 1_000_000)
    if mean < 0 or sd < 0:
        raise ValueError("Mean demand and its standard deviation cannot be negative.")
    if lead <= 0:
        raise ValueError("Lead time must be greater than zero.")
    draws = np.random.default_rng(_whole(seed, "Seed", 0, 2**32 - 1)).normal(mean * lead, sd * math.sqrt(lead), count)
    return np.clip(draws, 0.0, None)


def echelon_safety_stock(rows: Sequence[Mapping[str, Any]], service_level_pct: float) -> pd.DataFrame:
    """Safety stock for each echelon on its own: z x sigma x sqrt(lead time) at every node."""
    output = []
    for item in rows:
        name = str(item.get("Supply Chain Echelon") or "").strip()
        if not name:
            raise ValueError("Every row needs an echelon name.")
        nodes = _whole(item.get("Nodes Count"), f"Nodes count for {name}", 1, 10**6)
        sd = _finite_number(item.get("Weekly Demand SD / Node"), f"Weekly demand SD per node for {name}")
        stock = safety_stock(sd, item.get("Echelon Lead Time (wks)"), service_level_pct)
        output.append({
            "Supply Chain Echelon": name, "Nodes Count": nodes,
            "Echelon Lead Time (wks)": float(item["Echelon Lead Time (wks)"]),
            "Weekly Demand SD / Node": sd,
            "Safety Stock / Node": stock, "Safety Stock, all nodes": stock * nodes,
        })
    if not output:
        raise ValueError("Enter at least one echelon.")
    return pd.DataFrame(output)


def simulate_reorder_point_stock(days: int, starting_stock: float, mean_demand: float, sd_demand: float,
                                 reorder_point: float, order_quantity: float, lead_time_days: int,
                                 seed: int) -> pd.DataFrame:
    """Day-by-day stock under a reorder-point, fixed-quantity policy. Unmet demand is lost.

    Orders are placed at the end of a day when stock on hand plus stock on order is at or below
    the reorder point, and arrive before demand `lead_time_days` later.
    """
    horizon = _whole(days, "Days", 1, 3650)
    lead = _whole(lead_time_days, "Lead time", 1, 365)
    stock = _finite_number(starting_stock, "Starting stock")
    mean, sd = _finite_number(mean_demand, "Mean demand"), _finite_number(sd_demand, "Demand standard deviation")
    trigger, quantity = _finite_number(reorder_point, "Reorder point"), _finite_number(order_quantity, "Order quantity")
    if min(stock, mean, sd, trigger) < 0 or quantity <= 0:
        raise ValueError("Stock, demand and reorder point cannot be negative, and the order quantity must be positive.")
    draws = np.random.default_rng(_whole(seed, "Seed", 0, 2**32 - 1)).normal(mean, sd, horizon)
    demand = np.maximum(0, np.rint(draws)).astype(int)
    arrivals: dict[int, float] = {}
    rows = []
    for day in range(1, horizon + 1):
        arrived = arrivals.pop(day, 0.0)
        stock += arrived
        wanted = int(demand[day - 1])
        sold = min(stock, wanted)
        stock -= sold
        shortfall = trigger - stock - sum(arrivals.values())
        if shortfall >= 0:
            arrivals[day + lead] = quantity * (math.floor(shortfall / quantity) + 1)
        rows.append({"Day": day, "Demand": wanted, "Demand met": sold, "Order arrived": arrived, "Closing stock": stock})
    return pd.DataFrame(rows)


def aggregate_plan(demand: Sequence[float], units_per_worker: float, starting_workers: int, hiring_cost: float,
                   layoff_cost: float, holding_cost: float) -> dict[str, Any]:
    """Cost of a chase plan and of a level plan that never runs short. Starting stock is zero."""
    needed = [_finite_number(value, "Monthly demand") for value in demand]
    rate = _finite_number(units_per_worker, "Units per worker per month")
    workers = _whole(starting_workers, "Starting workforce", 0, 10**6)
    hire, layoff, hold = (_finite_number(value, name) for value, name in (
        (hiring_cost, "Hiring cost"), (layoff_cost, "Layoff cost"), (holding_cost, "Holding cost")))
    if not needed or min(needed) < 0 or sum(needed) <= 0:
        raise ValueError("Enter a monthly demand that is zero or more, with some demand in total.")
    if rate <= 0:
        raise ValueError("Units per worker per month must be greater than zero.")
    if min(hire, layoff, hold) < 0:
        raise ValueError("Costs cannot be negative.")

    def staff_for(units: float) -> int:
        return math.ceil(units / rate - 1e-9)

    crews = [staff_for(units) for units in needed]
    hired = sum(max(0, now - before) for before, now in zip([workers, *crews], crews))
    released = sum(max(0, before - now) for before, now in zip([workers, *crews], crews))
    totals = np.cumsum(needed)
    level_rate = float(max(total / month for month, total in enumerate(totals, start=1)))
    level_crew = staff_for(level_rate)
    ending = [level_rate * month - float(total) for month, total in enumerate(totals, start=1)]
    ending = [0.0 if abs(value) < 1e-6 else value for value in ending]
    level_hired, level_released = max(0, level_crew - workers), max(0, workers - level_crew)
    return {
        "chase": {"workers": crews, "hired": hired, "laid_off": released, "cost": hired * hire + released * layoff},
        "level": {
            "output": level_rate, "workers": level_crew, "hired": level_hired, "laid_off": level_released,
            "ending_inventory": ending, "holding_cost": sum(ending) * hold,
            "cost": level_hired * hire + level_released * layoff + sum(ending) * hold,
        },
    }


# ----------------------------------------------------------------------------- locations and freight

def haversine_km(lat_1: float, lon_1: float, lat_2: float, lon_2: float) -> float:
    """Great-circle distance in km. Road distance is longer."""
    a_lat, b_lat = _finite_number(lat_1, "Latitude"), _finite_number(lat_2, "Latitude")
    a_lon, b_lon = _finite_number(lon_1, "Longitude"), _finite_number(lon_2, "Longitude")
    if max(abs(a_lat), abs(b_lat)) > 90 or max(abs(a_lon), abs(b_lon)) > 180:
        raise ValueError("Latitude must be within 90 degrees and longitude within 180 degrees of zero.")
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    half = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b_lon - a_lon) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, half)))


def _weighted_points(points: Sequence[Sequence[float]]) -> list[tuple[float, float, float]]:
    cleaned = []
    for lat, lon, weight in points:
        amount = _finite_number(weight, "Demand")
        if amount < 0:
            raise ValueError("Demand cannot be negative.")
        haversine_km(lat, lon, lat, lon)  # refuses an impossible coordinate
        if amount > 0:
            cleaned.append((float(lat), float(lon), amount))
    if not cleaned:
        raise ValueError("At least one market needs demand greater than zero.")
    return cleaned


def tonne_km(lat: float, lon: float, points: Sequence[Sequence[float]]) -> float:
    """Demand multiplied by straight-line distance, added over all markets."""
    return sum(weight * haversine_km(lat, lon, p_lat, p_lon) for p_lat, p_lon, weight in _weighted_points(points))


def demand_weighted_centroid(points: Sequence[Sequence[float]]) -> tuple[float, float]:
    """Demand-weighted average of the coordinates: the classic centre-of-gravity estimate."""
    markets = _weighted_points(points)
    total = sum(weight for *_, weight in markets)
    return (sum(lat * weight for lat, _, weight in markets) / total,
            sum(lon * weight for _, lon, weight in markets) / total)


def lowest_tonne_km_site(points: Sequence[Sequence[float]]) -> tuple[float, float]:
    """The location with the least demand x great-circle distance (Weiszfeld's method on a sphere).

    The total is a convex function of the location while all markets lie within a quarter of the
    way round the Earth of each other, so the point found is the true minimum. Wider spreads are refused.
    """
    markets = _weighted_points(points)
    if any(haversine_km(a[0], a[1], b[0], b[1]) >= EARTH_RADIUS_KM * math.pi / 2 for a in markets for b in markets):
        raise ValueError("The markets are more than 10,000 km apart. This method is not reliable at that distance.")
    lat = np.radians([m[0] for m in markets])
    lon = np.radians([m[1] for m in markets])
    weight = np.array([m[2] for m in markets])
    vectors = np.column_stack((np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)))

    def pull(at: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Unit tangent directions from `at` to each market, and the angles to them."""
        cosine = np.clip(vectors @ at, -1.0, 1.0)
        tangent = vectors - cosine[:, None] * at
        length = np.linalg.norm(tangent, axis=1)
        return tangent / np.where(length > 1e-12, length, 1.0)[:, None], np.arctan2(length, cosine)

    def total(at: np.ndarray) -> float:
        return float(weight @ pull(at)[1])

    def step(at: np.ndarray, move: np.ndarray) -> np.ndarray:
        size = float(np.linalg.norm(move))
        if size < 1e-15:
            return at
        moved = math.cos(size) * at + math.sin(size) * move / size
        return moved / np.linalg.norm(moved)

    # A market is itself the best place when the pull of all the others is no stronger than its own weight.
    best = min(range(len(markets)), key=lambda i: total(vectors[i]))
    directions, angles = pull(vectors[best])
    here = angles < 1e-10
    force = (weight[:, None] * directions)[~here].sum(axis=0) if (~here).any() else np.zeros(3)
    if np.linalg.norm(force) <= weight[here].sum() * (1 + 1e-12):
        return markets[best][0], markets[best][1]

    # Otherwise step off that market downhill; every later step lowers the total, so no market is met again.
    point, size = vectors[best], 0.1
    while total(step(vectors[best], size * force / np.linalg.norm(force))) >= total(vectors[best]) and size > 1e-12:
        size /= 2
    point = step(vectors[best], size * force / np.linalg.norm(force))
    for _ in range(10_000):
        directions, angles = pull(point)
        move = (weight[:, None] * directions).sum(axis=0) / (weight / np.maximum(angles, 1e-15)).sum()
        point = step(point, move)
        if np.linalg.norm(move) < 1e-10:
            break
    return math.degrees(math.asin(max(-1.0, min(1.0, float(point[2]))))), math.degrees(math.atan2(point[1], point[0]))


def freight_plan(hubs: Sequence[Mapping[str, Any]], markets: Sequence[Mapping[str, Any]],
                 rate_per_ton_km: float) -> dict[str, Any]:
    """Cheapest way to serve every market from the hubs within their capacity, by great-circle distance."""
    rate = _finite_number(rate_per_ton_km, "Freight rate")
    if rate <= 0:
        raise ValueError("Freight rate must be greater than zero.")
    distance = {
        (str(hub["name"]), str(market["market"])): haversine_km(hub["lat"], hub["lon"], market["lat"], market["lon"])
        for hub in hubs for market in markets
    }
    if not distance:
        raise ValueError("Add at least one hub and one market.")
    if len({str(hub["name"]) for hub in hubs}) < len(hubs) or len({str(market["market"]) for market in markets}) < len(markets):
        raise ValueError("Give every hub and every market its own name.")
    demand = {str(market["market"]): _finite_number(market["demand_tons_yr"], "Annual demand") for market in markets}
    result = optimize_supply_chain_network(
        [{"supplier": hub["name"], "supply_capacity": hub["capacity_tons"]} for hub in hubs],
        [{"site": name, "demand": amount} for name, amount in demand.items()],
        [{"supplier": hub, "site": market, "unit_cost": km * rate, "capacity": demand[market]}
         for (hub, market), km in distance.items()],
        # Dearer than any lane, so demand is left out only when the hubs have no capacity for it.
        unmet_demand_penalty_per_unit=10.0 * (max(distance.values()) * rate + 1.0),
    )
    if result["status"] != "OPTIMAL":
        raise ValueError(result.get("warning") or "No freight plan was found.")
    lanes = [
        {"Origin Hub": row["Supplier"], "Destination Market": row["Site"],
         "Distance (km)": distance[(row["Supplier"], row["Site"])],
         "Annual Flow (Tons)": row["Units shipped"], "Annual Freight Cost ($)": row["Transport cost"]}
        for row in result["shipment_plan"].to_dict("records") if row["Units shipped"] > 1e-6
    ]
    return {"lanes": pd.DataFrame(lanes), "total_cost": result["transport_cost"],
            "unmet_tons": result["total_unmet_demand"], "distances": distance}


def solve_warehouse_plan(customers: Sequence[Mapping[str, Any]], warehouses: Sequence[Mapping[str, Any]],
                         cost_weight: float, carbon_weight: float, *,
                         cost_per_unit_km: float = 1.25, kg_co2e_per_unit_km: float = 0.22) -> dict[str, Any]:
    """Assign each customer to one open warehouse within capacity.

    Dollars and kilograms cannot be added, so each is first divided by the lowest value it can
    reach on its own. The weights then trade a percentage of cost against a percentage of carbon.
    """
    w_cost, w_carbon = _finite_number(cost_weight, "Cost weight"), _finite_number(carbon_weight, "Carbon weight")
    cost_rate = _finite_number(cost_per_unit_km, "Transport cost per unit-km")
    carbon_rate = _finite_number(kg_co2e_per_unit_km, "Emission factor per unit-km")
    if min(w_cost, w_carbon, cost_rate, carbon_rate) < 0:
        raise ValueError("Weights and rates cannot be negative.")
    if w_cost + w_carbon <= 0:
        raise ValueError("Set at least one weight above zero. With both at zero there is nothing to optimise.")
    if not customers or not warehouses:
        raise ValueError("Add at least one customer and one warehouse.")
    demand = [_finite_number(row.get("Demand"), f"Demand for {row.get('Customer')}") for row in customers]
    fixed = [_finite_number(row.get("fixed_cost"), f"Fixed cost for {row.get('name')}") for row in warehouses]
    capacity = [_finite_number(row.get("capacity"), f"Capacity for {row.get('name')}") for row in warehouses]
    if min(demand) < 0 or min(fixed) < 0 or min(capacity) < 0:
        raise ValueError("Demand, fixed cost and capacity cannot be negative.")
    rows, sites = range(len(customers)), range(len(warehouses))
    km = {(i, j): haversine_km(customers[i]["lat"], customers[i]["lon"], warehouses[j]["lat"], warehouses[j]["lon"])
          for i in rows for j in sites}

    def solve(money_scale: float, carbon_scale: float) -> tuple[str, float, float, list[int]]:
        model = pulp.LpProblem("Warehouse_Assignment", pulp.LpMinimize)
        opened = [pulp.LpVariable(f"open_{j}", cat="Binary") for j in sites]
        serve = {(i, j): pulp.LpVariable(f"serve_{i}_{j}", cat="Binary") for i in rows for j in sites}
        money = pulp.lpSum(fixed[j] * opened[j] for j in sites) + pulp.lpSum(
            km[i, j] * cost_rate * demand[i] * serve[i, j] for i in rows for j in sites)
        carbon = pulp.lpSum(km[i, j] * carbon_rate * demand[i] * serve[i, j] for i in rows for j in sites)
        model += money_scale * money + carbon_scale * carbon
        for i in rows:
            model += pulp.lpSum(serve[i, j] for j in sites) == 1
        for j in sites:
            model += pulp.lpSum(demand[i] * serve[i, j] for i in rows) <= capacity[j] * opened[j]
            for i in rows:
                model += serve[i, j] <= opened[j]
        model.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=20))
        outcome = _solver_outcome(model)
        if outcome not in {"PROVEN_OPTIMAL", "BEST_FOUND"}:
            return outcome, 0.0, 0.0, []
        chosen = [max(sites, key=lambda j: pulp.value(serve[i, j]) or 0.0) for i in rows]
        used = set(chosen)
        return (outcome, sum(fixed[j] for j in used) + sum(km[i, chosen[i]] * cost_rate * demand[i] for i in rows),
                sum(km[i, chosen[i]] * carbon_rate * demand[i] for i in rows), chosen)

    cheapest = solve(1.0, 0.0)
    if not cheapest[3]:
        status = "Infeasible" if cheapest[0] == "INFEASIBLE" else "Not solved"
        return {"status": status, "total_cost": None, "total_carbon_kg": None, "minimum_cost": None, "rows": []}
    # Carbon falls with distance alone, so its lowest value ignores fixed costs.
    greenest = solve(0.0, 1.0) if w_carbon else cheapest
    plan = cheapest if not w_carbon else solve(w_cost / (cheapest[1] or 1.0), w_carbon / (greenest[2] or 1.0))
    if not plan[3]:
        return {"status": "Not solved", "total_cost": None, "total_carbon_kg": None, "minimum_cost": None, "rows": []}
    proven = all(part[0] == "PROVEN_OPTIMAL" for part in (cheapest, greenest, plan))
    assignment = []
    for i in rows:
        j = plan[3][i]
        assignment.append({
            "Customer": customers[i]["Customer"], "Assigned Warehouse": warehouses[j]["name"], "Demand": demand[i],
            "Distance (km)": round(km[i, j], 2),
            "Transport Cost per Unit ($)": round(km[i, j] * cost_rate, 2),
            "Transport Cost ($)": round(km[i, j] * cost_rate * demand[i], 2),
            "Emissions (kg CO2e)": round(km[i, j] * carbon_rate * demand[i], 2),
        })
    return {
        "status": "Optimal" if proven else "Best found, not proven optimal",
        "total_cost": plan[1], "total_carbon_kg": plan[2], "minimum_cost": cheapest[1], "rows": assignment,
        "warehouses_open": sorted({warehouses[j]["name"] for j in plan[3]}),
    }


# ----------------------------------------------------------------------------- comparison and carbon

SUPPLIER_CRITERIA = ("Unit Cost ($)", "Lead Time (Days)", "Carbon Score (kg CO2)", "Geopolitical Risk (1-10)")


def rank_suppliers(rows: Sequence[Mapping[str, Any]], weights: Mapping[str, float]) -> pd.DataFrame:
    """Score suppliers 0-100 on each criterion (lower is better), then take the weighted average.

    The best supplier in the list gets 100 on a criterion and the worst gets 0. If all are equal the
    criterion separates nobody and everyone gets 100.
    """
    names = [str(row.get("Supplier") or "").strip() for row in rows]
    if not names or not all(names):
        raise ValueError("Every row needs a supplier name.")
    values = {
        criterion: [_finite_number(row.get(criterion), f"{criterion} for {name}") for row, name in zip(rows, names)]
        for criterion in weights
    }
    for criterion, column in values.items():
        if min(column) < 0:
            raise ValueError(f"{criterion} cannot be negative.")

    def scaled(value: float, column: list[float]) -> float:
        low, high = min(column), max(column)
        return 100.0 if high == low else 100.0 * (high - value) / (high - low)

    card = score_supplier_performance(
        [{"supplier": name, "scores": {c: scaled(values[c][i], values[c]) for c in weights}} for i, name in enumerate(names)],
        weights,
    )["scorecard"]
    raw = pd.DataFrame({"Supplier": names, **values})
    ranked = raw.merge(card[["Supplier", "Composite score (0–100)"]], on="Supplier")
    ranked = ranked.rename(columns={"Composite score (0–100)": "Weighted Score"})
    return ranked.sort_values("Weighted Score", ascending=False, kind="stable").reset_index(drop=True)


def non_dominated(frame: pd.DataFrame, minimise: Sequence[str]) -> list[bool]:
    """True where no other row is at least as good on every objective and better on one."""
    keep, complete = pareto_mask(frame[list(minimise)], [True] * len(minimise))
    if not complete.all():
        raise ValueError("Every row needs a number for each objective.")
    return [bool(value) for value in keep]


def emissions_table(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    """Tonnes CO2e per activity row: amount x factor, through the carbon engine."""
    output = []
    for row in rows:
        source = str(row.get("Activity") or "").strip()
        scope = str(row.get("Scope") or "").strip()
        if not source or not scope:
            raise ValueError("Every row needs a scope and an activity.")
        unit = str(row.get("Unit") or "").strip()
        result = calculate_carbon_emissions(
            row.get("Amount"), row.get("Factor (kg CO2e per unit)"),
            activity_unit=unit, factor_unit=f"kg CO2e per {unit}" if unit else "",
            factor_source=str(row.get("Factor source") or ""), factor_date=str(row.get("Factor date") or ""),
            boundary=scope,
        )
        output.append({
            "Scope": scope, "Activity": source, "Amount": result["activity_amount"], "Unit": unit,
            "Factor (kg CO2e per unit)": result["emission_factor_kg_co2e_per_activity_unit"],
            "Factor source": result["factor_source"], "Factor date": result["factor_date"],
            "Emissions (t CO2e)": result["emissions_tonnes_co2e"],
        })
    if not output:
        raise ValueError("Enter at least one activity.")
    return pd.DataFrame(output)


# ----------------------------------------------------------------------------- hashes, records, messages

def sha256_hex(content: str | bytes) -> str:
    """SHA-256 fingerprint of the content (UTF-8 for text)."""
    return hashlib.sha256(content.encode("utf-8") if isinstance(content, str) else content).hexdigest()


_CHAIN_FIELDS = ("Record", "Timestamp", "User", "Entry", "Previous hash")
CHAIN_START = "0" * 64


def _record_hash(record: Mapping[str, Any]) -> str:
    return sha256_hex(json.dumps([record[field] for field in _CHAIN_FIELDS], ensure_ascii=False))


def add_chain_record(chain: Sequence[Mapping[str, Any]], *, timestamp: str, user: str, entry: str) -> list[dict[str, Any]]:
    """Return the chain with one more record, whose SHA-256 covers the hash of the record before it."""
    text = str(entry or "").strip()
    if not text:
        raise ValueError("Enter what happened.")
    record: dict[str, Any] = {
        "Record": len(chain) + 1, "Timestamp": str(timestamp), "User": str(user), "Entry": text,
        "Previous hash": chain[-1]["SHA-256"] if chain else CHAIN_START,
    }
    record["SHA-256"] = _record_hash(record)
    return [*(dict(item) for item in chain), record]


def first_broken_record(chain: Sequence[Mapping[str, Any]]) -> int | None:
    """Number of the first record that no longer matches its hash or its predecessor, or None."""
    previous = CHAIN_START
    for number, record in enumerate(chain, start=1):
        if (any(field not in record for field in (*_CHAIN_FIELDS, "SHA-256"))
                or record["Record"] != number or record["Previous hash"] != previous
                or record["SHA-256"] != _record_hash(record)):
            return number
        previous = record["SHA-256"]
    return None


# ----------------------------------------------------------------------------- draft files

_LATEX_SPECIAL = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}


def latex_text(value: Any) -> str:
    """Escape text so that LaTeX prints it as typed."""
    return "".join(_LATEX_SPECIAL.get(character, character) for character in str(value))


def draft_paper_latex(title: str, analogies: Sequence[Mapping[str, Any]], *, journal: str = "",
                      source_equation: str = "", reformulation: str = "") -> str:
    """LaTeX outline of a paper about the recorded analogies. It claims no result."""
    to_do = "TO DO by the author: "
    table_rows = "\n".join(
        " & ".join(latex_text(row.get(column, "")) for column in ("Source Domain", "Target IE Problem", "Structural Homology", "Evidence")) + r" \\"
        for row in analogies
    ) or r"None recorded & & & \\"
    target = f"\nIntended journal: {latex_text(journal)}." if journal.strip() else ""
    return rf"""% UNVERIFIED DRAFT. Nothing in this file has been proved or tested.
\documentclass[11pt]{{article}}
\usepackage{{amsmath,booktabs,tabularx}}
\title{{{latex_text(title)}}}
\author{{{to_do}author names}}
\begin{{document}}
\maketitle

\begin{{abstract}}
{to_do}state the problem, the method and the measured result.{target}
\end{{abstract}}

\section{{Introduction}}
{to_do}describe the problem and cite the related work that you have read.

\section{{Proposed analogies}}
The table lists hypotheses. The last column shows what supports each one.

\begin{{table}}[h]
\begin{{tabularx}}{{\textwidth}}{{XXXX}}
\toprule
Source field & Industrial engineering problem & Correspondence & Evidence \\
\midrule
{table_rows}
\bottomrule
\end{{tabularx}}
\end{{table}}

\section{{Formulation}}
Original equation: {latex_text(source_equation) or to_do + "add the original equation."}

Operations-research version: {latex_text(reformulation) or to_do + "add the objective, variables and constraints."}

\section{{Test of the analogy}}
{to_do}report the data, the comparison method, the result and its uncertainty.

\section{{Limitations}}
{to_do}state where the analogy fails.

\end{{document}}
"""


def draft_smoothing_script(title: str) -> str:
    """Starter script: how exponential smoothing changes the variance of simulated demand."""
    return f'''"""Starter script for a draft paper. Replace the simulated demand with your own data.

Working title: {" ".join(str(title).split()).replace(chr(92), "/").replace(chr(34), chr(39))}
It compares the variance of simulated demand before and after exponential smoothing.
It does not test any analogy between fields.
"""
import numpy as np
import pandas as pd

SEED, PERIODS, MEAN_DEMAND, SMOOTHING = 42, 200, 120, 0.3


def run() -> pd.DataFrame:
    demand = np.random.default_rng(SEED).poisson(MEAN_DEMAND, PERIODS)
    smoothed = pd.Series(demand, dtype=float).ewm(alpha=SMOOTHING, adjust=False).mean()
    table = pd.DataFrame({{
        "Period": [f"P{{i + 1:03d}}" for i in range(PERIODS)],
        "Simulated demand": demand,
        "Smoothed demand": smoothed,
    }})
    ratio = table["Smoothed demand"].var() / table["Simulated demand"].var()
    print(table.head(10).to_string(index=False))
    print(f"Variance after smoothing / before: {{ratio:.3f}}")
    return table


if __name__ == "__main__":
    run()
'''


# ----------------------------------------------------------------------------- research pages

def byproduct_exchange(disposal_cost: float, virgin_cost: float, moving_cost: float, supplier_share_pct: float = 50.0) -> dict[str, Any]:
    """Price per tonne that splits the gain from a by-product exchange (Nash bargaining, two firms).

    The supplier avoids its disposal cost. The buyer avoids buying new material and pays to move and
    treat the by-product. An equal share is the Nash solution for two equally strong parties. A
    negative price means the supplier pays the buyer to take the material.
    """
    disposal, virgin, moving = (
        _finite_number(value, label) for value, label in
        ((disposal_cost, "Disposal cost"), (virgin_cost, "New material cost"), (moving_cost, "Moving and treatment cost"))
    )
    if min(disposal, virgin, moving) < 0:
        raise ValueError("Costs cannot be negative.")
    share = _percent(supplier_share_pct, "Supplier share") / 100
    gain = disposal + virgin - moving
    if gain <= 0:
        return {"gain": gain, "price": None, "supplier_gain": None, "buyer_gain": None}
    return {"gain": gain, "price": share * gain - disposal, "supplier_gain": share * gain, "buyer_gain": (1 - share) * gain}


def check_predictions(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    """Compare each prediction with its measurement. One result outside the tolerance contradicts it."""
    output = []
    for row in rows:
        claim = str(row.get("Prediction") or "").strip()
        if not claim:
            raise ValueError("Every row needs a prediction in words.")
        predicted = _finite_number(row.get("Predicted value"), f"Predicted value for {claim}")
        observed = _finite_number(row.get("Measured value"), f"Measured value for {claim}")
        tolerance = _finite_number(row.get("Tolerance (+/- %)"), f"Tolerance for {claim}")
        if predicted == 0 or tolerance < 0:
            raise ValueError(f"{claim}: a percentage tolerance needs a predicted value other than zero and cannot be negative.")
        error = 100 * abs(observed - predicted) / abs(predicted)
        output.append({
            "Prediction": claim, "Predicted value": predicted, "Measured value": observed, "Tolerance (+/- %)": tolerance,
            "Error (%)": error, "Result": "Contradicted" if error > tolerance else "Not contradicted",
        })
    if not output:
        raise ValueError("Enter at least one prediction.")
    return pd.DataFrame(output)


def assignment_qubo(costs: pd.DataFrame) -> dict[str, Any]:
    """QUBO form of a one-to-one assignment, with its exact optimum from a classical method.

    Energy = sum of c x + P x (each row chosen once) + P x (each column chosen once), as squared
    deviations from 1. P is larger than the sum of all costs, so no broken rule can pay off.
    """
    table = costs.apply(pd.to_numeric, errors="coerce")
    size = len(table)
    if table.shape != (size, size) or not 2 <= size <= 8:
        raise ValueError("Enter a square cost table with 2 to 8 rows and as many columns.")
    values = table.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Every cost must be a number that is zero or more.")
    penalty = 1.0 + float(values.sum())
    count = size * size
    matrix = np.zeros((count, count))
    for first in range(count):
        matrix[first, first] = values.flat[first] - 2 * penalty
        for second in range(first + 1, count):
            if first // size == second // size or first % size == second % size:
                matrix[first, second] = 2 * penalty
    names = [f"{row} / {column}" for row in table.index for column in table.columns]
    chosen_rows, chosen_columns = optimize.linear_sum_assignment(values)
    return {
        "qubo": pd.DataFrame(matrix, index=names, columns=names), "offset": 2 * size * penalty, "penalty": penalty,
        "assignment": [(table.index[r], table.columns[c]) for r, c in zip(chosen_rows, chosen_columns)],
        "minimum_cost": float(values[chosen_rows, chosen_columns].sum()),
    }


DEMAND_SHAPES = ("Normal", "Poisson", "Lognormal", "Gamma", "Uniform")


def _demand_sample(shape: str, mean: float, sd: float, size: int, seed: int) -> np.ndarray:
    """Random demand with the given mean and standard deviation (Poisson: the mean only), never below zero."""
    rng = np.random.default_rng(seed)
    if shape == "Poisson":
        return rng.poisson(mean, size).astype(float)
    if sd == 0:
        return np.full(size, mean)
    if shape == "Normal":
        if sd > mean / 2:
            raise ValueError("With a standard deviation above half the mean, normal demand would often be negative. Choose Lognormal or Gamma.")
        return np.maximum(0.0, rng.normal(mean, sd, size))
    if shape == "Lognormal":
        variance = math.log(1 + (sd / mean) ** 2)
        return rng.lognormal(math.log(mean) - variance / 2, math.sqrt(variance), size)
    if shape == "Gamma":
        return rng.gamma((mean / sd) ** 2, sd**2 / mean, size)
    if shape == "Uniform":
        if sd * math.sqrt(3) > mean:
            raise ValueError("With this standard deviation, uniform demand would go below zero. Choose Lognormal or Gamma.")
        return np.maximum(0.0, rng.uniform(mean - sd * math.sqrt(3), mean + sd * math.sqrt(3), size))
    raise ValueError(f"Choose one of: {', '.join(DEMAND_SHAPES)}.")


def _run_stock(start: float, supply: np.ndarray, demand: np.ndarray) -> tuple[list[float], list[float]]:
    stock, closing, unmet = start, [], []
    for arriving, wanted in zip(supply, demand):
        available = stock + arriving
        sold = min(available, wanted)
        stock = available - sold
        closing.append(stock)
        unmet.append(wanted - sold)
    return closing, unmet


def simulate_shocks(periods: int, shape: str, mean_demand: float, sd_demand: float, starting_stock: float,
                    supply_per_period: float, shocks: Sequence[Mapping[str, Any]], seed: int) -> pd.DataFrame:
    """Stock with and without shocks, on the same random demand. Unmet demand is lost.

    A shock changes demand and supply by a percentage from its first to its last period. Shocks that
    overlap are multiplied together.
    """
    horizon = _whole(periods, "Periods", 1, 2000)
    mean, sd = _finite_number(mean_demand, "Mean demand"), _finite_number(sd_demand, "Demand standard deviation")
    start, supply = _finite_number(starting_stock, "Starting stock"), _finite_number(supply_per_period, "Supply per period")
    if mean <= 0 or min(sd, start, supply) < 0:
        raise ValueError("Mean demand must be above zero. Standard deviation, stock and supply cannot be negative.")
    demand_factor, supply_factor = np.ones(horizon), np.ones(horizon)
    for row in shocks:
        name = str(row.get("Shock") or "").strip() or "a shock without a name"
        first = _whole(row.get("First period"), f"First period of {name}", 1, horizon)
        last = _whole(row.get("Last period"), f"Last period of {name}", first, horizon)
        for column, factor in (("Demand change (%)", demand_factor), ("Supply change (%)", supply_factor)):
            change = _finite_number(row.get(column), f"{column} of {name}")
            if change < -100:
                raise ValueError(f"{column} of {name} cannot be below -100.")
            factor[first - 1:last] *= 1 + change / 100
    demand = _demand_sample(shape, mean, sd, horizon, _whole(seed, "Seed", 0, 2**32 - 1))
    plain_stock, plain_unmet = _run_stock(start, np.full(horizon, supply), demand)
    shocked_stock, shocked_unmet = _run_stock(start, supply * supply_factor, demand * demand_factor)
    return pd.DataFrame({
        "Period": range(1, horizon + 1),
        "Demand": demand, "Stock": plain_stock, "Unmet demand": plain_unmet,
        "Demand with shocks": demand * demand_factor, "Supply with shocks": supply * supply_factor,
        "Stock with shocks": shocked_stock, "Unmet demand with shocks": shocked_unmet,
    })


HASH_METHODS = {"SHA-256": "sha256", "SHA3-512": "sha3_512", "BLAKE2b": "blake2b"}


def reproducibility_manifest(details: Mapping[str, Any], files: Mapping[str, bytes], method: str) -> str:
    """JSON list of the files' hashes and of the settings that the author typed in."""
    algorithm = HASH_METHODS[method]
    return json.dumps({
        "hash_algorithm": algorithm,
        "files": {name: hashlib.new(algorithm, content).hexdigest() for name, content in sorted(files.items())},
        "details": dict(details),
    }, indent=2, ensure_ascii=False)


VERIFY_SCRIPT = '''"""Check files and package versions against manifest.json. Run it in the folder with the files.

It shows whether the files are unchanged and the listed packages match. It does not re-run the study.
"""
import hashlib
import json
import sys
from importlib import metadata
from pathlib import Path

folder = Path(__file__).resolve().parent
manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
problems = 0

for name, expected in manifest["files"].items():
    path = folder / name
    if not path.is_file():
        result = "MISSING"
    elif hashlib.new(manifest["hash_algorithm"], path.read_bytes()).hexdigest() == expected:
        result = "same"
    else:
        result = "CHANGED"
    problems += result != "same"
    print(f"{result:8} {name}")

for item in manifest["details"].get("packages", "").replace(",", "\\n").splitlines():
    name, _, wanted = (part.strip() for part in item.partition("=="))
    if not name or not wanted:
        continue
    try:
        installed = metadata.version(name)
    except metadata.PackageNotFoundError:
        installed = "not installed"
    problems += installed != wanted
    print(f"{'same' if installed == wanted else 'DIFFERENT':8} {name} {wanted} (installed: {installed})")

print("No differences found." if not problems else f"{problems} difference(s) found.")
sys.exit(1 if problems else 0)
'''


def code_structure(source: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(functions, assertions) found in Python source by reading it. The code is not run."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(f"Python cannot read this code. Line {exc.lineno}: {exc.msg}.") from exc
    except (ValueError, RecursionError, MemoryError) as exc:
        raise ValueError("Python cannot read this code. It may contain invalid characters or be nested too deeply.") from exc

    def count(nodes: Sequence[ast.AST], *kinds: type) -> int:
        return sum(isinstance(node, kinds) for node in nodes)

    functions, assertions = [], []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inside = list(ast.walk(node))
            arguments = node.args
            names = [a.arg for a in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)]
            functions.append({
                "Function": node.name, "Line": node.lineno, "Arguments": ", ".join(names),
                "Branches": count(inside, ast.If, ast.IfExp, ast.Match), "Loops": count(inside, ast.For, ast.While, ast.AsyncFor),
                "Assertions": count(inside, ast.Assert), "Raises": count(inside, ast.Raise), "Returns": count(inside, ast.Return),
            })
        elif isinstance(node, ast.Assert):
            assertions.append({"Line": node.lineno, "Condition checked": ast.unparse(node.test)})
    return (
        pd.DataFrame(functions, columns=["Function", "Line", "Arguments", "Branches", "Loops", "Assertions", "Raises", "Returns"]),
        pd.DataFrame(assertions, columns=["Line", "Condition checked"]).sort_values("Line", ignore_index=True),
    )


# One model for every language: minimise cost x quantity, within limits, with a minimum total.
_PYTHON_DATA = """# {names}
COST = {cost}
LOW = {low}
HIGH = {high}
REQUIRED = {required}
"""
_MODEL_TEMPLATES = {
    "PuLP (Python)": "import pulp\n\n" + _PYTHON_DATA + """
model = pulp.LpProblem("cost_model", pulp.LpMinimize)
x = {{i: pulp.LpVariable(f"x_{{i}}", LOW[i], HIGH[i], cat="{pulp_kind}") for i in COST}}
model += pulp.lpSum(COST[i] * x[i] for i in COST)
model += pulp.lpSum(x.values()) >= REQUIRED, "required_total"
model.solve(pulp.PULP_CBC_CMD(msg=False))

print("Status:", pulp.LpStatus[model.status])
print("Total cost:", pulp.value(model.objective))
for i in x:
    print(i, x[i].value())
""",
    "Pyomo (Python)": "import pyomo.environ as pyo\n\n" + _PYTHON_DATA + """
model = pyo.ConcreteModel()
model.I = pyo.Set(initialize=list(COST))
model.x = pyo.Var(model.I, domain=pyo.{pyomo_kind}, bounds=lambda m, i: (LOW[i], HIGH[i]))
model.total_cost = pyo.Objective(expr=sum(COST[i] * model.x[i] for i in model.I), sense=pyo.minimize)
model.required_total = pyo.Constraint(expr=sum(model.x[i] for i in model.I) >= REQUIRED)
result = pyo.SolverFactory("cbc").solve(model)

print(result.solver.termination_condition)
model.x.display()
""",
    "Gurobi (Python)": "import gurobipy as gp\nfrom gurobipy import GRB\n\n" + _PYTHON_DATA + """
model = gp.Model("cost_model")
x = model.addVars(list(COST), lb=LOW, ub=HIGH, obj=COST, vtype=GRB.{gurobi_kind}, name="x")
model.addConstr(x.sum() >= REQUIRED, "required_total")
model.optimize()

if model.Status == GRB.OPTIMAL:
    for i in COST:
        print(i, x[i].X)
""",
    "OR-Tools (Python)": "from ortools.linear_solver import pywraplp\n\n" + _PYTHON_DATA + """
solver = pywraplp.Solver.CreateSolver("SCIP")
x = {{i: solver.{ortools_kind}(LOW[i], HIGH[i], f"x_{{i}}") for i in COST}}
solver.Minimize(sum(COST[i] * x[i] for i in COST))
solver.Add(sum(x.values()) >= REQUIRED)
status = solver.Solve()

print("Optimal" if status == pywraplp.Solver.OPTIMAL else f"Status code {{status}}")
for i in x:
    print(i, x[i].solution_value())
""",
    "CVXPY (Python)": "import cvxpy as cp\nimport numpy as np\n\n" + _PYTHON_DATA + """
cost, low, high = (np.array(list(values.values())) for values in (COST, LOW, HIGH))
x = cp.Variable(len(cost), integer={is_integer})
model = cp.Problem(cp.Minimize(cost @ x), [x >= low, x <= high, cp.sum(x) >= REQUIRED])
model.solve()

print(model.status, model.value)
print(x.value)
""",
    "JuMP (Julia)": """using JuMP, HiGHS

# {names}
cost = {cost_list}
low = {low_list}
high = {high_list}
required = {required}

model = Model(HiGHS.Optimizer)
@variable(model, low[i] <= x[i = 1:length(cost)] <= high[i]{julia_kind})
@constraint(model, sum(x) >= required)
@objective(model, Min, sum(cost[i] * x[i] for i in eachindex(cost)))
optimize!(model)

println(termination_status(model))
println(value.(x))
""",
    "AMPL": """# {names}
set I = 1..{count};
param cost {{I}};
param low {{I}};
param high {{I}};
param required;
var x {{i in I}}{ampl_kind} >= low[i], <= high[i];
minimize total_cost: sum {{i in I}} cost[i] * x[i];
subject to required_total: sum {{i in I}} x[i] >= required;

data;
param required := {required};
param: cost low high :=
{ampl_rows};

model;
solve;
display x;
""",
}
MODEL_LANGUAGES = tuple(_MODEL_TEMPLATES)


def cost_model_code(language: str, rows: Sequence[Mapping[str, Any]], required_total: float, kind: str) -> str:
    """Solver code for: minimise total cost, each quantity within its limits, total at least `required_total`.

    `kind` is "Continuous", "Integer" or "Yes/no" (limits 0 and 1 replace the item's own). Raises ValueError when no quantities can meet the total.
    """
    required = _finite_number(required_total, "Required total")
    names, cost, low, high = [], {}, {}, {}
    for number, row in enumerate(rows, start=1):
        name = " ".join(str(row.get("Item") or f"Item {number}").split())
        cost[number] = _finite_number(row.get("Cost per unit"), f"Cost per unit of {name}")
        low[number] = 0.0 if kind == "Yes/no" else _finite_number(row.get("Minimum"), f"Minimum of {name}")
        high[number] = 1.0 if kind == "Yes/no" else _finite_number(row.get("Maximum"), f"Maximum of {name}")
        if low[number] > high[number]:
            raise ValueError(f"{name}: the minimum is above the maximum.")
        names.append(f"{number} = {name}")
    if not names:
        raise ValueError("Enter at least one item.")
    whole = kind != "Continuous"
    if required > sum(math.floor(value) if whole else value for value in high.values()):
        raise ValueError("No solution exists: the maximum quantities add up to less than the required total.")
    return _MODEL_TEMPLATES[language].format(
        names="; ".join(names), cost=cost, low=low, high=high, required=required, count=len(names),
        cost_list=list(cost.values()), low_list=list(low.values()), high_list=list(high.values()),
        ampl_rows="\n".join(f"{i} {cost[i]} {low[i]} {high[i]}" for i in cost),
        is_integer=whole, pulp_kind="Integer" if whole else "Continuous", pyomo_kind="Integers" if whole else "Reals",
        gurobi_kind="INTEGER" if whole else "CONTINUOUS", ortools_kind="IntVar" if whole else "NumVar",
        julia_kind=", Int" if whole else "", ampl_kind=" integer" if whole else "",
    )


def _bibtex_marks(text: str) -> tuple[dict[tuple[str, int], list[int]], dict[int, int]]:
    """Where each brace and quote stands, by the depth of the braces before it. One pass for the whole file."""
    places, depths, depth = {}, {}, 0
    for found in re.finditer(r'[{}"]', text):
        mark, position = found.group(), found.start()
        places.setdefault((mark, depth), []).append(position)
        depths[position] = depth
        depth += (mark == "{") - (mark == "}")
    return places, depths


def _bibtex_value(text: str, start: int, marks: tuple[dict[tuple[str, int], list[int]], dict[int, int]]) -> tuple[str, int]:
    """Value that starts at `start` ({braced}, "quoted" or bare) and the position after it."""
    if start < len(text) and text[start] in '{"':
        places, depths = marks
        closing = places.get(("}", depths[start] + 1) if text[start] == "{" else ('"', depths[start]), [])
        following = bisect.bisect_right(closing, start)
        if following < len(closing):
            return text[start + 1:closing[following]], closing[following] + 1
        return text[start + 1:start + 2001], len(text)  # Never closed: the start is enough to show it.
    match = re.compile(r"[^,}\s]*").match(text, start)
    return match.group(), match.end()


def parse_bibtex(text: str) -> list[dict[str, str]]:
    """Key, author, title, year and DOI of each BibTeX entry. A field that is not there stays empty."""
    entries, marks = [], _bibtex_marks(text)
    for head in re.finditer(r"@(\w+)\s*\{\s*([^,\s{}]+)\s*,", text):
        if head.group(1).lower() in {"comment", "string", "preamble"}:
            continue
        fields, position = {}, head.end()
        while match := re.compile(r"[\s,]*([\w-]+)\s*=\s*").match(text, position):
            value, position = _bibtex_value(text, match.end(), marks)
            fields[match.group(1).lower()] = " ".join(value.replace("{", "").replace("}", "").split())
        entries.append({"key": head.group(2), **{name: fields.get(name, "") for name in ("author", "title", "year", "doi")}})
    return entries


def bibtex_entry(key: str, fields: Mapping[str, str]) -> str:
    """One BibTeX entry with the fields that have a value."""
    lines = [f"  {name} = {{{str(value).strip()}}}" for name, value in fields.items() if str(value or "").strip()]
    return "@misc{" + ",\n".join([re.sub(r"[^\w:.-]+", "_", key.strip()) or "entry", *lines]) + "\n}\n"


def trend_to_limit(days: Sequence[float], readings: Sequence[float], limit: float) -> dict[str, Any]:
    """Straight-line trend of a condition reading and the days left until the line reaches the limit.

    `days_left` counts from the last reading. It is None, with the reason in `note`, when the line
    does not rise. It is a trend, not a failure prediction.
    """
    times = np.array([_finite_number(day, "Day") for day in days], dtype=float)
    values = np.array([_finite_number(reading, "Reading") for reading in readings], dtype=float)
    ceiling = _finite_number(limit, "Limit")
    if len(times) != len(values) or len(set(times.tolist())) < 3:
        raise ValueError("Enter readings from at least three different days.")
    fit = stats.linregress(times, values)
    last = float(times.max())
    result = {"rise_per_day": float(fit.slope), "r_squared": float(fit.rvalue**2), "line_today": float(fit.intercept + fit.slope * last), "days_left": None, "note": ""}
    if max(result["line_today"], float(values[times == last].max())) >= ceiling:
        result.update(days_left=0.0, note="The latest reading or the trend line is already at the limit.")
    elif fit.slope <= 0:
        result["note"] = "The readings are not rising, so the trend line does not reach the limit."
    else:
        result["days_left"] = (ceiling - result["line_today"]) / float(fit.slope)
    return result
