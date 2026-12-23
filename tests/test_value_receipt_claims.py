"""The result receipt must not turn a built-in planning time into time or money saved."""
import time

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture(autouse=True)
def _restore_value_evidence():
    """The page scripts below replace functions of the module in place. Put the real ones back after each test."""
    yield
    import importlib

    import shoir_value_evidence

    importlib.reload(shoir_value_evidence)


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


def test_the_financial_bridge_is_not_called_verified_without_a_source():
    """R2-12. 'Verified benefit / period' showed SAR 1,000 for typed values while the evidence status said 'Reference estimate'."""
    def script():
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db = lambda: None
        ve._saved_baseline = lambda owner, module: None
        ve.render_value_evidence_engine("someone", "Inventory")

    at = AppTest.from_function(script, default_timeout=30).run()
    assert not at.exception
    at.number_input(key="ve_fin_baseline").set_value(1500.0).run()
    at.number_input(key="ve_fin_post").set_value(400.0).run()
    at.number_input(key="ve_fin_impl").set_value(100.0).run()
    assert not at.exception
    # 1,500 - 400 - 100 = 1,000 per period.
    shown = {m.label: m.value for m in at.metric}
    assert shown["Benefit / period (as entered)"] == "SAR 1,000"
    # Labels, the formula, the chart and the scorecard may not use the word at all.
    charts = [c.proto.spec for c in at.get("plotly_chart")]
    assert len(charts) == 1 and "Economic benefit (as entered)" in charts[0]
    assert len(at.dataframe) == 1
    labels = [m.label for m in at.metric] + [e.label for e in at.expander] + [b.label for b in at.button]
    labels += [c.value for c in at.code] + charts + [at.dataframe[0].value.to_csv()]
    assert [label for label in labels if "verified" in label.lower()] == []
    # The page's prose may use it only in the two sentences that say the figures are not verified yet.
    prose = " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])
    for denial in ("Nothing is presented as a verified result until the source is recorded",
                   "ROI and payback are not reported as verified until the underlying costs and source evidence are supplied"):
        assert prose.count(denial) == 1
        prose = prose.replace(denial, "")
    assert "verified" not in prose.lower()
    assert any("Evidence status: Reference estimate" in c.value for c in at.caption)


def test_the_evidence_status_follows_the_source_not_just_the_selection():
    """Choosing 'Audited' without typing a source must still read 'Reference estimate'."""
    def script():
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db = lambda: None
        ve._saved_baseline = lambda owner, module: None
        ve.render_value_evidence_engine("someone", "Inventory")

    def status(at):
        return [c.value for c in at.caption if "Evidence status:" in c.value][0]

    at = AppTest.from_function(script, default_timeout=30).run()
    at.selectbox(key="ve_fin_state").select("Audited").run()
    assert "Evidence status: Reference estimate." in status(at)
    at.text_input(key="ve_fin_source").set_value("Plant ledger 2026-Q3").run()
    assert "Evidence status: Audited." in status(at)


def test_saving_a_financial_bridge_stores_the_row(tmp_path, monkeypatch):
    """Found in review. The INSERT had 14 placeholders for 15 columns, so every save raised and nothing was stored.

    Working, 12 periods a year: benefit per period 1,500 - 400 - 100 = 1,000; annual operating benefit
    (1,500 - 400) x 12 = 13,200; annual net 13,200 - 100 = 13,100; ROI 13,100 / 100 x 100 = 13,100%;
    payback 100 / (13,200 / 12) = 0.0909 months.
    """
    import shoir_records as records
    import shoir_value_evidence as ve

    monkeypatch.chdir(tmp_path)
    with records.acting_for("tenant-a"):
        records.create_record_tables()
        ve.ensure_value_evidence_db()
        bridge = ve.calculate_financial_bridge(1500, 400, 100, 12)
        ve.save_financial_bridge("VB-TEST", "tenant-a", "Inventory", 1500, 400, 100, 12, bridge, "  Plant ledger Q3  ")
        conn = records.connect_records(ve.DB_PATH)
        try:
            row = conn.execute(
                "SELECT owner, module, baseline_cost, post_cost, implementation_cost, verified_economic_benefit, "
                "frequency_per_year, annualized_operational_benefit, annual_net_benefit, roi_percent, payback_months, "
                "currency, source FROM shoir_value_financial_bridges WHERE bridge_id='VB-TEST'").fetchone()
        finally:
            conn.close()
    assert row[:8] == ("tenant-a", "Inventory", 1500.0, 400.0, 100.0, 1000.0, 12.0, 13200.0)
    assert row[8] == 13100.0 and row[9] == pytest.approx(13100.0) and row[10] == pytest.approx(100 / 1100)
    assert row[11:] == ("SAR", "Plant ledger Q3")


def test_a_reference_baseline_is_not_called_a_baseline_of_the_customers_own():
    """Found in review. Any saved row turned the status into 'Customer-calibrated', even the app's own reference
    text in any letter case, whether it came from a snapshot or from a financial bridge."""
    def script(source):
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db = lambda: None
        ve._saved_baseline = lambda owner, module: {
            "task": "t", "baseline_minutes": 60.0, "shoir_minutes": 10.0, "studies_per_year": 1, "hourly_rate": 0, "source": source}
        ve.render_value_evidence_engine("someone", "Inventory")

    def status(source):
        at = AppTest.from_function(script, kwargs={"source": source}, default_timeout=30).run()
        assert not at.exception
        return {m.label: m.value for m in at.metric}["Evidence status"]

    for built_in in ("Reference planning benchmark", "reference planning benchmark", "Reference planning estimate", "  "):
        assert status(built_in) == "Reference estimate"
    assert status("Plant time study, March 2026") == "Own baseline recorded"


def test_two_saves_of_the_same_values_in_the_same_second_get_different_ids():
    """Found in review. The id hashed the values and the second, so the second click raised a UNIQUE error."""
    import shoir_value_evidence as ve

    ids = {ve._new_id("VB", "tenant-a", "Inventory", 1500.0, 400.0, 100.0) for _ in range(50)}
    assert len(ids) == 50 and all(i.startswith("VB-") for i in ids)


def test_a_save_message_is_shown_on_the_view_after_the_rerun():
    """Found in review. The success message was followed at once by a rerun, so it was never seen."""
    def script():
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db = lambda: None
        ve._saved_baseline = lambda owner, module: None
        ve.render_value_evidence_engine("someone", "Inventory")

    at = AppTest.from_function(script, default_timeout=30)
    at.session_state["_ve_flash"] = "Financial bridge VB-X saved."
    at.run()
    assert [s.value for s in at.success] == ["Financial bridge VB-X saved."]
    at.run()
    assert not at.success, "shown once"


def test_an_undefined_roi_is_never_read_as_zero():
    """R2-29. The bridge table stores 0.0 for an undefined ROI (its column is NOT NULL), so a reader must use this."""
    import shoir_value_evidence as ve

    assert ve.financial_bridge_roi(0.0, 0.0) is None
    assert ve.financial_bridge_roi(None, 0.0) is None
    assert ve.financial_bridge_roi(100.0, 13100.0) == 13100.0
    assert ve.financial_bridge_roi(100.0, 0.0) == 0.0  # A real ROI of zero.


def test_the_baseline_saved_message_is_shown_and_a_reference_source_is_not_prefilled():
    """Found in review. 'Value baseline saved' was followed by a rerun and never shown; an older save kept the
    built-in reference text as the source, which the form then offered back as if it were the customer's."""
    def script():
        import time as _t
        import streamlit as st
        import shoir_value_evidence as ve

        ve._saved_baseline = lambda owner, module: {
            "baseline_minutes": 45.0, "shoir_minutes": 5.0, "studies_per_year": 1, "hourly_rate": 100,
            "source": "Reference planning benchmark", "currency": "SAR"}
        ve.record_time_snapshot = lambda *a, **k: None
        st.session_state["shoir_value_active_run"] = {
            "module": "Inventory", "label": "Run", "started_at": _t.perf_counter() - 1.0, "started_wall": "x"}
        ve.render_value_receipt("Inventory", "someone")

    at = AppTest.from_function(script, default_timeout=30)
    at.session_state["_ve_flash"] = "Value baseline saved for this module."
    at.run()
    assert not at.exception and [s.value for s in at.success] == ["Value baseline saved for this module."]
    assert at.text_input(key="shoir_result_calibrate_inventory_source").value == ""
