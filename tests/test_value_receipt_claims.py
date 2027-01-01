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


# --- The hourly rate: a rate that was not entered is never replaced by an assumed one ---

OWN = {"baseline_minutes": 120.0, "source": "Time study 12 Dec", "studies_per_year": 4, "currency": "SAR"}


@pytest.mark.parametrize("value, expected", [
    (100, 100.0), ("100", 100.0), (0.01, 0.01), (1e6, 1e6), (1e6 + 1, None), (1e9, None), (1e308, None),
    (0, None), (0.0, None), ("0", None), (-0.01, None), (-250, None),
    (None, None), ("", None), ("abc", None), (float("nan"), None), (float("inf"), None), (float("-inf"), None),
])
def test_only_a_positive_finite_rate_counts_as_entered(value, expected):
    from shoir_value_evidence import entered_hourly_rate

    assert entered_hourly_rate(value) == expected


@pytest.mark.parametrize("rate", [0, -5.0, None, float("nan"), float("inf"), 1e308, "abc"])
def test_no_money_is_shown_without_an_hourly_rate_of_the_customers_own(rate):
    at = _run({**OWN, "hourly_rate": rate})
    assert not at.exception
    text = _text(at)
    assert "250" not in text and "SAR 1" not in text and "SAR 0" not in text
    assert "No hourly value is recorded" in text
    for label in ("Labor-value", "Annual labor-value"):
        assert [m.value for m in at.metric if m.label.startswith(label)] == ["No hourly value entered"]
    assert "Your recorded baseline" in text  # The time comparison stays.


def test_a_missing_rate_is_not_replaced_by_a_default():
    assert "250" not in _text(_run(dict(OWN)))


def test_the_smallest_entered_rate_is_used_as_entered():
    # 120 min baseline against about 1 s: about 1.99 h saved at 0.01 a hour is 0.02, shown as 0 with no rounding up.
    at = _run({**OWN, "hourly_rate": 0.01})
    for label in ("Labor-value", "Annual labor-value"):
        assert [m.value for m in at.metric if m.label.startswith(label)] == ["SAR 0"]
    assert "250" not in _text(at) and "No hourly value is recorded" not in _text(at)


def test_a_rate_that_was_entered_gives_the_money_difference():
    at = _run({**OWN, "hourly_rate": 100})
    # 2 h baseline minus about 1 s: 1.9997 h at 100 an hour is 200, and four studies a year give 800.
    assert [m.value for m in at.metric if m.label.startswith("Labor-value")] == ["SAR 200"]
    assert [m.value for m in at.metric if m.label.startswith("Annual labor-value")] == ["SAR 800"]


# --- The save of the baseline form ---


def test_the_baseline_form_saves_what_the_customer_entered_and_says_so(tmp_path, monkeypatch):
    """The receipt removes its own run once shown, so a save made after the rerun was never reached: nothing was stored."""
    monkeypatch.chdir(tmp_path)

    def script():
        import time as _t
        import streamlit as st
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db()
        ve.record_time_snapshot = lambda *a, **k: None
        if "started" not in st.session_state:
            st.session_state["started"] = True
            st.session_state["shoir_value_active_run"] = {"module": "Inventory", "label": "Run", "started_at": _t.perf_counter() - 1.0, "started_wall": "x"}
        ve.render_value_receipt("Inventory", "someone")
        st.session_state["read_back"] = ve._saved_baseline("someone", "Inventory")  # In the script: the file depends on the session.

    at = AppTest.from_function(script, default_timeout=30).run()
    assert not at.exception and at.session_state["read_back"] is None and "shoir_value_active_run" not in at.session_state
    key = "shoir_result_calibrate_" + "inventory"
    at.number_input(key=key + "_baseline").set_value(90.0)
    at.number_input(key=key + "_frequency").set_value(12.0)
    at.number_input(key=key + "_hourly").set_value(120.0)
    at.text_input(key=key + "_source").set_value("Time study 12 Dec")
    next(b for b in at.button if b.label == "Save value baseline").click()
    at.run()
    assert not at.exception
    assert any("Value baseline saved" in s.value for s in at.success)
    saved = at.session_state["read_back"]
    assert (saved["baseline_minutes"], saved["studies_per_year"], saved["hourly_rate"], saved["source"]) == (90.0, 12.0, 120.0, "Time study 12 Dec")


# --- The ROI lab computes only from what was entered ---


def _lab(**entered):
    def script():
        import shoir_enterprise_ops as ops

        ops.render_benchmarking_evidence("someone")

    at = AppTest.from_function(script, default_timeout=30).run()
    for key, value in entered.items():
        at.number_input(key="roi_" + key).set_value(value)
    return at.run() if entered else at


ROI_LABELS = ("Annual hours saved", "Annual labor value", "Payback", "Cycle reduction")


def _values(at):
    """The four figures of the ROI panel; the benchmarking page shows other metrics beside them."""
    return {m.label: m.value for m in at.metric if m.label in ROI_LABELS}


def test_the_roi_lab_shows_no_figure_before_anything_is_entered():
    at = _lab()
    assert not at.exception
    assert _values(at) == {"Annual hours saved": "Enter times and runs", "Annual labor value": "Enter a labor rate", "Payback": "Enter a rate and a cost", "Cycle reduction": "n/a"}


def test_the_roi_lab_gives_each_figure_when_its_inputs_are_entered():
    # 120 minutes become 30: 1.5 h saved a run, 100 runs, adoption 1: 150 h. At 40 an hour: 6,000. Cost 3,000: payback 6 months.
    at = _lab(baseline_minutes=120.0, shoir_minutes=30.0, annual_runs=100.0)
    assert _values(at)["Annual hours saved"] == "150.0" and _values(at)["Annual labor value"] == "Enter a labor rate"
    at.number_input(key="roi_hourly_rate").set_value(40.0)
    at.number_input(key="roi_implementation_cost").set_value(3000.0)
    at.run()
    assert (_values(at)["Annual labor value"], _values(at)["Payback"], _values(at)["Cycle reduction"]) == ("6,000.00", "6.0 months", "75.0%")


# --- Found by the fifth review ---


def test_the_form_starts_blank_and_a_save_without_a_time_stores_nothing(tmp_path, monkeypatch):
    """The built-in 150 minutes was prefilled and saved as the customer's own when only a rate was entered."""
    monkeypatch.chdir(tmp_path)

    def script():
        import time as _t
        import streamlit as st
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db()
        ve.record_time_snapshot = lambda *a, **k: None
        if "started" not in st.session_state:
            st.session_state["started"] = True
            st.session_state["shoir_value_active_run"] = {"module": "Inventory", "label": "Run", "started_at": _t.perf_counter() - 1.0, "started_wall": "x"}
        ve.render_value_receipt("Inventory", "someone")
        st.session_state["read_back"] = ve._saved_baseline("someone", "Inventory")

    at = AppTest.from_function(script, default_timeout=30).run()
    key = "shoir_result_calibrate_inventory"
    assert at.number_input(key=key + "_baseline").value == 0.0
    at.number_input(key=key + "_hourly").set_value(100.0)
    next(b for b in at.button if b.label == "Save value baseline").click()
    at.run()
    assert not at.exception and at.session_state["read_back"] is None
    assert any("Nothing was saved" in str(m.value) for m in [*at.success, *at.info, *at.warning, *at.error])
    assert not any("Entered by the customer" in str(m.value) or "SAR" in str(m.value) for m in at.metric)


@pytest.mark.parametrize("shoir", [0.0])
def test_the_roi_lab_asks_for_the_shoir_time_instead_of_taking_it_as_zero(shoir):
    """A blank Shoir-IE time gave 1,000 h, 50,000 and a 100% reduction as if the work took no time."""
    at = _lab(baseline_minutes=240.0, annual_runs=250.0, shoir_minutes=shoir)
    at.number_input(key="roi_hourly_rate").set_value(50.0)
    at.number_input(key="roi_implementation_cost").set_value(1000.0)
    at.run()
    assert _values(at) == {"Annual hours saved": "Enter times and runs", "Annual labor value": "Enter a labor rate", "Payback": "Enter a rate and a cost", "Cycle reduction": "n/a"}


@pytest.mark.parametrize("rate", [-5.0, None, float("inf"), 1e308, "abc", 0, 0.01, 1e6])
def test_the_full_evidence_page_opens_whatever_rate_was_stored(rate):
    """A stored -5, None, inf or text stopped the whole page; a huge rate showed "SAR inf"."""
    def script(rate):
        import shoir_value_evidence as ve

        ve._saved_baseline = lambda owner, module: {"task": "t", "baseline_minutes": 60.0, "shoir_minutes": 10.0, "studies_per_year": 1, "hourly_rate": rate, "source": "Time study"}
        ve.render_value_evidence_engine("someone", "Inventory")

    at = AppTest.from_function(script, kwargs={"rate": rate}, default_timeout=30).run()
    assert not at.exception
    assert "inf" not in " ".join(str(m.value) for m in at.metric).casefold()


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), 1e308 * 10])
def test_the_roi_calculation_refuses_a_non_finite_input(bad):
    from benchmark_harness import calculate_roi_evidence

    with pytest.raises(ValueError):
        calculate_roi_evidence(120.0, 30.0, 100.0, bad)
    with pytest.raises(ValueError):
        calculate_roi_evidence(120.0, 30.0, bad, 50.0)


_OLD_BRIDGES = """CREATE TABLE shoir_value_financial_bridges (
    bridge_id TEXT PRIMARY KEY, owner TEXT NOT NULL, module TEXT NOT NULL, baseline_cost REAL NOT NULL,
    post_cost REAL NOT NULL, implementation_cost REAL NOT NULL, verified_economic_benefit REAL NOT NULL,
    frequency_per_year REAL NOT NULL, annualized_operational_benefit REAL NOT NULL, annual_net_benefit REAL NOT NULL,
    roi_percent REAL NOT NULL, payback_months REAL, currency TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL)"""


def test_an_undefined_roi_is_stored_as_null_and_an_old_file_is_upgraded_without_losing_a_row(tmp_path, monkeypatch):
    """R2-29 (owner decision D-09). A file made by an earlier release has roi_percent NOT NULL. Opening it rebuilds the
    table with the rows as they were; a bridge with no implementation cost is then stored with NULL, not 0.0.

    Working: baseline 500, after 300, implementation cost 0, 4 periods a year: benefit per period 200; annualised
    200 x 4 = 800; net 800 - 0 = 800; ROI undefined (division by a zero cost); payback undefined.
    """
    import shoir_records as records
    import shoir_value_evidence as ve

    monkeypatch.chdir(tmp_path)
    with records.acting_for("tenant-a"):
        records.create_record_tables()
        conn = records.connect_records(ve.DB_PATH)
        conn.execute("DROP TABLE shoir_value_financial_bridges")  # The file of an earlier release has the old table.
        conn.execute(_OLD_BRIDGES)
        conn.execute("INSERT INTO shoir_value_financial_bridges VALUES ('OLD-1','tenant-a','Inventory',500,300,0,200,4,800,800,0.0,NULL,'SAR','Ledger','2026-01-01T00:00:00')")
        conn.execute("INSERT INTO shoir_value_financial_bridges VALUES ('OLD-2','tenant-a','Inventory',1500,400,100,1000,12,13200,13100,13100.0,0.09,'SAR','Ledger','2026-01-02T00:00:00')")
        conn.commit()
        conn.close()
        ve.ensure_value_evidence_db()
        ve.ensure_value_evidence_db()  # Running it again changes nothing.
        bridge = ve.calculate_financial_bridge(500, 300, 0, 4)
        assert bridge["roi_percent"] is None
        ve.save_financial_bridge("NEW-1", "tenant-a", "Inventory", 500, 300, 0, 4, bridge, "Ledger")
        conn = records.connect_records(ve.DB_PATH)
        try:
            notnull = {r[1]: r[3] for r in conn.execute("PRAGMA table_info(shoir_value_financial_bridges)")}
            rows = {r[0]: r[1:] for r in conn.execute("SELECT bridge_id, implementation_cost, roi_percent FROM shoir_value_financial_bridges")}
            leftovers = conn.execute("SELECT name FROM sqlite_master WHERE name LIKE '%before_roi%'").fetchall()
        finally:
            conn.close()
    assert notnull["roi_percent"] == 0, "the column must now accept NULL"
    assert rows == {"OLD-1": (0.0, 0.0), "OLD-2": (100.0, 13100.0), "NEW-1": (0.0, None)}
    assert not leftovers
    assert ve.financial_bridge_roi(*rows["OLD-1"]) is None and ve.financial_bridge_roi(*rows["NEW-1"]) is None
    assert ve.financial_bridge_roi(*rows["OLD-2"]) == 13100.0


def test_a_failed_upgrade_leaves_the_old_table_and_its_rows(tmp_path, monkeypatch):
    import sqlite3

    import shoir_value_evidence as ve

    conn = sqlite3.connect(tmp_path / "x.db")
    conn.execute(_OLD_BRIDGES)
    conn.execute("INSERT INTO shoir_value_financial_bridges VALUES ('OLD-1','a','m',1,1,1,1,1,1,1,0.0,NULL,'SAR','s','t')")
    conn.commit()
    monkeypatch.setattr(ve, "_SCHEMA", "CREATE TABLE IF NOT EXISTS other (x TEXT)")  # The new table cannot be made.
    with pytest.raises(StopIteration):
        ve.make_bridge_roi_nullable(conn)
    assert conn.execute("SELECT COUNT(*) FROM shoir_value_financial_bridges").fetchone()[0] == 1
    assert {r[1]: r[3] for r in conn.execute("PRAGMA table_info(shoir_value_financial_bridges)")}["roi_percent"] == 1


def _in_reading_order(node):
    """Every element of the page in the order a person reads it, with columns and tabs opened."""
    for child in node.children.values():
        yield child
        if hasattr(child, "children"):
            yield from _in_reading_order(child)


def test_the_starting_study_times_are_called_planning_references_next_to_the_hours():
    """V7-030, principle 16. The engine opens with study times built into the app, so a first visit showed "Hours saved / study
    2.83 h" with nothing beside it to say the times were not measured. The sentence that says so stood about 90 lines lower.

    Working for Venture Studio (built in: 180 min before, 10 min after): (180 - 10) / 60 = 2.83 h a study. With a baseline the
    customer recorded as 60 min against 10 min: (60 - 10) / 60 = 0.83 h, and then the page makes no such statement.
    """
    def script(source):
        import shoir_value_evidence as ve

        ve.ensure_value_evidence_db = lambda: None
        ve._saved_baseline = lambda owner, module: (
            {"task": "t", "baseline_minutes": 60.0, "shoir_minutes": 10.0, "studies_per_year": 1, "hourly_rate": 0, "source": source}
            if source else None)
        ve.render_value_evidence_engine("someone", "Venture Studio")

    def first(elements, kind, field, text):
        found = next((i for i, e in enumerate(elements) if e.type == kind and text in str(getattr(e, field))), None)
        assert found is not None, f"the page has no {kind} with {text!r} in its {field}"
        return found

    first_visit = AppTest.from_function(script, kwargs={"source": None}, default_timeout=30)
    for _ in range(2):  # the second run is the rerun of the same page
        first_visit.run()
        assert not first_visit.exception, [e.value for e in first_visit.exception]
        elements = list(_in_reading_order(first_visit.main))
        hours = first(elements, "metric", "label", "Hours saved / study")
        note = first(elements, "caption", "value", "planning references built into the app")
        next_section = first(elements, "markdown", "value", "2 · Financial value")
        assert hours < note < next_section, "the note must stand between the hours and the next section"
        assert "not measurements of Shoir-IE or of your work" in elements[note].value
        assert {m.label: m.value for m in first_visit.metric}["Hours saved / study"] == "2.83 h"

    own = AppTest.from_function(script, kwargs={"source": "Plant time study, March 2026"}, default_timeout=30).run()
    assert not own.exception, [e.value for e in own.exception]
    tiles = {m.label: m.value for m in own.metric}
    assert tiles["Evidence status"] == "Own baseline recorded" and tiles["Hours saved / study"] == "0.83 h"
    assert not any("planning references built into the app" in c.value for c in own.caption)
