"""The result receipt must not turn a built-in planning time into time or money saved."""
import time

from streamlit.testing.v1 import AppTest


def _run(saved):
    def script(saved):
        import time as _t
        import streamlit as st
        import shoir_value_evidence as ve

        ve._saved_baseline = lambda owner, module: saved
        ve.record_time_snapshot = lambda *a, **k: None
        st.session_state["shoir_value_active_run"] = {
            "module": "Inventory", "label": "Run", "started_at": _t.perf_counter() - 1.0, "started_wall": "x"}
        ve.render_value_receipt("Inventory", "someone")

    at = AppTest.from_function(script, kwargs={"saved": saved}, default_timeout=30)
    return at.run()


def _text(at):
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [f"{m.label} {m.value}" for m in at.metric]
    return " ".join(parts)


def test_without_a_baseline_of_the_customers_own_no_saving_is_shown():
    at = _run(None)
    assert not at.exception
    text = _text(at)
    assert "saved measurable" not in text
    assert "Time saved" not in text and "labor-value" not in text.lower().replace("no time or money", "")
    assert "SAR" not in text
    assert len(at.metric) == 0
    assert "No time or money saving is shown" in text


def test_a_leftover_reference_source_still_counts_as_no_baseline():
    at = _run({"baseline_minutes": 150.0, "source": "Reference planning benchmark", "studies_per_year": 1, "hourly_rate": 250, "currency": "SAR"})
    assert len(at.metric) == 0


def test_with_the_customers_own_baseline_the_comparison_names_its_source():
    at = _run({"baseline_minutes": 120.0, "source": "Time study 12 Dec", "studies_per_year": 4, "hourly_rate": 100, "currency": "SAR"})
    assert not at.exception
    text = _text(at)
    assert "Time study 12 Dec" in text
    assert "Your recorded baseline" in text
    assert "saved measurable" not in text
