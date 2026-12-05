"""General-purpose simulation experiment and replication-analysis companion."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import zipfile
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import streamlit as st
from scipy.stats import t

from shoir_tool_registry import require_tool_access
from shoir_target_engines import simulate_discrete_event_process
from shoir_research_data import safe_csv_bytes
from shoir_research_data import safe_csv_bytes

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_OUTPUT_ROWS = 1_000_000
REQUIRED_COLUMNS = [
    "run_id", "scenario_id", "replication", "metric_name", "metric_value",
    "unit", "software_name", "software_version",
]


def _safe_filename(filename: str) -> str:
    name = str(filename or "").replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" .")
    if not name or name in {".", ".."}:
        raise ValueError("A safe non-empty filename is required.")
    return name[:180]


def build_simulation_companion_bundle() -> bytes:
    """Create tool-neutral CSV templates; no native model or integration is generated."""
    templates = {
        "arrivals.csv": ["entity_type", "arrival_pattern", "distribution", "parameter_1", "parameter_2", "time_unit", "source_reference"],
        "activities.csv": ["activity_id", "activity_name", "processing_distribution", "parameter_1", "parameter_2", "time_unit", "notes"],
        "queues.csv": ["queue_id", "queue_name", "capacity", "queue_discipline", "overflow_rule", "notes"],
        "resources.csv": ["resource_id", "resource_name", "capacity", "calendar_reference", "skills_or_constraints", "notes"],
        "routing.csv": ["from_activity_id", "to_activity_id", "routing_probability", "branch_condition", "notes"],
        "experiment_plan.csv": ["scenario_id", "scenario_name", "run_length", "warm_up", "replications", "random_seed", "time_unit", "changed_inputs"],
        "simulation_outputs.csv": REQUIRED_COLUMNS + ["metric_definition", "observation_period", "source_file_name", "notes"],
    }
    spec = {
        "schema_version": "shoir-simulation-companion/v2",
        "purpose": "Tool-neutral model specification, experiment planning and output evidence organisation.",
        "included": [
            "System boundary and problem definition",
            "Entities, arrival assumptions, activities, queues, resources and routing",
            "Schedules, input assumptions, warm-up and run-length planning",
            "Scenario design and replication planning",
            "Imported replication-output structural checks",
            "Replication-level summary statistics and confidence intervals",
        ],
        "not_included": [
            "Native simulation model files",
            "Direct control or execution of third-party simulation software",
            "Automatic authentication of imported simulation output",
            "Calibration against operational observations unless performed and documented by the researcher",
        ],
        "evidence_note": (
            "Keep the original native model and unmodified software exports. This companion does not create, "
            "execute or certify a native simulation model."
        ),
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("model_specification.json", json.dumps(spec, indent=2) + "\n")
        for name, headers in templates.items():
            buffer = io.StringIO(newline="")
            csv.writer(buffer, lineterminator="\n").writerow(headers)
            archive.writestr("templates/" + name, buffer.getvalue())
        archive.writestr(
            "README.txt",
            "SHOIR-IE SIMULATION COMPANION\n\n"
            "Use your chosen simulation software for model construction and execution. This package organises "
            "assumptions, experiment plans and imported outputs. It does not create or execute a native model.\n"
            "Preserve the original model file and unmodified exports. Structural validation does not authenticate their origin.\n",
        )
    return output.getvalue()


def build_experiment_plan_bundle(
    model_spec: Mapping[str, Any],
    scenarios: Sequence[Mapping[str, Any]],
) -> bytes:
    """Export the user-authored model definition and scenario matrix as portable evidence."""
    if not isinstance(model_spec, Mapping):
        raise TypeError("A structured model specification is required.")
    if not scenarios:
        raise ValueError("At least one user-defined scenario is required.")
    safe = dict(model_spec)
    required = ("problem_definition", "system_boundary", "entities", "arrivals", "activities", "queues", "resources", "routing", "assumptions", "software_name", "software_version", "time_unit")
    missing = [key for key in required if not str(safe.get(key) or "").strip()]
    if missing:
        raise ValueError("Model specification is missing: " + ", ".join(missing))
    plan_rows = []
    seen = set()
    for index, item in enumerate(scenarios, start=1):
        if not isinstance(item, Mapping):
            raise ValueError("Each scenario must be a structured record.")
        scenario_id = str(item.get("scenario_id") or "").strip()
        name = str(item.get("scenario_name") or "").strip()
        if not scenario_id or not name:
            raise ValueError(f"Scenario {index} needs a scenario ID and name.")
        if scenario_id in seen:
            raise ValueError(f"Duplicate scenario ID: {scenario_id}")
        seen.add(scenario_id)
        run_length = float(item.get("run_length") or 0)
        warm_up = float(item.get("warm_up") or 0)
        replications = float(item.get("replications") or 0)
        if not all(math.isfinite(value) for value in (run_length, warm_up, replications)):
            raise ValueError(f"Scenario {scenario_id} has non-finite run parameters.")
        if run_length <= 0 or warm_up < 0 or warm_up >= run_length:
            raise ValueError(f"Scenario {scenario_id} needs run_length > warm_up >= 0.")
        if replications < 1 or replications % 1:
            raise ValueError(f"Scenario {scenario_id} replication count must be a positive whole number.")
        seed = item.get("random_seed")
        if seed in (None, ""):
            raise ValueError(f"Scenario {scenario_id} requires an explicit random seed.")
        plan_rows.append({
            "scenario_id": scenario_id,
            "scenario_name": name,
            "run_length": run_length,
            "warm_up": warm_up,
            "replications": int(replications),
            "random_seed": int(seed),
            "time_unit": str(item.get("time_unit") or safe.get("time_unit")),
            "changed_inputs": str(item.get("changed_inputs") or ""),
        })
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("model_specification.json", json.dumps(safe, ensure_ascii=False, sort_keys=True, indent=2))
        archive.writestr("scenario_plan.csv", safe_csv_bytes(pd.DataFrame(plan_rows)))
        archive.writestr(
            "README.txt",
            "User-authored simulation experiment specification.\n"
            "This is a preparation/evidence package, not an executable native simulation model.\n"
            "Model implementation, run execution and source-software validation remain external steps.\n",
        )
    return output.getvalue()


def read_simulation_output_csv(raw: bytes) -> pd.DataFrame:
    """Read replication output while preserving IDs/codes and rejecting duplicate source headers."""
    if not raw:
        raise ValueError("Simulation output CSV is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("Simulation output CSV exceeds the 20 MiB limit.")
    try:
        decoded = raw.decode("utf-8-sig")
        headers = next(csv.reader(io.StringIO(decoded, newline="")))
    except (UnicodeDecodeError, csv.Error, StopIteration) as exc:
        raise ValueError("Simulation output must contain a readable UTF-8 CSV header.") from exc
    normalized = [str(value).strip().casefold() for value in headers]
    if not normalized or any(not value for value in normalized):
        raise ValueError("Simulation output headers must be non-empty.")
    duplicates = sorted({
        value for value in normalized
        if normalized.count(value) > 1
    })
    if duplicates:
        raise ValueError("Duplicate source CSV headers are not allowed: " + ", ".join(duplicates))
    try:
        frame = pd.read_csv(
            io.BytesIO(raw),
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            low_memory=False,
            skip_blank_lines=False,
        )
    except Exception as exc:
        raise ValueError(f"Simulation output CSV could not be parsed: {type(exc).__name__}: {exc}") from exc
    if list(map(str, frame.columns)) != [str(value).strip() for value in headers]:
        raise ValueError("CSV parser changed the source headings; correct the original export.")
    if frame.empty:
        raise ValueError("Simulation output contains no replication records.")
    return frame


def validate_simulation_output_import(frame: pd.DataFrame) -> dict[str, Any]:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError("Output must be a non-empty table.")
    if len(frame) > MAX_OUTPUT_ROWS:
        raise ValueError(f"Output exceeds the {MAX_OUTPUT_ROWS:,}-row import limit.")
    if frame.shape[1] > 100:
        raise ValueError("Output exceeds the 100-column import limit.")
    if frame.columns.duplicated().any():
        raise ValueError("Duplicate columns are not allowed.")
    missing = [name for name in REQUIRED_COLUMNS if name not in frame.columns]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))
    d = frame.copy()
    for column in ("run_id", "scenario_id", "metric_name", "unit", "software_name", "software_version"):
        d[column] = d[column].astype(str).str.strip()
        if d[column].eq("").any():
            raise ValueError(f"{column} contains blank values.")
    d["replication"] = pd.to_numeric(d["replication"], errors="coerce")
    d["metric_value"] = pd.to_numeric(d["metric_value"], errors="coerce")
    if d[["replication", "metric_value"]].isna().any().any():
        raise ValueError("replication and metric_value must be numeric and non-missing.")
    if (d["replication"] < 1).any() or (d["replication"] % 1 != 0).any():
        raise ValueError("replication must contain positive whole numbers.")
    if not np.isfinite(d["metric_value"].to_numpy(dtype=float)).all():
        raise ValueError("metric_value must be finite.")
    if d.duplicated(["run_id", "scenario_id", "replication", "metric_name"]).any():
        raise ValueError("Duplicate run/scenario/replication/metric records found.")
    software_pairs = sorted({
        (str(name), str(version))
        for name, version in zip(d["software_name"], d["software_version"])
    })
    return {
        "status": "STRUCTURE_VALIDATED_ONLY",
        "rows": int(len(d)),
        "runs": int(d["run_id"].nunique()),
        "scenarios": int(d["scenario_id"].nunique()),
        "replications": int(d["replication"].nunique()),
        "software": [{"name": name, "version": version} for name, version in software_pairs],
        "metric_names": sorted(d["metric_name"].unique().tolist()),
        "units": sorted(d["unit"].unique().tolist()),
        "metric_definition_column_present": "metric_definition" in d.columns,
        "provenance": "USER_IMPORTED_EXTERNAL_SIMULATION_OUTPUT",
        "warning": (
            "Structural checks do not authenticate the source software, native model or run environment. "
            "Retain the native model and original export; metric meanings and units require researcher confirmation."
        ),
    }


def summarize_simulation_replications(frame: pd.DataFrame, confidence: float = 0.95) -> pd.DataFrame:
    validate_simulation_output_import(frame)
    level = float(confidence)
    if not 0.5 < level < 1:
        raise ValueError("confidence must be between 0.50 and 1.00.")
    rows = []
    grouping_columns = [
        "run_id", "software_name", "software_version",
        "scenario_id", "metric_name", "unit",
    ]
    for key, group in frame.groupby(grouping_columns, sort=True, dropna=False):
        values = pd.to_numeric(group["metric_value"], errors="raise").astype(float)
        n = len(values)
        mean = float(values.mean())
        sd = float(values.std(ddof=1)) if n > 1 else None
        if n > 1:
            half = float(t.ppf((1 + level) / 2, n - 1) * sd / math.sqrt(n))
            lower, upper = mean - half, mean + half
        else:
            lower = upper = None
        rows.append({
            "run_id": key[0],
            "software_name": key[1],
            "software_version": key[2],
            "scenario_id": key[3],
            "metric_name": key[4],
            "unit": key[5],
            "replications": n,
            "mean": mean,
            "standard_deviation": sd,
            "confidence_level": level,
            "ci_lower": lower,
            "ci_upper": upper,
            "minimum": float(values.min()),
            "maximum": float(values.max()),
            "interval_status": "CALCULATED" if n > 1 else "NOT_CALCULABLE_SINGLE_REPLICATION",
        })
    return pd.DataFrame(rows)


def build_native_simulation_evidence_bundle(
    model_inputs: Mapping[str, Any],
    result: Mapping[str, Any],
) -> bytes:
    """Bundle reproducible inputs and native T071 practice-simulation outputs."""
    if str(result.get("status") or "") != "DISCRETE_EVENT_SIMULATION_COMPLETED":
        raise ValueError("A completed native T071 simulation result is required.")
    table_names = (
        "metric_summary",
        "replication_results",
        "station_summary",
        "station_replication_details",
    )
    missing = [
        name for name in table_names
        if not isinstance(result.get(name), pd.DataFrame)
    ]
    if missing:
        raise ValueError("Native simulation result is missing output tables: " + ", ".join(missing))
    input_payload = json.dumps(
        dict(model_inputs), ensure_ascii=False, sort_keys=True, default=str,
    ).encode("utf-8")
    table_payloads = {
        name: safe_csv_bytes(result[name])
        for name in table_names
    }
    manifest = {
        "schema_version": "shoir-native-t071-evidence/v1",
        "engine": "SHOIR-IE T071 native FCFS serial discrete-event engine",
        "engine_status": result.get("status"),
        "method": result.get("method"),
        "model_input_sha256": hashlib.sha256(input_payload).hexdigest(),
        "model_inputs": dict(model_inputs),
        "output_sha256": {
            name: hashlib.sha256(payload).hexdigest()
            for name, payload in table_payloads.items()
        },
        "row_counts": {
            name: int(len(result[name]))
            for name in table_names
        },
        "limitations": list(result.get("limitations") or []),
        "competition_boundary": (
            "These are native SHOIR-IE T071 practice results. They are not Simul8 output "
            "and must not be represented as an official Simul8 model or competition run."
        ),
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("model_inputs.json", input_payload)
        archive.writestr("analysis/metric_summary.csv", table_payloads["metric_summary"])
        archive.writestr("analysis/replication_results.csv", table_payloads["replication_results"])
        archive.writestr("analysis/station_summary.csv", table_payloads["station_summary"])
        archive.writestr("analysis/station_replication_details.csv", table_payloads["station_replication_details"])
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True, default=str),
        )
    return output.getvalue()


def build_simulation_evidence_bundle(
    raw: bytes,
    filename: str,
    manifest: dict[str, Any],
    summary: pd.DataFrame,
) -> bytes:
    safe_name = _safe_filename(filename)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("source/" + safe_name, raw)
        archive.writestr("analysis/replication_summary.csv", safe_csv_bytes(summary))
        archive.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False, default=str))
    return output.getvalue()


def _available_projects(user: str) -> tuple[dict[str, Any], list[str]]:
    from shoir_research_workspace_ui import _ensure_loaded
    from shoir_ieom_project_store import list_projects
    _ensure_loaded(user)
    projects = st.session_state.get("shoir_research_workspace_projects") or {}
    return projects, list_projects(projects, user, include_archived=False)


def _render_project_selector(user: str, key: str, title: str) -> str:
    try:
        projects, project_ids = _available_projects(user)
    except PermissionError:
        st.info("Attaching simulation evidence to a research project also requires the Research Pack (T090) entitlement.")
        return ""
    if not project_ids:
        st.info("Create a research project in Research Quality Center → Projects & Linked Data to attach simulation evidence.")
        return ""
    labels = {project_id: str(projects[project_id].get("title") or project_id) for project_id in project_ids}
    return st.selectbox(
        title,
        project_ids,
        format_func=lambda value: labels.get(value, value),
        key=key,
    )


def render_simulation_companion() -> None:
    user = str(st.session_state.get("current_user") or "")
    tier = str(st.session_state.get("user_tier") or "Starter")
    if not st.session_state.get("authenticated") or not user or user.casefold() in {"guest", "guest visitor"}:
        st.error("Sign in to use Simulation Experiment Companion.")
        st.stop()
    try:
        require_tool_access(tier, "T071")
    except PermissionError as exc:
        st.error("This tool requires the existing Enterprise T071 simulation entitlement.")
        st.caption(str(exc))
        st.stop()

    st.title("Simulation Experiment Companion")
    st.caption("Document process assumptions, prepare experiments and analyse replication-level output from your chosen simulation software.")
    st.warning(
        "This companion does not create or run a native third-party model. Keep the original model and unmodified exports. "
        "Output validation is structural, not software attestation. Any external academic, accreditation or event requirements for native model files and software must be checked separately."
    )
    tabs = st.tabs([
        "Model definition & experiment plan",
        "Native T071 simulation",
        "Imported outputs & analysis",
    ])

    with tabs[0]:
        st.subheader("Structured model specification")
        st.caption("This is a user-authored model description and preparation record. It is not executable model code.")
        current = dict(st.session_state.get("shoir_simulation_experiment_spec") or {})
        with st.form("simulation_companion_model_spec_form"):
            problem = st.text_area("Problem definition", value=str(current.get("problem_definition") or ""))
            boundary = st.text_area("System boundary and scope", value=str(current.get("system_boundary") or ""))
            entities = st.text_area("Entities and attributes", value=str(current.get("entities") or ""))
            arrivals = st.text_area("Arrivals and input distributions (parameters, units and source)", value=str(current.get("arrivals") or ""))
            activities = st.text_area("Activities and processing times/distributions", value=str(current.get("activities") or ""))
            queues = st.text_area("Queues, capacity and queue discipline", value=str(current.get("queues") or ""))
            resources = st.text_area("Resources, capacities and schedules", value=str(current.get("resources") or ""))
            routing = st.text_area("Routing and branching logic", value=str(current.get("routing") or ""))
            assumptions = st.text_area("Assumptions, calibration source and limitations", value=str(current.get("assumptions") or ""))
            model_software = st.text_input("Simulation software used for intended model execution", value=str(current.get("software_name") or ""))
            software_version = st.text_input("Software version", value=str(current.get("software_version") or ""))
            time_unit = st.text_input("Time unit", value=str(current.get("time_unit") or ""))
            warmup = st.number_input("Warm-up duration", min_value=0.0, value=float(current.get("warm_up") or 0.0))
            run_length = st.number_input("Run length", min_value=0.01, value=float(current.get("run_length") or 100.0))
            replications = st.number_input("Replication count", min_value=1, max_value=10000, value=int(current.get("replications") or 30))
            random_seed = st.number_input("Random seed", min_value=0, max_value=2**31 - 1, value=int(current.get("random_seed") or 2026))
            scenario_text = st.text_area(
                "Scenario matrix (one row per scenario: scenario_id | scenario_name | changed_inputs)",
                value=str(current.get("scenario_text") or "baseline | Baseline | No changes"),
            )
            submit_spec = st.form_submit_button("Save model specification and experiment plan", type="primary")
        if submit_spec:
            try:
                if not all(value.strip() for value in [problem, boundary, entities, arrivals, activities, queues, resources, routing, assumptions, model_software, software_version, time_unit]):
                    raise ValueError("Complete all model definition fields before saving the specification.")
                if warmup >= run_length:
                    raise ValueError("Warm-up duration must be less than the total run length.")
                scenarios = []
                for line in scenario_text.splitlines():
                    if not line.strip():
                        continue
                    parts = [part.strip() for part in line.split("|")]
                    if len(parts) != 3 or not parts[0] or not parts[1]:
                        raise ValueError("Each scenario line must contain scenario_id | scenario_name | changed_inputs.")
                    scenarios.append({
                        "scenario_id": parts[0],
                        "scenario_name": parts[1],
                        "changed_inputs": parts[2],
                        "run_length": run_length,
                        "warm_up": warmup,
                        "replications": replications,
                        "random_seed": random_seed,
                        "time_unit": time_unit,
                    })
                model_spec = {
                    "problem_definition": problem.strip(),
                    "system_boundary": boundary.strip(),
                    "entities": entities.strip(),
                    "arrivals": arrivals.strip(),
                    "activities": activities.strip(),
                    "queues": queues.strip(),
                    "resources": resources.strip(),
                    "routing": routing.strip(),
                    "assumptions": assumptions.strip(),
                    "software_name": model_software.strip(),
                    "software_version": software_version.strip(),
                    "time_unit": time_unit.strip(),
                    "run_length": run_length,
                    "warm_up": warmup,
                    "replications": int(replications),
                    "random_seed": int(random_seed),
                    "scenario_text": scenario_text,
                    "saved_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
                }
                package = build_experiment_plan_bundle(model_spec, scenarios)
                st.session_state["shoir_simulation_experiment_spec"] = model_spec
                st.session_state["shoir_simulation_experiment_package"] = package
                from workspace_persistence import save_user_workspace
                saved = save_user_workspace(user, st.session_state)
                if saved:
                    st.success("Experiment specification saved durably. This does not mean a simulation was executed.")
                else:
                    st.warning("Experiment specification is available for this session, but durable save failed.")
            except Exception as exc:
                st.error(f"Experiment specification was not accepted: {type(exc).__name__}: {exc}")
        package = st.session_state.get("shoir_simulation_experiment_package")
        spec = st.session_state.get("shoir_simulation_experiment_spec") or {}
        if package:
            st.json({
                "status": "SPECIFICATION_SAVED_NOT_SIMULATED",
                "software_name": spec.get("software_name"),
                "software_version": spec.get("software_version"),
                "run_length": spec.get("run_length"),
                "warm_up": spec.get("warm_up"),
                "replications": spec.get("replications"),
                "random_seed": spec.get("random_seed"),
                "scenario_text": spec.get("scenario_text"),
            })
            st.download_button(
                "Download model and experiment specification ZIP",
                package,
                "simulation_experiment_specification.zip",
                "application/zip",
                key="sim_companion_plan_download",
            )
            selected_project = _render_project_selector(
                user, "sim_companion_plan_project", "Attach experiment specification to research project"
            )
            if selected_project and st.button("Attach experiment specification to project", key="sim_companion_plan_attach"):
                try:
                    from shoir_research_workspace_ui import attach_generated_evidence_to_project
                    attached = attach_generated_evidence_to_project(
                        user, selected_project,
                        filename="simulation_experiment_specification.zip",
                        raw=package,
                        evidence_type="OTHER_RESEARCH_EVIDENCE",
                        description="User-authored model assumptions and experiment plan. No native simulation run or model file is included.",
                    )
                    st.json(attached)
                except Exception as exc:
                    st.error(f"Project attachment failed safely: {type(exc).__name__}: {exc}")

    with tabs[1]:
        st.subheader("Run a native SHOIR-IE T071 serial-process simulation")
        st.warning(
            "This runs the existing SHOIR-IE discrete-event engine for ordered serial stations, FCFS queues and finite identical servers. "
            "It does not execute Simul8, and it is not a substitute for any competition rule requiring Simul8."
        )
        default_stations = [
            {"station": "Receiving", "servers": 1, "mean_service_time": 2.0, "service_distribution": "deterministic"},
            {"station": "Put-away", "servers": 1, "mean_service_time": 3.0, "service_distribution": "exponential"},
            {"station": "Picking", "servers": 2, "mean_service_time": 2.0, "service_distribution": "deterministic"},
        ]
        prior_inputs = dict(st.session_state.get("shoir_simulation_native_inputs") or {})
        with st.form("sim_companion_native_run_form"):
            stations_json = st.text_area(
                "Ordered process stations (JSON list)",
                value=str(prior_inputs.get("stations_json") or json.dumps(default_stations, indent=2)),
                height=220,
                help="Each station needs a unique name, whole-number servers, positive mean_service_time and deterministic or exponential service_distribution.",
            )
            c1, c2, c3 = st.columns(3)
            job_count = c1.number_input(
                "Jobs per replication",
                min_value=2,
                max_value=5000,
                value=int(prior_inputs.get("job_count") or 500),
                step=50,
            )
            interarrival = c2.number_input(
                "Mean interarrival time",
                min_value=0.001,
                value=float(prior_inputs.get("mean_interarrival_time") or 1.5),
                step=0.1,
            )
            replications = c3.number_input(
                "Independent replications",
                min_value=1,
                max_value=50,
                value=int(prior_inputs.get("replications") or 20),
            )
            c4, c5, c6 = st.columns(3)
            warmup_jobs = c4.number_input(
                "Warm-up jobs excluded",
                min_value=0,
                max_value=max(0, int(job_count) - 1),
                value=min(int(prior_inputs.get("warmup_jobs") or 10), int(job_count) - 1),
            )
            arrival_distribution = c5.selectbox(
                "Arrival distribution",
                ["deterministic", "exponential"],
                index=0 if prior_inputs.get("arrival_distribution", "deterministic") == "deterministic" else 1,
            )
            random_seed = c6.number_input(
                "Base random seed",
                min_value=0,
                max_value=2**31 - 1,
                value=int(prior_inputs.get("random_seed") or 42),
            )
            time_unit = st.text_input(
                "Time unit",
                value=str(prior_inputs.get("time_unit") or "minutes"),
            )
            st.caption("Interactive run guard: no more than 50,000 total jobs across all replications.")
            run_native = st.form_submit_button(
                "Run T071 discrete-event simulation",
                type="primary",
                disabled=int(job_count) * int(replications) > 50000,
            )
        if run_native:
            try:
                require_tool_access(tier, "T071")
                if int(job_count) * int(replications) > 50000:
                    raise ValueError("The interactive run is limited to 50,000 total jobs across replications.")
                stations = json.loads(stations_json)
                if not isinstance(stations, list):
                    raise ValueError("Process stations must be a JSON list.")
                model_inputs = {
                    "stations": stations,
                    "job_count": int(job_count),
                    "mean_interarrival_time": float(interarrival),
                    "arrival_distribution": arrival_distribution,
                    "warmup_jobs": int(warmup_jobs),
                    "replications": int(replications),
                    "random_seed": int(random_seed),
                    "time_unit": time_unit.strip(),
                    "engine": "SHOIR-IE T071",
                    "run_boundary": "SERIAL_ROUTE_FCFS_FINITE_IDENTICAL_SERVERS",
                }
                result = simulate_discrete_event_process(
                    stations,
                    job_count=int(job_count),
                    mean_interarrival_time=float(interarrival),
                    arrival_distribution=arrival_distribution,
                    warmup_jobs=int(warmup_jobs),
                    replications=int(replications),
                    random_seed=int(random_seed),
                    time_unit=time_unit.strip(),
                )
                st.session_state["shoir_simulation_native_inputs"] = {
                    **model_inputs,
                    "stations_json": stations_json,
                }
                st.session_state["shoir_simulation_native_result"] = result
                from workspace_persistence import save_user_workspace
                from durable_account_store import durable_backend_configured
                saved = bool(save_user_workspace(user, st.session_state))
                if saved and durable_backend_configured():
                    st.success("Simulation results saved to the configured managed workspace.")
                elif saved:
                    st.warning("Simulation results are in local SQLite fallback only. Download the evidence ZIP before leaving this session.")
                else:
                    st.error("Persistent workspace save was not confirmed. Download the evidence ZIP before leaving.")
            except Exception as exc:
                st.error(f"Native T071 simulation refused or failed safely: {type(exc).__name__}: {exc}")

        native_result = st.session_state.get("shoir_simulation_native_result")
        native_inputs = dict(st.session_state.get("shoir_simulation_native_inputs") or {})
        if isinstance(native_result, dict) and native_result.get("status") == "DISCRETE_EVENT_SIMULATION_COMPLETED":
            st.success("Native T071 simulation completed. Review model assumptions and validation limitations before interpreting results.")
            st.json({
                "status": native_result.get("status"),
                "job_count": native_result.get("job_count"),
                "warmup_jobs_excluded_from_performance_metrics": native_result.get("warmup_jobs_excluded_from_performance_metrics"),
                "replications": native_result.get("replications"),
                "station_count": native_result.get("station_count"),
                "time_unit": native_result.get("time_unit"),
                "base_random_seed": native_result.get("base_random_seed"),
                "method": native_result.get("method"),
            })
            st.markdown("**Performance summary across replications**")
            st.dataframe(native_result["metric_summary"], use_container_width=True, hide_index=True)
            st.markdown("**Station-level performance**")
            st.dataframe(native_result["station_summary"], use_container_width=True, hide_index=True)
            with st.expander("Replication-level and station-level detail"):
                st.markdown("Replication results")
                st.dataframe(native_result["replication_results"], use_container_width=True, hide_index=True)
                st.markdown("Station replication details")
                st.dataframe(native_result["station_replication_details"], use_container_width=True, hide_index=True)
            st.markdown("**Model limitations**")
            for limitation in native_result.get("limitations") or []:
                st.write("- " + str(limitation))
            try:
                native_evidence = build_native_simulation_evidence_bundle(
                    native_inputs,
                    native_result,
                )
                st.download_button(
                    "Download native T071 inputs, replication outputs and SHA-256 manifest",
                    data=native_evidence,
                    file_name="shoir_t071_native_simulation_evidence.zip",
                    mime="application/zip",
                    key="sim_native_evidence_download",
                )
                selected_project = _render_project_selector(
                    user,
                    "sim_native_project",
                    "Attach native T071 practice run evidence to Research Pack project",
                )
                if selected_project and st.button(
                    "Attach native T071 run to research project",
                    key="sim_native_project_attach",
                ):
                    from shoir_research_workspace_ui import attach_generated_evidence_to_project
                    attached = attach_generated_evidence_to_project(
                        user,
                        selected_project,
                        filename="shoir_t071_native_simulation_evidence.zip",
                        raw=native_evidence,
                        evidence_type="NATIVE_SHOIR_T071_SIMULATION_PRACTICE",
                        description=(
                            "Reproducible native SHOIR-IE T071 serial-route simulation, with user-supplied "
                            "inputs, seeded replications, station metrics and SHA-256 evidence. Not Simul8 output."
                        ),
                    )
                    st.json(attached)
            except Exception as exc:
                st.error(f"Native simulation evidence export or attachment failed safely: {type(exc).__name__}: {exc}")

    with tabs[2]:
        st.subheader("Import external replication-level simulation output")
        st.caption("Required: run_id, scenario_id, replication, metric_name, metric_value, unit, software_name and software_version.")
        st.download_button(
            "Download output schema",
            safe_csv_bytes(pd.DataFrame(columns=REQUIRED_COLUMNS + ["metric_definition", "observation_period", "source_file_name", "notes"])),
            "simulation_output_schema.csv",
            "text/csv",
            key="sim_companion_schema_download",
        )
        uploaded = st.file_uploader("Import replication-level output (CSV)", type=["csv"], key="sim_companion_output")
        confidence = st.selectbox("Confidence interval", [0.90, 0.95, 0.99], index=1, key="sim_companion_conf")
        if uploaded:
            raw = uploaded.getvalue()
            if len(raw) > MAX_UPLOAD_BYTES:
                st.error("Upload exceeds 20 MB.")
            else:
                try:
                    frame = read_simulation_output_csv(raw)
                    checked = validate_simulation_output_import(frame)
                    summary = summarize_simulation_replications(frame, confidence)
                    st.success("Output structure checked; source authenticity and model validity are not established.")
                    st.json(checked)
                    st.dataframe(summary, use_container_width=True, hide_index=True)
                    manifest = {
                        **checked,
                        "source_file_name": _safe_filename(uploaded.name),
                        "source_sha256": hashlib.sha256(raw).hexdigest(),
                        "uploaded_by": user,
                        "confidence_level": confidence,
                        "calculated_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
                        "metric_definitions": (
                            frame["metric_definition"].dropna().astype(str).drop_duplicates().tolist()
                            if "metric_definition" in frame else []
                        ),
                    }
                    evidence = build_simulation_evidence_bundle(raw, uploaded.name, manifest, summary)
                    st.download_button(
                        "Download original output + replication summary + manifest",
                        evidence,
                        "simulation_output_evidence.zip",
                        "application/zip",
                        key="sim_companion_evidence",
                    )
                    selected_project = _render_project_selector(
                        user, "sim_companion_output_project", "Attach simulation output evidence to research project"
                    )
                    if selected_project and st.button("Attach simulation output package to project", key="sim_companion_output_attach"):
                        try:
                            from shoir_research_workspace_ui import attach_generated_evidence_to_project
                            attached = attach_generated_evidence_to_project(
                                user, selected_project,
                                filename="simulation_output_evidence.zip",
                                raw=evidence,
                                evidence_type="OTHER_RESEARCH_EVIDENCE",
                                description="Original imported replication output with structural checks, summary and source hash. Native model execution is not authenticated.",
                            )
                            st.json(attached)
                        except Exception as exc:
                            st.error(f"Project attachment failed safely: {type(exc).__name__}: {exc}")
                except Exception as exc:
                    st.error(f"Output import failed safely: {type(exc).__name__}: {exc}")
    st.caption("The existing native T071/T072 tools remain separate. This companion does not replace them or claim direct third-party integration.")
