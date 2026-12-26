"""Integrated enterprise operations/governance layers for Shoir-IE.

These helpers extend existing modules instead of creating parallel workflows.
They are intentionally additive and data-grounded: missing operational data is
shown as unavailable rather than replaced with invented performance.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from shoir_forecasting import names_each_row, series_key, shown_name
from shoir_table_view import show_first
from shoir_records import connect_records
from shoir_safe_export import safe_csv
from shoir_table_editor import keeping_editor


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _df(value: Any) -> pd.DataFrame:
    if isinstance(value, pd.DataFrame):
        return value.copy(deep=True)
    if isinstance(value, list):
        try:
            return pd.DataFrame(value)
        except Exception:
            return pd.DataFrame()
    if isinstance(value, dict):
        return pd.DataFrame([value])
    return pd.DataFrame()


def _numeric(series: Any) -> pd.Series:
    return pd.to_numeric(pd.Series(series), errors="coerce")


def _render_universal_viz(module: str, preferred_key: str | None = None) -> None:
    """Attach the shared visualization studio without inventing data."""
    try:
        from shoir_live_visuals import render_live_visualization_studio
        render_live_visualization_studio(module, expanded=False, preferred_key=preferred_key)
    except Exception as exc:
        st.info(f"Universal visualization is temporarily unavailable for this module: {type(exc).__name__}.")
    

def _status_health(status: str) -> float | None:
    s = str(status or "").strip().lower()
    if not s:
        return None
    if any(x in s for x in ("critical", "failed", "down", "error", "offline")):
        return 25.0
    if any(x in s for x in ("warning", "degraded", "standby", "maintenance", "review")):
        return 65.0
    if any(x in s for x in ("active", "running", "connected", "healthy", "optimal", "normal", "ready", "verified")):
        return 95.0
    if any(x in s for x in ("pending", "queued")):
        return 75.0
    return None


# ---------------------------------------------------------------------------
# Digital Twin + scenario replay / what-if
# ---------------------------------------------------------------------------

def build_twin_state_frame(
    workstations: Any,
    agv_fleet: Any,
    des_queues: Any,
    sensors: Any,
    buffers: Any,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []

    ws = _df(workstations)
    for _, r in ws.iterrows():
        health = _status_health(r.get("status"))
        rows.append({
            "Entity": str(r.get("id") or r.get("name") or "Workstation"),
            "Domain": "Production",
            "Status": str(r.get("status") or "Unknown"),
            "Health": health,
            "Load": np.nan,
            "Source": "Workstation state",
        })

    agv = _df(agv_fleet)
    for _, r in agv.iterrows():
        battery = float(_numeric([r.get("battery")]).fillna(np.nan).iloc[0]) if pd.notna(_numeric([r.get("battery")]).iloc[0]) else np.nan
        rows.append({
            "Entity": str(r.get("agv_id") or r.get("id") or "AGV"),
            "Domain": "Transport",
            "Status": str(r.get("status") or "Unknown"),
            "Health": max(0.0, min(100.0, battery)) if np.isfinite(battery) else _status_health(r.get("status")),
            "Load": np.nan,
            "Source": "AGV telemetry",
        })

    q = _df(des_queues)
    for _, r in q.iterrows():
        arr = float(_numeric([r.get("arrival_rate")]).fillna(0).iloc[0])
        srv = float(_numeric([r.get("service_rate")]).fillna(0).iloc[0])
        util = 100.0 * arr / srv if srv > 0 else np.nan
        rows.append({
            "Entity": str(r.get("queue_id") or r.get("station") or "Queue"),
            "Domain": "Process Flow",
            "Status": "Stable" if np.isfinite(util) and util <= 85 else ("Risk" if np.isfinite(util) else "Unknown"),
            "Health": max(0.0, min(100.0, 100.0 - max(0.0, util - 70.0) * 2.0)) if np.isfinite(util) else np.nan,
            "Load": util,
            "Source": "DES queue state",
        })

    s = _df(sensors)
    for _, r in s.iterrows():
        reading = float(_numeric([r.get("reading")]).fillna(np.nan).iloc[0]) if pd.notna(_numeric([r.get("reading")]).iloc[0]) else np.nan
        threshold = float(_numeric([r.get("threshold")]).fillna(np.nan).iloc[0]) if pd.notna(_numeric([r.get("threshold")]).iloc[0]) else np.nan
        health = None
        if np.isfinite(reading) and np.isfinite(threshold) and threshold > 0:
            health = max(0.0, min(100.0, 100.0 - max(0.0, reading / threshold - 0.7) * 333.0))
        rows.append({
            "Entity": str(r.get("sensor_id") or r.get("name") or "Sensor"),
            "Domain": "Telemetry",
            "Status": str(r.get("status") or "Unknown"),
            "Health": health,
            "Load": (reading / threshold * 100.0) if np.isfinite(reading) and np.isfinite(threshold) and threshold else np.nan,
            "Source": "Sensor state",
        })

    b = _df(buffers)
    for _, r in b.iterrows():
        current = float(_numeric([r.get("current_wip")]).fillna(np.nan).iloc[0]) if pd.notna(_numeric([r.get("current_wip")]).iloc[0]) else np.nan
        cap = float(_numeric([r.get("max_capacity")]).fillna(np.nan).iloc[0]) if pd.notna(_numeric([r.get("max_capacity")]).iloc[0]) else np.nan
        util = 100.0 * current / cap if np.isfinite(current) and np.isfinite(cap) and cap > 0 else np.nan
        rows.append({
            "Entity": str(r.get("buffer_id") or "Buffer"),
            "Domain": "WIP",
            "Status": str(r.get("state") or "Unknown"),
            "Health": max(0.0, min(100.0, 100.0 - max(0.0, util - 75.0) * 4.0)) if np.isfinite(util) else np.nan,
            "Load": util,
            "Source": "Kanban buffer state",
        })

    return pd.DataFrame(rows)


def run_twin_what_if(
    queue_df: pd.DataFrame,
    buffer_df: pd.DataFrame,
    agv_df: pd.DataFrame,
    *,
    service_multiplier: float = 1.0,
    arrival_multiplier: float = 1.0,
    downtime_rate: float = 0.0,
    battery_drain: float = 2.0,
    ticks: int = 24,
) -> pd.DataFrame:
    """Replay a deterministic what-if scenario from current twin state.

    Each queue is simulated on its own, because spare capacity at one queue cannot clear
    another. "Utilization %" is the most loaded queue. One tick is one unit of the rates'
    time, for example one hour when the rates are per hour. Stock in a buffer starts at the
    queue it feeds ("to_ws" equal to the queue's "station"); other stock is held unchanged.
    A queue with a missing rate is named in "Queues Not Simulated". Queue capacity is not applied.
    """
    q = _df(queue_df).reset_index(drop=True)
    b = _df(buffer_df).reset_index(drop=True)
    agv = _df(agv_df)
    if q.empty and b.empty and agv.empty:
        return pd.DataFrame()

    service_multiplier = max(0.1, float(service_multiplier))
    arrival_multiplier = max(0.0, float(arrival_multiplier))
    downtime_rate = max(0.0, min(1.0, float(downtime_rate)))
    battery_drain = max(0.0, float(battery_drain))
    ticks = max(1, min(240, int(ticks)))

    def rates(column: str) -> np.ndarray:
        values = _numeric(q[column]).to_numpy(dtype=float) if column in q.columns else np.full(len(q), np.nan)
        return np.where(np.isfinite(values) & (values >= 0), values, np.nan)

    arrival_rate, service_rate = rates("arrival_rate"), rates("service_rate")
    name_column = next((c for c in ("queue_id", "station", "name", "id") if c in q.columns), None)
    names = [str(q.at[i, name_column]) if name_column else f"Queue {i + 1}" for i in range(len(q))]
    names = [name if names.count(name) == 1 else f"{name} ({i + 1})" for i, name in enumerate(names)]
    usable = [i for i in range(len(q)) if np.isfinite(arrival_rate[i]) and np.isfinite(service_rate[i])]
    skipped = ", ".join(names[i] for i in range(len(q)) if i not in usable)

    queue_wip = {i: 0.0 for i in usable}
    held_wip = 0.0
    stations = {str(q.at[i, "station"]).strip().casefold(): i for i in usable} if "station" in q.columns else {}
    stock = _numeric(b["current_wip"]).fillna(0).clip(lower=0) if "current_wip" in b.columns else pd.Series(0.0, index=b.index)
    not_stated = _numeric(b["current_wip"]).isna() if "current_wip" in b.columns else pd.Series(True, index=b.index)
    no_stock = ", ".join(str(b.at[i, "buffer_id"]) if "buffer_id" in b.columns else f"Buffer {n + 1}" for n, i in enumerate(b.index) if not_stated[i])
    for row, amount in stock.items():
        target = stations.get(str(b.at[row, "to_ws"]).strip().casefold()) if "to_ws" in b.columns else None
        if target is None and "to_ws" not in b.columns and len(q) == 1 and usable:
            target = usable[0]
        if target is None:
            held_wip += float(amount)
        else:
            queue_wip[target] += float(amount)

    active_agv0 = int((agv.get("status", pd.Series(dtype=object)).astype(str).str.lower().isin(["moving", "active", "navigating", "picking"])).sum()) if not agv.empty else 0
    battery_values = _numeric(agv.get("battery", [])).dropna() if "battery" in agv.columns and not agv.empty else pd.Series(dtype=float)
    battery = float(battery_values.mean()) if not battery_values.empty else np.nan

    arrivals = {i: arrival_rate[i] * arrival_multiplier for i in usable}
    planned = {i: service_rate[i] * service_multiplier for i in usable}
    load = {i: arrivals[i] / planned[i] if planned[i] > 0 else (np.inf if arrivals[i] > 0 else 0.0) for i in usable}
    bottleneck = max(usable, key=lambda i: load[i]) if usable else None

    rows: list[dict[str, Any]] = []
    rng = np.random.default_rng(1708)
    for tick in range(1, ticks + 1):
        disruptions = 1.0 if rng.random() < downtime_rate else 0.0
        for i in usable:
            queue_wip[i] = max(0.0, queue_wip[i] + arrivals[i] - planned[i] * (1.0 - disruptions))
        if np.isfinite(battery):
            battery = max(0.0, battery - battery_drain * max(0.0, 1.0 - disruptions))
        # Nothing is served in a downtime tick, so there is no utilisation to report.
        running = disruptions == 0.0
        row = {
            "Tick": tick,
            "Scenario": "What-if",
            "Arrivals": sum(arrivals.values()) if usable else np.nan,
            "Effective Service": sum(planned.values()) * (1.0 - disruptions) if usable else np.nan,
            "Utilization %": 100.0 * load[bottleneck] if usable and running and np.isfinite(load[bottleneck]) else np.nan,
            "Bottleneck Queue": names[bottleneck] if usable else "",
            "WIP": sum(queue_wip.values()) + held_wip,
            "WIP Outside Simulated Queues": held_wip,
            "Queues Not Simulated": skipped,
            "Buffers Without a Stock Entry": no_stock,
            "AGV Avg Battery %": battery,
            "Active AGVs": active_agv0,
            "Downtime Shock": bool(disruptions),
        }
        if len(usable) > 1:
            for i in usable:
                row[f"WIP · {names[i]}"] = queue_wip[i]
                row[f"Utilization % · {names[i]}"] = 100.0 * load[i] if running and np.isfinite(load[i]) else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def render_digital_twin_extension(username: str = "unknown") -> None:
    st.markdown("### 🔄 Twin Synchronization & Scenario Replay")
    st.caption("Adds a governed replay layer to the existing Digital Twin. Current asset, queue, buffer and AGV state is the starting point; what-if output is explicitly simulated.")
    workstations = st.session_state.get("dt_workstations", [])
    agv = st.session_state.get("agv_fleet", [])
    queues = st.session_state.get("des_queues", [])
    sensors = st.session_state.get("iot_sensors", [])
    buffers = st.session_state.get("kanban_buffers", [])

    snapshot = build_twin_state_frame(workstations, agv, queues, sensors, buffers)
    st.session_state["digital_twin_state_snapshot"] = snapshot
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Entities listed", f"{len(snapshot):,}")
    c2.metric("Assets / machines", f"{len(_df(workstations)):,}")
    c3.metric("Sensor rows entered", f"{len(_df(sensors)):,}")
    c4.metric("Queues / buffers", f"{len(_df(queues)) + len(_df(buffers)):,}")

    with st.expander("🎬 Replay / What-if", expanded=False):
        w1, w2, w3, w4 = st.columns(4)
        service = w1.slider("Service-rate multiplier", 0.50, 1.50, 1.00, 0.05, key="twin_ext_service")
        arrival = w2.slider("Demand / arrival multiplier", 0.50, 1.75, 1.00, 0.05, key="twin_ext_arrival")
        downtime = w3.slider("Random downtime shock rate", 0.00, 0.50, 0.05, 0.01, key="twin_ext_downtime")
        drain = w4.number_input("AGV battery drain / tick", 0.0, 20.0, 2.0, 0.5, key="twin_ext_battery")
        ticks = st.slider("Replay ticks", 4, 96, 24, 4, key="twin_ext_ticks")
        if st.button("▶ Run synchronized what-if replay", type="primary", use_container_width=True, key="twin_ext_run"):
            result = run_twin_what_if(_df(queues), _df(buffers), _df(agv), service_multiplier=service, arrival_multiplier=arrival, downtime_rate=downtime, battery_drain=drain, ticks=ticks)
            st.session_state["digital_twin_replay_df"] = result
            st.success("What-if replay completed from the current twin state.")
        result = st.session_state.get("digital_twin_replay_df", pd.DataFrame())
        if isinstance(result, pd.DataFrame) and not result.empty:
            if "Bottleneck Queue" in result.columns:
                last = result.iloc[-1]
                if last["Queues Not Simulated"]:
                    st.warning(f"Not simulated, because an arrival or service rate is missing: {last['Queues Not Simulated']}. The totals leave these queues out.")
                if last.get("Buffers Without a Stock Entry"):
                    st.warning(f"No current stock is entered for: {last['Buffers Without a Stock Entry']}. The WIP starts without them.")
                peak = result["Utilization %"].max()
                if pd.notna(peak) and peak >= 100:
                    st.error(f"{last['Bottleneck Queue']} is loaded to {peak:.0f}% of its service rate, so its queue does not settle.")
                st.caption(
                    "Utilization is that of the most loaded queue. One tick is one unit of the rates' time, for example one hour. "
                    "A downtime shock stops every queue for that tick. Queue capacity limits are not applied."
                )
            st.dataframe(result, use_container_width=True, hide_index=True)
            fig = px.line(result, x="Tick", y=["WIP", "Utilization %"], title="Digital Twin Scenario Replay")
            st.plotly_chart(fig, use_container_width=True)
            st.download_button("📥 Download replay evidence", safe_csv(result, index=False).encode(), "shoir_ie_twin_replay.csv", "text/csv", use_container_width=True)


# ---------------------------------------------------------------------------
# Control Tower
# ---------------------------------------------------------------------------

NO_HEALTH_DATA = "No health data"


def _stated_conditions(frame: pd.DataFrame, extra_healthy: Sequence[str] = ()) -> list[str]:
    """Worst condition written in each row's status columns. Rows that state none are left out."""
    from shoir_enterprise_layer import recorded_health_state

    names = {"status", "state", "condition", "health status", "alarm", "alarm state"}
    columns = [c for c in frame.columns if str(c).strip().casefold().replace("_", " ") in names]
    stated: list[str] = []
    for _, row in frame[columns].iterrows():
        levels = {recorded_health_state(value, extra_healthy) for value in row if isinstance(value, str)}
        worst = next((level for level in ("Attention", "Review", "Healthy") if level in levels), None)
        if worst:
            stated.append(worst)
    return stated


def build_control_tower_health(state: Mapping[str, Any]) -> pd.DataFrame:
    """Summarise the module tables. An area gets a figure only when its table measures or states its condition."""
    frames: list[dict[str, Any]] = []

    def add(area: str, value: float | None, status: str, signal: str, stated: Sequence[str] = ()):
        # A measure outside 0-100, or a blank one, is not a percentage that can be shown as health.
        if value is not None and not (np.isfinite(value) and 0.0 <= value <= 100.0):
            value = None
        if value is None and status == "Observed":
            status = NO_HEALTH_DATA
        faults = list(stated).count("Attention")
        if faults:
            status = "Attention"
            signal = f"{faults} record(s) state a fault. {signal}"
        frames.append({"Area": area, "Health %": value, "Status": status, "Signal": signal})

    ws = _df(state.get("workstations"))
    if not ws.empty and "status" in ws.columns:
        stated = _stated_conditions(ws, ("active",))
        health = stated.count("Healthy") * 100.0 / len(stated) if stated else None
        add("Production", health, "Observed", f"{stated.count('Healthy')} of {len(stated)} workstation(s) with a stated condition are running; {len(ws) - len(stated)} state none", stated)

    supply = _df(state.get("supply"))
    if not supply.empty:
        util_col = next((c for c in supply.columns if "util" in str(c).lower()), None)
        if util_col:
            util = float(_numeric(supply[util_col]).mean())
            if np.isfinite(util):
                add("Supply", max(0.0, min(100.0, 100.0 - max(0.0, util - 80.0) * 3.0)), "Observed", f"Mean utilization {util:.1f}%. Scored 100 up to 80%, then 3 points less for each point above.", _stated_conditions(supply))
            else:
                add("Supply", None, "Observed", "The utilization column has no readings.", _stated_conditions(supply))
        else:
            add("Supply", None, "Review", f"{len(supply):,} facility record(s); no measurable health/utilization signal mapped.")

    inv = _df(state.get("inventory"))
    if not inv.empty:
        threshold = next((c for c in inv.columns if any(x in str(c).lower() for x in ("threshold", "safety", "reorder"))), None)
        # "Safety stock" is a threshold. Taken as the stock too, it was compared with itself and always passed.
        stock = next((c for c in inv.columns if c != threshold and any(x in str(c).lower() for x in ("stock", "inventory")) and "safety" not in str(c).lower()), None)
        if stock and threshold:
            s = _numeric(inv[stock]); t = _numeric(inv[threshold])
            both = s.notna() & t.notna()
            ratio = float((s[both] >= t[both]).mean() * 100) if both.any() else None
            add("Inventory", ratio, "Observed", f"Items at or above their threshold; {int((~both).sum())} of {len(inv)} have a missing figure")
        else:
            add("Inventory", None, NO_HEALTH_DATA, f"{len(inv)} inventory record(s) without both a stock level and a threshold to compare")

    quality = _df(state.get("quality"))
    if not quality.empty:
        numeric = quality.select_dtypes(include=np.number)
        if not numeric.empty:
            missing = float(numeric.isna().mean().mean() * 100)
            add("Quality", None, NO_HEALTH_DATA, f"{len(numeric.columns)} numeric quality measure(s), {missing:.0f}% of values missing. The numbers alone do not say whether quality is acceptable.", _stated_conditions(quality))

    maint = _df(state.get("maintenance"))
    if not maint.empty:
        health_col = next((c for c in maint.columns if str(c).lower() in {"health", "health score", "risk score"}), None)
        if health_col:
            vals = _numeric(maint[health_col]).dropna()
            if "risk" in str(health_col).lower():
                score = float(100.0 - vals.mean()) if len(vals) else None
            else:
                score = float(vals.mean()) if len(vals) else None
            stated = _stated_conditions(maint)
            add("Maintenance", score, "Observed", f"Mean of {health_col} over {len(vals)} of {len(maint)} asset(s)", stated)

    transport = _df(state.get("transport"))
    if not transport.empty:
        battery = next((c for c in transport.columns if "battery" in str(c).lower()), None)
        if battery:
            add("Transport", float(_numeric(transport[battery]).mean()), "Observed", "Mean battery charge, not vehicle condition", _stated_conditions(transport))
        else:
            add("Transport", None, "Review", f"{len(transport):,} transport record(s); no measurable health/battery signal mapped.")

    workforce = _df(state.get("workforce"))
    if not workforce.empty:
        productivity = next((c for c in workforce.columns if any(x in str(c).lower() for x in ("productive", "utilization", "capacity", "efficiency"))), None)
        score = float(_numeric(workforce[productivity]).mean()) if productivity else None
        add("Workforce", score, "Observed" if score is not None else "Review", f"Mean of {productivity}" if productivity else "No workforce measure is mapped.")

    energy = _df(state.get("energy"))
    if not energy.empty:
        used = next((c for c in energy.columns if any(x in str(c).lower() for x in ("kwh", "energy", "consumption"))), None)
        vals = _numeric(energy[used]).dropna() if used else pd.Series(dtype=float)
        add("Energy", None, NO_HEALTH_DATA, (f"{used}: total {vals.sum():,.1f} over {len(vals)} record(s). " if len(vals) else "") + "No target is recorded, so this is not a health figure.", _stated_conditions(energy))

    carbon = _df(state.get("carbon"))
    if not carbon.empty:
        emissions = next((c for c in carbon.columns if any(x in str(c).lower() for x in ("co2", "carbon", "emission"))), None)
        if emissions:
            vals = _numeric(carbon[emissions]).dropna()
            add("Carbon", None, NO_HEALTH_DATA, (f"{emissions}: total {vals.sum():,.1f} over {len(vals)} record(s). " if len(vals) else "") + "No target is recorded, so this is not a health figure.", _stated_conditions(carbon))

    expected_areas = [
        "Production", "Supply", "Inventory", "Quality", "Maintenance",
        "Transport", "Workforce", "Energy", "Carbon",
    ]
    present = {row["Area"] for row in frames}
    for area in expected_areas:
        if area not in present:
            add(area, None, "No Data", "No source dataset or measurable KPI signal is currently mapped.")

    return pd.DataFrame(frames)


def control_tower_operator_status(health: pd.DataFrame, attention_threshold: float) -> pd.Series:
    """Status against the operator's threshold. A blank figure is "No health data", and a recorded fault always wins."""
    score = _numeric(health["Health %"])
    recorded = health["Status"].astype(str)
    return pd.Series(np.select(
        [recorded.eq("No Data"), recorded.eq("Attention") | (score < attention_threshold), score.isna(), recorded.eq("Review")],
        ["No Data", "Attention", NO_HEALTH_DATA, "Review"], default="Healthy",
    ), index=health.index)


def ensure_control_tower_schema() -> None:
    with connect_records() as con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS control_tower_actions("
            "action_id TEXT PRIMARY KEY,workspace TEXT NOT NULL,domain TEXT,action TEXT,owner TEXT,status TEXT,"
            "notes TEXT,created_at TEXT,updated_at TEXT,created_by TEXT)"
        )
        if "workspace" not in {row[1] for row in con.execute("PRAGMA table_info(control_tower_actions)")}:
            con.execute("ALTER TABLE control_tower_actions ADD COLUMN workspace TEXT NOT NULL DEFAULT 'default'")
        con.execute("CREATE INDEX IF NOT EXISTS idx_control_tower_actions_ws ON control_tower_actions(workspace,updated_at DESC)")


def render_control_tower_extension() -> None:
    username = st.session_state.get("current_user", "unknown")
    workspace = str(
        st.session_state.get("shoir_workspace_name")
        or st.session_state.get("workspace")
        or st.session_state.get("active_workspace_name")
        or "default"
    )
    try:
        from shoir_enterprise_layer import build_control_tower_health_from_canonical, canonical_health
        health = build_control_tower_health_from_canonical(username, workspace)
        manifest = canonical_health(username, workspace)
        st.session_state["control_tower_canonical_health"] = manifest
    except Exception:
        health = pd.DataFrame()
        manifest = {"coverage": 0.0}
    if health.empty or int(health.get("Records", pd.Series(dtype=float)).sum()) == 0:
        state = {
            "workstations": st.session_state.get("dt_workstations", []),
            "supply": st.session_state.get("supply_nodes", []),
            "inventory": st.session_state.get("inventory_playback", st.session_state.get("meio_data", [])),
            "quality": st.session_state.get("quality_df", []),
            "maintenance": st.session_state.get("maintenance_assets", []),
            "transport": st.session_state.get("agv_fleet", []),
            "workforce": st.session_state.get("work_elements", []),
            "energy": st.session_state.get("energy_units", []),
            "carbon": st.session_state.get("carbon_sources", []),
        }
        health = build_control_tower_health(state)
        signal_source = "Current module state"
    else:
        signal_source = "Canonical Digital Thread"
    st.session_state["control_tower_unified_health_df"] = health

    st.markdown("### 🗼 Unified Industrial Control Tower")
    st.caption(
        f"Source: **{signal_source}** · Canonical coverage: **{float(manifest.get('coverage', 0.0)):.1f}%**. "
        "Only observed or explicitly entered data is shown."
    )
    if health.empty:
        st.info("No cross-domain operational datasets are currently available.")
        return

    # Operator controls: filters and configurable attention thresholds are durable
    # within the workspace session and make the tower actionable instead of read-only.
    c1,c2,c3=st.columns(3)
    status_options=["Healthy","Review","Attention",NO_HEALTH_DATA,"No Data"]
    status_filter=c1.multiselect(
        "Status filter", status_options, default=status_options,
        key="ct_status_filter"
    )
    attention_threshold=c2.slider(
        "Attention threshold (%)", 0, 100, 70, 5, key="ct_attention_threshold"
    )
    show_no_data=c3.checkbox("Show No Data domains", value=True, key="ct_show_no_data")

    view=health.copy(deep=True)
    if "Health %" in view.columns:
        view["Operator Status"]=control_tower_operator_status(view,attention_threshold)
    if status_filter:
        view=view[view["Operator Status"].isin(status_filter)]
    if not show_no_data:
        view=view[view["Operator Status"].ne("No Data")]
    st.dataframe(view, use_container_width=True, hide_index=True)
    st.caption(
        "Health is given only where a condition is recorded or measured. \"No health data\" means that records exist but none says how the area is doing."
        + (f" {len(health)-len(view)} area(s) are hidden by the filters." if len(view)<len(health) else "")
    )

    if "Health %" in view.columns:
        fig=px.bar(view,x="Area",y="Health %",color="Operator Status",range_y=[0,100],title="Industrial domain health")
        st.plotly_chart(fig,use_container_width=True)

    # Persist an explicit action queue so the tower supports intervention, not only observation.
    try:
        ensure_control_tower_schema()
        with connect_records("enterprise_full_workspace.db") as con:
            actions=pd.read_sql(
                "SELECT action_id,domain,action,owner,status,notes,created_at,updated_at "
                "FROM control_tower_actions WHERE workspace=? ORDER BY updated_at DESC LIMIT 250",
                con, params=(workspace,)
            )
    except Exception:
        actions=pd.DataFrame()

    st.markdown("### 🎛️ Action Center")
    a1,a2=st.columns([1.2,1.8])
    with a1:
        domain_choices=view["Area"].astype(str).tolist() if not view.empty else health["Area"].astype(str).tolist()
        action_domain=st.selectbox("Domain",domain_choices or ["Operations"],key="ct_action_domain")
        action_type=st.selectbox(
            "Action",["Investigate","Assign owner","Mitigate","Escalate","Verify","Close"],
            key="ct_action_type"
        )
        action_owner=st.text_input("Owner",value=username,key="ct_action_owner")
    with a2:
        action_notes=st.text_area("Action notes / evidence",height=118,key="ct_action_notes")
        action_status=st.selectbox("Status",["Planned","In Progress","Blocked","Done"],key="ct_action_status")
        if st.button("➕ Create control-tower action",type="primary",use_container_width=True,key="ct_action_create"):
            import uuid,sqlite3
            action_id="CTA-"+uuid.uuid4().hex[:10].upper()
            with connect_records("enterprise_full_workspace.db") as con:
                con.execute(
                    "INSERT INTO control_tower_actions(action_id,workspace,domain,action,owner,status,notes,created_at,updated_at,created_by) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (action_id,workspace,action_domain,action_type,action_owner.strip() or username,action_status,action_notes.strip(),_now(),_now(),username)
                )
                con.commit()
            st.session_state["control_tower_last_action"]=action_id
            st.success(f"Action created · {action_id}")
            st.rerun()

    if not actions.empty:
        st.markdown("#### Open action queue")
        action_view=actions[actions["status"].astype(str).str.lower().ne("done")].copy()
        st.dataframe(action_view,use_container_width=True,hide_index=True)
        action_ids=action_view["action_id"].astype(str).tolist() if not action_view.empty else []
        if action_ids:
            selected_action=st.selectbox("Action to update",action_ids,key="ct_action_update_id")
            new_status=st.selectbox("Move action to",["Planned","In Progress","Blocked","Done"],key="ct_action_update_status")
            update_note=st.text_input("Update note",key="ct_action_update_note")
            if st.button("✅ Update selected action",use_container_width=True,key="ct_action_update"):
                import sqlite3
                with connect_records("enterprise_full_workspace.db") as con:
                    con.execute("UPDATE control_tower_actions SET status=?,notes=?,updated_at=? WHERE action_id=? AND workspace=?",(new_status,update_note,_now(),selected_action,workspace))
                    con.commit()
                st.success(f"{selected_action} updated.")
                st.rerun()
    elif actions is not None:
        st.info("No control-tower actions have been created yet. Use the form above to turn an observed issue into tracked work.")

    st.markdown("### 🔗 Decision Operating Loop")
    st.caption("Observe → prioritize → assign → mitigate → verify. Control actions are stored with the workspace record.")
# ---------------------------------------------------------------------------
# Connectivity + health monitoring
# ---------------------------------------------------------------------------

def normalize_connector_health(df: pd.DataFrame) -> pd.DataFrame:
    d = _df(df)
    if d.empty:
        return pd.DataFrame(columns=["Name", "System Type", "Protocol", "Status", "Health %", "Latency ms", "Freshness min", "Errors"])
    d = d.rename(columns={
        "connector_id": "Connector ID",
        "system_name": "Name",
        "protocol": "Protocol",
        "status": "Status",
        "last_sync": "Last Sync",
    }).copy()
    if "Name" not in d.columns:
        d["Name"] = [f"Connector {i+1}" for i in range(len(d))]
    if "System Type" not in d.columns:
        d["System Type"] = "Unclassified"
    if "Protocol" not in d.columns:
        d["Protocol"] = "Configured"
    if "Status" not in d.columns:
        d["Status"] = "Unknown"
    d["Latency ms"] = _numeric(d.get("Latency ms", pd.Series([np.nan] * len(d), index=d.index)))
    d["Freshness min"] = _numeric(d.get("Freshness min", pd.Series([np.nan] * len(d), index=d.index)))
    d["Errors"] = _numeric(d.get("Errors", pd.Series([0] * len(d), index=d.index))).fillna(0)
    base = d["Status"].map(lambda x: _status_health(x) if x else np.nan)
    latency_penalty = d["Latency ms"].fillna(0).clip(lower=0) * 0.2
    error_penalty = d["Errors"].clip(lower=0) * 5.0
    freshness_penalty = d["Freshness min"].fillna(0).clip(lower=0) * 0.5
    d["Health %"] = (base - latency_penalty - error_penalty - freshness_penalty).clip(lower=0, upper=100)
    return d


def render_changes_since_last_read(before: Any, frame: pd.DataFrame, complete: bool) -> None:
    """Compare this read of a source with the one before it in the same session, record by record."""
    from shoir_table_checks import compare_by_key, key_columns

    if not isinstance(before, dict) or not isinstance(before.get("frame"), pd.DataFrame) or before["frame"].empty:
        return
    st.markdown("**Changes since the read before this one**")
    keys = key_columns(before["frame"], frame)
    if not keys:
        st.info("The two reads cannot be compared record by record: no column is filled in every row and different in each.")
        return
    key = st.selectbox("Column that names each record", keys, key="conn_sample_key")
    found = compare_by_key(before["frame"], frame, key)
    counts = {"New": len(found["new"]), "Not in this read": len(found["gone"]), "Changed": found["changed"], "Same": found["same"]}
    for column, (label, count) in zip(st.columns(4), counts.items()):
        column.metric(label, count)
    if not found["same"] and not found["changed"] and {str(value) for value in found["new"]} & {str(value) for value in found["gone"]}:
        st.warning("One read holds this column as numbers and the other as text, so no record was found again.")
    if not (complete and before.get("complete")):
        st.caption("At least one of the two reads is incomplete, so a record that is new or not in this read can also have been outside the part that was read.")
    if found["columns_not_compared"]:
        st.caption("Not compared, because only one read has them or the name is there twice: " + ", ".join(found["columns_not_compared"][:20]))
    for label, values in (("New", found["new"]), ("Not in this read", found["gone"])):
        if values:
            st.caption(f"{label}: " + ", ".join(str(value)[:60] for value in values[:20]) + (f" and {len(values) - 20} more" if len(values) > 20 else ""))
    if len(found["changes"]):
        show_first(found["changes"], 100, use_container_width=True, hide_index=True)


def render_connectivity_extension() -> None:
    from shoir_enterprise_layer import (
        connector_health_frame, connector_run_frame, connector_schedule_frame,
        test_connector_profile, schedule_connector_sync, run_due_connector_syncs,
        connector_readiness, validate_connector_profile, fetch_connector_sample,
    )

    username = st.session_state.get("current_user", "unknown")
    workspace = str(
        st.session_state.get("shoir_workspace_name")
        or st.session_state.get("workspace")
        or st.session_state.get("active_workspace_name")
        or "default"
    )
    raw = st.session_state.get("conn_df", st.session_state.get("erp_connectors", []))
    health = normalize_connector_health(_df(raw))
    persisted = connector_health_frame(username, workspace)
    if not persisted.empty:
        persisted = persisted.rename(columns={
            "name": "Name", "system_type": "System Type", "protocol": "Protocol",
            "status": "Status", "latency_ms": "Latency ms", "detail": "Errors",
            "checked_at": "Last Sync",
        })
        health = pd.concat([health, persisted], ignore_index=True)
        if "Name" in health.columns and "Protocol" in health.columns:
            health = health.drop_duplicates(subset=["Name", "Protocol"], keep="last")
    st.session_state["connectivity_health_df"] = health

    st.markdown("### 🔌 Connector Health & Deployment Readiness")
    st.caption("One governed adapter surface for SAP · Oracle · WMS · MES · ERP · REST · SQL · MQTT · OPC-UA. Live tests are opt-in; this build validates executable transports only and never stores secret values.")

    with st.expander("🧭 Live Connection Wizard", expanded=False):
        left, right = st.columns(2)
        with left:
            system_type = st.selectbox("System", ["SAP","ORACLE","WMS","MES","ERP","REST","SQL","MQTT","OPC-UA"], key="conn_wizard_system")
            defaults = {"SAP":"ODATA","ORACLE":"REST","WMS":"REST","MES":"REST","ERP":"REST","REST":"REST","SQL":"SQL","MQTT":"MQTT","OPC-UA":"OPC-UA"}
            protocols = ["REST","ODATA","HTTPS","SQL","JDBC","MQTT","OPC-UA"]
            default_protocol = defaults.get(system_type, "REST")
            protocol = st.selectbox("Protocol / adapter", protocols, index=protocols.index(default_protocol), key=f"conn_wizard_protocol_{system_type}")
            st.caption(connector_readiness(system_type, protocol))
            name = st.text_input("Connection name", value=f"{system_type} connection", key=f"conn_wizard_name_{system_type}")
        with right:
            endpoint = st.text_input("Endpoint / DSN", placeholder="https://… | postgresql://… | mqtts://… | opc.tcp://…", key="conn_wizard_endpoint")
            secret_ref = st.text_input("Secret reference (optional)", placeholder="env:SHOIR_CONNECTOR_<NAME>_TOKEN", type="password", key="conn_wizard_secret_ref", help="Name of a token your administrator registered for this endpoint and your account. The secret value is never shown or saved.")
            timeout = st.number_input("Timeout (seconds)", 1.0, 60.0, 8.0, 1.0, key="conn_wizard_timeout")

        profile = validate_connector_profile(system_type, protocol, endpoint)
        if profile["valid"]:
            st.success("Adapter ready · " + str(profile.get("adapter", protocol)))
        else:
            st.warning("Configuration needs attention: " + " ".join(profile["errors"]))

        c1, c2 = st.columns(2)
        with c1:
            if st.button("🧪 Test connection", type="primary", use_container_width=True, key="conn_wizard_test"):
                if not endpoint.strip():
                    st.warning("Enter an endpoint before testing.")
                else:
                    result = test_connector_profile(username, name, system_type, protocol, endpoint, secret_ref, workspace, float(timeout))
                    st.session_state["connector_last_test"] = result
                    st.session_state["_connector_tested"] = [username, protocol, endpoint]  # "_": never saved
                    st.rerun()
        with c2:
            interval = st.number_input("Sync interval (minutes)", 1, 10080, 60, 5, key="conn_wizard_interval")
            enabled = st.checkbox("Enable schedule", value=True, key="conn_wizard_enabled")
            if st.button("⏱️ Save synchronization schedule", use_container_width=True, key="conn_wizard_schedule"):
                last = st.session_state.get("connector_last_test") or {}
                connector_id = str(last.get("connector_id") or "")
                if not connector_id:
                    st.warning("Test the connection first so a connector ID exists.")
                else:
                    try:
                        sid = schedule_connector_sync(username, connector_id, int(interval), workspace, bool(enabled))
                        st.success(f"Synchronization schedule saved · {sid}")
                    except ValueError as exc:
                        st.warning(str(exc))

    st.caption("The address and the reference typed here are not saved. After a test the connection is kept with its server and path only: no password, and no values that could be a key. A connection that needs a password in its address cannot run on a schedule. Do not use an address whose path is itself a secret.")
    last = st.session_state.get("connector_last_test")
    if isinstance(last, dict):
        st.markdown("**Last connector test:** " + str(last.get("status", "Unknown")) + " · " + f"{float(last.get('latency_ms', 0.0)):.1f} ms · " + str(last.get("detail", "")))

    schedules = connector_schedule_frame(username, workspace)
    if not schedules.empty:
        st.markdown("#### ⏱️ Synchronization schedules")
        st.dataframe(schedules, use_container_width=True, hide_index=True)
        st.caption("These checks do not run by themselves. A check that is due runs when you press the button.")
        if st.button("▶️ Run due synchronization checks", use_container_width=True, key="conn_run_due"):
            try:
                result = run_due_connector_syncs(username, workspace, max_attempts=3, require_approval=True)
                st.session_state["connector_due_run_result"] = result
                st.rerun()
            except PermissionError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error("Scheduled connector checks failed: " + str(exc))
    due_result = st.session_state.get("connector_due_run_result")
    if isinstance(due_result, pd.DataFrame) and not due_result.empty:
        st.markdown("#### Latest scheduled synchronization result")
        st.dataframe(due_result, use_container_width=True, hide_index=True)

    last_test = st.session_state.get("connector_last_test") or {}
    if last_test.get("connector_id") and str(last_test.get("status")) == "Healthy" and st.session_state.get("_connector_tested") == [username, protocol, endpoint] and str(protocol).upper() in {"REST","ODATA","HTTPS","SQL","JDBC"}:
        with st.expander("📥 Pull bounded sample + map canonical fields", expanded=False):
            sample_query = ""
            if str(protocol).upper() in {"SQL","JDBC"}:
                sample_query = st.text_area("Read-only SQL query", value="SELECT * FROM your_table", key="conn_sample_query")
            sample_limit = st.number_input("Sample limit", 1, 10000, 1000, 100, key="conn_sample_limit")
            if st.button("📥 Fetch sample", use_container_width=True, key="conn_sample_fetch"):
                with st.spinner("Reading the source. Up to 50 pages can take a minute."):
                    result = fetch_connector_sample(username, str(last_test["connector_id"]), protocol, endpoint, secret_ref, sample_query, workspace, int(sample_limit), float(timeout))
                # The last read that gave rows, and where it came from. The address can hold a password, so both stay out of the saved workspace.
                place = [username, workspace, str(last_test["connector_id"]), str(protocol), endpoint, sample_query]
                earlier = st.session_state.get("_connector_sample_latest")
                same_source = isinstance(earlier, dict) and earlier.get("read_from") == place
                st.session_state["_connector_sample_before"] = earlier if same_source else None
                if isinstance(result.get("frame"), pd.DataFrame) and not result["frame"].empty:
                    st.session_state["_connector_sample_latest"] = {"frame": result["frame"], "complete": bool(result.get("complete")), "read_from": place}
                st.session_state["connector_sample_result"] = dict(result)
            sample = st.session_state.get("connector_sample_result")
            if isinstance(sample, dict):
                (st.caption if sample.get("complete") else st.warning)(str(sample.get("detail", "")))
                frame = sample.get("frame")
                if isinstance(frame, pd.DataFrame) and not frame.empty:
                    show_first(frame, 100, use_container_width=True, hide_index=True)
                    st.json(sample.get("schema_mapping", {}))
                    st.session_state["connector_sample_df"] = frame.copy(deep=True)
                    render_changes_since_last_read(st.session_state.get("_connector_sample_before"), frame, bool(sample.get("complete")))
    if health.empty:
        st.info("Register or test a connector above to begin health monitoring.")
    else:
        st.dataframe(health, use_container_width=True, hide_index=True)
        if "Health %" in health.columns:
            fig = px.bar(health, x="Name", y="Health %", color="Protocol", range_y=[0,100], title="Enterprise Connector Health")
            st.plotly_chart(fig, use_container_width=True)
        runs = connector_run_frame(username, workspace, 100)
        if not runs.empty:
            st.markdown("#### Connector Test / Sync History")
            st.dataframe(runs, use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# Enterprise Security
# ---------------------------------------------------------------------------

def security_posture() -> pd.DataFrame:
    checks: list[dict[str, Any]] = []

    def add(control: str, status: str, evidence: str):
        checks.append({"Control": control, "Status": status, "Evidence": evidence})

    add("RBAC", "Configured" if st.session_state.get("current_role") else "Review", "Active role is scoped in workspace session.")
    add("Workspace isolation", "Configured" if st.session_state.get("current_user") else "Review", "User-scoped workspace state is used by the persistence layer.")
    add("Audit trail", "Configured" if os.path.exists("enterprise_full_workspace.db") else "Review", "Application audit tables are available when the local/managed store is active.")

    secret_keys = []
    try:
        for section in ("database", "admin", "anthropic", "authentication", "oidc", "sso", "mfa"):
            try:
                block = st.secrets[section]
                if isinstance(block, Mapping):
                    secret_keys.extend([f"{section}.{k}" for k in block.keys()])
            except Exception:
                pass
    except Exception:
        pass

    oidc = any(k.startswith("oidc.") or k.startswith("sso.") or k.startswith("authentication.") for k in secret_keys)
    mfa = any(k.startswith("mfa.") for k in secret_keys)
    add("SSO / OIDC", "Configured" if oidc else "Not configured", "Configuration presence only; secret values are never displayed.")
    add("MFA", "Configured" if mfa else "Not configured", "Configuration presence only; secret values are never displayed.")

    protected = [k for k in st.session_state.keys() if re.search(r"password|token|secret|otp|payment", str(k), re.I)]
    add("Secure file/session handling", "Configured", f"{len(protected)} sensitive session key(s) excluded from workspace persistence.")
    add("Security scanning", "CI hook" if os.path.exists(".github/workflows") else "Review", "Repository CI configuration is the source of truth for automated scanning.")
    return pd.DataFrame(checks)


def render_security_extension() -> None:
    from shoir_enterprise_layer import security_maturity_status, security_access_check, inspect_upload

    username = st.session_state.get("current_user", "unknown")
    workspace = str(st.session_state.get("shoir_workspace_name") or st.session_state.get("workspace") or st.session_state.get("active_workspace_name") or "default")
    posture = security_posture()
    st.session_state["enterprise_security_posture_df"] = posture

    with st.expander("🔐 Secure File Handling", expanded=False):
        uploaded = st.file_uploader("Security-scan an engineering file", type=["csv","xlsx","txt","md","json","pdf","docx"], key="enterprise_security_file_scan_upload")
        if uploaded is not None:
            raw = uploaded.getvalue()
            try:
                scan_result = inspect_upload(uploaded.name, raw, uploaded.type or "")
                scan = pd.DataFrame([
                    {"Check":"SHA-256","Status":"PASS","Evidence":scan_result["sha256"]},
                    {"Check":"File size","Status":"PASS" if scan_result["bytes"] <= 50_000_000 else "FAIL","Evidence":str(f"{scan_result['bytes']:,} bytes")},
                    {"Check":"Upload safety","Status":"PASS" if scan_result["safe"] else "FAIL","Evidence":"; ".join(scan_result["reasons"]) or "Extension/container/signature checks passed"},
                ])
                st.session_state["security_file_scan_df"] = scan
                st.dataframe(scan, use_container_width=True, hide_index=True)
                if not scan_result["safe"]:
                    st.error("File rejected by the secure upload gate.")
            except Exception as exc:
                st.error("Secure upload scan failed: " + str(exc))

    st.markdown("### 🔐 Enterprise Security Posture")
    st.dataframe(posture, use_container_width=True, hide_index=True)
    maturity = security_maturity_status(username, workspace)
    st.markdown("### 🛡️ Security Control Maturity")
    st.dataframe(maturity, use_container_width=True, hide_index=True)
    gate = security_access_check(username, "connector_sync", workspace, require_approval=False)
    message = "Allowed" if gate["allowed"] else "Blocked"
    if gate["reasons"]:
        message += " · " + " ".join(gate["reasons"])
    st.caption("Current connector-sync authorization: " + message)
    configured = int(maturity["State"].isin(["Verified","Connected","Configured"]).sum()) if not maturity.empty else 0
    c1, c2 = st.columns(2)
    c1.metric("Controls configured / verified", f"{configured}/{len(maturity)}")
    c2.metric("Sensitive session keys", f"{sum(1 for key in st.session_state.keys() if re.search(r'password|token|secret|otp|payment', str(key), re.I)):,}")
    st.caption("SSO/OIDC and MFA remain provider/session dependent. Secret values are never displayed or stored in connector health records.")
    _render_universal_viz("Enterprise Security & Governance", "enterprise_security_posture_df")


# ---------------------------------------------------------------------------
# Cloud persistence + collaboration
# ---------------------------------------------------------------------------

def artifact_fingerprint(value: Any) -> str:
    if isinstance(value, pd.DataFrame):
        raw = value.to_csv(index=False).encode("utf-8")
    else:
        raw = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def record_artifact(kind: str, name: str, value: Any, source_module: str, owner: str = "unknown", reference: str = "") -> dict[str, Any]:
    entry = {
        "artifact_id": "ART-" + hashlib.sha1(f"{owner}|{kind}|{name}|{_now()}".encode()).hexdigest()[:12].upper(),
        "kind": str(kind),
        "name": str(name),
        "source_module": str(source_module),
        "reference": str(reference),
        "sha256": artifact_fingerprint(value),
        "rows": int(len(value)) if isinstance(value, pd.DataFrame) else None,
        "columns": int(len(value.columns)) if isinstance(value, pd.DataFrame) else None,
        "created_at": _now(),
        "owner": owner,
    }
    catalog = st.session_state.setdefault("shoir_artifact_catalog", [])
    same = next(
        (
            item for item in catalog
            if item.get("kind") == entry["kind"]
            and item.get("name") == entry["name"]
            and item.get("source_module") == entry["source_module"]
            and item.get("sha256") == entry["sha256"]
        ),
        None,
    )
    if same is not None:
        return same
    catalog.insert(0, entry)
    st.session_state["shoir_artifact_catalog"] = catalog[:500]
    return entry


def render_persistence_extension(username: str, show_controls: bool = True) -> None:
    from durable_account_store import durable_backend_configured
    from workspace_persistence import SAVE_STATUS, save_user_workspace
    from workspace_recovery import reload_saved_workspace
    st.markdown("### ☁️ Durable Workspace & Artifact Journal")
    cloud_ready = bool(durable_backend_configured())
    catalog = st.session_state.get("shoir_artifact_catalog", [])
    save_status = st.session_state.get(SAVE_STATUS) or {}
    last_saved = str(save_status.get("last_saved_at") or "")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Managed persistence", "Configured" if cloud_ready else "Not configured")
    c2.metric("Artifact records", f"{len(catalog):,}")
    c3.metric("Owner", username or "unknown")
    c4.metric("Last confirmed save", f"{last_saved[11:16]} UTC" if last_saved else "None yet")
    if show_controls:
        save_col, restore_col = st.columns(2)
        with save_col:
            if st.button("💾 Save workspace now", type="primary", use_container_width=True, key="enterprise_persistence_save"):
                if save_user_workspace(username, st.session_state):
                    st.success("Workspace saved." if cloud_ready else "Workspace saved on this server only. It is lost when the app restarts.")
                else:
                    reason = (st.session_state.get(SAVE_STATUS) or {}).get("message") or "The storage service did not confirm the save."
                    st.error(f"Not saved. {reason}")
        with restore_col:
            st.button("🔄 Restore saved workspace", use_container_width=True, key="enterprise_persistence_restore",
                      on_click=reload_saved_workspace, help="Replaces what is on this screen with the last saved version.")
    if catalog:
        st.dataframe(pd.DataFrame(catalog), use_container_width=True, hide_index=True)
    st.caption("Workspace state, including module datasets/results and artifact metadata, follows the configured persistence path. Exported binary files are represented by provenance/hash metadata unless separately stored in a connected file/object store.")


def render_collaboration_extension(username: str) -> None:
    from shoir_enterprise_layer import add_collaboration_item, collaboration_frame

    workspace = str(
        st.session_state.get("shoir_workspace_name")
        or st.session_state.get("workspace")
        or st.session_state.get("active_workspace_name")
        or "default"
    )
    st.markdown("### 👥 Engineering Collaboration Board")
    users = st.session_state.get("workspace_users", [])
    users_df = _df(users)
    if users_df.empty:
        users_df = pd.DataFrame({"User": [username], "Role": ["Owner"]})
    st.session_state["collaboration_roster_df"] = users_df

    with st.expander("Comments · Mentions · Assignments · Reviewers", expanded=False):
        comment = st.text_area("Comment", key="collab_comment_text")
        mention = st.text_input("Mention", placeholder="@Engineer or @Manager", key="collab_mention_text")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            if st.button("💬 Add comment", use_container_width=True, key="collab_add_comment"):
                if comment.strip():
                    iid = add_collaboration_item(username, "Comment", comment.strip(), "Engineering comment", workspace=workspace)
                    st.success(f"Comment saved · {iid}")
        with c2:
            if st.button("🔔 Add mention", use_container_width=True, key="collab_add_mention"):
                if mention.strip():
                    iid = add_collaboration_item(username, "Mention", mention.strip(), "Workspace mention", workspace=workspace)
                    st.success(f"Mention saved · {iid}")
        with c3:
            assignee = st.selectbox("Assignee", users_df.iloc[:, 0].astype(str).tolist(), key="collab_assignee")
            if st.button("📌 Assign review", use_container_width=True, key="collab_assign"):
                iid = add_collaboration_item(
                    username, "Assignment", "Review assigned", "Engineering review",
                    assignee=assignee, status="Pending", workspace=workspace,
                )
                st.success(f"Assignment saved · {iid}")
        with c4:
            reviewer = st.text_input("Reviewer role", "Engineering Manager", key="collab_reviewer_role")
            if st.button("🧑‍⚖️ Add reviewer", use_container_width=True, key="collab_reviewer"):
                iid = add_collaboration_item(
                    username, "Reviewer", "Reviewer role added", "Engineering review",
                    reviewer=reviewer, status="Pending", workspace=workspace,
                )
                st.success(f"Reviewer saved · {iid}")

    persisted = collaboration_frame(username, workspace)
    if not persisted.empty:
        st.markdown("#### Persisted collaboration activity")
        st.dataframe(persisted, use_container_width=True, hide_index=True)
        st.session_state["collaboration_assignment_df"] = persisted.copy(deep=True)
        _render_universal_viz("Team Workspaces & RBAC", "collaboration_assignment_df")
    else:
        st.info("No persisted collaboration items exist in this workspace yet.")



# ---------------------------------------------------------------------------
# Research Studio + Reporting
# ---------------------------------------------------------------------------

def _latex_escape(text: str) -> str:
    replacements = {
        "\\": "\\textbackslash{}",
        "&": "\\&",
        "%": "\\%",
        "_": "\\_",
        "#": "\\#",
        "{": "\\{",
        "}": "\\}",
    }
    return "".join(replacements.get(char, char) for char in str(text or ""))


def build_research_manuscript(
    protocol: Mapping[str, Any],
    citations: pd.DataFrame,
    results_tables: Sequence[tuple[str, pd.DataFrame]],
    username: str,
) -> tuple[str, str]:
    """Generate an evidence-bounded manuscript scaffold in Markdown and LaTeX."""
    protocol = dict(protocol or {})
    title = str(protocol.get("title") or protocol.get("research_question") or "Shoir-IE Engineering Study").strip()

    md_lines = [
        f"# {title}",
        "",
        "## Abstract",
        f"**Objective:** {protocol.get('objective') or '[not recorded]'}",
        f"**Research question:** {protocol.get('research_question') or '[not recorded]'}",
        f"**Hypothesis:** {protocol.get('hypothesis') or '[not recorded]'}",
        "",
        "## Methods",
        f"- Methodology: {protocol.get('methodology') or '[not recorded]'}",
        f"- Primary endpoint: {protocol.get('primary_endpoint') or '[not recorded]'}",
        f"- Sample size: {protocol.get('sample_size') if protocol.get('sample_size') is not None else '[not recorded]'}",
        f"- Replications: {protocol.get('replications') if protocol.get('replications') is not None else '[not recorded]'}",
        f"- Alpha: {protocol.get('alpha') if protocol.get('alpha') is not None else '[not recorded]'}",
        f"- Confidence level: {protocol.get('confidence_level') if protocol.get('confidence_level') is not None else '[not recorded]'}",
        f"- Random seed: {protocol.get('random_seed') if protocol.get('random_seed') is not None else '[not recorded]'}",
        "",
        "## Results",
    ]

    has_results = False
    for name, frame in results_tables:
        if isinstance(frame, pd.DataFrame) and not frame.empty:
            has_results = True
            md_lines.append(f"### {name}")
            md_lines.append(frame.head(50).to_html(index=False))
            md_lines.append("")
    if not has_results:
        md_lines.append("[No verified result table is currently recorded.]")

    md_lines.extend([
        "",
        "## Discussion",
        "[Interpret the observed results, uncertainty, practical implications, and competing explanations using only the recorded evidence.]",
        "",
        "## Limitations",
        "- Confirm all assumptions, exclusions, data-quality findings, and validation limitations before submission.",
        "",
        "## Reproducibility",
        f"- Study owner: {username}",
        f"- Protocol hash: {protocol.get('protocol_hash') or '[not recorded]'}",
        "- Include the supplementary evidence bundle and provenance manifest with the manuscript.",
        "",
        "## References",
    ])

    if isinstance(citations, pd.DataFrame) and not citations.empty:
        for _, row in citations.iterrows():
            citation = str(row.get("Citation", "")).strip()
            locator = str(row.get("DOI / URL", "")).strip()
            combined = citation or locator
            if combined:
                md_lines.append(f"- {combined}")
    if len(md_lines) == 0:
        md_lines.append("[No citation records]")

    latex_title = _latex_escape(title)
    latex_lines = [
        "\\documentclass{article}",
        "\\usepackage[margin=1in]{geometry}",
        "\\begin{document}",
        f"\\section*{{{latex_title}}}",
        f"\\textbf{{Objective:}} {_latex_escape(protocol.get('objective') or '[not recorded]')}\\par",
        f"\\textbf{{Research question:}} {_latex_escape(protocol.get('research_question') or '[not recorded]')}\\par",
        f"\\textbf{{Hypothesis:}} {_latex_escape(protocol.get('hypothesis') or '[not recorded]')}",
        "\\section*{Methods}",
        "\\begin{itemize}",
        f"\\item Methodology: {_latex_escape(protocol.get('methodology') or '[not recorded]')}",
        f"\\item Primary endpoint: {_latex_escape(protocol.get('primary_endpoint') or '[not recorded]')}",
        f"\\item Replications: {_latex_escape(protocol.get('replications') if protocol.get('replications') is not None else '[not recorded]')}",
        "\\end{itemize}",
        "\\section*{Results}",
        "Insert verified study tables and exact exported figures from the supplementary evidence bundle.",
        "\\section*{Discussion}",
        "Interpret only the recorded evidence and documented limitations.",
        "\\section*{Reproducibility}",
        f"Study owner: {_latex_escape(username)}. Protocol hash: {_latex_escape(protocol.get('protocol_hash') or '[not recorded]')}.",
        "\\end{document}",
    ]

    return "\n".join(md_lines) + "\n", "\n".join(latex_lines) + "\n"


def render_research_extension(username: str) -> None:
    st.markdown("### 📝 Research Studio Integration")
    st.caption("Protocol → hypothesis → run tracking → citations → results → manuscript/supplementary evidence.")
    proto = st.session_state.get("research_protocol") or st.session_state.get("current_research_protocol") or {}
    if not proto:
        try:
            from industrial_experience import load_research_protocol
            study_id = st.session_state.get("sx_research_study_id") or st.session_state.get("active_research_study_id")
            if study_id:
                proto = load_research_protocol(str(study_id), username) or {}
        except Exception:
            proto = {}
    if isinstance(proto, dict) and proto:
        pcols = st.columns(4)
        pcols[0].metric("Hypothesis", "Defined" if proto.get("hypothesis") else "Missing")
        pcols[1].metric("Primary endpoint", "Defined" if proto.get("primary_endpoint") else "Missing")
        pcols[2].metric("Replications", proto.get("replications", "—"))
        pcols[3].metric("Protocol lock", "Locked" if proto.get("protocol_locked") else "Draft")
    with st.expander("📚 Citations & supplementary evidence", expanded=False):
        citations = keeping_editor(
            st.session_state.setdefault(
                "research_citations_df",
                pd.DataFrame({"Citation": [""], "Role": ["Background"], "DOI / URL": [""], "Notes": [""]}),
            ),
            num_rows="dynamic", use_container_width=True, key="research_citations_editor",
        )
        files = keeping_editor(
            st.session_state.setdefault(
                "research_supplementary_df",
                pd.DataFrame({"File": ["results.csv", "figures/", "protocol.json"], "Purpose": ["Results", "Figures", "Protocol"]}),
            ),
            num_rows="dynamic", use_container_width=True, key="research_supplementary_editor",
        )
        st.session_state["research_citations_df"] = citations.copy(deep=True)
        st.session_state["research_supplementary_df"] = files.copy(deep=True)
        if st.button("🧾 Create manuscript evidence manifest", use_container_width=True, key="research_manifest"):
            manifest = {
                "generated_at": _now(),
                "owner": username,
                "protocol": proto,
                "citations": citations.to_dict("records"),
                "supplementary": files.to_dict("records"),
                "artifact_catalog": st.session_state.get("shoir_artifact_catalog", []),
            }
            st.session_state["research_manuscript_manifest"] = manifest
            st.success("Research manuscript evidence manifest staged.")
        manifest = st.session_state.get("research_manuscript_manifest")
        if isinstance(manifest, dict):
            st.download_button("📥 Download research manifest", json.dumps(manifest, indent=2, default=str).encode(), "shoir_ie_research_manifest.json", "application/json", use_container_width=True)

        protocol_for_paper = proto if isinstance(proto, dict) else {}
        result_tables = []
        for key in [
            "experiment_results", "experiment_factorial_effects", "experiment_mc_results",
            "experiment_bootstrap_results", "experiment_sensitivity_results",
            "experiment_engine_effects_df", "experiment_engine_mc_samples",
            "experiment_engine_bootstrap_df", "experiment_engine_sensitivity_df",
            "experiment_engine_replication_df",
        ]:
            frame = _df(st.session_state.get(key))
            if not frame.empty:
                result_tables.append((key.replace("_", " ").title(), frame))
        st.markdown("#### 📝 Manuscript & Supplementary Package")
        st.caption("Generates a reproducible manuscript scaffold from the recorded protocol and observed result tables. Missing findings stay marked as gaps.")
        if st.button("✍️ Generate manuscript draft", use_container_width=True, key="research_generate_manuscript"):
            md, tex = build_research_manuscript(protocol_for_paper, citations, result_tables, username)
            st.session_state["research_manuscript_md"] = md
            st.session_state["research_manuscript_tex"] = tex
            st.success("Manuscript scaffold generated from the recorded evidence.")
        md = st.session_state.get("research_manuscript_md")
        tex = st.session_state.get("research_manuscript_tex")
        if isinstance(md, str) and md:
            st.download_button("📄 Download manuscript (Markdown)", md.encode("utf-8"), "shoir_ie_manuscript.md", "text/markdown", use_container_width=True, key="research_md_download")
        if isinstance(tex, str) and tex:
            st.download_button("📐 Download manuscript scaffold (LaTeX)", tex.encode("utf-8"), "shoir_ie_manuscript.tex", "text/x-tex", use_container_width=True, key="research_tex_download")
    _render_universal_viz("Experiment Lab", None)


def build_provenance_manifest(module: str, tables: Sequence[tuple[str, pd.DataFrame]], owner: str) -> dict[str, Any]:
    return {
        "schema_version": "2.0",
        "module": module,
        "owner": owner,
        "generated_at": _now(),
        "tables": [
            {
                "name": name,
                "rows": int(len(df)) if isinstance(df, pd.DataFrame) else 0,
                "columns": int(len(df.columns)) if isinstance(df, pd.DataFrame) else 0,
                "sha256": artifact_fingerprint(df),
            }
            for name, df in tables
            if isinstance(df, pd.DataFrame)
        ],
        "chart": st.session_state.get("liveviz_last_chart_config_" + hashlib.sha1(str(module).encode()).hexdigest()[:12], {}),
    }


def render_reporting_extension(module: str, tables: Sequence[tuple[str, pd.DataFrame]], username: str) -> None:
    manifest = build_provenance_manifest(module, tables, username)
    st.session_state["report_provenance_manifest"] = manifest
    with st.expander("📑 Provenance & exact-graph export manifest", expanded=False):
        st.json(manifest)
        st.caption("The existing Excel/PDF/PowerPoint export actions should receive the same figure object used by the module. This manifest records the source hashes and the exact chart configuration used for reconstruction.")
        st.download_button("📥 Download provenance manifest", json.dumps(manifest, indent=2, default=str).encode(), f"shoir_ie_{re.sub(r'[^A-Za-z0-9]+','_',module).lower()}_provenance.json", "application/json", use_container_width=True)
    _render_universal_viz(module, None)


# ---------------------------------------------------------------------------
# Data Intelligence
# ---------------------------------------------------------------------------

_UNIT_RE = re.compile(r"(kg|g|mg|lb|ton|t|m|km|cm|mm|l|ml|m3|m²|m2|s|sec|min|hr|h|day|days|%)\s*(?:\)|\])?$", re.I)


def infer_data_intelligence(df: pd.DataFrame, previous: pd.DataFrame | None = None) -> pd.DataFrame:
    from shoir_series_identity import fenced_outliers, not_checked_text  # That module needs this one.
    from shoir_table_checks import different_values

    d = _df(df)
    outside, unknown_series = fenced_outliers(d)
    rows = []
    for position, col in enumerate(d.columns):
        name = str(col)
        lower = name.lower()
        unit = ""
        m = _UNIT_RE.search(name)
        if m:
            unit = m.group(1)
        series = d.iloc[:, position]
        parsed_date = pd.to_datetime(series, errors="coerce") if series.dtype == object else series
        date_like = bool(pd.api.types.is_datetime64_any_dtype(series) or (len(series.dropna()) >= 5 and parsed_date.notna().mean() >= 0.8))
        unique_ratio = float(different_values(series) / max(1, len(series)))
        numeric = pd.api.types.is_numeric_dtype(series)
        outliers = outside.get(str(col), None if str(col) in unknown_series else 0)  # Blank: not checked.
        id_like = bool(re.search(r"(^id$|_id$|id_|identifier|code$|sku|asset|order|wo)", lower))
        drift = np.nan
        if isinstance(previous, pd.DataFrame) and col in previous.columns and numeric:
            old = pd.to_numeric(previous[col], errors="coerce").dropna()
            new = pd.to_numeric(series, errors="coerce").dropna()
            if len(old) >= 10 and len(new) >= 10 and old.std(ddof=1) > 0 and new.std(ddof=1) > 0:
                # A change in percent has no meaning when the earlier values cancel out to almost zero.
                drift = float((new.mean() - old.mean()) / abs(old.mean()) * 100) if abs(old.mean()) > 0.05 * old.abs().mean() else np.nan
        rows.append({
            "Column": name,
            "Type": str(series.dtype),
            "Numeric": numeric,
            "Date-like": date_like,
            "ID-like": id_like,
            "Inferred Unit": unit or "Unspecified",
            "Missing %": float(series.isna().mean() * 100),
            "Unique %": unique_ratio * 100,
            "Outliers": outliers,
            "Drift % vs prior": drift,
        })
    out = pd.DataFrame(rows)
    out.attrs["not_checked"] = not_checked_text(unknown_series)
    return out


def render_data_intelligence_extension(module: str, df: pd.DataFrame, previous: pd.DataFrame | None = None) -> None:
    intel = infer_data_intelligence(df, previous)
    st.session_state[f"data_intelligence_{hashlib.sha1(str(module).encode()).hexdigest()[:10]}"] = intel
    st.markdown("### 🔍 Data Intelligence")
    if intel.empty:
        st.info("No table is available for schema intelligence.")
        return
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Fields profiled", f"{len(intel):,}")
    c2.metric("ID-like fields", f"{int(intel['ID-like'].sum()):,}")
    c3.metric("Date-like fields", f"{int(intel['Date-like'].sum()):,}")
    c4.metric("Total outliers", f"{int(intel['Outliers'].sum()):,}" if intel.loc[intel["Numeric"], "Outliers"].notna().any() else "n/a")
    if intel.attrs.get("not_checked"):
        st.warning(intel.attrs["not_checked"])
    st.dataframe(intel, use_container_width=True, hide_index=True)
    _render_universal_viz(module, f"data_intelligence_{hashlib.sha1(str(module).encode()).hexdigest()[:10]}")


# ---------------------------------------------------------------------------
# Knowledge Layer
# ---------------------------------------------------------------------------

def _extract_upload_text(uploaded: Any) -> str:
    name = str(getattr(uploaded, "name", "")).lower()
    raw = uploaded.getvalue()
    if name.endswith((".txt", ".md", ".csv")):
        try:
            return raw.decode("utf-8", errors="ignore")
        except Exception:
            return str(raw[:10000])
    if name.endswith(".xlsx"):
        try:
            book = pd.ExcelFile(io.BytesIO(raw))
            chunks = []
            for sheet in book.sheet_names[:10]:
                frame = pd.read_excel(book, sheet_name=sheet)
                left_out = f"[Only the first 100 of {len(frame):,} rows are included.]\n" if len(frame) > 100 else ""
                chunks.append(f"## {sheet}\n{left_out}{frame.head(100).to_csv(index=False)}")
            if len(book.sheet_names) > 10:
                chunks.append(f"[Only the first 10 of {len(book.sheet_names)} sheets are included.]")
            return "\n".join(chunks)
        except Exception:
            return ""
    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:30])
            return text + (f"\n[Only the first 30 of {len(reader.pages)} pages are included.]" if len(reader.pages) > 30 else "")
        except Exception:
            return ""
    if name.endswith(".docx"):
        try:
            from docx import Document
            doc = Document(io.BytesIO(raw))
            return "\n".join(p.text for p in doc.paragraphs)
        except Exception:
            return ""
    return ""


def knowledge_context(query: str = "", max_chars: int = 6000) -> str:
    sources = st.session_state.get("shoir_knowledge_sources", [])
    if not sources:
        return ""
    q_terms = [x for x in re.findall(r"[a-z0-9_]+", str(query).lower()) if len(x) >= 3]
    ranked = []
    for src in sources:
        text = str(src.get("text", ""))
        lower = text.lower()
        score = sum(lower.count(term) for term in q_terms) if q_terms else 0
        ranked.append((score, src))
    ranked.sort(key=lambda x: (-x[0], str(x[1].get("name", ""))))
    blocks = []
    remaining = max_chars
    for score, src in ranked:
        body = str(src.get("text", ""))[:max(0, remaining - 300)]
        if not body:
            continue
        blocks.append(f"[Knowledge source: {src.get('name','unknown')}; relevance={score}]\n{body}")
        remaining -= len(body) + 120
        if remaining <= 0:
            break
    return "\n\n".join(blocks)


def render_knowledge_extension(username: str = "unknown") -> None:
    st.markdown("### 📚 Industrial Knowledge Layer")
    st.caption("Upload SOPs, manuals, standards notes and company guidance. Sources are hashed, stored in workspace state, and made available as evidence context to Copilot.")
    up = st.file_uploader("Upload knowledge source", type=["txt", "md", "csv", "xlsx", "pdf", "docx"], key="knowledge_layer_upload")
    sources = st.session_state.setdefault("shoir_knowledge_sources", [])
    st.session_state.setdefault("knowledge_registry_df", pd.DataFrame(columns=["Source","SHA-256","Owner","Uploaded","Characters"]))
    if up is not None:
        signature = hashlib.sha256(up.getvalue()).hexdigest()
        if not any(x.get("sha256") == signature for x in sources):
            extracted = _extract_upload_text(up)
            if extracted:
                sources.insert(0, {
                    "name": up.name,
                    "sha256": signature,
                    "owner": username,
                    "uploaded_at": _now(),
                    "text": extracted[:200000],
                })
                record_artifact("Knowledge", up.name, extracted, "AI Copilot", username, "shoir_knowledge_sources")
                st.success(f"Knowledge source added: {up.name}")
            else:
                st.warning("The file was accepted but no extractable text was found.")
    if sources:
        table = pd.DataFrame([{
            "Source": x.get("name"),
            "SHA-256": x.get("sha256", "")[:16] + "…",
            "Owner": x.get("owner"),
            "Uploaded": x.get("uploaded_at"),
            "Characters": len(str(x.get("text", ""))),
        } for x in sources])
        st.session_state["knowledge_registry_df"] = table.copy(deep=True)
        st.dataframe(table, use_container_width=True, hide_index=True)
        query = st.text_input("Knowledge search", key="knowledge_layer_query")
        if query:
            ctx = knowledge_context(query, 3500)
            st.text_area("Copilot context preview", ctx, height=180, disabled=True)
    _render_universal_viz("AI Copilot", None)


# ---------------------------------------------------------------------------
# Model registry, jobs, real-time monitoring, economics, sustainability,
# human factors and geospatial integration layers
# ---------------------------------------------------------------------------

def render_model_registry_extension(username: str = "unknown") -> None:
    st.markdown("### 🧬 Model Reproducibility Layer")
    st.caption("Adds solver-version and result-hash governance to the existing Model Registry without replacing its current records.")
    registry = st.session_state.get("model_registry_df", pd.DataFrame())
    reg = _df(registry)
    c1, c2, c3 = st.columns(3)
    model_version = c1.text_input("Model version", "1.1.0", key="model_ext_version")
    solver_version = c2.text_input("Solver / runtime version", "CBC / HiGHS / SciPy", key="model_ext_solver")
    result_ref = c3.text_input("Result reference", "current workspace result", key="model_ext_result_ref")
    if st.button("🧬 Record reproducibility snapshot", use_container_width=True, key="model_ext_record"):
        entry = {
            "Model Version": model_version.strip(),
            "Solver Version": solver_version.strip(),
            "Result Reference": result_ref.strip(),
            "Data Hash": artifact_fingerprint(reg) if not reg.empty else "",
            "Recorded By": username,
            "Recorded At": _now(),
        }
        catalog = st.session_state.setdefault("model_reproducibility_catalog", [])
        catalog.insert(0, entry)
        st.session_state["model_reproducibility_catalog"] = catalog[:200]
        record_artifact("Model Snapshot", model_version, entry, "Engineering Model Registry", username, "model_reproducibility_catalog")
        st.success("Reproducibility snapshot recorded.")
    data = pd.DataFrame(st.session_state.get("model_reproducibility_catalog", []))
    if not data.empty:
        st.dataframe(data, use_container_width=True, hide_index=True)
    _render_universal_viz("Engineering Model Registry", "model_registry_governance_df")


def render_jobs_extension(username: str = "unknown", module: str = "Industrial Simulation Lab") -> None:
    from shoir_enterprise_layer import create_job_record, update_job_record, list_jobs, request_job_action

    workspace = str(st.session_state.get("shoir_workspace_name") or st.session_state.get("workspace") or st.session_state.get("active_workspace_name") or "default")
    st.markdown("### 🕐 Engineering Job Control")
    st.caption("Single enterprise job registry for queued/running/completed work with cooperative pause, cancel and retry controls.")
    with st.expander("Create / control job", expanded=False):
        job_type = st.selectbox("Job type", ["Simulation","Optimization","Forecast","Report","Data profiling","Connector sync"], key=f"job_ext_type_{module}")
        payload_text = st.text_area("Job payload JSON", '{"priority":"standard","requested_by":"operator"}', key=f"job_ext_payload_{module}")
        if st.button("➕ Queue job", use_container_width=True, key=f"job_ext_queue_{module}"):
            try:
                payload = json.loads(payload_text)
            except Exception:
                payload = {"raw_payload": payload_text}
            jid = create_job_record(username, module, job_type, payload, workspace)
            st.session_state["job_ext_active"] = jid
            st.success(f"Queued {jid}")
        jobs = list_jobs(username, workspace, 200)
        active = st.session_state.get("job_ext_active")
        if active and not jobs.empty and active in set(jobs["job_id"].astype(str)):
            row = jobs.loc[jobs["job_id"].astype(str).eq(str(active))].iloc[0]
            st.dataframe(pd.DataFrame([row.to_dict()]), use_container_width=True, hide_index=True)
            a1, a2, a3, a4 = st.columns(4)
            if a1.button("▶ Run", use_container_width=True, key=f"job_ext_run_{module}"):
                update_job_record(username, active, status="Running", progress=max(1.0, float(row["progress"])), message="Operator requested start.", workspace=workspace)
                st.rerun()
            if a2.button("⏸ Pause", use_container_width=True, key=f"job_ext_pause_{module}"):
                request_job_action(username, active, "pause", workspace)
                st.rerun()
            if a3.button("⏹ Cancel", use_container_width=True, key=f"job_ext_cancel_{module}"):
                request_job_action(username, active, "cancel", workspace)
                st.rerun()
            if a4.button("↻ Retry", use_container_width=True, key=f"job_ext_retry_{module}"):
                request_job_action(username, active, "retry", workspace)
                st.rerun()
        elif not jobs.empty:
            st.selectbox("Select job", jobs["job_id"].astype(str).tolist(), key=f"job_ext_select_{module}")
            selected = st.session_state.get(f"job_ext_select_{module}")
            if selected:
                st.session_state["job_ext_active"] = selected

    jobs = list_jobs(username, workspace, 200)
    if not jobs.empty:
        st.dataframe(jobs, use_container_width=True, hide_index=True)
        st.session_state["enterprise_job_history_df"] = jobs.copy(deep=True)
        st.session_state["job_history_df"] = jobs.copy(deep=True)
        _render_universal_viz(module, "enterprise_job_history_df")
    else:
        st.info("No enterprise jobs have been queued in this workspace.")



ANOMALY_MIN_READINGS = 10
ANOMALY_LIMIT = 3.5
_NAME_ENDINGS = ("", " id", " name", " tag", " code", " number", " no")
_ID_ENDINGS = ("id", "tag", "code", "number", "no")  # Compact form: what a heading must end in to be an identifier.


def _compact(column: Any) -> str:
    """A heading without case, spaces or punctuation: "Machine No.", "Machine #", "machine_no" and "MACHINENO" agree."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(column).replace("#", " number "))  # "ProductID" is "Product ID".
    return re.sub(r"[^a-z0-9]", "", spaced.casefold())


def _names(bases: Sequence[str], endings: Sequence[str] = _NAME_ENDINGS, plurals: Sequence[str] = ()) -> frozenset[str]:
    return frozenset({_compact(base + ending) for base in bases for ending in endings} | {_compact(p) for p in plurals})


_ITEM_WORDS = (
    "asset", "machine", "equipment", "sensor", "device", "product", "sku", "item", "part", "material", "supplier", "vendor", "category", "model",
    "warehouse", "operator", "department", "shift", "batch", "pump", "tool", "robot", "resource", "crew", "team", "zone", "area", "location",
    "region", "store", "customer", "group", "division", "branch", "market", "worker", "employee", "vehicle", "truck", "tank", "valve", "motor",
    "fan", "conveyor", "product type", "item category", "material group", "customer segment", "product segment", "article", "client", "project",
    "process", "factory", "facility", "variant", "brand", "channel", "family", "product family", "segment", "press", "furnace", "compressor",
)


def _plural(word: str) -> str:
    if word.endswith("y"):
        return word[:-1] + "ies"
    return word + ("es" if word.endswith(("s", "x", "ch", "sh")) else "s")


_PLURAL_NAMES = frozenset(_compact(_plural(word)) for word in _ITEM_WORDS)  # "Parts", "Customers": counts when they hold numbers.
_EQUIPMENT_WORDS = tuple(_compact(w) for w in (
    "machine", "asset", "equipment", "sensor", "device", "pump", "motor", "tank", "valve", "fan", "compressor", "conveyor", "robot",
    "press", "furnace", "vehicle", "truck", "station", "workstation",
))
# Headings that name one machine or site by its name or id: "Machine", "Station Name", "Asset Tag", "Site". Not a type or a description.
_EQUIPMENT_HEADINGS = frozenset(w + end for w in (*_EQUIPMENT_WORDS, "site", "plant") for end in ("", "s", "name", "names", *_ID_ENDINGS))


_SERIES_COLUMNS = (
    _names(_ITEM_WORDS, (*_NAME_ENDINGS, " names", " type", " description", " family", " group"), plurals=tuple(_plural(word) for word in _ITEM_WORDS)),
    _names(("metric", "type", "measure", "parameter", "signal", "tag"), (" name", " id", " code")) | _names(("metric", "type", "measure", "parameter", "signal", "tag"), ("",)),
    _names(("station", "workstation", "work center", "work centre", "workcell", "cell", "node", "line", "production line", "product line", "product group"),
           plurals=("stations", "lines")),
    _names(("site", "plant"), ("", " id", " name", " code", " number", " no")),
    _names(("unit", "uom", "unit of measure"), ("",)),  # The same metric in two units is two series.
)


def _is_whole_numbers(values: pd.Series) -> bool:
    numbers = pd.to_numeric(values, errors="coerce").dropna()
    return bool(len(numbers)) and bool(np.isfinite(numbers).all()) and bool((numbers % 1 == 0).all())


def _code_like(values: pd.Series) -> bool:
    """Text is a name. A number is a code only when it is whole and repeats (a few codes over many rows)."""
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return True
    return _is_whole_numbers(values) and values.nunique() * 2 <= values.notna().sum()


def _repeats_like_codes(values: pd.Series) -> bool:
    """Whether whole numbers come back the way codes do: at most about half (60%) of the rows hold a different number."""
    return _is_whole_numbers(values) and values.nunique() * 10 <= values.notna().sum() * 6


# Whole numbers under these headings are codes of a machine or product. Under any other heading of the groups (a "Parts" count,
# a "Sensor" reading, "Units") they are measurements, unless the heading ends in id, code, number, no or tag.
_NUMERIC_NAME_HEADINGS = _names(("asset", "machine", "equipment", "device", "product", "sku", "supplier", "vendor", "category", "station", "workstation",
                                 "work center", "work centre", "workcell", "cell", "node", "line", "production line", "product line", "product group",
                                 "site", "plant", "unit", "pump", "robot", "vehicle", "truck", "tank", "valve", "motor", "fan", "conveyor", "warehouse", "store"), ("",))


def _is_name(column: Any, values: pd.Series) -> bool:
    """Whether the values under a series-like heading name the series, as opposed to being measured or counted.

    Text names. Fractional numbers are readings. Whole numbers under a plural heading ("Parts") are counts. Under a heading
    that ends in id, code, number, no or tag, or names a product or place, they are codes however often they repeat. Under a
    heading that names equipment or a site ("Fan", "Machine") they are codes when they repeat like codes, and otherwise
    readings such as a speed. Under any other heading ("Sensor", "Shift") repeating whole numbers are taken as codes too: the choice that never mixes series.
    """
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return True
    if not _is_whole_numbers(values):
        return False
    name = _compact(column)
    if name in _PLURAL_NAMES:
        return False
    if name.endswith(_ID_ENDINGS):
        return True
    if name in _NUMERIC_NAME_HEADINGS:
        return name not in _EQUIPMENT_HEADINGS or _repeats_like_codes(values)
    return _code_like(values)


def is_unclear_name(column: Any) -> bool:
    """A heading under which whole numbers might be codes or readings ("Sensor", "Shift"), so a note is due when they were used as names."""
    name = _compact(column)
    return not (name.endswith(_ID_ENDINGS) or name in _NUMERIC_NAME_HEADINGS or name in _PLURAL_NAMES)


def is_series_column(column: Any, values: pd.Series | None = None) -> bool:
    """Whether a column names the asset, metric, place or unit of a reading, and so is not itself a reading.

    Given the values, a numeric column of measured (fractional or never repeating) numbers under such a heading, for
    example "Sensor" holding 10.2, 9.8 ..., is a reading and not a name.
    """
    if _compact(column) not in set().union(*_SERIES_COLUMNS):
        return False
    return values is None or _is_name(column, values)


def is_identifier_heading(column: Any) -> bool:
    """Headings that end in id, code, number, no or tag name an item: their numbers are never measurements."""
    return _compact(column).endswith(_ID_ENDINGS) and is_series_column(column)


def _column_name(column: Any) -> str:  # Kept for callers that compare plain headings.
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(column))
    return re.sub(r"[\s_]+", " ", spaced).strip().casefold()


def _names_as_text(values: pd.Series) -> pd.Series:
    """The names of a column, one text per name: "Pump A" and "pump  a" are one machine, shown as it was first written.

    A blank name is a series of its own, "(blank)": its rows are neither lost nor mixed in.
    """
    cells = values.astype(object)
    keys = cells.map(series_key)
    first = ~keys.duplicated()
    shown = dict(zip(keys[first], cells[first].map(shown_name)))
    return keys.map(shown).astype(object)


def _detected_series(df: pd.DataFrame, exclude: Sequence[Any] = ()) -> list[tuple[Any, pd.Series]]:
    """The columns that name the series, found by their heading, each with its names as text."""
    found = []
    for names in _SERIES_COLUMNS:
        for position, column in enumerate(df.columns):
            if _compact(column) not in names or column in exclude:
                continue
            values = df.iloc[:, position]
            if not _is_name(column, values):
                continue  # Measured or counted numbers under such a heading are readings, not names.
            text = _names_as_text(values)
            if text.nunique() < 2:
                continue
            # A heading whose values are mostly different on every row names the row (a serial number, a batch or sample
            # label), not a series. Text that names equipment or a site ("Machine", "Asset Tag", "Site") is the exception: a table
            # of machines with one reading each leaves every machine with too few readings to judge, which is said, instead of
            # judging the machines against one another. Numbers under those headings must repeat like codes to be names.
            equipment = _compact(column) in _EQUIPMENT_HEADINGS
            numeric = pd.api.types.is_numeric_dtype(values) and not pd.api.types.is_bool_dtype(values)
            if equipment and numeric and not _repeats_like_codes(values):
                continue
            if not (equipment and not numeric) and names_each_row(text):
                continue  # Nearly every name is used once or twice: a row identifier, not a machine.
            # Many different "units" with one or two readings each are serial numbers, not units of measure.
            if "uom" in names and text.nunique() > 4 and text.nunique() * 3 > len(text):
                continue
            found.append((column, text))
    return found


def detected_series_columns(df: pd.DataFrame, exclude: Sequence[Any] = ()) -> list[Any]:
    """The columns that series_label would use on its own, shown to the user as the default of their choice."""
    return [column for column, _ in _detected_series(df, exclude)]


def series_label(df: pd.DataFrame, exclude: Sequence[Any] = (), by: Sequence[Any] | None = None) -> pd.Series | None:
    """Name the series (asset, metric, place, unit) of every row, or None when the table holds a single series.

    ``by`` is the user's own choice of the columns that name the series: it replaces the guess from the headings. An empty
    choice says that the whole table is one series. A blank name is a series of its own, "(blank)". A chosen column that is
    not in the table is refused: a choice that cannot be applied must not turn into one pooled series.
    """
    if by is None:
        parts = [text for _, text in _detected_series(df, exclude)]
    else:
        parts = []
        for column in dict.fromkeys(by):
            if column not in df.columns:
                raise ValueError(f"The series column '{column}' is not in the table, so nothing was compared by it.")
            if column in exclude:
                continue  # The column that holds the readings cannot also name the series.
            values = df.loc[:, column]
            # A heading that appears twice names the series by both columns.
            if isinstance(values, pd.DataFrame):
                parts.extend(_names_as_text(values.iloc[:, i]) for i in range(values.shape[1]))
            else:
                parts.append(_names_as_text(values))
    if not parts:
        return None
    label = parts[0]
    for part in parts[1:]:
        label = label + " · " + part
    return label.rename("Series")


def _reading_columns(d: pd.DataFrame) -> list[str]:
    """Columns that can hold readings, the most likely one first."""
    skip = {"id", "threshold", "limit", "alarmlimit"}
    usable = [
        c for c in d.columns
        if _compact(c) not in skip and not is_series_column(c, d[c]) and not pd.api.types.is_bool_dtype(d[c])
        and not pd.api.types.is_datetime64_any_dtype(d[c]) and _numeric(d[c]).notna().any()
    ]
    named = [c for c in usable if any(x in str(c).lower() for x in ("value", "reading", "measurement", "vibration", "temperature", "pressure"))]
    others = [c for c in usable if c not in named and pd.api.types.is_numeric_dtype(d[c])]
    # Whole numbers under "Fan" or "Machine" may be readings (a speed), but they are never the first guess.
    return named + sorted(others, key=lambda c: _compact(c) in _EQUIPMENT_HEADINGS and _is_whole_numbers(d[c]))


def robust_z_scores(values: pd.Series) -> pd.Series:
    """Modified z-score of Iglewicz and Hoaglin: distance from the median in robust standard deviations.

    An ordinary z-score cannot exceed (n-1)/sqrt(n), so with 10 readings or fewer it never
    reaches 3, and one extreme reading inflates the spread that it is judged against. When
    more than half of the readings are equal, the mean absolute deviation sets the scale.
    """
    distance = values - values.median()
    spread = distance.abs().median()
    if spread > 0:
        return 0.6745 * distance / spread
    mean_spread = distance.abs().mean()
    return distance / (1.253314 * mean_spread) if mean_spread > 0 else distance


def build_realtime_monitoring(df: pd.DataFrame, threshold: float | None = None, value_col: str | None = None, series_by: Sequence[Any] | None = None, series_known: bool | None = None) -> pd.DataFrame:
    """Compare each reading with the median of the same asset and metric, and with its limit.

    A series needs ``ANOMALY_MIN_READINGS`` readings before it is assessed for anomalies.
    ``threshold`` applies to every row; without it, the table's own threshold column is used.
    ``series_by`` is the user's own choice of the columns that name the series; without it they are found by their headings.
    ``series_known=False`` says that another column holds the readings apart and nobody has said what it is: nothing is then
    called an anomaly or within range. Without a choice by the user this is worked out here.
    """
    d = _df(df)
    if d.empty:
        return pd.DataFrame()
    d = d.copy()
    time_col = next((c for c in d.columns if any(x in str(c).lower() for x in ("timestamp", "time", "date"))), None)
    if value_col is None or value_col not in d.columns:
        candidates = [c for c in _reading_columns(d) if c != time_col]
        value_col = candidates[0] if candidates else None
    if value_col is None:
        d["Anomaly"] = False
        d["Anomaly Status"] = "No reading"
        return d
    values = _numeric(d[value_col]).astype(float).replace([np.inf, -np.inf], np.nan)
    values.index = d.index
    label = series_label(d, exclude=[value_col], by=series_by)
    if series_known is None:
        series_known = True
        if series_by is None:
            from shoir_series_identity import unsure_readings  # That module needs this one.

            series_known = not unsure_readings(d, detected_series_columns(d, [value_col]), label, value_col, [time_col] if time_col is not None else [])
    grouped = values.groupby(label if label is not None else np.zeros(len(d)), sort=False)
    readings = grouped.transform("count")
    enough = readings >= ANOMALY_MIN_READINGS
    d["Robust Z-Score"] = grouped.transform(robust_z_scores).where(enough)
    d["Anomaly"] = d["Robust Z-Score"].abs() > ANOMALY_LIMIT
    if not series_known:
        d["Robust Z-Score"], d["Anomaly"] = np.nan, False
    d["Anomaly Status"] = np.select(
        [values.isna(), np.full(len(d), not series_known), ~enough, d["Anomaly"]],
        ["No reading", "Series not identified", "Insufficient data (" + readings.astype(int).astype(str) + f" of {ANOMALY_MIN_READINGS} readings)", "Anomaly"],
        default="Within range",
    )
    limit = None
    if threshold is not None:
        d["Threshold"] = float(threshold)
        limit = d["Threshold"]
    else:
        own = next((c for c in d.columns if _column_name(c) in {"threshold", "limit", "alarm limit"}), None)
        if own is not None:
            limit = _numeric(d[own])
    if limit is not None:
        # Blank when there is no reading or no limit: neither can be called within limits.
        d["Threshold Breach"] = (values > limit).astype("boolean").where(values.notna() & limit.notna())
    if time_col:
        d[time_col] = pd.to_datetime(d[time_col], errors="coerce")
        d = d.sort_values(time_col)
    return d


def _load_persisted_telemetry(limit: int = 500) -> pd.DataFrame:
    try:
        import sqlite3
        with connect_records("enterprise_full_workspace.db", timeout=10) as conn:
            data = pd.read_sql(
                "SELECT asset_id AS Asset, ts AS Timestamp, metric AS Metric, value AS Value, source AS Source "
                "FROM telemetry_events ORDER BY id DESC LIMIT ?",
                conn,
                params=(int(limit),),
            )
        return data.sort_values("Timestamp")
    except Exception:
        return pd.DataFrame()


def render_realtime_monitoring_extension(sensor_df: Any = None, module: str = "Digital Twin & DES", series_hint: Sequence[Any] = ()) -> None:
    """The readings check. ``series_hint`` names columns that start as the choice of series when the table has them."""
    source = _df(sensor_df if sensor_df is not None else st.session_state.get("iot_sensors", []))
    persisted = _load_persisted_telemetry()
    from_stored = not persisted.empty and (source.empty or "Timestamp" not in source.columns)
    if from_stored:
        source = persisted
    if source.columns.duplicated().any():
        twice = ", ".join(sorted({str(c) for c in source.columns[source.columns.duplicated()]}))
        st.markdown("### 📡 Monitoring & Anomaly Detection")
        st.warning(f"The table has two columns headed {twice}, so nothing was checked. Rename one of them.")
        return
    monitor = build_realtime_monitoring(source)
    st.session_state[f"realtime_monitoring_{hashlib.sha1(module.encode()).hexdigest()[:10]}"] = monitor
    st.markdown("### 📡 Monitoring & Anomaly Detection")
    if from_stored:
        sources = ", ".join(sorted({str(v) for v in source["Source"].dropna().unique()})) if "Source" in source.columns else "not recorded"
        simulated = " Some of these rows are simulated." if "Source" in source.columns and source["Source"].astype(str).str.contains("simul", case=False).any() else ""
        st.caption(f"Checking the {len(source):,} stored telemetry rows (source: {sources}).{simulated} Readings entered on this page are not included while stored telemetry exists. No sensor feed is connected.")
    else:
        st.caption("Uses the readings entered or imported here. No sensor feed is connected.")
    if monitor.empty:
        st.info("There are no readings yet.")
        return
    measures = [c for c in _reading_columns(source) if not pd.api.types.is_datetime64_any_dtype(monitor[c])]
    if not measures:
        st.warning("The telemetry table has no column of numeric readings, so nothing was checked.")
        st.dataframe(monitor, use_container_width=True, hide_index=True)
        return
    metric = st.selectbox("Telemetry measure", measures, key=f"rt_metric_{module}")
    threshold = st.number_input(
        "Alert threshold for every row (optional)", value=None, key=f"rt_threshold_{module}",
        help="Leave blank to use each row's own threshold, if the table has one.",
    )
    if st.button("↻ Refresh persisted telemetry", use_container_width=True, key=f"rt_refresh_{module}"):
        refreshed = _load_persisted_telemetry()
        if not refreshed.empty:
            source = refreshed
    from shoir_series_choice import choose_series_columns

    time_name = next((c for c in source.columns if any(x in str(c).lower() for x in ("timestamp", "time", "date"))), None)
    start = detected_series_columns(source, [metric])
    hinted = [c for c in series_hint if c in source.columns and c != metric]
    if hinted:  # The caller knows which columns name the sensors: an id that is new on every row is then not one of them.
        start = [c for c in start if c in hinted or not names_each_row(_names_as_text(source[c]))]
        start += [c for c in hinted if c not in start]
    series_by = choose_series_columns(source, [metric, time_name], start, f"rt_series_{module}")
    from shoir_series_identity import confirm_groups

    unsure = confirm_groups(source, series_by, f"rt_groups_{module}", metric, [time_name] if time_name is not None else []) if metric in source.columns else {}
    updated = build_realtime_monitoring(source, threshold, metric if metric in source.columns else None, series_by=series_by, series_known=not unsure)
    st.session_state[f"realtime_monitoring_{hashlib.sha1(module.encode()).hexdigest()[:10]}"] = updated
    anomalies = int(updated.get("Anomaly", pd.Series(dtype=bool)).sum()) if "Anomaly" in updated.columns else 0
    breaches = int(updated.get("Threshold Breach", pd.Series(dtype=bool)).sum()) if "Threshold Breach" in updated.columns else 0
    unassessed = int((~updated["Anomaly Status"].isin(["Anomaly", "Within range"])).sum())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Samples", f"{len(updated):,}")
    c2.metric("Anomalies", f"{anomalies:,}" if unassessed < len(updated) else "n/a")
    c3.metric("Not assessed for anomalies", f"{unassessed:,}")
    c4.metric("Threshold breaches", f"{breaches:,}" if "Threshold Breach" in updated.columns else "No limit set")
    st.caption(
        f"An anomaly is a reading more than {ANOMALY_LIMIT} robust standard deviations from the median of the same asset and metric. "
        f"A series needs at least {ANOMALY_MIN_READINGS} readings. A reading within range has not been shown to be acceptable for the machine; set a limit for that. "
        + (f"Series are named by: {', '.join(map(str, series_by))}." if series_by else "The whole table is treated as one series.")
    )
    st.dataframe(updated, use_container_width=True, hide_index=True)
    if metric in updated.columns:
        time_col = next((c for c in updated.columns if pd.api.types.is_datetime64_any_dtype(updated[c])), None)
        series = series_label(updated, exclude=[metric], by=series_by)
        fig = px.line(updated, x=time_col if time_col else updated.index, y=metric, color=series, markers=True, title=f"{module} · Telemetry readings")
        st.plotly_chart(fig, use_container_width=True)
    _render_universal_viz(module, f"realtime_monitoring_{hashlib.sha1(module.encode()).hexdigest()[:10]}")


def render_economics_extension(username: str = "unknown") -> None:
    st.markdown("### 💰 Total Cost of Ownership & Decision Economics")
    st.caption("Extends the existing engineering-economics workflow with lifecycle TCO and scenario-ready economics evidence.")
    base_capex = float(st.number_input("CAPEX", 0.0, 1e9, 150000.0, key="econ_ext_capex"))
    annual_opex = float(st.number_input("Annual OPEX", 0.0, 1e9, 35000.0, key="econ_ext_opex"))
    years = int(st.number_input("Lifecycle years", 1, 50, 10, key="econ_ext_years"))
    salvage = float(st.number_input("End-of-life salvage", 0.0, 1e9, 10000.0, key="econ_ext_salvage"))
    discount = float(st.number_input("Discount rate", 0.0, 1.0, 0.10, key="econ_ext_discount"))
    rows = []
    balance = base_capex
    discounted_opex = 0.0
    for year in range(1, years + 1):
        discounted = annual_opex / ((1 + discount) ** year)
        discounted_opex += discounted
        rows.append({"Year": year, "OPEX": annual_opex, "Discounted OPEX": discounted})
    tco_nominal = base_capex + annual_opex * years - salvage
    tco_discounted = base_capex + discounted_opex - salvage / ((1 + discount) ** years)
    out = pd.DataFrame(rows)
    out["Cumulative Nominal OPEX"] = out["OPEX"].cumsum()
    st.session_state["engineering_economics_tco_df"] = out
    c1, c2, c3 = st.columns(3)
    c1.metric("Nominal TCO", f"{tco_nominal:,.2f}")
    c2.metric("Discounted TCO", f"{tco_discounted:,.2f}")
    c3.metric("Lifecycle", f"{years} yr")
    st.dataframe(out, use_container_width=True, hide_index=True)
    st.plotly_chart(px.line(out, x="Year", y=["OPEX", "Discounted OPEX"], title="Lifecycle OPEX Profile"), use_container_width=True)
    record_artifact("Economics", "TCO", out, "Engineering Economics", username, "engineering_economics_tco_df")


def render_sustainability_extension(username: str = "unknown") -> None:
    st.markdown("### 🌱 Sustainability-to-Decision Bridge")
    carbon = _df(st.session_state.get("carbon_sources", []))
    energy = _df(st.session_state.get("energy_units", []))
    lca = _df(st.session_state.get("lca_materials", []))
    rows = []
    if not carbon.empty:
        col = next((c for c in carbon.columns if any(x in str(c).lower() for x in ("co2", "emission", "carbon"))), None)
        val = float(_numeric(carbon[col]).sum()) if col else np.nan
        rows.append({"Metric": "Carbon", "Value": val, "Unit": "Configured source unit"})
    if not energy.empty:
        col = next((c for c in energy.columns if any(x in str(c).lower() for x in ("kwh", "energy", "consumption"))), None)
        val = float(_numeric(energy[col]).sum()) if col else np.nan
        rows.append({"Metric": "Energy", "Value": val, "Unit": "Configured source unit"})
    if not lca.empty:
        numeric = lca.select_dtypes(include=np.number)
        for col in list(numeric.columns)[:3]:
            rows.append({"Metric": f"LCA · {col}", "Value": float(_numeric(lca[col]).sum()), "Unit": "Source unit"})
    summary = pd.DataFrame(rows)
    st.session_state["sustainability_decision_bridge_df"] = summary
    if summary.empty:
        st.info("No sustainability source data is currently available.")
        return
    st.dataframe(summary, use_container_width=True, hide_index=True)
    st.plotly_chart(px.bar(summary, x="Metric", y="Value", title="Sustainability KPI Bridge"), use_container_width=True)
    _render_universal_viz("Industrial Sustainability & LCA", "sustainability_decision_bridge_df")


def render_benchmarking_evidence(username: str = "unknown") -> None:
    """Extend the existing Benchmarking module with measured ROI evidence."""
    from benchmark_harness import calculate_roi_evidence

    st.markdown("### 🧪 Benchmark & ROI Evidence Lab")
    st.caption("Enter measured baseline and Shoir-IE timings. The calculator does not invent savings; it exposes the assumptions used to derive them.")
    c1, c2, c3 = st.columns(3)
    baseline = c1.number_input("Baseline cycle time (minutes)", 0.0, 100000.0, 0.0, 5.0, key="roi_baseline_minutes")
    shoir = c2.number_input("Shoir-IE cycle time (minutes)", 0.0, 100000.0, 0.0, 1.0, key="roi_shoir_minutes")
    runs = c3.number_input("Annual runs", 0.0, 10000000.0, 0.0, 10.0, key="roi_annual_runs")
    c4, c5, c6 = st.columns(3)
    hourly_rate = c4.number_input("Engineering labor rate / hour", 0.0, 100000.0, 0.0, 5.0, key="roi_hourly_rate")
    implementation_cost = c5.number_input("Implementation cost", 0.0, 100000000.0, 0.0, 1000.0, key="roi_implementation_cost")
    adoption = c6.slider("Expected adoption fraction", 0.0, 1.0, 1.0, 0.05, key="roi_adoption_fraction")
    result = calculate_roi_evidence(baseline, shoir, runs, hourly_rate, implementation_cost, adoption)
    # A figure is shown only when every entry it rests on was given: nothing is assumed in place of a missing one.
    have_times = baseline > 0 and shoir > 0 and runs > 0
    have_rate = have_times and hourly_rate > 0
    hours = result["annual_hours_saved"] if have_times else None
    value = result["annual_labor_value"] if have_rate else None
    net = result["first_year_net_value"] if have_rate and implementation_cost > 0 else None
    payback = result["payback_months"] if have_rate and implementation_cost > 0 else None
    reduction = result["cycle_reduction_pct"] if baseline > 0 and shoir > 0 else None
    metrics = pd.DataFrame([
        {"Metric": "Annual hours saved", "Value": hours, "Unit": "hours/year"},
        {"Metric": "Annual labor value", "Value": value, "Unit": "currency/year"},
        {"Metric": "First-year net value", "Value": net, "Unit": "currency"},
        {"Metric": "Cycle reduction", "Value": reduction, "Unit": "%"},
    ])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Annual hours saved", f"{hours:,.1f}" if hours is not None else "Enter times and runs")
    m2.metric("Annual labor value", f"{value:,.2f}" if value is not None else "Enter a labor rate")
    m3.metric("Payback", f"{payback:,.1f} months" if payback is not None else ("Not reached" if net is not None else "Enter a rate and a cost"))
    m4.metric("Cycle reduction", f"{reduction:,.1f}%" if reduction is not None else "n/a")
    st.dataframe(metrics, use_container_width=True, hide_index=True)
    st.caption("Evidence status: " + result["evidence_status"] + ". Every figure comes from the values entered above; none is assumed.")
    st.session_state["benchmark_roi_df"] = metrics.copy(deep=True)
    _render_universal_viz("Benchmarking & Engineering Standards", "benchmark_roi_df")

def render_human_factors_extension(username: str = "unknown") -> None:
    st.markdown("### 🧑‍🏭 Workforce & Human-Factors Decision Layer")
    tasks = _df(st.session_state.get("ergonomic_tasks", []))
    studies = _df(st.session_state.get("time_studies", []))
    source = tasks if not tasks.empty else studies
    if source.empty:
        st.info("No ergonomic or time-study records are available.")
        return
    numeric = list(source.select_dtypes(include=np.number).columns)
    if not numeric:
        st.dataframe(source, use_container_width=True, hide_index=True)
        return
    metrics = []
    for col in numeric[:6]:
        values = _numeric(source[col]).dropna()
        mean_value = float(values.mean()) if len(values) else np.nan
        p95_value = float(values.quantile(0.95)) if len(values) else np.nan
        metrics.append({
            "Measure": col,
            "Mean": mean_value,
            "P95": p95_value,
            "Spread (P95-Mean)": p95_value - mean_value if np.isfinite(mean_value) and np.isfinite(p95_value) else np.nan,
            "CV %": float(values.std(ddof=1) / values.mean() * 100) if len(values) > 1 and values.mean() else np.nan,
        })
    result = pd.DataFrame(metrics)
    st.session_state["human_factors_metrics_df"] = result
    st.dataframe(result, use_container_width=True, hide_index=True)
    st.plotly_chart(px.bar(
        result,
        x="Measure",
        y="Mean",
        hover_data=["P95", "Spread (P95-Mean)", "CV %"],
        title="Human Factors / Workload Measures",
    ), use_container_width=True)
    st.caption("These outputs are engineering workload measures, not medical or clinical assessments.")


def freight_options(nodes: pd.DataFrame, markets: pd.DataFrame, rate_per_ton_km: float, multiplier: float = 1.0) -> tuple[pd.DataFrame, list[str]]:
    """Yearly freight cost of serving each market entirely from each facility.

    Cost = great-circle km × tons per year × $ per ton-km × multiplier. The rows are
    alternatives, so their sum is not a network cost. Places with unusable coordinates are
    returned by name, and a missing demand leaves the cost blank.
    """
    from shoir_app_calculations import haversine_km

    if not all(np.isfinite(x) and x > 0 for x in (rate_per_ton_km, multiplier)):
        raise ValueError("The freight rate and the multiplier must be greater than zero.")
    rows: list[dict[str, Any]] = []
    skipped: list[str] = []

    def located(frame: pd.DataFrame, names: Sequence[str], fallback: str) -> list[tuple[str, float, float, pd.Series]]:
        places = []
        for _, record in frame.iterrows():
            name = str(next((record[c] for c in names if c in record.index), fallback))
            try:
                lat, lon = float(record["lat"]), float(record["lon"])
                haversine_km(lat, lon, lat, lon)
            except (KeyError, TypeError, ValueError):
                skipped.append(name)
                continue
            places.append((name, lat, lon, record))
        return places

    destinations = located(_df(markets), ("market", "name"), "Market")
    for origin, lat, lon, _ in located(_df(nodes), ("name", "id"), "Facility"):
        for destination, m_lat, m_lon, market in destinations:
            distance = haversine_km(lat, lon, m_lat, m_lon)
            demand = float(_numeric([market.get("demand_tons_yr")]).iloc[0])
            demand = demand if np.isfinite(demand) and demand >= 0 else np.nan
            rows.append({
                "Origin": origin, "Destination": destination, "Distance km": distance, "Demand tons/yr": demand,
                "Rate $/ton-km": rate_per_ton_km * multiplier,
                "Scenario Freight Cost": distance * demand * rate_per_ton_km * multiplier,
            })
    return pd.DataFrame(rows), skipped


def render_geospatial_extension(username: str = "unknown") -> None:
    st.markdown("### 🗺️ Geospatial Network Intelligence")
    nodes = _df(st.session_state.get("supply_nodes", []))
    markets = _df(st.session_state.get("demand_markets", []))
    if nodes.empty or markets.empty:
        st.info("Provide both facility and demand-market coordinates to build the network intelligence view.")
        return
    left, right = st.columns(2)
    saved_rate = float(_numeric([st.session_state.get("freight_rate_per_ton_km", 0.18)]).fillna(0.18).iloc[0])
    freight_rate = float(left.number_input("Freight rate ($ per ton-km)", 0.001, 100.0, min(100.0, max(0.001, saved_rate)), 0.01, format="%.3f", key="geo_ext_freight_rate", help="0.18 is a sample value. Enter your own contract rate."))
    rate = float(right.number_input("Scenario freight-rate multiplier", 0.5, 2.0, 1.0, 0.05, key="geo_ext_rate"))
    routes, skipped = freight_options(nodes, markets, freight_rate, rate)
    if skipped:
        st.warning("Left out because the latitude or longitude is missing or invalid: " + ", ".join(skipped) + ".")
    st.session_state["geospatial_network_routes_df"] = routes
    show_first(routes, 100, use_container_width=True, hide_index=True)
    st.caption("Cost = straight-line distance × tons per year × rate. Road distance is longer. Each row serves the whole market from one facility, so the rows are alternatives and do not add up to a network cost.")
    if not routes.empty and routes["Scenario Freight Cost"].notna().any():
        st.plotly_chart(px.scatter(routes.dropna(subset=["Scenario Freight Cost"]), x="Distance km", y="Scenario Freight Cost", size="Demand tons/yr", hover_data=["Origin","Destination"], title="Geospatial Route / Cost Surface"), use_container_width=True)


def render_artifact_journal_for_tables(module: str, tables: Sequence[tuple[str, pd.DataFrame]], username: str) -> None:
    for name, frame in tables:
        if isinstance(frame, pd.DataFrame) and not frame.empty:
            record_artifact("Table", name, frame, module, username, "workspace-state")
