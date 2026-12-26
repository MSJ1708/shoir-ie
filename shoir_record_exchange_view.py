"""The screen for records from other systems. All rules are in ``shoir_record_exchange``."""
from __future__ import annotations

import json
from typing import Any

import pandas as pd
import streamlit as st

import shoir_record_exchange as exchange
from shoir_data_dictionary import TIME_ZONES
from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset, data_context
from shoir_safe_export import safe_csv

NONE = "Not in this table"
SHOWN = 500


def _try(action: Any) -> bool:
    try:
        action()
    except exchange.ExchangeError as exc:
        st.error(str(exc))
        return False
    return True


def _say(text: str) -> None:
    st.session_state["exchange_said"] = text


def render_record_exchange(workspace: str, username: str) -> None:
    exchange.ensure_exchange_schema()
    st.markdown("### Records from other systems")
    st.caption("Bring in an extract of your ERP, MES, WMS, quality or maintenance system, check it against a published contract, and see what was accepted, refused or changed. "
               "The rows come from the active dataset: import a file or read a connection first. Nothing is written back to the other system. "
               "This checks files and reads. It does not mean that a product of a named vendor was tested.")
    if said := st.session_state.pop("exchange_said", ""):
        st.success(said)
    _systems(workspace, username)
    known = exchange.sources(workspace)
    if known.empty:
        st.info("Register the first system above. Then the steps to bring in its records appear here.")
    else:
        _bring_in(workspace, username, known)
        _waiting(workspace, username)
        _accepted(workspace, known)
        _history(workspace, known)
    with st.expander("Contracts: the fields that each kind of record has"):
        st.dataframe(exchange.field_matrix(), hide_index=True, width="stretch")
        one, two, three = st.columns(3)
        name = one.selectbox("Contract", list(exchange.CONTRACTS), format_func=lambda key: exchange.CONTRACTS[key].title, key="exchange_doc")
        one.caption(f"Used for: {exchange.CONTRACTS[name].uses}")
        two.download_button("Field list (CSV)", safe_csv(exchange.field_matrix(), index=False).encode("utf-8-sig"), "record_contracts.csv", "text/csv", key="exchange_doc_csv")
        two.download_button("Empty table (CSV)", (",".join(item.name for item in exchange.CONTRACTS[name].items) + "\n").encode(), f"{name}_template.csv", "text/csv", key="exchange_doc_template")
        three.download_button("JSON schema", json.dumps(exchange.json_schema(name), indent=2).encode(), f"{name}.schema.json", "application/json", key="exchange_doc_schema")


def _systems(workspace: str, username: str) -> None:
    known, every = exchange.sources(workspace), exchange.runs(workspace)
    if len(known):
        rows = []
        for row in known.to_dict("records"):
            own = every[every["source"] == row["source"]]
            good = own[own["status"].str.startswith("Complete")]
            rows.append({"System": row["source"], "State": exchange.state_of(row, own), "Product and version": row["product"], "Environment": row["environment"], "Answers for the data": row["steward"],
                         "Last accepted run (UTC)": good.iloc[0]["ended_at"] if len(good) else "", "Newest change in the source (UTC)": good.iloc[0]["newest_change"] if len(good) else "",
                         "Hours between extracts": row["every_hours"] or None, "Leads for": ", ".join(exchange.CONTRACTS[name].title for name in json.loads(row["leads_json"] or "[]") if name in exchange.CONTRACTS)})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with st.expander("Register or manage a system", expanded=known.empty):
        with st.form("exchange_register", clear_on_submit=True):
            left, right = st.columns(2)
            source = left.text_input("Name of the system", placeholder="ERP Riyadh")
            product = left.text_input("Product, edition and version", placeholder="As the vendor calls it")
            environment = left.selectbox("Environment", exchange.ENVIRONMENTS)
            steward = right.text_input("Who answers for the data")
            hours = right.number_input("Hours between two extracts (0: no fixed interval)", min_value=0.0, value=0.0, step=1.0)
            sent = st.form_submit_button("Register system", type="primary")
        if sent and _try(lambda: exchange.register_source(workspace, source, product, environment, steward, hours, username)):
            _say(f"{source} is registered.")
            st.rerun()
        if len(known):
            one, two, three = st.columns(3)
            name = one.selectbox("System", known["source"], key="exchange_manage")
            paused = bool(known.set_index("source").loc[name, "paused"])
            if one.button("Resume" if paused else "Pause", key="exchange_pause", help="A paused system takes no records. Nothing is deleted."):
                if _try(lambda: exchange.set_paused(workspace, name, not paused)):
                    _say(f"{name} is {'active again' if paused else 'paused'}.")
                    st.rerun()
            contract = two.selectbox("Kind of record", list(exchange.CONTRACTS), format_func=lambda key: exchange.CONTRACTS[key].title, key="exchange_lead_kind")
            if two.button("Let this system lead", key="exchange_lead", help="Its records count when two systems hold the same record. Neither overwrites the other."):
                if _try(lambda: exchange.set_leading(workspace, contract, name)):
                    _say(f"{name} leads for {exchange.CONTRACTS[contract].title.lower()}.")
                    st.rerun()
            three.download_button("Diagnostics for support", json.dumps(exchange.diagnostics(workspace, name), indent=2).encode(), "exchange_diagnostics.json", "application/json", key="exchange_diagnostics",
                                  help="Settings, counts and states. No record values and no names of people.")


def _bring_in(workspace: str, username: str, known: pd.DataFrame) -> None:
    st.markdown("#### Bring in records")
    table = st.session_state.get(SHARED_TABLE_KEYS[0])
    if not isinstance(table, pd.DataFrame) or table.empty:
        st.info("There is no active dataset. Import the extract under Shared Data, or read a connection.")
        return
    context = data_context(dict(st.session_state))
    st.caption(f"Active dataset: {len(table):,} rows, {len(table.columns)} columns, SHA-256 {str(context['table_sha256'])[:12]}")
    one, two = st.columns(2)
    source = one.selectbox("From system", known["source"], key="exchange_source")
    name = two.selectbox("Kind of record", list(exchange.CONTRACTS), format_func=lambda key: exchange.CONTRACTS[key].title, key="exchange_kind")
    contract, columns = exchange.CONTRACTS[name], [str(column) for column in table.columns]
    table = table.set_axis(columns, axis=1)
    chosen, units = exchange.suggest(name, columns)
    tag = f"{name}_{str(context['table_sha256'])[:12]}"
    st.markdown("**Which column holds which field?** A suggestion is only a suggestion: check each one.")
    picked, unit_of, code_of, grid = {}, {}, {}, st.columns(3)
    for at, item in enumerate(contract.items):
        with grid[at % 3]:
            column = st.selectbox(f"{item.name}{' *' if item.required else ''}", [NONE, *columns], index=columns.index(chosen[item.name]) + 1 if item.name in chosen else 0, help=item.meaning, key=f"exchange_col_{tag}_{item.name}")
            if column == NONE:
                continue
            picked[item.name] = column
            if item.unit:
                choices = exchange.units_for(item)
                unit = st.selectbox(f"Unit of {column}", choices, index=choices.index(units[item.name]) if units.get(item.name) in choices else None, placeholder="Choose", key=f"exchange_unit_{tag}_{item.name}_{column}")
                if unit:
                    unit_of[item.name] = unit
            if item.kind == exchange.CODE:
                found = [text for text in dict.fromkeys(str(value).strip() for value in table[column].dropna()) if text and text.casefold() not in item.codes]
                for text in found[:12]:
                    meaning = st.selectbox(f"'{text[:40]}' means", item.codes, index=None, placeholder="Choose", key=f"exchange_code_{tag}_{item.name}_{column}_{text}")
                    if meaning:
                        code_of.setdefault(item.name, {})[text] = meaning
                if len(found) > 12:
                    st.caption(f"{len(found) - 12} more values are not shown. Rows with them are kept aside.")
    a, b, c = st.columns(3)
    mark = a.selectbox("Decimal sign in text numbers", [".", ","], key="exchange_mark")
    order = b.selectbox("Dates are written", list(exchange.DATE_ORDERS), key="exchange_order")
    zone = c.selectbox("Time zone of times without one", TIME_ZONES, key="exchange_zone")
    whole = st.checkbox("This table is the whole extract: a stored record that is not in it is marked as missing (never deleted)", key="exchange_whole")
    settings = exchange.Settings(picked, unit_of, code_of, mark, exchange.DATE_ORDERS[order], zone, whole)
    asked = json.dumps([workspace, source, name, settings.as_dict(), context["table_sha256"]], sort_keys=True)
    if st.button("Look at the result first", type="primary", key="exchange_preview"):
        st.session_state["exchange_asked"] = asked
    if st.session_state.get("exchange_asked") != asked:
        st.caption("Nothing is stored until you have seen the result.")
        return
    try:
        plan = exchange.preview(workspace, name, source, table, settings)
    except exchange.ExchangeError as exc:
        st.error(str(exc))
        return
    _show(plan.counts, plan.totals)
    for note in plan.notes:
        st.warning(note)
    if plan.rejected:
        st.warning(f"{len(plan.rejected):,} rows break the contract. They are kept aside with their original values, and you can correct them.")
        st.dataframe(pd.DataFrame([{"Row": row["row"], "Reason": row["reason"]} for row in plan.rejected[:SHOWN]]), hide_index=True, width="stretch")
    if plan.updated:
        with st.expander(f"What changes in {len(plan.updated):,} stored records"):
            st.dataframe(_differences(plan.updated[:SHOWN]), hide_index=True, width="stretch")
    many = len(plan.missing) * 2 > plan.known
    sure = st.checkbox(f"The extract is complete although {len(plan.missing):,} of {plan.known:,} stored records are not in it", key="exchange_sure") if many else False
    if st.button("Store this result", key="exchange_store", disabled=many and not sure):
        if _try(lambda: _say(f"Run {exchange.run(workspace, name, source, table, settings, username, expected=plan, accept_missing=sure)} is recorded in your workspace.")):
            st.session_state.pop("exchange_asked", None)
            st.rerun()


def _show(counts: dict[str, int], totals: list[dict[str, Any]]) -> None:
    st.dataframe(pd.DataFrame([counts]), hide_index=True, width="stretch")
    st.caption("Every row that was read is in exactly one of the groups created, updated, unchanged, same row twice, replaced, older or rejected."
               if exchange.balanced(counts) else "The groups do not add up to the rows that were read. Do not use this run and tell support.")
    if totals:
        st.dataframe(pd.DataFrame(totals), hide_index=True, width="stretch")
        st.caption("Control sums, to compare with a report of the other system. They add all units of measure together. A difference comes from rows that were not accepted.")


def _differences(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame([{"Key": " / ".join(json.loads(row["key"])), "Field": name, "Stored": str(row["before"].get(name, "")), "New": str(row["values"].get(name, ""))}
                         for row in rows for name in sorted(set(row["before"]) | set(row["values"])) if row["before"].get(name) != row["values"].get(name)])


def _waiting(workspace: str, username: str) -> None:
    rows = exchange.waiting(workspace)
    if rows.empty:
        return
    st.markdown(f"#### Rows kept aside: {len(rows):,}")
    run_id = st.selectbox("Run", list(dict.fromkeys(rows["run_id"])), format_func=lambda key: f"{key}, {rows[rows['run_id'] == key].iloc[0]['source']}, {(rows['run_id'] == key).sum():,} rows", key="exchange_aside_run")
    own = rows[rows["run_id"] == run_id].head(SHOWN)
    table = pd.DataFrame([json.loads(text) for text in own["original_json"]], index=own["row_no"].rename("Row"))
    st.dataframe(own[["row_no", "reason"]].rename(columns={"row_no": "Row", "reason": "Reason"}), hide_index=True, width="stretch")
    edited = st.data_editor(table.astype(object).where(table.notna(), None).map(lambda value: None if value is None else str(value)), width="stretch", key=f"exchange_edit_{run_id}_{len(own)}")
    picked = st.multiselect("Rows", list(own["row_no"]), default=list(own["row_no"]) if len(own) <= 20 else [], key=f"exchange_rows_{run_id}_{len(own)}")
    note = st.text_input("What was corrected, or why the rows are not used", key="exchange_note")
    one, two = st.columns(2)
    if one.button("Send the corrected rows again", key="exchange_again", disabled=not picked):
        if _try(lambda: _say(f"Run {exchange.replay(workspace, run_id, _as_before(table, edited).loc[picked], username, note)} took the corrected rows. Rows that are still wrong wait under it.")):
            st.rerun()
    if two.button("Do not use these rows", key="exchange_dismiss", disabled=not picked):
        if _try(lambda: exchange.dismiss(workspace, run_id, picked, username, note)):
            _say(f"{len(picked)} rows are closed. They stay on record with your reason.")
            st.rerun()


def _as_before(table: pd.DataFrame, edited: pd.DataFrame) -> pd.DataFrame:
    """The edited texts, and the original value, a number for example, wherever nothing was edited."""
    result = table.astype(object).copy()
    for column in result.columns:
        for row in result.index:
            old, new = result.at[row, column], edited.at[row, column]
            blank = old is None or old != old
            if (new is None or new == "") if blank else str(old) == str(new):
                continue
            result.at[row, column] = new
    return result


def _accepted(workspace: str, known: pd.DataFrame) -> None:
    st.markdown("#### Accepted records")
    one, two = st.columns(2)
    name = one.selectbox("Kind of record", list(exchange.CONTRACTS), format_func=lambda key: exchange.CONTRACTS[key].title, key="exchange_open_kind")
    leads = [row["source"] for row in known.to_dict("records") if name in json.loads(row["leads_json"] or "[]")]
    names = list(known["source"])
    source = two.selectbox("System", names, index=names.index(leads[0]) if leads else 0, key=f"exchange_open_{name}_{leads}")
    table = exchange.records(workspace, name, source)
    if table.empty:
        st.info(f"No accepted records of this kind from {source}.")
        return
    st.dataframe(table.head(SHOWN), hide_index=True, width="stretch")
    if len(table) > SHOWN:
        st.caption(f"The first {SHOWN} of {len(table):,} records are shown.")
    double = exchange.two_systems(workspace, name)
    if len(double):
        st.warning(f"Two systems disagree on {double['Key'].nunique():,} records. " + (f"{leads[0]} leads." if leads else "No system leads: choose one above before you use the records."))
        st.dataframe(double.head(SHOWN), hide_index=True, width="stretch")
    one, two = st.columns(2)
    if one.button("Use these records as the active dataset", key="exchange_use"):
        activate_dataset(st.session_state, table, source=f"{source}: {exchange.CONTRACTS[name].title}", status="CONTRACT CHECKED", source_key="record_exchange", version=exchange.CONTRACTS[name].version)
        _say(f"{len(table):,} records are the active dataset.")
        st.rerun()
    two.download_button("Records (CSV)", safe_csv(table, index=False).encode("utf-8-sig"), f"{name}.csv", "text/csv", key="exchange_records_csv")


def _history(workspace: str, known: pd.DataFrame) -> None:
    every = exchange.runs(workspace)
    if every.empty:
        return
    with st.expander(f"Runs: {len(every):,}"):
        counts = pd.DataFrame([json.loads(text) for text in every["counts_json"]])
        shown = pd.concat([every[["run_id", "started_at", "ended_at", "source", "contract", "contract_version", "status", "actor", "correlation_id", "table_sha256", "message"]], counts], axis=1)
        st.dataframe(shown.head(SHOWN), hide_index=True, width="stretch")
        st.download_button("Runs (CSV)", safe_csv(shown, index=False).encode("utf-8-sig"), "exchange_runs.csv", "text/csv", key="exchange_runs_csv")
        run_id = st.selectbox("Reconciliation of run", every["run_id"], key="exchange_reconcile")
        row = every.set_index("run_id").loc[run_id]
        if row["status"] == "Failed":
            st.error(row["message"])
        else:
            _show(json.loads(row["counts_json"]), json.loads(row["totals_json"]))
