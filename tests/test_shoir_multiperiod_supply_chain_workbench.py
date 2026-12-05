from __future__ import annotations

from streamlit.testing.v1 import AppTest


def test_t060_multi_period_mode_runs_through_the_existing_workbench():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    page = root / "pages" / "Industrial_Engineering_Workbench.py"
    at = AppTest.from_file(page, default_timeout=120)
    at.session_state["current_user"] = "multi-period-supply-chain-workbench-check"
    at.session_state["authenticated"] = True
    at.session_state["user_tier"] = "Enterprise Plus Tier"
    at.run(timeout=120)
    assert not at.exception, "\n".join(str(error.value) for error in at.exception)

    at.selectbox(key="shoir_100_tool_inspector").select(
        "T060 · Supply Chain Network Planner"
    )
    at.run(timeout=120)
    assert not at.exception, "\n".join(str(error.value) for error in at.exception)

    at.radio(key="tool060_planning_horizon").set_value("Multi-period")
    at.run(timeout=120)
    assert not at.exception, "\n".join(str(error.value) for error in at.exception)

    at.button(key="tool060_run").click()
    at.run(timeout=120)
    assert not at.exception, "\n".join(str(error.value) for error in at.exception)

    result = at.session_state["shoir_tool_result_T060"]
    assert result["status"] == "OPTIMAL"
    assert result["independent_validation"]["passed"] is True
    assert result["total_unmet_demand"] == 0
    assert len(result["site_period_balance"]) == 6
    assert set(result["site_period_balance"]["Period"]) == {"W1", "W2", "W3"}
    assert (result["site_period_balance"]["Inventory balance residual"].abs() < 1e-5).all()
    assert result["data_provenance"] == "USER_ENTERED_UNVERIFIED"
