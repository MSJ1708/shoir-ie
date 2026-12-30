import numpy as np
import pandas as pd

import shoir_enterprise_layer as ent
from shoir_live_visuals import build_visualization_suite, figure_fingerprint


def _local_enterprise_db(monkeypatch, tmp_path):
    monkeypatch.setattr(ent, "DEFAULT_DB", str(tmp_path / "enterprise.db"))
    monkeypatch.setattr(ent, "_remote", lambda: False)


def test_digital_twin_round_trip_and_workspace_isolation(monkeypatch, tmp_path):
    _local_enterprise_db(monkeypatch, tmp_path)
    state = pd.DataFrame({
        "Asset": ["M-01", "M-02"],
        "Temperature": [62.0, 71.0],
        "Vibration": [1.8, 2.4],
        "Status": ["Running", "Warning"],
    })
    snapshot_id = ent.save_twin_snapshot("alice", state, source="test", workspace="plant-a")
    assert snapshot_id.startswith("TWS-")

    loaded = ent.load_twin_state("alice", workspace="plant-a")
    assert set(loaded["Asset"]) == {"M-01", "M-02"}
    assert ent.load_twin_state("bob", workspace="plant-a").empty

    ent.record_artifact("alice", "decision", "Test Decision", {"value": 1}, workspace="plant-a")
    ent.record_artifact("bob", "decision", "Other Decision", {"value": 2}, workspace="plant-a")
    assert len(ent.list_artifacts("alice", workspace="plant-a")) == 2
    assert len(ent.list_artifacts("bob", workspace="plant-a")) == 1


def test_control_tower_health_and_telemetry_anomaly():
    health = ent.build_control_tower_health({
        "Production": {"records": 10, "status": "Ready"},
        "Quality": {"records": 10, "status": "Warning", "alerts": 1},
    })
    assert "Health Score" in health.columns
    assert health.loc[health["Area"].eq("Quality"), "Health Score"].iloc[0] == 35

    values = [10.0] * 20 + [1000.0]
    telemetry = pd.DataFrame({
        "Timestamp": pd.date_range("2026-01-01", periods=len(values), freq="h"),
        "Asset": ["M-01"] * len(values),
        "Value": values,
    })
    analyzed = ent.analyze_telemetry(telemetry, timestamp_col="Timestamp", value_col="Value", group_col="Asset", window=10, z_threshold=3.0)
    assert "Anomaly" in analyzed.columns
    assert bool(analyzed["Anomaly"].iloc[-1])


def test_job_queue_can_be_cancelled_before_execution(monkeypatch, tmp_path):
    _local_enterprise_db(monkeypatch, tmp_path)
    job_id = ent.create_job_record("alice", "Experiment Lab", "test", {"n": 1})
    assert ent.request_job_action("alice", job_id, "cancel")
    jobs = ent.list_jobs("alice")
    row = jobs.loc[jobs["job_id"].eq(job_id)].iloc[0]
    assert row["status"] == "Cancelled"


def test_data_intelligence_and_visualization_suite():
    df = pd.DataFrame({
        "Area": ["Production", "Quality", "Maintenance"],
        "Health Score": [95, 62, 84],
        "Value": [100, 80, 90],
        "Timestamp": pd.date_range("2026-01-01", periods=3, freq="D"),
    })
    report = ent.profile_data_intelligence(df)
    assert 0 <= report["data_quality_score"] <= 100
    chart_df = ent.data_intelligence_frame(report)
    assert {"Metric", "Value"} == set(chart_df.columns)

    suite = build_visualization_suite(df, context="Control Tower", max_figures=4)
    assert suite
    assert any("Health map" in title for title, _ in suite)
    assert all(figure_fingerprint(fig) for _, fig in suite)
    assert len({figure_fingerprint(fig) for _, fig in suite}) == len(suite)


def test_connector_profiles_reject_malformed_endpoints():
    good = ent.validate_connector_profile("MQTT", "MQTT", "mqtts://broker.example")
    assert good["valid"]
    bad = ent.validate_connector_profile("OPC-UA", "OPC-UA", "https://wrong.example")
    assert not bad["valid"]
    assert bad["errors"]


def test_monitoring_rule_evaluation_is_explicit():
    df = pd.DataFrame({"Value": [2.0, 5.0, 8.0]})
    result = ent.evaluate_monitoring_rule(df, "Value", ">=", 5)
    assert result["Alert"].tolist() == [False, True, True]
    assert result["Rule Status"].tolist() == ["Normal", "Attention", "Attention"]


# --------------------------------------------------------------------------- twin state from stored readings

def readings(*rows):
    return pd.DataFrame(rows, columns=["id", "asset_id", "ts", "metric", "value"])


def test_twin_state_is_the_newest_reading_of_each_metric_for_each_asset_and_counts_what_it_left_out():
    # CNC-01 Temperature: 65 at 08:00, then 70 at 09:00, so 70. CNC-01 Vibration: only 2.4, at 08:30. Packing-01 Temperature: 72.
    # Packing-01 never had a vibration reading, so that cell is empty. It is not 0.
    state, left_out = ent.twin_state_from_readings(readings(
        (1, "CNC-01", "2026-01-05T08:00:00", "Temperature", 65.0),
        (2, "CNC-01", "2026-01-05T09:00:00", "Temperature", 70.0),
        (3, "CNC-01", "2026-01-05T08:30:00", "Vibration", 2.4),
        (4, "Packing-01", "2026-01-05T07:00:00", "Temperature", 72.0),
        (5, "CNC-01", "not a time", "Temperature", 99.0),                       # the highest id so far, but it has no time: it must not win
        (6, "CNC-01", "05/01/2026", "Vibration", 50.0),                         # 5 January or 1 May: the day and month are not guessed
        (7, "", "2026-01-05T10:00:00", "Temperature", 1.0),                     # no asset
        (8, "Press-02", "2026-01-05T10:00:00", "Pressure", float("inf")),       # not a number
    ))
    assert list(state.columns) == ["Asset", "Temperature", "Temperature · time", "Vibration", "Vibration · time"]
    assert state["Asset"].tolist() == ["CNC-01", "Packing-01"]
    assert state["Temperature"].tolist() == [70.0, 72.0]
    assert state["Temperature · time"].tolist() == ["2026-01-05 09:00:00 UTC", "2026-01-05 07:00:00 UTC"]
    assert state.loc[0, "Vibration"] == 2.4 and state.loc[0, "Vibration · time"] == "2026-01-05 08:30:00 UTC"
    assert pd.isna(state.loc[1, "Vibration"]) and pd.isna(state.loc[1, "Vibration · time"])
    assert left_out == {"no asset or metric": 1, "a time that is not written year-month-day": 2, "a value that is not a finite number": 1}


def test_twin_state_compares_times_with_their_offset_and_does_not_read_a_year_as_a_time():
    # 08:00 at +02:00 is 06:00 UTC. A time with no offset is read as UTC, so 07:00 is the later reading, although as text
    # "2026-01-05T07:00:00" sorts below "2026-01-05T08:00:00+02:00".
    state, left_out = ent.twin_state_from_readings(readings(
        (1, "A", "2026-01-05T08:00:00+02:00", "T", 1.0),
        (2, "A", "2026-01-05T07:00:00", "T", 2.0),
        (3, "A", "2026", "T", 3.0),            # a year is not a time of day
        (4, "A", "20260105", "T", 4.0),        # nor is a number
    ))
    assert state["T"].tolist() == [2.0] and state["T · time"].tolist() == ["2026-01-05 07:00:00 UTC"]
    assert left_out["a time that is not written year-month-day"] == 2


def test_twin_state_does_not_depend_on_row_order_and_a_tie_goes_to_the_reading_stored_last():
    table = readings(
        (3, "A", "2026-01-05T08:00:00", "T", 3.0),
        (9, "A", "2026-01-05T08:00:00", "T", 9.0),    # the same time, stored later: this one
        (4, "B", "2026-01-05T06:00:00", "T", 4.0),
        (5, "B", "2026-01-05T06:30:00", "T", 5.0),    # the later time
    )
    for seed in range(12):
        state, _ = ent.twin_state_from_readings(table.sample(frac=1, random_state=seed))
        assert state["Asset"].tolist() == ["A", "B"] and state["T"].tolist() == [9.0, 5.0], seed


def test_twin_state_keeps_a_metric_called_asset_or_source_in_its_own_column():
    state, _ = ent.twin_state_from_readings(readings((1, "A", "2026-01-05", "Source", 1.0), (2, "A", "2026-01-05", "Asset", 2.0)))
    assert list(state.columns) == ["Asset", "Asset (2)", "Asset · time", "Source (2)", "Source · time"]
    row = state.iloc[0]
    assert (row["Asset"], row["Asset (2)"], row["Source (2)"]) == ("A", 2.0, 1.0)


def test_twin_state_refuses_readings_that_are_not_a_table_or_lack_a_column():
    for wrong in ([], None, {"id": [1]}):
        try:
            ent.twin_state_from_readings(wrong)
        except TypeError:
            continue
        raise AssertionError(f"{wrong!r} was accepted")
    try:
        ent.twin_state_from_readings(pd.DataFrame({"id": [1], "asset_id": ["A"]}))
    except ValueError as exc:
        assert "missing: ts, metric, value" in str(exc)
    else:
        raise AssertionError("a table without time, metric and value was accepted")


def _store_readings(rows):
    """Put readings where the Live Industrial Digital Twin screen puts them: the account's telemetry_events table."""
    from contextlib import closing

    with closing(ent._local_connect()) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS telemetry_events(id INTEGER PRIMARY KEY AUTOINCREMENT, asset_id TEXT, ts TEXT, metric TEXT, value REAL, source TEXT)")
        conn.executemany("INSERT INTO telemetry_events(asset_id,ts,metric,value,source) VALUES(?,?,?,?,?)", rows)
        conn.commit()


def test_updating_the_twin_state_adds_a_snapshot_only_for_readings_that_exist_and_not_twice(monkeypatch, tmp_path):
    """It said "Twin snapshot synchronized" and stored an empty snapshot when nothing was stored, and stored a copy at each press."""
    _local_enterprise_db(monkeypatch, tmp_path)
    # Nothing stored: the table does not exist yet. No state, no snapshot.
    none = ent.update_twin_state_from_stored_readings("alice", "plant-a")
    assert (none["readings_read"], none["assets"], none["snapshot_id"], none["unchanged"]) == (0, 0, None, False)
    assert ent.load_twin_state("alice", "plant-a").empty and ent.twin_replay("alice", workspace="plant-a").empty
    # Readings that cannot be used (a NaN is stored as NULL by SQLite): counted, and still no snapshot.
    _store_readings([("CNC-01", "05/01/2026", "Temperature", 65.0, "typed"), ("CNC-01", "2026-01-05", "Temperature", float("nan"), "typed")])
    unusable = ent.update_twin_state_from_stored_readings("alice", "plant-a")
    assert unusable["snapshot_id"] is None and (unusable["readings_read"], unusable["readings_used"]) == (2, 0)
    assert unusable["left_out"] == {"a time that is not written year-month-day": 1, "a value that is not a finite number": 1}
    assert ent.load_twin_state("alice", "plant-a").empty and ent.twin_replay("alice", workspace="plant-a").empty
    # Three usable readings of two assets: 5 read, 3 used, 2 assets, one snapshot.
    _store_readings([
        ("CNC-01", "2026-01-05T08:00:00", "Temperature", 65.0, "typed"),
        ("CNC-01", "2026-01-05T09:00:00", "Temperature", 70.0, "typed"),
        ("Packing-01", "2026-01-05T07:00:00", "Temperature", 72.0, "typed"),
    ])
    first = ent.update_twin_state_from_stored_readings("alice", "plant-a")
    assert first["snapshot_id"].startswith("TWS-") and (first["readings_read"], first["readings_used"], first["assets"]) == (5, 3, 2)
    twin = ent.load_twin_state("alice", "plant-a").set_index("Asset")
    assert twin["Temperature"].to_dict() == {"CNC-01": 70.0, "Packing-01": 72.0} and set(twin["Source"]) == {"stored readings"}
    assert ent.twin_replay("alice", workspace="plant-a")["scenario_name"].tolist() == ["Stored readings"]
    # The same readings again: the state already matches, so nothing is added.
    again = ent.update_twin_state_from_stored_readings("alice", "plant-a")
    assert again["unchanged"] is True and again["snapshot_id"] is None and len(ent.twin_replay("alice", workspace="plant-a")) == 1
    # A newer reading of one asset changes that asset, and adds one snapshot.
    _store_readings([("Packing-01", "2026-01-05T11:00:00", "Temperature", 80.0, "typed")])
    changed = ent.update_twin_state_from_stored_readings("alice", "plant-a")
    assert changed["snapshot_id"] and len(ent.twin_replay("alice", workspace="plant-a")) == 2
    assert ent.load_twin_state("alice", "plant-a").set_index("Asset")["Temperature"].to_dict() == {"CNC-01": 70.0, "Packing-01": 80.0}
    # Another account, and another workspace of the same account, see none of it.
    assert ent.load_twin_state("bob", "plant-a").empty and ent.load_twin_state("alice", "plant-b").empty


def test_the_twin_state_reads_the_newest_stored_readings_first_and_says_when_it_stopped_early(monkeypatch, tmp_path):
    _local_enterprise_db(monkeypatch, tmp_path)
    _store_readings([("A", f"2026-01-05T08:0{n}:00", "T", float(n), "typed") for n in range(1, 6)])
    assert ent.stored_twin_readings(2)["id"].tolist() == [5, 4]
    monkeypatch.setattr(ent, "TWIN_READINGS_LIMIT", 3)
    capped = ent.update_twin_state_from_stored_readings("alice")
    assert (capped["capped"], capped["readings_read"]) == (True, 3)
    assert ent.load_twin_state("alice")["T"].tolist() == [5.0]
    monkeypatch.setattr(ent, "TWIN_READINGS_LIMIT", 5)
    assert ent.update_twin_state_from_stored_readings("alice")["capped"] is False


def test_a_sample_reading_never_replaces_a_stored_one_and_every_value_names_its_source():
    # A Temperature: 60 from "operator" at 08:00, and a later sample of 99 at 09:00. The sample is later but it is a sample, so 60
    # stays, with its source "operator". B Temperature: only a sample, 72 at 07:00, so 72 is shown and labelled "simulated".
    # C Temperature: two readings from "Sample-Line" count as samples too (the word is matched in any case), so the later of
    # the two, 5.0 at 10:00, is shown with that source.
    table = pd.DataFrame(
        [
            (1, "A", "2026-01-05 08:00", "Temperature", 60.0, "operator"),
            (2, "A", "2026-01-05 09:00", "Temperature", 99.0, "simulated"),
            (3, "B", "2026-01-05 07:00", "Temperature", 72.0, "simulated"),
            (4, "C", "2026-01-05 09:00", "Temperature", 4.0, "Sample-Line"),
            (5, "C", "2026-01-05 10:00", "Temperature", 5.0, "Sample-Line"),
        ],
        columns=["id", "asset_id", "ts", "metric", "value", "source"],
    )
    state, left_out = ent.twin_state_from_readings(table)
    assert list(state.columns) == ["Asset", "Temperature", "Temperature · time", "Temperature · source"]
    assert state["Asset"].tolist() == ["A", "B", "C"]
    assert state["Temperature"].tolist() == [60.0, 72.0, 5.0]
    assert state["Temperature · source"].tolist() == ["operator", "simulated", "Sample-Line"]
    assert state["Temperature · time"].tolist() == ["2026-01-05 08:00:00 UTC", "2026-01-05 07:00:00 UTC", "2026-01-05 10:00:00 UTC"]
    assert left_out == {"no asset or metric": 0, "a time that is not written year-month-day": 0, "a value that is not a finite number": 0}


def test_a_later_stored_reading_still_wins_between_two_stored_sources():
    # Neither source is a sample, so only the time decides: 61 at 09:00 beats 60 at 08:00, and its source is shown.
    table = pd.DataFrame(
        [(1, "A", "2026-01-05 08:00", "T", 60.0, "sensor-1"), (2, "A", "2026-01-05 09:00", "T", 61.0, "operator")],
        columns=["id", "asset_id", "ts", "metric", "value", "source"],
    )
    state, _ = ent.twin_state_from_readings(table)
    assert state["T"].tolist() == [61.0] and state["T · source"].tolist() == ["operator"]


def test_the_investor_demo_keeps_its_made_up_assets_out_of_the_visitors_own_twin_state(monkeypatch, tmp_path):
    # The demo saves a made-up plant. If that went to the visitor's default workspace, the "Stored twin state" screen would show
    # assets that no stored reading gave. It goes to its own workspace, so the default one stays empty.
    import shoir_investor_demo as demo

    _local_enterprise_db(monkeypatch, tmp_path)
    demo._persist_twin("visitor")
    assert ent.load_twin_state("visitor").empty
    held = ent.load_twin_state("visitor", workspace=demo.DEMO_TWIN_WORKSPACE)
    assert len(held) > 0 and set(held["Source"]) == {"investor-demo"}
