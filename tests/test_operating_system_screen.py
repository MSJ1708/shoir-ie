"""The Industrial Operating System screen shows the customer's figures, never made-up ones."""
from __future__ import annotations

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_160


def page():
    import streamlit as st
    from shoir_160 import render_160_command_center
    from shoir_lineage import activate_dataset

    if "sample" in st.session_state:
        activate_dataset(st.session_state, st.session_state["sample"], source="plant.xlsx")
    render_160_command_center("ana", "Enterprise")


@pytest.fixture
def screen(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def open_screen(table=None):
        at = AppTest.from_function(page, default_timeout=90)
        at.session_state["authenticated"], at.session_state["current_user"] = True, "ana"
        if table is not None:
            at.session_state["sample"] = table
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        return at

    return open_screen


@pytest.mark.parametrize("changes,output,filled", [
    ((0, 0), 100, 100),           # Capacity 110 covers demand 100.
    ((10, -5), 104.5, 95),        # Demand 110, capacity 104.5: 104.5 / 110 = 95%.
    ((-50, 0), 50, 100),
])
def test_scenario_output_is_the_lower_of_demand_and_capacity(changes, output, filled):
    kpis = shoir_160.scenario_kpis(100, 110, 1000, *changes, cost_pct=8)
    assert kpis["Throughput"] == pytest.approx(output) and kpis["Demand filled %"] == pytest.approx(filled)
    assert kpis["Operating Cost"] == pytest.approx(1080)


@pytest.mark.parametrize("bad", [(0, 1, 1), (1, -1, 1), (1, 1, float("nan"))])
def test_a_scenario_without_usable_inputs_is_refused(bad):
    with pytest.raises(ValueError):
        shoir_160.scenario_kpis(*bad)


def test_a_saved_scenario_uses_the_entered_figures(screen):
    at = screen()
    at.number_input(key="os160_base_demand").set_value(200.0)
    at.number_input(key="os160_base_capacity").set_value(180.0)
    at.slider(key="os160_demand_delta").set_value(0)
    at.slider(key="os160_capacity_delta").set_value(0)
    at.button(key="os160_fork").click().run()
    assert not at.exception
    table = next(d.value for d in at.dataframe if "Demand filled %" in d.value.columns)
    assert table.iloc[0][["Throughput", "Demand filled %"]].tolist() == [180, 90]


def test_there_are_no_charts_without_data(screen):
    at = screen()
    assert any("nothing to chart yet" in note.value for note in at.info)
    text = " ".join(str(chart.proto) for chart in at.get("plotly_chart"))
    for invented in ("Machining", "Scenario radar", "Industrial flow view", "Line A"):
        assert invented not in text


def test_charts_use_the_active_dataset(screen):
    at = screen(pd.DataFrame({"Line": ["North", "North", "South"], "Output": [10, 20, 40], "Scrap": [1, 2, 3]}))
    text = " ".join(str(chart.proto) for chart in at.get("plotly_chart"))
    assert "Mean Output by Line" in text and "South" in text
    assert any("plant.xlsx" in caption.value for caption in at.caption)


def test_nothing_on_the_screen_is_called_verified_without_evidence(screen):
    at = screen()
    assert not [m.label for m in at.metric if "verified" in m.label.lower()]
    assert "Verified" not in shoir_160.feature_matrix()["coverage"].tolist()
