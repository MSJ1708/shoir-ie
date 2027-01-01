"""Records from other systems: what is accepted, what is kept aside, and that nothing is lost, doubled or mixed."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import jsonschema
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import shoir_record_exchange as exchange
import shoir_records
from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset

PO = {"order_id": "PO", "line": "Line", "sku": "Item", "supplier": "Vendor", "ordered_qty": "Qty", "unit_of_measure": "UoM"}
STOP = {"event_id": "No", "machine": "Machine", "downtime": "Stop"}


@pytest.fixture(autouse=True)
def account(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    st.session_state.clear()
    with shoir_records.acting_for("alice"):
        exchange.ensure_exchange_schema()
        register("ERP")
        yield
    st.session_state.clear()


def register(name, workspace="W", hours=0):
    exchange.register_source(workspace, name, "Synthetic ERP 1.0", "Test", "Sam Steward", hours, "alice")


def orders(*rows, **more):
    """Rows of (order, line, quantity)."""
    return pd.DataFrame([{"PO": po, "Line": line, "Item": "A1", "Vendor": "Synthetic Steel", "Qty": qty, "UoM": "PC", **more} for po, line, qty in rows])


def changed(table, *times):
    return table.assign(Changed=list(times))


def settings(**more):
    return exchange.Settings(**{"columns": PO, **more})


TIMED = settings(columns={**PO, "changed_at": "Changed"})


def whole_timed():
    return settings(columns={**PO, "changed_at": "Changed"}, whole=True)


def store(table, how=None, source="ERP", contract="purchase_order_line", **more):
    return exchange.run("W", contract, source, table, how or settings(), "alice", **more)


def counts(run_id):
    return json.loads(exchange.runs("W").set_index("run_id").loc[run_id, "counts_json"])


def stored(source="ERP"):
    table = exchange.records("W", "purchase_order_line", source)
    return dict(zip(table["order_id"] + "/" + table["line"], table["ordered_qty"]))


def reasons(table, how=None, contract="purchase_order_line"):
    plan = exchange.preview("W", contract, "ERP", table, how or settings())
    assert exchange.balanced(plan.counts)
    return [row["reason"] for row in plan.rejected]


# --- runs ------------------------------------------------------------------------

def test_looking_stores_nothing_and_storing_does_what_was_shown():
    table = orders(("1", 10, 5), ("1", 20, 7.5))
    plan = exchange.preview("W", "purchase_order_line", "ERP", table, settings())
    assert plan.counts["created"] == 2 and stored() == {} and exchange.runs("W").empty
    run_id = store(table, expected=plan)
    assert stored() == {"1/10": 5, "1/20": 7.5}
    row = exchange.runs("W").iloc[0]
    assert (row["run_id"], row["status"], row["actor"], row["contract_version"], row["correlation_id"]) == (run_id, "Complete", "alice", "1.0", run_id)


def test_the_same_extract_twice_changes_nothing():
    table = orders(("1", 10, 5), ("2", 10, 6))
    store(table)
    again = counts(store(table))
    assert (again["created"], again["updated"], again["unchanged"]) == (0, 0, 2) and stored() == {"1/10": 5, "2/10": 6}


def test_a_changed_record_is_updated_and_its_former_values_are_kept():
    store(orders(("1", 10, 5)))
    run_id = store(orders(("1", 10, 9)))
    with shoir_records.connect_records() as conn:
        found = conn.execute("SELECT before_json, after_json FROM exchange_changes WHERE run_id=?", (run_id,)).fetchall()
    assert [(json.loads(a)["ordered_qty"], json.loads(b)["ordered_qty"]) for a, b in found] == [(5, 9)]


def test_an_older_extract_that_arrives_late_does_not_win():
    store(changed(orders(("1", 10, 9)), "2026-04-02 08:00"), TIMED)
    late = counts(store(changed(orders(("1", 10, 5)), "2026-04-01 08:00"), TIMED))
    assert late["older than stored"] == 1 and stored() == {"1/10": 9}
    # 09:00+03:00 is 06:00 UTC, which is before 08:00 UTC although its text is larger.
    store(changed(orders(("1", 10, 4)), "2026-04-02T09:00:00+03:00"), TIMED)
    assert stored() == {"1/10": 9}
    assert "nobody can tell which is newer" in reasons(orders(("1", 10, 5)))[0]


def test_the_newest_of_two_rows_counts_and_a_tie_is_kept_aside():
    table = orders(("1", 10, 5), ("1", 10, 8), ("2", 10, 1), ("2", 10, 2), ("3", 10, 3), ("3", 10, 3))
    plan = exchange.preview("W", "purchase_order_line", "ERP", changed(table, "2026-04-02 08:00", "2026-04-01 08:00", *["2026-04-01 08:00"] * 4), TIMED)
    assert [row["values"]["ordered_qty"] for row in plan.created] == [5, 3]
    assert plan.counts["replaced by a newer row"] == 1 and plan.counts["same row twice"] == 1 and [row["row"] for row in plan.rejected] == [3, 4]
    assert exchange.balanced(plan.counts)
    assert len(reasons(orders(("1", 10, 5), ("1", 10, 8)))) == 2  # Without a time of change nobody knows.


def test_a_record_with_one_wrong_row_is_not_half_accepted():
    assert reasons(orders(("1", 10, 5), ("1", 10, "x"))) == ["Another row with the same key is wrong", "ordered_qty 'x' is not a number with '.' as its decimal sign"]


def test_records_missing_from_a_whole_extract_are_marked_never_deleted():
    whole = settings(whole=True)
    store(orders(("1", 10, 5), ("2", 10, 6), ("3", 10, 7)))
    assert counts(store(orders(("1", 10, 5))))["missing"] == 0  # A part says nothing about the rest.
    store(orders(("1", 10, 5), ("2", 10, 6)), whole)
    table = exchange.records("W", "purchase_order_line", "ERP").set_index("order_id")
    assert list(table["Missing in the last whole extract"]) == ["", "", "Yes"]
    back = counts(store(orders(("1", 10, 5), ("2", 10, 6), ("3", 10, 7)), whole))
    assert back["back again"] == 1 and set(exchange.records("W", "purchase_order_line", "ERP")["Missing in the last whole extract"]) == {""}


def test_an_extract_that_lost_most_records_needs_a_yes():
    store(orders(("1", 10, 5), ("2", 10, 6), ("3", 10, 7)))
    with pytest.raises(exchange.ExchangeError, match="2 of 3 stored records"):
        store(orders(("1", 10, 5)), settings(whole=True))
    assert len(exchange.runs("W")) == 1
    store(orders(("1", 10, 5)), settings(whole=True), accept_missing=True)
    assert len(stored()) == 3


def test_a_row_without_a_key_stops_the_marking_and_a_refused_row_still_counts_as_seen():
    store(orders(("1", 10, 5), ("2", 10, 6), ("3", 10, 7)))
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("1", 10, 5), ("2", 10, "x"), ("3", 10, 7)), settings(whole=True))
    assert plan.missing == []
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("1", 10, 5), ("2", 10, 6), (None, 10, 7)), settings(whole=True))
    assert plan.missing == [] and "missing records cannot be told" in plan.notes[0]


def test_an_error_halfway_stores_nothing_and_the_next_run_starts_clean(monkeypatch):
    store(orders(("1", 10, 5)))
    real = exchange._json

    def fails(value):
        if value == {"PO": "3", "Line": 10, "Item": "A1", "Vendor": "Synthetic Steel", "Qty": 7, "UoM": "PC"}:
            raise OSError("disk full at /secret/path")
        return real(value)

    table = orders(("1", 10, 99), ("2", 10, 6), ("3", 10, 7))
    monkeypatch.setattr(exchange, "_json", fails)
    with pytest.raises(OSError):
        store(table)
    monkeypatch.setattr(exchange, "_json", real)
    assert stored() == {"1/10": 5}
    failed = exchange.runs("W").iloc[0]
    assert failed["status"] == "Failed" and "OSError" in failed["message"] and "secret" not in failed["message"]
    assert exchange.state_of(exchange.sources("W").iloc[0], exchange.runs("W"), 0) == "Last run failed: Purchase order lines"
    store(table)
    assert stored() == {"1/10": 99, "2/10": 6, "3/10": 7}


def test_the_next_extract_starts_a_day_before_the_newest_change_of_that_kind_and_system():
    assert exchange.next_extract("W", "purchase_order_line", "ERP") == ("", "")
    register("MES")
    store(changed(orders(("1", 10, 5), ("2", 10, 5)), "2026-04-02 08:00", "2026-04-05 08:00"), TIMED)
    store(changed(orders(("3", 10, 5)), "2026-04-01 08:00"), TIMED)  # A late part does not move the start back.
    store(changed(orders(("3", 10, 5)), "2026-04-09 08:00"), TIMED, source="MES")
    store(orders(("4", 10, 5)))  # A run without times of change says nothing.
    assert exchange.next_extract("W", "purchase_order_line", "ERP") == ("Changed", "2026-04-04T08:00:00Z")
    assert exchange.next_extract("W", "item", "ERP") == ("", "")


def test_a_store_that_changed_since_the_look_is_noticed():
    table = orders(("1", 10, 5))
    plan = exchange.preview("W", "purchase_order_line", "ERP", table, settings())
    store(orders(("1", 10, 6)))
    with pytest.raises(exchange.ExchangeError, match="changed since you looked"):
        store(table, expected=plan)
    assert stored() == {"1/10": 6}


def test_two_systems_never_overwrite_each_other():
    register("MES")
    store(orders(("1", 10, 5), ("2", 10, 1)))
    store(orders(("1", 10, 8), ("2", 10, 1)), source="MES")
    assert stored() == {"1/10": 5, "2/10": 1} and stored("MES") == {"1/10": 8, "2/10": 1}
    assert exchange.two_systems("W", "purchase_order_line").to_dict("records") == [{"Key": "1 / 10", "Field": "ordered_qty", "Values": "ERP: 5.0; MES: 8.0"}]
    exchange.set_leading("W", "purchase_order_line", "ERP")
    exchange.set_leading("W", "purchase_order_line", "MES")
    assert dict(zip(exchange.sources("W")["source"], exchange.sources("W")["leads_json"])) == {"ERP": "[]", "MES": '["purchase_order_line"]'}


# --- quarantine ----------------------------------------------------------------

def test_a_kept_row_can_be_corrected_and_is_read_as_before():
    how = settings(decimal_mark=",")
    first = store(orders(("1", 10, "1.250,5"), ("2", 10, "about 7"), ("3", 10, "?")), how)
    assert stored() == {"1/10": 1250.5}
    rows = exchange.waiting("W")
    assert list(rows["row_no"]) == [2, 3] and json.loads(rows.iloc[0]["original_json"])["Qty"] == "about 7"
    corrected = pd.DataFrame([json.loads(text) for text in rows["original_json"]], index=rows["row_no"])
    corrected.loc[2, "Qty"] = "7,25"
    with pytest.raises(exchange.ExchangeError, match="what was corrected"):
        exchange.replay("W", first, corrected, "alice", " ")
    second = exchange.replay("W", first, corrected, "alice", "Asked the buyer")
    assert stored() == {"1/10": 1250.5, "2/10": 7.25}
    row = exchange.runs("W").set_index("run_id").loc[second]
    assert (row["parent_run_id"], row["correlation_id"]) == (first, first)
    left = exchange.waiting("W")
    assert list(left["run_id"]) == [second]
    with pytest.raises(exchange.ExchangeError, match="no longer waiting"):
        exchange.replay("W", first, corrected, "alice", "Again")
    exchange.dismiss("W", second, list(left["row_no"]), "alice", "Order was cancelled")
    assert exchange.waiting("W").empty
    with shoir_records.connect_records() as conn:
        assert conn.execute("SELECT state, closed_by, closed_note FROM exchange_rejects WHERE run_id=?", (second,)).fetchall() == [("Not used", "alice", "Order was cancelled")]


# --- values --------------------------------------------------------------------

@pytest.mark.parametrize("written, mark, expected", [
    ("1,250.5", ".", 1250.5), ("1.250,5", ",", 1250.5), ("1,250", ",", 1.25), ("1.250", ",", 1250), ("1.250", ".", 1.25), (" 12 ", ".", 12), (3, ",", 3),
])
def test_numbers_follow_the_chosen_decimal_sign(written, mark, expected):
    store(orders(("1", 10, written)), settings(decimal_mark=mark))
    assert stored() == {"1/10": expected}


@pytest.mark.parametrize("written, why", [
    ("1,25", "decimal sign"), ("1e3", "decimal sign"), ("nan", "decimal sign"), (float("inf"), "finite"), ("5-", "below 0"), (-5, "below 0"), (True, "not a number"), ("", "blank"), (None, "blank"), ("٥", "decimal sign"),
])
def test_what_is_no_clear_quantity_is_kept_aside(written, why):
    found = reasons(orders(("1", 10, written)))
    assert len(found) == 1 and why in found[0]


def test_a_stock_balance_may_be_negative_with_the_sign_behind():
    table = pd.DataFrame({"P": ["R1"], "S": ["A1"], "Q": ["1,250.50-"], "U": ["PC"]})
    exchange.run("W", "stock_balance", "ERP", table, exchange.Settings({"facility": "P", "sku": "S", "on_hand_qty": "Q", "unit_of_measure": "U"}), "alice")
    assert exchange.records("W", "stock_balance", "ERP")["on_hand_qty"].tolist() == [-1250.5]


@pytest.mark.parametrize("written, order, expected", [
    ("20260403", "", "2026-04-03"), (20260403, "", "2026-04-03"), ("2026-04-03", "dmy", "2026-04-03"), ("03.04.2026", "dmy", "2026-04-03"), ("03/04/2026", "mdy", "2026-03-04"),
    (pd.Timestamp("2026-04-03"), "", "2026-04-03"), ("00000000", "", None),
])
def test_dates_follow_the_chosen_order(written, order, expected):
    how = settings(columns={**PO, "order_date": "Date"}, date_order=order)
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("1", 10, 5), Date=written), how)
    assert plan.created[0]["values"].get("order_date") == expected


@pytest.mark.parametrize("written, order", [("03/04/2026", ""), ("31.02.2026", "dmy"), ("13/25/2026", "mdy"), ("20261340", ""), ("soon", "dmy"), (pd.Timestamp("2026-04-03 14:00"), "")])
def test_a_date_that_can_mean_two_days_is_not_guessed(written, order):
    assert "order_date" in reasons(orders(("1", 10, 5), Date=written), settings(columns={**PO, "order_date": "Date"}, date_order=order))[0]


def test_units_are_converted_and_never_guessed():
    table = pd.DataFrame({"No": ["1"], "Machine": ["M1"], "Stop": [1.5]})
    with pytest.raises(exchange.ExchangeError, match="unit of downtime"):
        reasons(table, exchange.Settings(STOP), "downtime_event")
    exchange.run("W", "downtime_event", "ERP", table, exchange.Settings(STOP, {"downtime": "h"}), "alice")
    assert exchange.records("W", "downtime_event", "ERP")["downtime (min)"].tolist() == [90]
    assert exchange.suggest("downtime_event", ["No", "Machine", "Downtime (h)"])[1] == {"downtime": "h"}
    assert exchange.suggest("downtime_event", ["No", "Machine", "Downtime"])[1] == {}


def test_times_become_utc_and_an_hour_that_comes_twice_is_kept_aside():
    how = exchange.Settings({**STOP, "started_at": "From"}, {"downtime": "min"}, time_zone="Asia/Riyadh")
    table = pd.DataFrame({"No": ["1"], "Machine": ["M1"], "Stop": [5], "From": ["2026-04-03 01:30"]})
    plan = exchange.preview("W", "downtime_event", "ERP", table, how)
    assert plan.created[0]["values"]["started_at"] == "2026-04-02T22:30:00Z"  # Riyadh is three hours ahead.
    berlin = exchange.Settings({**STOP, "started_at": "From"}, {"downtime": "min"}, time_zone="Europe/Berlin")
    assert "not a clear time" in reasons(table.assign(From="2026-10-25 02:30"), berlin, "downtime_event")[0]


def test_codes_need_a_translation():
    table = pd.DataFrame({"No": ["1", "2"], "Machine": "M1", "Stop": 5, "P": ["Ja", "no"]})
    columns = {**STOP, "planned": "P"}
    assert "planned 'Ja' is not translated" in reasons(table, exchange.Settings(columns, {"downtime": "min"}), "downtime_event")[0]
    plan = exchange.preview("W", "downtime_event", "ERP", table, exchange.Settings(columns, {"downtime": "min"}, {"planned": {"ja": "yes"}}))
    assert [row["values"]["planned"] for row in plan.created] == ["yes", "no"]


def test_identifiers_stay_as_they_are():
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("0045", 10.0, 5), ("45", 10.0, 6)), settings())
    assert [json.loads(row["key"]) for row in plan.created] == [["0045", "10"], ["45", "10"]]
    assert "more digits" in reasons(orders((4.5e17, 10, 5)))[0]


def test_what_contradicts_itself_is_kept_aside():
    how = settings(columns={**PO, "received_qty": "Got", "accepted_qty": "Good"})
    assert reasons(orders(("1", 10, 5), Got=4, Good=5), how) == ["More was accepted than received"]
    priced = settings(columns={**PO, "unit_price": "Price", "currency": "Cur"})
    assert reasons(orders(("1", 10, 5), Price=4, Cur=None), priced) == ["A price needs its currency"]
    assert reasons(orders(("1", 10, 5), Price=4, Cur="sar"), priced) == []


def test_control_sums_show_what_was_not_accepted():
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("1", 10, 0.1), ("2", 10, 0.2), ("3", None, 7)), settings())
    assert plan.totals == [{"Field": "ordered_qty", "Unit": "", "Sum of the table": 7.3, "Sum of the accepted records": 0.3, "Difference": 7.0}]


@pytest.mark.parametrize("change, why", [
    (lambda t: t.iloc[:0], "no rows"), (lambda t: pd.concat([t] * 20_001), "at most 20,000"), (lambda t: t.drop(columns="Qty"), "no column Qty"), (lambda t: pd.concat([t, t[["Qty"]]], axis=1), "same name"),
])
def test_a_table_that_does_not_fit_is_refused(change, why):
    with pytest.raises(exchange.ExchangeError, match=why):
        exchange.preview("W", "purchase_order_line", "ERP", change(orders(("1", 10, 5))), settings())


def test_one_column_cannot_fill_two_fields_and_needed_fields_are_asked_for():
    with pytest.raises(exchange.ExchangeError, match="cannot fill two"):
        reasons(orders(("1", 10, 5)), settings(columns={**PO, "supplier": "Item"}))
    with pytest.raises(exchange.ExchangeError, match="Choose a column for: supplier"):
        reasons(orders(("1", 10, 5)), settings(columns={k: v for k, v in PO.items() if k != "supplier"}))


# --- systems, accounts, documents -------------------------------------------------

def test_a_paused_system_takes_nothing_and_loses_nothing():
    store(orders(("1", 10, 5)))
    exchange.set_paused("W", "ERP", True)
    with pytest.raises(exchange.ExchangeError, match="paused"):
        store(orders(("1", 10, 6)))
    assert stored() == {"1/10": 5} and len(exchange.runs("W")) == 1
    exchange.set_paused("W", "ERP", False)
    store(orders(("1", 10, 6)))
    assert stored() == {"1/10": 6}


def test_the_state_says_when_an_extract_is_late():
    register("MES", hours=24)
    row = exchange.sources("W").set_index("source").loc["MES"]
    assert exchange.state_of(row, exchange.runs("W"), 0) == "No run yet"
    store(orders(("1", 10, 5)), source="MES")
    done = exchange.runs("W")
    done["ended_at"] = "2026-04-01T08:00:00Z"
    assert exchange.state_of(row, done, 0, datetime(2026, 4, 2, 7, tzinfo=timezone.utc)) == "Up to date"
    assert exchange.state_of(row, done, 0, datetime(2026, 4, 2, 9, tzinfo=timezone.utc)) == "Late: Purchase order lines"


def test_the_state_looks_at_each_kind_of_record_and_at_all_waiting_rows():
    register("MES", hours=24)
    row = exchange.sources("W").set_index("source").loc["MES"]
    first = store(orders(("1", 10, 5), ("2", 10, "x")), source="MES")
    store(pd.DataFrame([{"No": 1, "Machine": "M1", "Stop": 5}]), settings(columns=STOP, units={"downtime": "min"}), source="MES", contract="downtime_event")
    every, now = exchange.runs("W"), datetime(2026, 4, 9, 8, tzinfo=timezone.utc)
    every["ended_at"] = ["2026-04-09T07:00:00Z", "2026-04-01T08:00:00Z"]  # The stops are new, the orders old.
    assert exchange.state_of(row, every, 0, now) == "Late: Purchase order lines"
    every["ended_at"] = "2026-04-09T07:00:00Z"
    assert exchange.state_of(row, every, 1, now) == "Rows are waiting" and exchange.state_of(row, every, 0, now) == "Up to date"
    exchange.replay("W", first, orders(("2", 10, 1)).set_axis([2]), "alice", "Typo")  # Corrected rows do not make an old extract new.
    every = exchange.runs("W")
    every["ended_at"] = ["2026-04-09T07:00:00Z", "2026-04-09T07:00:00Z", "2026-04-01T08:00:00Z"]
    assert exchange.state_of(row, every, 0, now) == "Late: Purchase order lines"


def test_another_account_or_workspace_sees_and_changes_nothing():
    run_id = store(orders(("1", 10, 5), ("2", 10, "x")))
    with pytest.raises(exchange.ExchangeError, match="Register"):
        exchange.preview("Other", "purchase_order_line", "ERP", orders(("1", 10, 5)), settings())
    exchange.dismiss("Other", run_id, [2], "alice", "No")
    with shoir_records.acting_for("bob"):
        exchange.ensure_exchange_schema()
        assert exchange.sources("W").empty and exchange.runs("W").empty and exchange.waiting("W").empty and stored() == {}
        with pytest.raises(exchange.ExchangeError):
            exchange.replay("W", run_id, orders(("2", 10, 1)).set_axis([2]), "bob", "Mine")
        exchange.dismiss("W", run_id, [2], "bob", "Mine")
    assert len(exchange.waiting("W")) == 1 and stored() == {"1/10": 5}


def test_everything_travels_with_the_saved_workspace(tmp_path, monkeypatch):
    shoir_records.create_record_tables()
    store(orders(("1", 10, 5), ("2", 10, "x")))
    tables, left_out = shoir_records.export_records("alice")
    assert not left_out
    (tmp_path / "other device").mkdir()
    monkeypatch.chdir(tmp_path / "other device")
    shoir_records.create_record_tables()
    shoir_records.import_records("alice", tables)
    assert stored() == {"1/10": 5} and len(exchange.waiting("W")) == 1 and len(exchange.sources("W")) == 1


def test_the_diagnostics_hold_no_record_values_and_no_names():
    store(orders(("PO-4711", 10, "secret; is blank 9"), ("PO-4712", 10, 5)))
    found = exchange.diagnostics("W", "ERP")
    for item in found["runs"]:  # Random letters and digits, so they can hold any short text.
        assert item.pop("run_id").startswith("RUN-") and item.pop("correlation_id").startswith("RUN-")
    text = json.dumps(found)
    assert found["runs"][0]["counts"]["rejected"] == 1 and "is not a number with" in text
    for private in ("4711", "4712", "secret", "Synthetic Steel", "alice", "Sam", "A1"):
        assert private not in text


@pytest.mark.parametrize("here, there, kept", [("2026-04-06 08:00", "2026-04-05 08:00", 7), ("2026-04-05 08:00", "2026-04-06 08:00", 5), ("2026-04-06 08:00:00.5", "2026-04-06 08:00", 7)])
def test_the_newer_record_stays_when_two_devices_meet(tmp_path, monkeypatch, here, there, kept):
    shoir_records.create_record_tables()
    store(changed(orders(("1", 10, 5)), there), TIMED)
    tables, _ = shoir_records.export_records("alice")
    (tmp_path / "other device").mkdir()
    monkeypatch.chdir(tmp_path / "other device")
    shoir_records.create_record_tables()
    register("ERP")
    store(changed(orders(("1", 10, 7), ("2", 10, 1)), here, here), TIMED)
    shoir_records.import_records("alice", tables)
    assert stored() == {"1/10": kept, "2/10": 1}


# --- found by the review of 26 December --------------------------------------------

def test_a_code_means_what_the_person_chose_and_not_what_it_looks_like():
    stops = pd.DataFrame({"No": [1, 2], "Machine": "M1", "Stop": 5, "Planned": [True, False]})
    how = {"columns": {**STOP, "planned": "Planned"}, "units": {"downtime": "min"}}

    def planned(table, codes):
        plan = exchange.preview("W", "downtime_event", "ERP", table, settings(**how, codes={"planned": codes}))
        return [row["values"].get("planned") for row in plan.created], len(plan.rejected)

    assert planned(stops, {"True": "no", "False": "yes"}) == (["no", "yes"], 0)
    assert planned(stops, {}) == ([], 2)
    assert planned(stops.assign(Planned=[1.0, 0.0]), {"1.0": "yes", "0.0": "no"}) == (["yes", "no"], 0)
    assert planned(stops.assign(Planned=["not  planned", "Planned stop"]), {"not  planned": "no", "planned stop": "yes"}) == (["no", "yes"], 0)


def test_a_late_older_whole_extract_marks_nothing_as_missing():
    late = "2026-04-05 08:00"
    store(changed(orders(("1", 10, 5), ("2", 10, 5), ("3", 10, 5)), late, late, late), TIMED)
    plan = exchange.preview("W", "purchase_order_line", "ERP", changed(orders(("1", 10, 4), ("2", 10, 4)), "2026-04-01 08:00", "2026-04-01 08:00"), whole_timed())
    assert plan.missing == [] and plan.counts["older than stored"] == 2 and any("made before an earlier one" in note for note in plan.notes)


def test_a_record_that_changed_after_the_newest_row_is_not_called_missing():
    store(changed(orders(("1", 10, 5), ("2", 10, 5), ("3", 10, 5)), "2026-04-01 08:00", "2026-04-02 08:00", "2026-04-05 08:00"), TIMED)
    plan = exchange.preview("W", "purchase_order_line", "ERP", changed(orders(("2", 10, 5)), "2026-04-02 08:00"), whole_timed())
    assert [json.loads(key)[0] for key in plan.missing] == ["1"] and any("1 stored records are not in this extract, but" in note for note in plan.notes)


def test_a_missing_record_that_returns_older_is_kept_aside():
    store(changed(orders(("1", 10, 5), ("2", 10, 5)), "2026-04-03 08:00", "2026-04-02 08:00"), TIMED)
    store(changed(orders(("2", 10, 5)), "2026-04-04 08:00"), whole_timed(), accept_missing=True)
    assert "marked as missing" in reasons(changed(orders(("1", 10, 5)), "2026-04-01 08:00"), TIMED)[0]
    store(changed(orders(("1", 10, 5)), "2026-04-03 08:00"), TIMED)
    assert not exchange.records("W", "purchase_order_line", "ERP")["Missing in the last whole extract"].any()


def test_a_corrected_row_never_replaces_what_a_later_run_stored():
    first = store(orders(("1", 10, "x"), ("2", 10, "x")))
    store(orders(("1", 10, 99)))
    again = exchange.replay("W", first, orders(("1", 10, 5), ("2", 10, 6)).set_axis([1, 2]), "alice", "Typo")
    assert stored() == {"1/10": 99, "2/10": 6} and "A later run already stored" in exchange.waiting("W").iloc[0]["reason"]
    exchange.replay("W", again, orders(("1", 10, 5)).set_axis([1]), "alice", "Once more")  # The data is still as old as the first run.
    assert stored()["1/10"] == 99
    # The same values are no conflict, and a second correction of a row that only this chain touched is taken.
    exchange.replay("W", exchange.waiting("W").iloc[0]["run_id"], orders(("1", 10, 99)).set_axis([1]), "alice", "Agreed")
    assert exchange.waiting("W").empty


def test_rows_of_one_run_can_be_corrected_one_after_the_other():
    first = store(orders(("1", 10, "x"), ("1", 10, "y")))
    exchange.replay("W", first, orders(("1", 10, 5)).set_axis([1]), "alice", "Typo")
    exchange.replay("W", first, orders(("1", 10, 6)).set_axis([2]), "alice", "The later count is right")
    assert stored() == {"1/10": 6} and exchange.waiting("W").empty


def test_corrections_in_the_order_of_the_list_leave_the_newer_value():
    older, newer = store(orders(("1", 10, "x"))), store(orders(("1", 10, "y")))
    exchange.replay("W", older, orders(("1", 10, 5)).set_axis([1]), "alice", "Typo")
    exchange.replay("W", newer, orders(("1", 10, 7)).set_axis([1]), "alice", "Typo")
    assert stored() == {"1/10": 7} and exchange.waiting("W").empty


def test_an_old_correction_with_the_same_value_does_not_make_the_record_old():
    older = store(orders(("1", 10, "x"), ("1", 10, "y")))
    store(orders(("1", 10, 99)))
    exchange.replay("W", older, orders(("1", 10, 99)).set_axis([1]), "alice", "Same as today")
    exchange.replay("W", older, orders(("1", 10, 5)).set_axis([2]), "alice", "Typo")
    assert stored() == {"1/10": 99} and "later run" in exchange.waiting("W")["reason"].iloc[0]


def test_an_old_correction_does_not_bring_back_what_a_later_whole_extract_no_longer_has():
    store(orders(("1", 10, 5), ("2", 10, 5), ("3", 10, 5)))
    old = store(orders(("1", 10, "x"), ("4", 10, "x"), ("2", 10, "x")))
    store(orders(("2", 10, 6), ("3", 10, 5)), settings(whole=True))
    exchange.replay("W", old, orders(("1", 10, 5), ("4", 10, 5)).set_axis([1, 2]), "alice", "Typo")
    assert exchange.waiting("W")["reason"].str.contains("later whole extract").sum() == 2
    assert [values["order_id"] for values, missing, _run in exchange.stored_values("W", "purchase_order_line", "ERP") if not missing] == ["2", "3"]
    # The correction of a row of the newest extract is as new as that extract.
    newest = store(orders(("2", 10, 6), ("3", 10, 5), ("5", 10, "x")), settings(whole=True))
    exchange.replay("W", newest, orders(("5", 10, 7)).set_axis([3]), "alice", "Typo")
    assert stored()["5/10"] == 7


def test_a_record_that_was_missing_before_and_is_still_missing_later_stays_missing():
    store(orders(("1", 10, 5), ("2", 10, 5), ("3", 10, 5)))
    store(orders(("2", 10, 5), ("3", 10, 5)), settings(whole=True))  # Order 1 is missing from here on.
    old = store(orders(("1", 10, "x")))
    store(orders(("2", 10, 6), ("3", 10, 5)), settings(whole=True))
    exchange.replay("W", old, orders(("1", 10, 5)).set_axis([1]), "alice", "Typo")
    assert [values["order_id"] for values, missing, _run in exchange.stored_values("W", "purchase_order_line", "ERP") if not missing] == ["2", "3"]


def test_a_later_whole_extract_counts_even_if_all_its_rows_were_refused():
    old = store(orders(("4", 10, "x")))
    store(orders(("2", 10, "x")), settings(whole=True))
    exchange.replay("W", old, orders(("4", 10, 5)).set_axis([1]), "alice", "Typo")
    assert stored() == {}


def test_a_whole_extract_from_before_says_nothing_about_a_correction():
    store(orders(("1", 10, 5)), settings(whole=True))
    old = store(orders(("4", 10, "x")))
    store(orders(("2", 10, 6)))
    exchange.replay("W", old, orders(("4", 10, 5)).set_axis([1]), "alice", "Typo")
    assert stored() == {"1/10": 5, "2/10": 6, "4/10": 5}


def test_codes_that_only_look_like_numbers_stay_apart():
    assert exchange._code_text("R1.0") == "r1.0" and exchange._code_text("1.0") == exchange._code_text(1) == "1"


def test_a_whole_extract_without_times_marks_no_timed_record_as_missing():
    store(changed(orders(("1", 10, 5), ("2", 10, 5), ("3", 10, 5)), *["2026-04-02 08:00"] * 3), TIMED)
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("1", 10, 5), ("2", 10, 5)), settings(whole=True))
    assert plan.missing == [] and any("the extract has none" in note for note in plan.notes)


def test_a_time_of_change_in_the_future_is_refused():
    now = pd.Timestamp.now(tz="UTC")
    table = changed(orders(("1", 10, 5), ("2", 10, 6)), "9999-12-31 00:00", (now + pd.Timedelta(hours=2)).strftime("%Y-%m-%d %H:%M"))
    assert len(reasons(table, TIMED)) == 1 and "in the future" in reasons(table, TIMED)[0]


def test_a_key_of_marks_that_nobody_sees_is_blank():
    assert reasons(orders(("\ufeff", 10, 5))) == ["order_id is blank"]


def test_numbers_beyond_every_column_are_refused():
    assert "more digits" in reasons(orders(("1", 10, 10**400)).astype({"Qty": object}))[0]


def test_a_code_keeps_its_meaning_beside_a_blank_cell():
    how = settings(columns={**STOP, "planned": "Plan"}, units={"downtime": "min"}, codes={"planned": {"1": "yes"}})
    table = pd.DataFrame({"No": [1, 2], "Machine": "M1", "Stop": 5, "Plan": [1, None]})
    assert table["Plan"].tolist()[0] == 1.0 and reasons(table, how, "downtime_event") == []


def test_a_run_whose_rows_were_corrected_is_no_longer_a_failed_one():
    row = exchange.sources("W").iloc[0]
    bad = store(orders(("1", 10, "x")))
    assert exchange.state_of(row, exchange.runs("W"), 1) == "Last run failed: Purchase order lines"
    exchange.replay("W", bad, orders(("1", 10, "y")).set_axis([1]), "alice", "Still wrong")
    assert exchange.state_of(row, exchange.runs("W"), 1) == "Last run failed: Purchase order lines"
    again = exchange.waiting("W").iloc[0]
    exchange.replay("W", again["run_id"], orders(("1", 10, 5)).set_axis([again["row_no"]]), "alice", "Typo")
    assert exchange.state_of(row, exchange.runs("W"), 0) == "No interval set"


def test_what_the_user_must_know_before_storing_is_said():
    def notes(table, how):
        return " ".join(exchange.preview("W", "purchase_order_line", "ERP", table, how).notes)

    with_date = settings(columns={**PO, "order_date": "Date"})
    store(orders(("1", 10, 5), Date="2026-04-03"), with_date)
    assert "Stored records hold order_date" in notes(orders(("1", 10, 5)), settings())
    assert notes(orders(("1", 10, 6), Date="2026-04-03"), with_date) == ""
    store(changed(orders(("7", 10, 5)), "2026-04-03 08:00"), TIMED)
    assert "1 rows have the same time of change" in notes(changed(orders(("7", 10, 6)), "2026-04-03 08:00"), TIMED)
    assert "same time" not in notes(changed(orders(("7", 10, 6)), "2026-04-03 09:00"), TIMED)


def test_a_batch_that_is_chosen_later_warns_about_double_stock():
    table = pd.DataFrame({"Site": ["N"], "Item": ["A"], "Stock": [10], "UoM": ["PC"], "Lot": ["L1"]})
    columns = {"facility": "Site", "sku": "Item", "on_hand_qty": "Stock", "unit_of_measure": "UoM"}
    store(table, settings(columns=columns), contract="stock_balance")
    plan = exchange.preview("W", "stock_balance", "ERP", table, settings(columns={**columns, "batch": "Lot"}))
    assert len(plan.created) == 1 and any("batch is part of the key" in note for note in plan.notes)


@pytest.mark.parametrize("field, value, why", [("Qty", 1e308, "has more digits"), ("Item", "A\ud800", "cannot be stored"), ("Item", datetime(2026, 4, 3), "is a date, not a text"), ("Item", "2026-04-03T00:00:00", "is a date, not a text")])
def test_one_impossible_value_does_not_stop_the_other_rows(field, value, why):
    table = pd.concat([orders(("1", 10, 5), ("2", 10, 5)).astype(object).assign(**{field: pd.Series([value, value], dtype=object)}), orders(("3", 10, 5))], ignore_index=True)
    run_id = store(table)
    assert stored() == {"3/10": 5} and exchange.waiting("W")["reason"].str.contains(why).tolist() == [True, True] and run_id


def test_the_same_text_in_two_unicode_forms_is_one_record():
    store(orders(("Caf\u00e9", 10, 5)))
    store(orders(("Cafe\u0301\u200b", 10, 6)))
    assert stored() == {"Caf\u00e9/10": 6}


def test_times_are_compared_as_times():
    stops = pd.DataFrame({"No": [1, 2], "Machine": "M1", "Stop": 5, "A": ["2026-04-03 08:00:00", "2026-04-03 08:00:01"], "B": ["2026-04-03 08:00:00.5", "2026-04-03 08:00:00.5"]})
    how = settings(columns={**STOP, "started_at": "A", "ended_at": "B"}, units={"downtime": "min"})
    plan = exchange.preview("W", "downtime_event", "ERP", stops, how)
    assert len(plan.created) == 1 and [row["row"] for row in plan.rejected] == [2]


def test_two_workspaces_of_one_account_hold_the_same_key_apart():
    register("ERP", workspace="Second")
    store(orders(("1", 10, 5)))
    plan = exchange.preview("Second", "purchase_order_line", "ERP", orders(("1", 10, 9)), settings())
    assert plan.counts["created"] == 1 and plan.known == 0


def test_every_accepted_record_fits_its_published_schema():
    how = settings(columns={**PO, "order_date": "Date", "unit_price": "Price", "currency": "Cur", "changed_at": "Changed"})
    plan = exchange.preview("W", "purchase_order_line", "ERP", orders(("1", 10, 5), Date="2026-04-03", Price="4.5", Cur="SAR", Changed="2026-04-03 08:00"), how)
    schema = exchange.json_schema("purchase_order_line")
    jsonschema.validate(plan.created[0]["values"], schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**plan.created[0]["values"], "ordered_qty": -1}, schema)
    for name in exchange.CONTRACTS:
        jsonschema.Draft202012Validator.check_schema(exchange.json_schema(name))
        items = {item.name for item in exchange.CONTRACTS[name].items}
        assert set(exchange.CONTRACTS[name].keys) <= items and {part for rule in exchange.CONTRACTS[name].order for part in rule[:2]} <= items


# --- screen --------------------------------------------------------------------

def screen():
    from shoir_record_exchange_view import render_record_exchange

    render_record_exchange("W", "alice")


def press(at, label):
    next(button for button in at.button if button.label == label).click().run()
    assert not at.exception


def test_the_whole_way_on_the_screen():
    at = AppTest.from_function(screen, default_timeout=60)
    at.session_state["current_user"], at.session_state["authenticated"] = "alice", True
    table = orders(("1", 10, 5), ("2", 10, "x")).rename(columns={"PO": "Order ID", "Item": "SKU", "Vendor": "Supplier", "Qty": "Ordered qty", "UoM": "Unit of measure"})
    state: dict = {}
    activate_dataset(state, table, source="orders.csv")
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception
    press(at, "Look at the result first")
    assert any("1 rows break the contract" in item.value for item in at.warning) and exchange.runs("W").empty
    press(at, "Store this result")
    assert "is recorded in your workspace" in at.success[0].value and stored() == {"1/10": 5}
    assert "Store this result" not in [button.label for button in at.button]
    next(field for field in at.text_input if field.label.startswith("What was corrected")).input("Order cancelled").run()
    press(at, "Do not use these rows")
    assert exchange.waiting("W").empty
    press(at, "Use these records as the active dataset")
    assert at.session_state[SHARED_TABLE_KEYS[0]]["order_id"].tolist() == ["1"]


def test_the_decimal_sign_and_the_time_zone_are_asked_for_when_the_table_leaves_them_open():
    at = AppTest.from_function(screen, default_timeout=60)
    at.session_state["current_user"], at.session_state["authenticated"] = "alice", True
    table = changed(orders(("1", 10, "1,234")), "2026-04-03 08:00").rename(columns={"PO": "Order ID", "Item": "SKU", "Vendor": "Supplier", "Qty": "Ordered qty", "UoM": "Unit of measure", "Changed": "Changed at"})
    state: dict = {}
    activate_dataset(state, table, source="orders.csv")
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert "Look at the result first" not in [button.label for button in at.button]
    assert any("decimal sign and the time zone" in item.value for item in at.info)

    def asked(label):
        return next(box for box in at.selectbox if box.label.startswith(label))

    asked("Decimal sign").select(",").run()
    asked("Time zone").select("Asia/Riyadh").run()
    press(at, "Look at the result first")
    press(at, "Store this result")
    assert stored() == {"1/10": 1.234}
    # The next table has its own signs and times, so both are asked for again.
    activate_dataset(state, table.assign(**{"Ordered qty": "2,500"}), source="later.csv")
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert asked("Decimal sign").value is None and asked("Time zone").value is None
    assert "Look at the result first" not in [button.label for button in at.button]


def test_a_point_typed_over_a_number_is_a_decimal_point():
    from shoir_record_exchange_view import _as_before

    table = pd.DataFrame({"Qty": [1.234, None], "Text": ["1.234", "5"]}, index=[1, 2], dtype=object)
    result = _as_before(table, pd.DataFrame({"Qty": ["1.235", "2.500"], "Text": ["1.235", "5"]}, index=[1, 2], dtype=object))
    assert result["Qty"].tolist() == [1.235, 2.5] and result["Text"].tolist() == ["1.235", "5"]


def test_a_number_beside_a_text_is_still_a_number():
    from shoir_record_exchange_view import _as_before

    table = pd.DataFrame({"Qty": [1.234, "1,5x"]}, index=[1, 2], dtype=object)
    assert _as_before(table, pd.DataFrame({"Qty": ["1.235", "1,5"]}, index=[1, 2], dtype=object))["Qty"].tolist() == [1.235, "1,5"]


def test_an_edited_cell_changes_and_the_others_keep_their_numbers():
    from shoir_record_exchange_view import _as_before

    table = pd.DataFrame({"Qty": [5, None], "Note": ["a", None]}, index=[2, 3], dtype=object)
    edited = pd.DataFrame({"Qty": ["5", "7"], "Note": ["a", None]}, index=[2, 3], dtype=object)
    result = _as_before(table, edited)
    assert result.at[2, "Qty"] == 5 and isinstance(result.at[2, "Qty"], int) and result.at[3, "Qty"] == "7" and result.at[3, "Note"] is None
