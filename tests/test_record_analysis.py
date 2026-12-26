"""From an extract to a result: seven whole ways, with figures worked out by hand."""
from __future__ import annotations

import io
import math
import statistics
from datetime import date, time, timedelta

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import shoir_record_analysis as analysis
import shoir_record_exchange as exchange
import shoir_records
from shoir_production_calendar import period


@pytest.fixture(autouse=True)
def account(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    st.session_state.clear()
    with shoir_records.acting_for("alice"):
        exchange.ensure_exchange_schema()
        exchange.register_source("W", "ERP", "Synthetic ERP 1.0", "Test", "Sam", 0, "alice")
        yield
    st.session_state.clear()


def take(contract, table, units=None, **more):
    """Bring a table in under a contract whose field names it already uses."""
    exchange.run("W", contract, "ERP", table, exchange.Settings({name: name for name in table.columns}, units or {}, **more), "alice")
    return analysis.current("W", contract, "ERP")


def at(clock, day=3):
    return pd.Timestamp(f"2026-04-0{day} {clock}", tz="UTC")


def made(*rows):
    """Rows of (number, product, good, scrap, start, end)."""
    return pd.DataFrame([{"confirmation_id": n, "order_id": "P1", "machine": "M1", "sku": sku, "good_qty": good, "scrap_qty": scrap, "unit_of_measure": "PC", "started_at": f"2026-04-03 {a}", "ended_at": f"2026-04-03 {b}"} for n, sku, good, scrap, a, b in rows])


def stops(*rows):
    """Rows of (number, minutes, reason, planned, start, end)."""
    return pd.DataFrame([{"event_id": n, "machine": "M1", "downtime": m, "reason": why, "planned": planned, "started_at": f"2026-04-03 {a}", "ended_at": f"2026-04-03 {b}"} for n, m, why, planned, a, b in rows])


MADE = made((1, "A", 190, 10, "06:00", "10:00"), (2, "B", 90, 10, "10:00", "14:00"))
STOPS = stops((1, 30, "Jam", "no", "07:00", "07:30"), (2, 18, "No material", "no", "08:00", "08:18"), (3, 20, "Cleaning", "yes", "12:00", "12:20"))


def losses(made_table=MADE, stop_table=STOPS, planned=480, cycles=None, start=None, end=None):
    confirmations = take("production_confirmation", made_table).rows
    halted = take("downtime_event", stop_table, {"downtime": "min"}).rows
    return analysis.production_losses(confirmations, halted, "M1", start or at("06:00"), end or at("14:00"), planned, {"A": 1.0, "B": 1.5} if cycles is None else cycles)


def test_oee_from_confirmations_and_stops():
    result = losses()
    # Unplanned 48 of 480 min: availability 432/480 = 90 %. Ideal 200 x 1 + 100 x 1.5 = 350 of 432 min. Good 280 of 300.
    assert result.figures["Availability (%)"] == pytest.approx(90)
    assert result.figures["Performance (%)"] == pytest.approx(350 / 432 * 100)
    assert result.figures["Quality (%)"] == pytest.approx(280 / 300 * 100)
    assert result.figures["OEE (%)"] == pytest.approx(0.9 * 350 / 432 * 280 / 300 * 100)
    assert result.table.to_dict("records") == [{"Reason": "Jam", "Downtime (min)": 30, "Share of downtime (%)": 62.5}, {"Reason": "No material", "Downtime (min)": 18, "Share of downtime (%)": 37.5}]
    assert any("1 planned stops are not counted" in note for note in result.notes)


@pytest.mark.parametrize("change, why", [
    ({"cycles": {"A": 1.0}}, "ideal cycle time of: B"), ({"planned": 481}, "fit into the period"), ({"planned": 0}, "above zero"),
    ({"stop_table": stops((1, 30, "Jam", "no", "07:00", "07:30"), (2, 18, "Jam", "no", "07:20", "07:38"))}, "counted twice"),
    ({"stop_table": stops((1, 30, "Jam", "no", "05:50", "06:20"))}, "cross the edge"),
    ({"stop_table": STOPS.drop(columns="started_at")}, "no start time"),
    ({"made_table": MADE.assign(started_at="2026-04-03 05:00")}, "began before the period"),
    ({"made_table": MADE.drop(columns="ended_at")}, "no end time"),
    ({"made_table": MADE.assign(unit_of_measure=["PC", "KG"])}, "several units"),
    ({"start": at("14:00"), "end": at("15:00"), "planned": 60}, "No confirmation"),
])
def test_oee_is_refused_when_the_records_do_not_fit(change, why):
    with pytest.raises(ValueError, match=why):
        losses(**change)


def test_performance_above_100_is_shown_and_explained():
    result = losses(cycles={"A": 2.0, "B": 2.0})
    assert result.figures["Performance (%)"] == pytest.approx(600 / 432 * 100) and any("above 100 %" in note for note in result.notes)


LINES = pd.DataFrame([
    # order, line, item, supplier, ordered, received, accepted, order date, promised, received on
    ("1", 1, "A", "North", 10, 10, 9, "2026-03-01", "2026-03-11", "2026-03-11"),   # On the day: on time. 10 days, 90 %.
    ("2", 1, "A", "North", 10, 10, 10, "2026-03-01", "2026-03-11", "2026-03-15"),  # Late. 14 days, 100 %.
    ("3", 1, "A", "North", 10, 6, 6, "2026-03-01", "2026-03-20", "2026-03-10"),    # Early but not complete. 9 days, 100 %.
    ("4", 1, "A", "North", 10, None, None, "2026-03-20", "2026-05-01", None),      # Not due yet.
    ("5", 1, "B", "South", 5, 5, None, "2026-03-01", "2026-03-09", "2026-03-08"),  # On time. 7 days, not inspected.
    ("6", 1, "B", "South", 5, 5, None, "2026-03-01", "2026-03-09", None),          # Arrived, but nobody knows when.
], columns=["order_id", "line", "sku", "supplier", "ordered_qty", "received_qty", "accepted_qty", "order_date", "promised_date", "received_date"]).assign(unit_of_measure="PC")


def test_supplier_delivery_by_hand():
    result = analysis.supplier_delivery(take("purchase_order_line", LINES).rows, date(2026, 4, 3))
    north, south = result.table.to_dict("records")
    assert (north["Lines due"], north["Complete and on time"], north["Lines inspected"]) == (3, 1, 3)
    assert north["Accepted share, mean of lines (%)"] == pytest.approx((90 + 100 + 100) / 3)
    assert north["Lead time, mean (day)"] == 11 and north["Lead time, standard deviation (day)"] == pytest.approx(7 ** 0.5)  # (1 + 9 + 4) / 2 = 7
    assert (south["Lines due"], south["Complete and on time"]) == (2, 1) and pd.isna(south["Accepted share, mean of lines (%)"])
    assert result.figures["Complete and on time (%)"] == pytest.approx(40)
    assert any("1 received lines have no receipt date" in note for note in result.notes)
    with pytest.raises(ValueError, match="was due"):
        analysis.supplier_delivery(take("purchase_order_line", LINES).rows, date(2026, 1, 1))


DECIDED = date(2026, 4, 30)
ITEM = pd.DataFrame([{"sku": "A", "unit_of_measure": "PC", "lead_time": 9, "minimum_order_qty": 50, "pack_qty": 30}])


def stock(*rows):
    return pd.DataFrame([{"facility": "R1", "location": place, "sku": sku, "on_hand_qty": 999, "usable_qty": usable, "unit_of_measure": unit} for place, sku, usable, unit in rows])


def ask(stock_table, lines=LINES, demand=10, item=ITEM):
    return analysis.replenishment(take("item", item, {"lead_time": "day"}).rows[0], take("stock_balance", stock_table).rows, take("purchase_order_line", lines).rows, demand, 5, 100, 50, 2, as_of=DECIDED)


def test_the_order_decision_counts_only_what_can_be_used_and_what_is_still_to_come():
    # Reorder point 10 x 9 + 2 x 5 x sqrt(9) = 120. Open: 4 of order 3 and 10 of order 4 = 14. Usable 60 + 45 = 105. Position 119.
    result = ask(stock(("X", "A", 60, "PC"), ("Y", "A", 45, "PC"), ("X", "B", 500, "PC")))
    assert result.figures["Reorder point"] == pytest.approx(120) and result.figures["Stock position"] == 119 and result.figures["Decision"] == "Order now"
    # Cheapest quantity: sqrt(2 x 3650 x 100 / 50) = 120.8, in packs of 30: 150.
    assert result.figures["Proposed quantity"] == 150
    assert any("1 PC were received but not accepted" in note for note in result.notes)
    enough = ask(stock(("X", "A", 107, "PC")))
    assert enough.figures["Decision"] == "No order needed now" and enough.figures["Proposed quantity"] == 0


def test_the_quantity_covers_the_smallest_order_and_a_large_shortage():
    much = ITEM.assign(minimum_order_qty=300)
    assert ask(stock(("X", "A", 60, "PC")), item=much).figures["Proposed quantity"] == 300
    # 100 days: reorder point 10 x 100 + 2 x 5 x 10 = 1100. Position 1 + 14 = 15. Short by 1085, in packs of 30: 1110.
    result = ask(stock(("X", "A", 1, "PC")), item=ITEM.assign(lead_time=100))
    assert result.figures["Proposed quantity"] == 1110 and any("more than twice" in note for note in result.notes)


@pytest.mark.parametrize("change, why", [
    ({"stock_table": stock(("X", "B", 1, "PC"))}, "no stock record"), ({"stock_table": stock(("X", "A", 1, "BOX"))}, "also use BOX"),
    ({"stock_table": stock(("X", "A", 1, "PC")).drop(columns="usable_qty")}, "free to use"), ({"item": ITEM.drop(columns="lead_time")}, "no lead time"),
])
def test_no_order_is_proposed_from_unclear_records(change, why):
    values = {"stock_table": stock(("X", "A", 1, "PC")), **change}
    item = values.pop("item", ITEM)
    with pytest.raises(ValueError, match=why):
        if "lead_time" in item:
            ask(values["stock_table"], item=item)
        else:
            analysis.replenishment(take("item", item).rows[0], take("stock_balance", values["stock_table"]).rows, [], 10, 5, 100, 50, 2, as_of=DECIDED)


def deliveries(*days, sku="A", **more):
    return [{"order_id": f"R{at}", "line": "1", "sku": sku, "supplier": "S1", "unit_of_measure": "PC", "ordered_qty": 10.0, "received_qty": 10.0, "order_date": "2026-01-01", "received_date": str(date(2026, 1, 1) + timedelta(days=took)), **more} for at, took in enumerate(days)]


def test_the_spread_of_the_lead_time_needs_more_stock():
    item, own = {"sku": "A", "unit_of_measure": "PC", "lead_time": 9.0}, [{"sku": "A", "unit_of_measure": "PC", "usable_qty": 500.0}]
    lines = [*deliveries(7, 8, 9, 10, 11), *deliveries(99, sku="B")]
    # Mean 9 days, variance (4 + 1 + 0 + 1 + 4) / 4 = 2.5. Safety stock 2 x sqrt(9 x 5^2 + 10^2 x 2.5) = 2 x sqrt(475) = 43.589.
    found = analysis.replenishment(item, own, lines, 10, 5, 100, 50, 2, as_of=DECIDED, from_deliveries=True)
    assert found.figures["Safety stock"] == pytest.approx(43.58898943540674) and found.figures["Reorder point"] == pytest.approx(133.58898943540674)
    assert found.figures["Standard deviation of the lead time (day)"] == pytest.approx(2.5 ** 0.5) and "lead time SD²" in found.rule and any("5 deliveries only" in note for note in found.notes)
    fixed = analysis.replenishment(item, own, lines, 10, 5, 100, 50, 2, as_of=DECIDED)
    assert fixed.figures["Safety stock"] == pytest.approx(30) and any("took 7 to 11 days, 9.0 on average" in note for note in fixed.notes)
    # Two lines of one order that arrive together are one delivery, not two proofs.
    with pytest.raises(ValueError, match="4 complete deliveries of A"):
        analysis.replenishment(item, own, [*deliveries(7, 8, 9, 10), {**deliveries(7)[0], "line": "2"}], 10, 5, 100, 50, 2, as_of=DECIDED, from_deliveries=True)
    with pytest.raises(ValueError, match="0 complete deliveries of A"):
        analysis.replenishment(item, own, deliveries(7, 8, 9, 10, 11, received_qty=0.0), 10, 5, 100, 50, 2, as_of=DECIDED, from_deliveries=True)
    two = analysis.replenishment(item, own, [*deliveries(7, 8, 9), *deliveries(9, 9, 9, supplier="S2")], 10, 5, 100, 50, 2, as_of=DECIDED, from_deliveries=True)
    assert any("2 suppliers" in note for note in two.notes)


def test_what_the_lead_time_leaves_out_is_said():
    item, own = {"sku": "A", "unit_of_measure": "PC", "lead_time": 9.0}, [{"sku": "A", "unit_of_measure": "PC", "usable_qty": 500.0}]
    good = deliveries(7, 8, 9, 10, 11)
    # Received on 2026-01-08 to 2026-01-12. Up to 30 April those are 108 to 112 days, both ends counted as days ago.
    old = [{**row, "order_id": "old", "order_date": "2016-01-01", "received_date": "2016-03-31"} for row in deliveries(90)]
    part = [{**row, "order_id": "part", "received_qty": 1.0} for row in deliveries(40)]
    undated = [{key: value for key, value in row.items() if key != "order_date"} | {"order_id": "blank"} for row in deliveries(3)]
    never = [{**row, "order_id": "open", "supplier": "S2", "received_qty": 0.0, "order_date": "2026-01-05"} for row in deliveries(0)]
    never = [{key: value for key, value in row.items() if key != "received_date"} for row in never]

    def ask_with(*more, **how):
        return analysis.replenishment(item, own, [*good, *more], 10, 5, 100, 50, 2, **{"as_of": DECIDED, "from_deliveries": True, **how})

    found = ask_with(*old, *part, *undated, *never)
    assert found.figures["Lead time (day)"] == 9 and found.figures["Safety stock"] == pytest.approx(43.58898943540674)
    text = " ".join(found.notes)
    assert "1 received order lines have no order date" in text and "1 received order lines arrived before the last 365 days or after 2026-04-30" in text and "1 received order lines arrived only in part" in text and "suppliers" not in text
    # 5 January to 30 April: 26 + 28 + 31 + 30 = 115 days. The part delivery was ordered on 1 January: 119 days.
    assert "2 order lines are open for longer than the longest of these deliveries, 11 days; the oldest for 119 days" in text
    recent = [{**row, "order_date": "2026-04-19"} for row in never]  # Open for 11 days, as long as the longest delivery.
    assert not any("open for longer" in note for note in ask_with(*recent).notes)
    assert any("open for longer than the lead time, 9 days" in note for note in ask_with(*never, from_deliveries=False).notes)
    assert ask_with(*old, within_days=5000).figures["Lead time (day)"] == pytest.approx((45 + 90) / 6)
    # The first arrived 112 days ago: in the last 113 days, not in the last 112.
    assert ask_with(within_days=113).figures["Lead time (day)"] == 9
    with pytest.raises(ValueError, match="4 complete deliveries of A arrived in the 112 days up to 2026-04-30"):
        ask_with(within_days=112)
    # What arrives after the day of the decision is not known on it.
    with pytest.raises(ValueError, match="4 complete deliveries"):
        ask_with(as_of=date(2026, 1, 11))


def test_a_stop_through_the_break_is_explained():
    """A shift of 480 min with 30 min of breaks, stopped for 460 min: more than the 450 planned."""
    shift = [(at("06:00"), at("14:00"))]
    built = take("production_confirmation", made((1, "A", 10, 0, "06:00", "14:00"))).rows
    for minutes, until in ((460, "13:40"), (100, "07:40")):
        halted = take("downtime_event", stops((1, minutes, "Power", "no", "06:00", until)), {"downtime": "min"}).rows
        if minutes == 460:
            with pytest.raises(ValueError, match="460 min of the shifts, but only 450 min are planned, because 30 min are breaks"):
                analysis.production_losses(built, halted, "M1", at("00:00"), at("00:00", 4), 450, {"A": 0.7}, shift)
        else:
            assert any("do not say when the breaks are" in note for note in analysis.production_losses(built, halted, "M1", at("00:00"), at("00:00", 4), 450, {"A": 0.7}, shift).notes)


def measurements(values, **more):
    return pd.DataFrame([{"inspection_id": 90 - n, "characteristic": "Width", "sku": "A", "measured_value": value, "value_unit": "mm", "inspected_at": f"2026-04-03 {8 + n:02d}:00", **more} for n, value in enumerate(values)])


def test_a_control_chart_follows_the_time_and_not_the_order_of_the_file():
    values = [10, 12, 11, 13, 12]
    # Moving ranges 2, 1, 2, 1: mean 1.5. Limits 11.6 +- 3 x 1.5 / 1.128.
    result = analysis.control_chart(take("inspection_result", measurements(values).iloc[::-1]).rows, "A", "Width")
    assert result.figures["Upper control limit (mm)"] == pytest.approx(statistics.fmean(values) + 4.5 / 1.128)
    assert result.table["Value (mm)"].tolist() == values and result.figures["Outside the limits"] == 0
    with pytest.raises(ValueError, match="same unit"):
        analysis.control_chart(take("inspection_result", measurements([1, 2, 3]).assign(value_unit=["mm", "cm", "mm"])).rows, "A", "Width")


def test_repair_figures_use_only_failures():
    jobs = pd.DataFrame([{"job_id": n, "machine": "M1", "kind": kind, "repair_time": minutes, "failure_code": code, "started_at": "2026-04-03 08:00"} for n, kind, minutes, code in [(1, "corrective", 120, "F1"), (2, "corrective", 240, "F2"), (3, "preventive", 600, None)]])
    result = analysis.repair_figures(take("maintenance_order", jobs, {"repair_time": "min"}).rows, "M1", *period(DAY, DAY + timedelta(days=30)), 300)
    assert (result.figures["Failures"], result.figures["MTBF (h)"], result.figures["MTTR (h)"]) == (2, 150, 3)
    with pytest.raises(ValueError, match="no corrective job"):
        analysis.repair_figures(take("maintenance_order", jobs, {"repair_time": "min"}).rows, "M2", *period(DAY, DAY + timedelta(days=30)), 300)


STEPS = pd.DataFrame([
    ("A", "9", "Cut", 2, 20, 40, 80), ("A", "10", "Mill", 3, None, None, 90), ("B", "1", "Cut", 1, None, None, 100),
], columns=["sku", "step", "work_centre", "run_time", "setup_time", "lot_qty", "yield_pct"]).assign(unit_of_measure="PC")
NEED = pd.DataFrame([(1, "A", 72, "2026-04-03"), (2, "B", 40, "2026-04-05"), (3, "A", 999, "2026-04-06")], columns=["demand_id", "sku", "demand_qty", "due_date"]).assign(unit_of_measure="PC")


def capacity(steps=STEPS, need=NEED, free=None, first=date(2026, 4, 3), last=date(2026, 4, 5)):
    rows = take("routing_step", steps, {"run_time": "min", **({"setup_time": "min"} if "setup_time" in steps else {})}).rows
    return analysis.work_centre_load(rows, take("demand", need).rows, first, last, {"Cut": 400, "Mill": 200} if free is None else free)


def test_the_load_grows_backwards_through_the_yield():
    # 72 good A: Mill starts 72 / 0.9 = 80 (240 min), Cut starts 80 / 0.8 = 100 (200 min, 100 in lots of 40: 3 set-ups of 20). B adds 40 min at Cut.
    result = capacity()
    mill, cut = result.table.to_dict("records")
    assert (mill["Work centre"], mill["Needed (min)"], mill["Load (%)"], mill["Missing (min)"]) == ("Mill", pytest.approx(240), pytest.approx(120), pytest.approx(40))
    assert (cut["Running (min)"], cut["Set-up (min)"], cut["Load (%)"], cut["Missing (min)"]) == (pytest.approx(240), 60, pytest.approx(75), 0)
    assert result.figures["Bottleneck"] == "Mill" and result.figures["Work centres above 100 %"] == "Mill" and result.figures["Demand lines"] == 2


@pytest.mark.parametrize("change, why", [
    ({"steps": STEPS.iloc[:2]}, "No routing for: B"), ({"free": {"Cut": 400}}, "available time of: Mill"), ({"steps": STEPS.assign(yield_pct=0.95)}, "brought in as 95"), ({"steps": STEPS.assign(yield_pct=101)}, "at most 100"),
    ({"steps": STEPS.assign(step=["cut", "mill", "1"])}, "need numbers"), ({"steps": STEPS.drop(columns="lot_qty")}, "no lot size"), ({"need": NEED.assign(unit_of_measure="BOX")}, "several units"),
    ({"first": date(2027, 1, 1), "last": date(2027, 1, 2)}, "No demand"), ({"first": date(2026, 4, 6)}, "end after"),
])
def test_the_load_is_not_given_when_something_is_missing(change, why):
    with pytest.raises(ValueError, match=why):
        capacity(**change)


def test_two_close_work_centres_and_missing_yields_are_named():
    notes = capacity(STEPS.drop(columns="yield_pct"), free={"Cut": 244 + 60, "Mill": 216}).notes
    assert any("3 steps have no yield" in note for note in notes)
    assert any("less than 5 points apart" in note for note in capacity(free={"Cut": 300, "Mill": 240}).notes)


DAY = date(2026, 4, 1)


def test_only_the_jobs_of_the_period_count():
    jobs = pd.DataFrame([{"job_id": n, "machine": "M1", "kind": "corrective", "repair_time": 2, "started_at": day} for n, day in enumerate(["2026-03-31 23:59", "2026-04-01 00:00", "2026-04-02 23:59", "2026-04-03 00:00"])])
    rows = take("maintenance_order", jobs, {"repair_time": "h"}).rows
    assert analysis.repair_figures(rows, "M1", *period(DAY, date(2026, 4, 2)), 48).figures["MTBF (h)"] == 24
    with pytest.raises(ValueError, match="fit into the period"):
        analysis.repair_figures(rows, "M1", *period(DAY, date(2026, 4, 2)), 49)
    del rows[0]["started_at"]
    with pytest.raises(ValueError, match="1 corrective jobs have no start"):
        analysis.repair_figures(rows, "M1", *period(DAY, date(2026, 4, 2)), 48)


def test_a_missing_received_quantity_is_never_read_as_nothing_received():
    full = take("purchase_order_line", LINES).rows
    without = [{name: value for name, value in row.items() if name not in ("received_qty", "accepted_qty")} for row in full]
    with pytest.raises(ValueError, match="receipt date but no received quantity"):
        analysis.supplier_delivery(without, date(2026, 5, 1))
    undated = [{name: value for name, value in row.items() if name != "received_date"} for row in without]
    with pytest.raises(ValueError, match="No order line says how much"):
        analysis.supplier_delivery(undated, date(2026, 5, 1))
    item, own = take("item", ITEM, {"lead_time": "day"}).rows[0], take("stock_balance", stock(("X", "A", 0, "PC"))).rows
    line = {"order_id": "1", "line": "1", "sku": "A", "supplier": "S", "ordered_qty": 250, "unit_of_measure": "PC"}
    for lines, why in (([line], "old orders would count"), ([{**line, "received_date": "2026-04-01"}], "still to come")):
        with pytest.raises(ValueError, match=why):
            analysis.replenishment(item, own, lines, 10, 5, 100, 50, 2, as_of=DECIDED)
    found = analysis.replenishment(item, own, [line, {**line, "line": "2", "received_qty": 250}], 10, 5, 100, 50, 2, as_of=DECIDED)
    assert found.figures["On order"] == 250 and any("1 order lines have no received quantity" in note for note in found.notes)


def test_after_an_order_the_position_is_above_the_reorder_point():
    # Reorder point 10 x 4 = 40 without spread; cheapest quantity sqrt(2 x 3650 x 100 / 50) = 120.8. Position 40 - 241.7 needs three of them, not two.
    item = {"sku": "A", "unit_of_measure": "PC", "lead_time": 4.0}
    lot = (2 * 3650 * 100 / 50) ** 0.5
    for short_by, lots in ((0, 1), (lot - 1, 1), (lot, 2), (2 * lot, 3)):
        found = analysis.replenishment(item, [{"sku": "A", "unit_of_measure": "PC", "usable_qty": 40 - short_by}], [], 10, 0, 100, 50, 2, as_of=DECIDED)
        assert found.figures["Proposed quantity"] == math.ceil(lots * lot - 1e-9)


def test_a_jump_inside_the_limits_is_named():
    # Eleven values at 10 and 11 in turn, then a jump: the value stays inside the limits only if they are wide enough.
    values = [10, 11] * 6 + [13.4]
    found = analysis.control_chart(take("inspection_result", measurements(values)).rows, "A", "Width")
    # Moving ranges: eleven of 1 and one of 2.4, mean 13.4 / 12 = 1.117; limit 3.267 x 1.117 = 3.65.
    assert found.figures["Large jumps between two"] == 0
    found = analysis.control_chart(take("inspection_result", measurements([10, 11] * 6 + [15])).rows, "A", "Width")
    # Now one of 4: mean 15 / 12 = 1.25, limit 4.08. With 5: mean 16 / 12 = 1.333, limit 4.36, so the jump to 16 counts.
    assert found.figures["Large jumps between two"] == 0
    found = analysis.control_chart(take("inspection_result", measurements([10, 11] * 6 + [16])).rows, "A", "Width")
    assert found.figures["Large jumps between two"] == 1 and any("at: 13" in note for note in found.notes)


@pytest.mark.parametrize("steps", [["9", "nan", "1"], ["10", "010", "1"]])
def test_steps_with_one_number_twice_or_no_number_are_refused(steps):
    with pytest.raises(ValueError, match="each used once"):
        capacity(STEPS.assign(step=steps))


def test_stops_and_confirmations_that_do_not_add_up_are_told():
    begin, end = pd.Timestamp("2026-04-01", tz="UTC"), pd.Timestamp("2026-04-02", tz="UTC")
    made = {"machine": "M1", "sku": "A", "good_qty": 100, "scrap_qty": 0, "unit_of_measure": "PC", "started_at": "2026-04-01T08:00:00Z", "ended_at": "2026-04-01T16:00:00Z"}
    stop = {"machine": "M1", "started_at": "2026-04-01T09:00:00Z", "ended_at": "2026-04-01T09:10:00Z", "planned": "no"}

    def losses(confirmations, minutes):
        return analysis.production_losses(confirmations, [{**stop, "downtime": minutes}], "M1", begin, end, 480, {"A": 1})

    with pytest.raises(ValueError, match="last longer than"):
        losses([made], 400)
    with pytest.raises(ValueError, match="1 confirmations end after the period"):
        losses([made, {**made, "ended_at": "2026-04-02T01:00:00Z"}], 10)
    nameless = {name: value for name, value in made.items() if name != "machine"}
    notes = " ".join(losses([made, nameless], 5).notes)
    assert "1 confirmations of this system name no machine" in notes and "1 stops have less downtime" in notes
    assert losses([made], 10).notes == []


def test_records_that_are_gone_from_the_source_are_not_used():
    take("purchase_order_line", LINES)
    left = take("purchase_order_line", LINES.iloc[:4], whole=True)
    assert len(left.rows) == 4 and left.gone == 2


def test_the_report_names_records_rule_and_entered_values():
    records = take("purchase_order_line", LINES)
    result = analysis.supplier_delivery(records.rows, date(2026, 4, 3))
    sheets = pd.read_excel(io.BytesIO(analysis.report(result, [records], {"Due by": "2026-04-03"}, made_at="2026-04-03T10:00:00Z", release="abc")), sheet_name=None)
    assert dict(zip(sheets["Result"]["What"], sheets["Result"]["Value"]))["Complete and on time (%)"] == pytest.approx(40)
    assert {"Rule", "Check before acting"} <= set(sheets["Result"]["What"]) and len(sheets["Details"]) == 2
    origin = sheets["Records"].iloc[0]
    assert origin["system"] == "ERP" and origin["records"] == 6 and str(origin["last_runs"]).startswith("RUN-") and sheets["Entered values"]["Value"].astype(str).tolist() == ["2026-04-03"]


def screen():
    import streamlit as st

    from shoir_record_exchange_view import render_record_exchange

    render_record_exchange(st.session_state.get("workspace", "W"), "alice")


def field(at_test, label):
    return next(item for item in at_test.number_input if item.label.startswith(label))


def test_a_confirmation_around_the_whole_period_is_not_dropped_in_silence():
    around = pd.concat([MADE, MADE.iloc[:1].assign(confirmation_id=9, started_at="2026-04-02 22:00", ended_at="2026-04-04 02:00")])
    with pytest.raises(ValueError, match="1 confirmations end after the period"):
        losses(around)


PLANT = pd.DataFrame([("North", "Mill", "L1", "M1"), ("North", "Mill", "L2", "M2"), ("South", "Mill", "L1", "M3"), ("South", None, None, "M4")], columns=["facility", "area", "line", "machine"])
HALTS = pd.DataFrame([
    (1, "M1", 30, "Jam", "no", "2026-04-03 07:00", "2026-04-03 07:30"), (2, "M1", 10, "Tool", "no", "2026-04-03 08:00", "2026-04-03 08:10"),
    (3, "M2", 25, "Tool", "no", "2026-04-03 07:00", "2026-04-03 07:25"), (4, "M3", 50, "Power", "no", "2026-04-03 23:50", "2026-04-04 00:40"),
    (5, "M4", 5, None, None, "2026-04-03 09:00", None), (6, "M1", 60, "Cleaning", "yes", "2026-04-03 12:00", "2026-04-03 13:00"), (7, "M9", 40, "Jam", "no", "2026-04-03 10:00", "2026-04-03 10:40"),
    (8, "M1", 99, "Jam", "no", "2026-04-05 07:00", "2026-04-05 08:39")], columns=["event_id", "machine", "downtime", "reason", "planned", "started_at", "ended_at"])


def by_place(level, halts=HALTS, plant=PLANT, first=date(2026, 4, 3), last=date(2026, 4, 3)):
    return analysis.lost_time_by_place(take("downtime_event", halts, {"downtime": "min"}).rows, take("equipment", plant).rows, level, *period(first, last))


@pytest.mark.parametrize("level, rows", [
    # 30 + 10 + 25 = 65 in the north; 5 and, before midnight, 10 of 50 in the south; 40 of a machine that nobody listed; 120 in all.
    ("facility", [("North", 3, 65, "Tool", 35), ("South", 2, 15, "Power", 10), ("Not in the equipment list", 1, 40, "Jam", 40)]),
    # Two areas and two lines have the same name in two sites. They stay apart.
    ("area", [("North", "Mill", 3, 65, "Tool", 35), ("South", "Mill", 1, 10, "Power", 10), ("Not in the equipment list", "", 1, 40, "Jam", 40), ("South", "No area recorded", 1, 5, "No reason recorded", 5)]),
    ("line", [("South", "Mill", "L1", 1, 10, "Power", 10), ("North", "Mill", "L1", 2, 40, "Jam", 30), ("Not in the equipment list", "", "", 1, 40, "Jam", 40), ("North", "Mill", "L2", 1, 25, "Tool", 25), ("South", "No area recorded", "No line recorded", 1, 5, "No reason recorded", 5)]),
])
def test_lost_time_is_added_up_to_each_level(level, rows):
    result = by_place(level)
    found = result.table.drop(columns="Share of downtime (%)")
    assert sorted(found.itertuples(index=False, name=None)) == sorted(rows)
    assert found["Downtime (min)"].tolist() == sorted(found["Downtime (min)"], reverse=True) and result.table["Share of downtime (%)"].sum() == pytest.approx(100)
    assert result.figures["Downtime (min)"] == 120 and result.figures["Stops"] == 6
    assert result.table.loc[result.table["Downtime (min)"] == 40, "Share of downtime (%)"].tolist()[0] == pytest.approx(100 / 3)


def test_the_screen_is_told_what_is_not_in_the_sum():
    result = by_place("machine")
    assert ("Not in the equipment list", "", "", "M9") in [tuple(row)[:4] for row in result.table.itertuples(index=False)]
    assert result.figures["Most time lost at"] == "North / Mill / L1 / M1"
    for words in ("1 machines are not in the equipment list: M9", "1 planned stops", "1 stops do not say", "1 stops cross the edge of the period"):
        assert any(words in note for note in result.notes), words
    assert any("1 machines of the list have no stop" in note for note in by_place("line", plant=pd.concat([PLANT, PLANT.iloc[:1].assign(machine="M7")])).notes)


@pytest.mark.parametrize("halts, plant, message", [
    (HALTS, pd.concat([PLANT, PLANT.iloc[:1].assign(facility="South")]), "more than one machine named M1"),
    (HALTS.drop(columns="started_at"), PLANT, "no start time"),
    (HALTS.assign(started_at=HALTS["started_at"].replace("2026-04-03 08:00", "2026-04-03 07:29")), PLANT, "1 stops overlap"),
    (HALTS.assign(downtime=[45, *HALTS["downtime"][1:]]), PLANT, "1 stops last longer"),
    (HALTS[HALTS["planned"] == "yes"], PLANT, "no unplanned stop"),
])
def test_lost_time_is_not_added_up_from_unclear_records(halts, plant, message):
    with pytest.raises(ValueError, match=message):
        by_place("line", halts, plant)


def test_a_day_is_the_production_day_of_the_plant():
    """The stop at 23:50 UTC on 3 April is at 02:50 on 4 April in Riyadh, but still in the production day that began at 06:00."""
    halted, plant = take("downtime_event", HALTS, {"downtime": "min"}).rows, take("equipment", PLANT).rows
    day = date(2026, 4, 3)
    assert analysis.lost_time_by_place(halted, plant, "line", *period(day, day, "Asia/Riyadh")).figures["Downtime (min)"] == 110
    assert analysis.lost_time_by_place(halted, plant, "line", *period(day, day, "Asia/Riyadh", time(6))).figures["Downtime (min)"] == 160


def test_a_stop_counts_with_its_part_inside_the_period():
    """M1 stood still from 23:00 on 1 April to 19:00 on 2 April: 1,140 of its 1,200 min are on 2 April. M2 stopped for 20 min."""
    halts = pd.DataFrame([(1, "M1", 1200, "Gearbox", "no", "2026-04-01 23:00", "2026-04-02 19:00"), (2, "M2", 20, "Jam", "no", "2026-04-02 08:00", "2026-04-02 08:20")], columns=HALTS.columns)
    result = by_place("machine", halts, first=date(2026, 4, 2), last=date(2026, 4, 2))
    assert result.figures["Downtime (min)"] == pytest.approx(1160) and result.figures["Most time lost at"].endswith("M1")
    assert any("2 machines of the list have no stop" in note for note in result.notes)
    days = [by_place("line", halts, first=date(2026, 4, day), last=date(2026, 4, day)).figures["Downtime (min)"] for day in (1, 2)]
    assert days == [pytest.approx(60), pytest.approx(1160)], "the days add up to the whole"
    # 600 of 1,200 min recorded: half of the part inside counts, and that is said.
    half = by_place("line", halts.assign(downtime=[600, 20]), first=date(2026, 4, 2), last=date(2026, 4, 2))
    assert half.figures["Downtime (min)"] == pytest.approx(590) and any("less downtime than" in note for note in half.notes)


def test_a_stop_outside_the_shifts_is_no_loss():
    """Shift 06:00 to 14:00 with 30 min of breaks: 450 min. A stop from 13:00 to 18:00 takes 60 of them. 300 units of 0.7 min need 210 min."""
    shift = [(at("06:00"), at("14:00"))]
    built = take("production_confirmation", made((1, "A", 300, 0, "06:00", "14:00"))).rows
    halted = take("downtime_event", stops((1, 300, "Power", "no", "13:00", "18:00"), (2, 50, "Night work", "no", "20:00", "20:50")), {"downtime": "min"}).rows
    result = analysis.production_losses(built, halted, "M1", at("00:00"), at("00:00", 4), 450, {"A": 0.7}, shift)
    assert result.figures["Availability (%)"] == pytest.approx(390 / 450 * 100) and result.figures["Performance (%)"] == pytest.approx(210 / 390 * 100)
    assert result.table["Reason"].tolist() == ["Power"] and result.table["Downtime (min)"].tolist() == [pytest.approx(60)]
    assert any("290 min of unplanned stops lie outside the shifts" in note for note in result.notes) and not any("confirmations end outside" in note for note in result.notes)
    late = take("production_confirmation", made((2, "A", 10, 0, "14:00", "15:00"))).rows
    assert any("1 confirmations end outside the shifts" in note for note in analysis.production_losses(late, [], "M1", at("00:00"), at("00:00", 4), 450, {"A": 0.7}, shift).notes)


def test_a_night_shift_belongs_to_the_day_in_which_it_began():
    from shoir_record_exchange_view import DELIVERY, LOSSES

    nights = pd.DataFrame([{"confirmation_id": n, "order_id": "P", "machine": "M1", "sku": "A", "good_qty": 100, "unit_of_measure": "PC", "started_at": f"2026-04-0{n} 22:00", "ended_at": f"2026-04-0{n + 1} 06:00"} for n in (1, 2, 3)])
    take("production_confirmation", nights)
    at_test = AppTest.from_function(screen, default_timeout=60)
    at_test.session_state["current_user"], at_test.session_state["authenticated"] = "alice", True
    at_test.run()
    at_test.selectbox(key="exchange_question").select(LOSSES).run()
    at_test.selectbox(key="exchange_plant_zone_W").select("UTC")
    at_test.time_input(key="exchange_day_begins_W").set_value(time(6)).run()
    assert [next(box for box in at_test.date_input if box.label == label).value for label in ("From", "To the end of")] == [date(2026, 4, 1), date(2026, 4, 3)]
    # Another question does not show the clock of the plant. It is still set afterwards.
    at_test.selectbox(key="exchange_question").select(DELIVERY).run()
    at_test.selectbox(key="exchange_question").select(LOSSES).run()
    assert at_test.selectbox(key="exchange_plant_zone_W").value == "UTC" and at_test.time_input(key="exchange_day_begins_W").value == time(6)
    assert [next(box for box in at_test.date_input if box.label == label).value for label in ("From", "To the end of")] == [date(2026, 4, 1), date(2026, 4, 3)]
    # Another workspace can belong to another plant.
    exchange.register_source("V", "ERP", "Synthetic ERP 1.0", "Test", "Sam", 0, "alice")
    exchange.run("V", "production_confirmation", "ERP", nights, exchange.Settings({name: name for name in nights.columns}, {}), "alice")
    at_test.session_state["workspace"] = "V"
    at_test.run()
    assert at_test.selectbox(key="exchange_plant_zone_V").value is None
    at_test.session_state["workspace"] = "W"
    at_test.run()
    at_test.selectbox(key="exchange_plant_zone_W").select("UTC")
    at_test.time_input(key="exchange_day_begins_W").set_value(time(6)).run()
    # A planned time that was entered for three days does not stay when the period is one day.
    field(at_test, "Planned production").set_value(1440.0).run()
    next(box for box in at_test.date_input if box.label == "To the end of").set_value(date(2026, 4, 1)).run()
    assert field(at_test, "Planned production").value is None


def test_without_an_equipment_list_nothing_is_added_up():
    with pytest.raises(ValueError, match="no equipment list"):
        analysis.lost_time_by_place(take("downtime_event", HALTS, {"downtime": "min"}).rows, [], "line", at("00:00"), at("23:00"))


def test_every_question_can_be_answered_on_the_screen():
    from shoir_record_exchange_view import CHART, DELIVERY, LOAD, LOSSES, ORDER, PLACES, REPAIR

    at_test = AppTest.from_function(screen, default_timeout=60)
    at_test.session_state["current_user"], at_test.session_state["authenticated"] = "alice", True
    at_test.run()
    assert any("Choose the time zone" in item.value for item in at_test.info)
    at_test.selectbox(key="exchange_plant_zone_W").select("UTC").run()
    for question in (LOSSES, PLACES, LOAD, DELIVERY, ORDER, CHART, REPAIR):
        at_test.selectbox(key="exchange_question").select(question).run()
        assert not at_test.exception and any("No accepted records yet" in item.value for item in at_test.info), question
    take("production_confirmation", MADE)
    take("downtime_event", STOPS, {"downtime": "min"})
    take("purchase_order_line", LINES)
    take("item", ITEM, {"lead_time": "day"})
    take("stock_balance", stock(("X", "A", 60, "PC")))
    take("inspection_result", measurements([10, 12, 11, 13, 12]))
    take("maintenance_order", pd.DataFrame([{"job_id": 1, "machine": "M1", "kind": "corrective", "repair_time": 2, "started_at": "2026-04-03 08:00"}, {"job_id": 2, "machine": "M1", "kind": "corrective", "repair_time": 2, "started_at": "2026-04-30 08:00"}]), {"repair_time": "h"})

    def answered(figure):
        assert not at_test.exception
        found = [table.value.set_index("Figure")["Value"] for table in at_test.dataframe if "Figure" in table.value.columns]
        assert len(found) == 1
        return found[0][figure]

    at_test.selectbox(key="exchange_question").select(LOSSES).run()
    assert not [table for table in at_test.dataframe if "Figure" in table.value.columns]  # Nothing before the missing values are entered.
    field(at_test, "Planned production").set_value(480.0)
    field(at_test, "Ideal cycle time of A").set_value(1.0)
    field(at_test, "Ideal cycle time of B").set_value(1.5)
    at_test.run()
    assert answered("Availability (%)") == "90"
    take("routing_step", STEPS, {"run_time": "min", "setup_time": "min"})
    take("demand", NEED.iloc[:2])
    at_test.selectbox(key="exchange_question").select(LOAD).run()
    field(at_test, "Available time of Mill").set_value(200.0)
    field(at_test, "Available time of Cut").set_value(400.0)
    at_test.run()
    assert answered("Its load (%)") == "120"
    take("equipment", PLANT)
    at_test.selectbox(key="exchange_question").select(PLACES).run()
    assert answered("Most time lost at") == "North / Mill / L1"
    at_test.selectbox(key="exchange_level").select("facility").run()
    assert answered("Most time lost at") == "North"
    at_test.selectbox(key="exchange_question").select(LOSSES).run()
    at_test.checkbox(key="exchange_by_shift_M1").check().run()
    field(at_test, "Ideal cycle time of A").set_value(1.0)
    field(at_test, "Ideal cycle time of B").set_value(1.5)
    field(at_test, "Planned production").set_value(480.0).run()
    assert not [table for table in at_test.dataframe if "Figure" in table.value.columns]  # The typed 480 no longer counts.
    at_test.text_input(key="exchange_shifts_M1").set_value("06:00-14:00/60")
    at_test.multiselect(key="exchange_weekdays_M1").set_value(["Friday"]).run()  # 3 April 2026 is a Friday.
    assert answered("Planned time (min)") == "420"
    at_test.text_input(key="exchange_shifts_M1").set_value("10:00-14:00/60").run()
    assert answered("Unplanned downtime (min)") == "0"  # Both unplanned stops were before 10:00.
    at_test.text_input(key="exchange_shifts_M1").set_value("06:00-14:00/60").run()
    # At midnight in Riyadh (21:00 UTC on the day before) the same confirmations are still on 3 April.
    at_test.selectbox(key="exchange_plant_zone_W").select("Asia/Riyadh").run()
    assert answered("Planned time (min)") == "420"
    at_test.time_input(key="exchange_day_begins_W").set_value(time(6))
    at_test.text_input(key="exchange_shifts_M1").set_value("06:00-14:00/60, 22:00-06:00/60").run()  # The night fits only into a day that begins at 06:00.
    assert answered("Planned time (min)") == "840"
    at_test.multiselect(key="exchange_weekdays_M1").set_value(["Sunday"]).run()
    assert not [table for table in at_test.dataframe if "Figure" in table.value.columns]
    at_test.selectbox(key="exchange_question").select(DELIVERY).run()
    assert answered("Complete and on time") == "2"
    at_test.selectbox(key="exchange_question").select(ORDER).run()
    for label, value in (("Mean demand", 10.0), ("Standard deviation", 5.0), ("Cost of placing", 100.0), ("Cost of holding", 50.0), ("Service factor", 2.0)):
        field(at_test, label).set_value(value)
    at_test.run()
    assert answered("Decision") == "Order now"
    next(box for box in at_test.checkbox if box.label.startswith("Take the lead time")).check().run()
    at_test.date_input(key="exchange_decision_day").set_value(date(2026, 4, 30))
    field(at_test, "Count deliveries of the last").set_value(200).run()
    assert any("in the 200 days up to 2026-04-30" in item.value for item in at_test.warning)
    at_test.selectbox(key="exchange_question").select(CHART).run()
    assert answered("Measurements") == "5"
    at_test.selectbox(key="exchange_question").select(REPAIR).run()
    field(at_test, "Operating hours").set_value(300.0).run()
    assert answered("MTBF (h)") == "150"


def test_the_screen_proposes_production_days_of_the_plant():
    from shoir_record_exchange_view import PLACES

    # 22:00 UTC on 2 April is 01:00 on 3 April in Riyadh, and still 2 April when the day begins at 06:00.
    take("downtime_event", HALTS.assign(started_at=["2026-04-02 22:00", *HALTS["started_at"][1:]], ended_at=["2026-04-02 22:30", *HALTS["ended_at"][1:]]), {"downtime": "min"})
    take("equipment", PLANT)
    at_test = AppTest.from_function(screen, default_timeout=60)
    at_test.session_state["current_user"], at_test.session_state["authenticated"] = "alice", True
    at_test.run()
    at_test.selectbox(key="exchange_question").select(PLACES).run()

    def proposed():
        return tuple(next(box for box in at_test.date_input if box.label == label).value for label in ("Stops from", "Stops to the end of"))

    at_test.selectbox(key="exchange_plant_zone_W").select("UTC").run()
    assert proposed() == (date(2026, 4, 2), date(2026, 4, 5))
    at_test.selectbox(key="exchange_plant_zone_W").select("Asia/Riyadh").run()
    assert proposed() == (date(2026, 4, 3), date(2026, 4, 5))
    at_test.time_input(key="exchange_day_begins_W").set_value(time(6)).run()
    assert proposed() == (date(2026, 4, 2), date(2026, 4, 5)) and not at_test.exception
