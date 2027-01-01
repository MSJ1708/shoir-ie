"""The register of models: versions stay as they were, states move step by step, limits come from the data."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import industrial_platform as platform
import shoir_model_registry as registry
from shoir_lineage import SHARED_TABLE_KEYS, table_fingerprint

WHAT = {"intended_use": "Weekly plan", "method": "Linear program", "risk": registry.RISKS[1]}
CHECK = "Compared with the plan of March, 40 orders, same cost."


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    st.session_state.clear()
    st.session_state["current_user"] = "alice"
    platform.init_platform_db()
    yield
    st.session_state.clear()


def states():
    return {row["version"]: row["status"] for row in registry.models()}


def put_in_use(version, **more):
    model_id = registry.register_version("Plan", version, registry.KINDS[0], "alice", **WHAT, **more)
    registry.change_state(model_id, registry.VALIDATED, "alice", CHECK)
    registry.change_state(model_id, registry.IN_USE, "alice", "Agreed in the weekly meeting.")
    return model_id


def test_a_version_keeps_the_data_it_was_made_with():
    table = pd.DataFrame({"Load": [2.0, 9.0, None], "Machine": ["a", "b", "c"], "Ok": [True, False, True]})
    model_id = registry.register_version("Plan", "1.0", "Forecast", "alice", **WHAT, state={SHARED_TABLE_KEYS[0]: table, "shoir_data_source": "loads.csv"})
    row = registry.models()[0]
    assert row["model_id"] == model_id and row["data_hash"] == table_fingerprint(table) and row["details"]["value_limits"] == {"Load": [2.0, 9.0]}
    assert row["details"]["data"]["data_source"] == "loads.csv" and row["status"] == registry.DRAFT
    registry.register_version("Other", "1.0", "Forecast", "alice", **WHAT)
    assert registry.models()[0]["data_hash"] == "" and registry.models()[0]["details"]["value_limits"] == {}


def test_values_outside_the_limits_are_counted():
    found = registry.outside_limits(pd.DataFrame({"Load": [1, 2, 9, 10, "x"], "Empty": [None] * 5}), {"Load": [2, 9], "Empty": [0, 1], "Gone": [0, 1]}).set_index("Column")
    assert found.loc["Load", ["Values now", "Outside", "Result"]].tolist() == [4, 2, "2 outside"]
    assert found["Result"].to_dict() == {"Load": "2 outside", "Empty": "No numbers", "Gone": "Column is missing"}
    assert found["Outside"].isna().tolist() == [False, True, True]


def test_a_registered_version_is_never_overwritten():
    registry.register_version("Plan", "1.0", "Forecast", "alice", **WHAT)
    with pytest.raises(ValueError, match="already registered"):
        registry.register_version(" plan ", "1.0", "Forecast", "alice", **{**WHAT, "method": "Another"}, change_note="new")
    with pytest.raises(ValueError, match="what changed"):
        registry.register_version("Plan", "1.1", "Forecast", "alice", **WHAT)
    with pytest.raises(ValueError, match="the intended use"):
        registry.register_version("New", "1", "Forecast", "alice", **{**WHAT, "intended_use": " "})
    assert len(registry.models()) == 1


def test_two_browsers_cannot_register_the_same_version(monkeypatch):
    first = registry.register_version("Plan", "1.0", "Forecast", "alice", **WHAT)
    registry.change_state(first, registry.VALIDATED, "alice", CHECK)
    with monkeypatch.context() as early:
        early.setattr(registry, "models", lambda *a, **k: [])  # The other browser looked before the first one stored.
        with pytest.raises(ValueError, match="already registered"):
            registry.register_version("plan", "v1.00", "Forecast", "alice", **{**WHAT, "method": "Another"})
    row = registry.models()[0]
    assert (row["status"], row["details"]["method"]) == (registry.VALIDATED, "Linear program") and len(registry.history(first)) == 2


@pytest.mark.parametrize("one, two, same", [("1.0", "1.00", True), ("v1.0", "1", True), ("1.0.0", "V 1", True), ("1.1", "1.10", False), ("1.0", "10", False), ("2024a", "2024b", False), ("0", "0.0", True), ("1.01", "1.1", False), ("1.²", "1.2", False), ("2024.10", "2024.1", False)])
def test_the_same_version_written_differently(one, two, same):
    assert (registry._version_key(one) == registry._version_key(two)) is same


def test_a_version_without_use_and_method_cannot_be_validated():
    platform.save_model_snapshot("Old", "MILP", {}, "hash", "alice", {})
    old = registry.models()[0]["model_id"]
    with pytest.raises(ValueError, match="no recorded use"):
        registry.change_state(old, registry.VALIDATED, "alice", CHECK)
    registry.change_state(old, registry.RETIRED, "alice", "Replaced by the new plan.")


def test_dots_are_no_evidence():
    model_id = registry.register_version("Plan", "1.0", "Forecast", "alice", **WHAT)
    with pytest.raises(ValueError, match="which check"):
        registry.change_state(model_id, registry.VALIDATED, "alice", "." * 40)


def test_limits_with_a_repeated_heading_and_rounding():
    table = pd.DataFrame([[1, 5, 0.3], [2, 9, 0.1]], columns=["Load", "Load", "Share"])
    limits = registry.value_limits(table)
    assert limits == {"Load": [1.0, 2.0], "Load (2)": [5.0, 9.0], "Share": [0.1, 0.3]}
    now = pd.DataFrame([[1, 10, 0.1 + 0.2], [3, 11, 0.31]], columns=["Load", "Load", "Share"])
    assert registry.outside_limits(now, limits)["Outside"].tolist() == [1, 2, 1]
    wide = pd.DataFrame([range(250)])
    assert len(registry.value_limits(wide)) == registry.COLUMNS_TAKEN == 200


def test_the_export_holds_what_was_recorded():
    registry.register_version("Plan", "1.0", "Forecast", "alice", **WHAT, limits_text="Not for night shifts", parameters={"a": 1}, state={SHARED_TABLE_KEYS[0]: pd.DataFrame({"Load": [2.0, 9.0]})})
    row = registry.details_table(registry.models()).iloc[0]
    assert (row["Intended use"], row["Method"], row["Known limits"], row["Parameters"], len(row["SHA-256 of the data"])) == ("Weekly plan", "Linear program", "Not for night shifts", '{"a": 1}', 64)
    assert registry.limits_table(registry.models()).to_numpy().tolist() == [["Plan", "1.0", "Load", 2.0, 9.0]]


def test_no_step_can_be_skipped_and_one_version_is_in_use():
    first = put_in_use("1.0")
    second = registry.register_version("Plan", "2.0", "Forecast", "alice", **WHAT, change_note="New costs")
    with pytest.raises(ValueError, match="cannot become"):
        registry.change_state(second, registry.IN_USE, "alice", CHECK)
    with pytest.raises(ValueError, match="which check"):
        registry.change_state(second, registry.VALIDATED, "alice", "ok")
    assert states() == {"1.0": registry.IN_USE, "2.0": registry.DRAFT}
    registry.change_state(second, registry.VALIDATED, "alice", CHECK)
    registry.change_state(second, registry.IN_USE, "alice", "Better on all orders.")
    assert states() == {"1.0": registry.REPLACED, "2.0": registry.IN_USE}
    registry.change_state(first, registry.IN_USE, "alice", "Version 2.0 gave late orders.")  # The way back.
    assert states() == {"1.0": registry.IN_USE, "2.0": registry.REPLACED}
    assert registry.history(first)["To"].tolist() == [registry.DRAFT, registry.VALIDATED, registry.IN_USE, registry.REPLACED, registry.IN_USE]
    registry.change_state(first, registry.RETIRED, "alice", "The line was closed.")
    with pytest.raises(ValueError, match="cannot become"):
        registry.change_state(first, registry.IN_USE, "alice", CHECK)


def test_models_with_other_names_stay_in_use():
    put_in_use("1.0")
    other = registry.register_version("Forecast", "1.0", "Forecast", "alice", **WHAT)
    registry.change_state(other, registry.VALIDATED, "alice", CHECK)
    registry.change_state(other, registry.IN_USE, "alice", "Agreed in the meeting.")
    assert [row["status"] for row in registry.models()] == [registry.IN_USE] * 2


def test_reviews_that_are_late_are_shown():
    today = date(2026, 5, 2)
    put_in_use("1.0", review_date="2026-05-01")
    row = registry.models()[0]
    assert registry.review_state(row, today) == "Review overdue" and registry.review_state(row, date(2026, 5, 1)) == "Review by 2026-05-01"
    assert registry.review_state({**row, "status": registry.RETIRED}, today) == "Not needed"
    assert registry.review_state({**row, "details": {}}, today) == "No review date"


def test_another_account_sees_nothing():
    from shoir_records import acting_for

    with acting_for("alice"):
        platform.init_platform_db()
        put_in_use("1.0")
    with acting_for("bob"):
        platform.init_platform_db()
        assert registry.models() == []
        with pytest.raises(ValueError, match="no longer exists"):
            registry.change_state("MOD-UNKNOWN", registry.RETIRED, "bob", CHECK)
    with acting_for("alice"):
        assert len(registry.models()) == 1


def test_the_register_is_saved_with_the_workspace_and_older_rows_open():
    from shoir_records import NOT_KEPT, SHARED_TABLES

    assert not {"platform_models", "platform_model_events"} & (NOT_KEPT | SHARED_TABLES)
    platform.save_model_snapshot("Old", "MILP", {}, "hash", "alice", {})
    row = registry.models()[0]
    assert row["details"] == {} and registry.overview([row], date(2026, 1, 1))["Review"].tolist() == ["No review date"]


def test_the_screen_registers_and_moves_a_version():
    def screen():
        import pandas as pd
        import streamlit as st

        import industrial_platform as platform
        platform.init_platform_db()
        st.session_state.setdefault("universal_active_dataset", pd.DataFrame({"Load": [1, 2]}))
        platform.render_module("Engineering Model Registry", "Enterprise", st.session_state["current_user"])

    at = AppTest.from_function(screen, default_timeout=60)
    at.session_state["current_user"] = "carol"
    at.run()
    assert not at.exception and any("No model is registered" in item.value for item in at.info)
    at.button(key="model_reg_save").click().run()
    assert any("Enter a name" in item.value for item in at.error)
    at.text_input(key="model_reg_name").set_value("<b>Plan</b>")
    at.text_area(key="model_reg_use").set_value("Weekly plan")
    at.text_area(key="model_reg_method").set_value("Linear program")
    at.text_area(key="model_reg_parameters").set_value("[1]")
    at.button(key="model_reg_save").click().run()
    assert any("JSON object" in item.value for item in at.error)
    at.text_area(key="model_reg_parameters").set_value('{"a": 1}')
    at.button(key="model_reg_save").click().run()
    assert not at.exception and any("registered as a draft" in item.value for item in at.success)
    next(item for item in at.text_area if item.label.startswith("Evidence")).set_value(CHECK).run()
    at.button(key="model_reg_change_state").click().run()
    assert not at.exception and any("is now: Validated" in item.value for item in at.success)
    assert any("Lowest at registration" in frame.value for frame in at.dataframe)
    assert any("Validated" in str(frame.value.get("State", "")) for frame in at.dataframe)
    at.run()
    assert not at.exception and not at.success
