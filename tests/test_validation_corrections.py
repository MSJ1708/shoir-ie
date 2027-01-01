"""Defects found by the independent calculation review: hand-worked values, blanks and stale results."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import shoir_app_calculations as calc
from industrial_platform import (
    capital_metrics, capital_table_metrics, currency_convert, fmea_score, mrp_explode,
    predictive_maintenance_score, sustainability_accounting,
)
from industrial_platform_excellence import sustainability_scenario
from shoir_engine_studio import build_factorial_design, robust_stochastic_scenario_analysis
from shoir_industrial_workbook import SafeFormulaEngine
from shoir_resilience_suite import disrupted_capacity_share, solve_transport_allocation
from test_platform_calculations import open_app, press  # noqa: F401 - open_app is a fixture

FLOWS = pd.DataFrame({"Year": [1, 2], "Cash Flow": [110.0, 121.0]})


# --------------------------------------------------------------------------- Investment

def test_capital_metrics_match_a_hand_calculation():
    # 110/1.1 + 121/1.21 = 200, so an investment of 200 breaks even at 10%.
    result = capital_table_metrics(200, FLOWS, 0.1)
    assert result["NPV"] == pytest.approx(0, abs=1e-9)
    assert result["IRR"] == pytest.approx(0.1)
    assert result["Payback Period"] == pytest.approx(1 + 90 / 121)
    assert capital_table_metrics(200, FLOWS.iloc[:1], 0.1, salvage_value=110)["IRR"] == pytest.approx(0.1)


def test_cash_flows_are_placed_by_year_and_not_by_row():
    swapped = FLOWS.iloc[::-1].reset_index(drop=True)
    assert capital_table_metrics(200, swapped, 0.1) == capital_table_metrics(200, FLOWS, 0.1)


@pytest.mark.parametrize("table", [
    pd.DataFrame({"Year": [1, 2], "Cash Flow": [110.0, np.nan]}),  # gave an IRR of 1000%
    pd.DataFrame({"Year": [1, 3], "Cash Flow": [110.0, 121.0]}),   # year 2 is missing
    pd.DataFrame({"Year": [1, 1], "Cash Flow": [110.0, 121.0]}),
    pd.DataFrame({"Year": [None], "Cash Flow": [None]}),
])
def test_incomplete_cash_flows_give_no_figures(table):
    with pytest.raises(ValueError):
        capital_table_metrics(200, table, 0.1)


def test_no_single_rate_of_return_is_named_when_several_fit():
    # -1000, 3600, -4310, 1716 has a net present value of zero at 10%, 20% and 30%.
    result = capital_metrics(1000, [3600, -4310, 1716], 0.1)
    assert result["NPV"] == pytest.approx(0, abs=1e-6)
    assert result["IRR"] is None and "more than one rate" in result["Note"]


# --------------------------------------------------------------------------- Maintenance

LIMITS = pd.DataFrame({
    "AssetClass": ["Press"], "Temperature Alert": [70.0], "Temperature Action": [100.0],
    "Vibration Alert": [3.0], "Vibration Action": [5.0], "Service Hours": [4000.0],
})


def one_asset(limits=LIMITS, **readings):
    row = {"Asset": "Press-02", "AssetClass": "Press", "Temperature": 82.0, "Vibration": 1.0, "RuntimeHours": 10.0, **readings}
    return predictive_maintenance_score(pd.DataFrame([row]), limits).iloc[0]


def test_a_known_alert_is_shown_when_another_reading_is_missing():
    result = one_asset(Vibration=np.nan)
    assert result["Condition"] == "Insufficient data" and math.isnan(result["Risk Score"])
    assert "Temperature at or above the alert limit" in result["Reason"] and "No valid reading for Vibration" in result["Reason"]
    assert result["Maintenance Action"].startswith("Check the cause")


def test_a_known_alert_is_shown_when_a_limit_is_missing():
    result = one_asset(LIMITS.drop(columns="Service Hours"))
    assert result["Condition"] == "No limits entered"
    assert "Temperature at or above the alert limit" in result["Reason"]


def test_an_asset_with_an_alert_is_listed_before_one_without():
    rows = pd.DataFrame({
        "Asset": ["Quiet", "Hot"], "AssetClass": "Press", "Temperature": [20.0, 82.0],
        "Vibration": [np.nan, np.nan], "RuntimeHours": [10.0, 10.0],
    })
    assert predictive_maintenance_score(rows, LIMITS)["Asset"].tolist() == ["Hot", "Quiet"]


def test_a_maintenance_verdict_is_removed_when_a_reading_changes(open_app):  # noqa: F811
    at = open_app("Predictive Maintenance Digital Twin")
    at.session_state["maint_limits_df"] = LIMITS
    at.session_state["maint_df"] = pd.DataFrame({"Asset": ["Press-02"], "AssetClass": ["Press"], "Temperature": [20.0], "Vibration": [1.0], "RuntimeHours": [10.0]})
    press(at.run(), "maint_run")
    assert at.session_state["maint_result"]["Condition"].tolist() == ["Below entered limits"]
    at.run()
    assert "maint_result" in at.session_state  # Nothing changed, so the result stays.
    at.session_state["maint_df"] = at.session_state["maint_df"].assign(Temperature=150.0)
    at.run()
    assert "maint_result" not in at.session_state
    assert any("inputs have changed" in i.value for i in at.info)


def test_the_investment_screen_explains_a_blank_year(open_app):  # noqa: F811
    at = press(open_app("Capital Investment & Engineering Economics"), "capex_run")
    assert at.session_state["capex_result"]["IRR"] is not None
    at.session_state["capex_df"] = pd.DataFrame({"Year": [1, 2], "Cash Flow": [45000.0, None]})
    press(at.run(), "capex_run")
    assert "capex_result" not in at.session_state
    assert any("Every row needs a year and a cash flow" in e.value for e in at.error)


# --------------------------------------------------------------------------- Tables with blanks

@pytest.mark.parametrize("engine", [sustainability_accounting, sustainability_scenario])
@pytest.mark.parametrize("quantity,factor", [(None, 0.42), (1000, None), (-5, 0.42), (1000, "about 0.4")])
def test_an_activity_without_a_usable_number_is_not_counted_as_zero(engine, quantity, factor):
    table = pd.DataFrame({"Activity": ["Power", "Diesel"], "Scope": ["Scope 2", "Scope 1"], "Quantity": [100, quantity], "EmissionFactor": [0.4, factor]}, dtype=object)
    with pytest.raises(ValueError, match="Diesel"):
        engine(table)


def test_other_tables_refuse_missing_numbers():
    with pytest.raises(ValueError, match="DemandQty"):
        mrp_explode(pd.DataFrame({"Product": ["P"], "DemandQty": [None]}), pd.DataFrame({"Parent": ["P"], "Component": ["C"], "QtyPer": [2]}))
    for score in (0, 11, 2.5, None):
        with pytest.raises(ValueError, match="1 to 10"):
            fmea_score(pd.DataFrame({"Severity": [score], "Occurrence": [5], "Detection": [5]}))
    money = pd.DataFrame({"Amount": [100.0, 92.0], "Currency": ["USD", "eur"]})
    assert currency_convert(money, "Amount", "Currency", "usd", {"USD": 1, "EUR": 0.92})["Base Amount"].tolist() == pytest.approx([100, 100])
    for rates in ({"USD": 1}, {"USD": 3.75, "EUR": 4.1}, {"USD": 1, "EUR": 0}):
        with pytest.raises(ValueError):
            currency_convert(money, "Amount", "Currency", "USD", rates)


def test_a_missing_bad_case_cannot_make_an_option_look_best():
    states = pd.DataFrame({
        "Decision": ["A", "A", "B", "B"], "State": ["Base", "Shock"] * 2,
        "Probability": [0.8, 0.2] * 2, "Cost": [100.0, None, 120.0, 150.0],
    })
    with pytest.raises(ValueError, match="A / Shock"):
        robust_stochastic_scenario_analysis(states, "Decision", "State", ["Cost"], {"Cost": True})
    with pytest.raises(ValueError, match="same scenarios"):
        robust_stochastic_scenario_analysis(states.drop(index=1), "Decision", "State", ["Cost"], {"Cost": True}, None)
    with pytest.raises(ValueError, match="add up to 1"):
        robust_stochastic_scenario_analysis(states.assign(Cost=1.0, Probability=0.8), "Decision", "State", ["Cost"], {"Cost": True})


def test_p95_uses_the_probabilities_entered():
    states = pd.DataFrame({"Decision": ["A"] * 3, "State": list("xyz"), "Probability": [0.90, 0.06, 0.04], "Cost": [100.0, 200.0, 900.0]})
    summary, _ = robust_stochastic_scenario_analysis(states, "Decision", "State", ["Cost"], {"Cost": True})
    assert summary["Expected Cost"].iloc[0] == pytest.approx(138)
    assert summary["P95 Cost"].iloc[0] == 200  # 96% of outcomes cost 200 or less.


def test_each_replication_is_one_full_set_of_runs():
    factors = pd.DataFrame({"Factor": ["Speed", "Heat"], "Low": [1, 10], "High": [2, 20]})
    design = build_factorial_design(factors, center_points=1, replications=3)
    for _, runs in design.groupby("Replication"):
        assert len(runs) == 5 and not runs.drop(columns=["Run", "RandomizedOrder", "Replication"]).duplicated().any()


# --------------------------------------------------------------------------- Logistics

DEPOTS = pd.DataFrame({
    "Supplier": ["Priced", "Blank"], "Capacity": [100, 100], "Unit Cost": [5.0, None], "Lead Days": [1, 1],
    "Risk %": [10, 10], "Carbon kg/unit": [1.0, 1.0], "Local Share %": [0, 0],
})


def demand(units):
    return pd.DataFrame({"Destination": ["Town"], "Demand": [units], "Priority": [3], "Due Days": [5]})


def test_a_blank_cost_is_neither_free_nor_hidden():
    model = solve_transport_allocation(DEPOTS, demand(150))
    assert model["metrics"]["service_level_pct"] == 100       # A missing price does not leave people without supplies.
    assert math.isnan(model["metrics"]["modeled_cost"])       # It used to report 500, as if the rest were free.
    cheaper = solve_transport_allocation(DEPOTS.assign(**{"Lead Days": [1.0, 1.1]}), demand(100))
    assert cheaper["routes"]["Supplier"].tolist() == ["Priced"] and cheaper["metrics"]["modeled_cost"] == 500


def test_a_disrupted_case_never_has_more_capacity_than_normal():
    assert disrupted_capacity_share(0, 65) == 1.0              # It used to be 1.16.
    assert disrupted_capacity_share(40, 25) == pytest.approx(0.7)
    assert disrupted_capacity_share(90, 0) == pytest.approx(0.1)
    assert all(disrupted_capacity_share(d, r) <= 1 for d in range(0, 101, 10) for r in range(0, 101, 10))


def test_freight_demand_is_not_lost_when_two_markets_share_a_name():
    hub = {"name": "H", "lat": 0, "lon": 0, "capacity_tons": 100}
    market = {"market": "M", "lat": 1, "lon": 1, "demand_tons_yr": 10}
    with pytest.raises(ValueError, match="its own name"):
        calc.freight_plan([hub], [market, {**market, "demand_tons_yr": 20}], 0.1)


# --------------------------------------------------------------------------- Lean and human factors

def test_kanban_does_not_gain_a_card_from_rounding():
    assert calc.kanban_cards(700, 0.5, 0.10, 35) == 11         # 700 x 0.5 x 1.1 / 35 is exactly 11.
    assert calc.kanban_cards(1200, 3, 0.20, 50) == 87          # 86.4 cards, rounded up.
    assert all(calc.kanban_cards(35 * n, 1, 0.10, 38.5) == n for n in range(1, 200))
    with pytest.raises(ValueError):
        calc.kanban_cards(100, 1, 0.1, 0)


def test_rest_allowance_follows_murrells_formula():
    assert calc.murrell_rest_minutes_per_hour(6.5, 4) == pytest.approx(30)
    assert calc.murrell_rest_minutes_per_hour(4, 4) == 0
    rest = calc.murrell_rest_minutes_per_hour(8, 5)
    assert (8 * (60 - rest) + 1.5 * rest) / 60 == pytest.approx(5)  # The rest brings the average down to the limit.
    with pytest.raises(ValueError):
        calc.murrell_rest_minutes_per_hour(8, 1.5)


@pytest.mark.parametrize("shape,sd", [("Normal", 60), ("Uniform", 60)])
def test_demand_that_would_go_negative_is_refused_and_not_cut_off(shape, sd):
    with pytest.raises(ValueError, match="Lognormal or Gamma"):
        calc.simulate_shocks(50, shape, 100, sd, 100, 100, [], 1)


# --------------------------------------------------------------------------- Workbook formulas, as Excel gives them

@pytest.mark.parametrize("text,expected", [
    ("=-2^2", 4), ("=-(2^2)", -4), ("=1-2^2", -3), ("=2^3^2", 64), ("=2^(3^2)", 512), ("=2^-3^2", 1 / 64),
    ("=-A1^2", 4), ("=3*-2^2", 12), ("=-2^3^2", 64),
    ("=AVERAGE(A1:A3)", 3), ("=COUNT(A1:A3)", 2), ("=MIN(A1:A3)", 2), ("=SUM(A1:A3)", 6), ("=A2+1", 1),
])
def test_workbook_powers_and_blank_cells_match_excel(text, expected):
    sheet = {"S": pd.DataFrame({"A": [2.0, None, 4.0]})}
    assert SafeFormulaEngine(sheet, {}).evaluate(text, "S") == pytest.approx(expected)


def test_a_demand_history_with_a_gap_is_not_forecast():
    with pytest.raises(ValueError, match="every period"):
        SafeFormulaEngine({"S": pd.DataFrame({"A": [10.0, None, 14.0]})}, {}).evaluate("=FORECAST_DEMAND(A1:A3)", "S")


# --------------------------------------------------------------------------- Quality

def test_gage_study_gives_the_pooled_figure_when_the_interaction_is_not_significant():
    """The reference fits the model without the interaction by least squares."""
    from shoir_target_engines import analyze_crossed_gage_rr

    rng, parts, people, trials = np.random.default_rng(5), 10, 3, 3
    part_effect, person_effect = rng.normal(0, 1, parts), rng.normal(0, 0.2, people)
    rows = [
        {"part": str(i), "operator": str(j), "trial": k, "measurement": 10 + part_effect[i] + person_effect[j] + rng.normal(0, 0.3)}
        for i in range(parts) for j in range(people) for k in range(trials)
    ]
    y = np.array([row["measurement"] for row in rows])
    part, person = (np.array([int(row[key]) for row in rows]) for key in ("part", "operator"))

    def residual(*groups):
        x = np.column_stack([np.ones(len(y))] + [(g == level).astype(float) for g in groups for level in np.unique(g)])
        return float(((y - x @ np.linalg.lstsq(x, y, rcond=None)[0]) ** 2).sum())

    both = residual(part, person)
    error = both / (len(y) - parts - people + 1)
    gauge = error + max(0, ((residual(part) - both) / (people - 1) - error) / (parts * trials))
    total = gauge + ((residual(person) - both) / (parts - 1) - error) / (people * trials)

    result = analyze_crossed_gage_rr(rows)
    assert result["gage_rr_percent_study_variation_if_pooled"] == pytest.approx(100 * math.sqrt(gauge / total))
    assert result["interaction_p_value"] > 0.05 and any("pools it" in text for text in result["warnings"])


def test_a_blank_reading_does_not_move_later_readings_to_another_subgroup():
    from industrial_platform_excellence import capability_extended

    readings = [9.0, 9.2, 11.0, 11.2, 10.0, 10.2]
    assert capability_extended(readings, 8, 12, subgroup_size=2)["Readings"] == 6
    with pytest.raises(ValueError, match="wrong subgroup"):
        capability_extended([9.0, None, *readings[2:], 10.1], 8, 12, subgroup_size=2)


@pytest.mark.parametrize("module", ["AGV Fleet Dispatcher", "Digital Twin & Discrete-Event Simulation"])
def test_an_unknown_vehicle_battery_is_not_shown_as_full(open_app, module):  # noqa: F811
    at = open_app(module)
    at.session_state["agv_fleet"] = [{"id": "V1", "agv_id": "V1", "x": 1, "y": 1, "status": "IDLE"}]
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["agv_fleet"][0]["battery"] is None
    if module == "AGV Fleet Dispatcher":
        assert next(m.value for m in at.metric if m.label == "Average Battery") == "Not known"


def test_a_vehicle_without_a_place_or_battery_gets_none(open_app):  # noqa: F811
    unit = {"agv_id": "<b>V1</b>", "status": "CHARGING", "x": None, "battery": None, "dist_traveled": None}
    at = open_app("Digital Twin & Discrete-Event Simulation")
    at.session_state["agv_fleet"] = [dict(unit)]
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["agv_fleet"][0]["x"] is None and at.session_state["agv_fleet"][0]["y"] is None
    assert any("no position is entered: <b>V1</b>" in c.value for c in at.caption)
    at.session_state["agv_fleet"] = [{**unit, "x": 5, "y": 5}]
    at.session_state["dt_workstations"][0]["name"] = "<i>Lathe</i>"
    at.run()
    drawing = next(m.value for m in at.markdown if "<svg" in m.value)
    assert "&lt;b&gt;V1" in drawing and "&lt;i&gt;Lathe" in drawing and "<b>V1" not in drawing and "<i>" not in drawing
    at = open_app("AGV Fleet Dispatcher")
    at.session_state["agv_fleet"] = [dict(unit), {**unit, "agv_id": "V2", "status": "NAVIGATING"}]
    at.run()
    next(b for b in at.button if "Step Simulation Tick" in b.label).click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert [(u["x"], u["y"], u["battery"]) for u in at.session_state["agv_fleet"]] == [(None, None, None)] * 2


def test_a_new_vehicle_gets_the_place_that_was_chosen(open_app):  # noqa: F811
    at = open_app("Digital Twin & Discrete-Event Simulation")
    at.slider(key="agv_new_x").set_value(20)
    at.slider(key="agv_new_y").set_value(70)
    next(b for b in at.button if "Dispatch AGV" in b.label).click().run()
    assert not at.exception, [e.value for e in at.exception]
    added = at.session_state["agv_fleet"][-1]
    assert (added["agv_id"], added["x"], added["y"]) == ("AGV-03", 20, 70)
    assert "AGV-03" in next(m.value for m in at.markdown if "<svg" in m.value)


def test_a_place_stored_as_text_does_not_stop_a_simulation_step(open_app):  # noqa: F811
    at = open_app("AGV Fleet Dispatcher")
    at.session_state["agv_fleet"] = [{"agv_id": "V1", "status": "NAVIGATING", "x": "3", "y": "4", "battery": "80", "dist_traveled": "2.5", "destination": "S1"},
                                     {"agv_id": "V2", "status": "IDLE", "x": "left", "y": 4, "battery": 50}]
    at.run()
    next(b for b in at.button if "Step Simulation Tick" in b.label).click().run()
    assert not at.exception, [e.value for e in at.exception]
    first, second = at.session_state["agv_fleet"]
    assert all(isinstance(first[name], (int, float)) for name in ("x", "y", "battery", "dist_traveled")) and second["x"] is None


def test_mrp_goes_through_every_level_of_the_bill_of_materials():
    demand = pd.DataFrame({"Product": ["P"], "DemandQty": [10]})
    bom = pd.DataFrame({"Parent": ["P", "C1"], "Component": ["C1", "R"], "QtyPer": [2, 4]})
    out = mrp_explode(demand, bom)
    need = dict(zip(out["Component"], out["Gross Requirement"]))
    assert need == {"C1": 20, "R": 80} and out.set_index("Component")["Level"].to_dict() == {"C1": 1, "R": 2}


def test_mrp_names_a_product_without_a_bill_of_materials_and_refuses_a_loop():
    demand = pd.DataFrame({"Product": ["P", "BOUGHT"], "DemandQty": [1, 5]})
    bom = pd.DataFrame({"Parent": ["P"], "Component": ["C"], "QtyPer": [1]})
    out = mrp_explode(demand, bom)
    assert out["Component"].tolist() == ["C"] and "BOUGHT" in out.attrs["warnings"][0]
    loop = pd.DataFrame({"Parent": ["P", "C"], "Component": ["C", "P"], "QtyPer": [1, 1]})
    with pytest.raises(ValueError, match="loops"):
        mrp_explode(pd.DataFrame({"Product": ["P"], "DemandQty": [1]}), loop)
