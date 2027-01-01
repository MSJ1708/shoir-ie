"""The screen for records from other systems. All rules are in ``shoir_record_exchange``."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd
import streamlit as st

import shoir_production_calendar as calendar
import shoir_record_analysis as analysis
import shoir_record_exchange as exchange
from shoir_data_dictionary import TIME_ZONES
from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset, data_context, release
from shoir_safe_export import release_file_name, safe_csv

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
        _analyse(workspace, known)
        _history(workspace, known)
    with st.expander("Contracts: the fields that each kind of record has"):
        st.dataframe(exchange.field_matrix(), hide_index=True, width="stretch")
        one, two, three = st.columns(3)
        name = one.selectbox("Contract", list(exchange.CONTRACTS), format_func=lambda key: exchange.CONTRACTS[key].title, key="exchange_doc")
        one.caption(f"Used for: {exchange.CONTRACTS[name].uses}")
        two.download_button("Field list (CSV)", safe_csv(exchange.field_matrix(), index=False).encode("utf-8-sig"), release_file_name("record_contracts.csv"), "text/csv", key="exchange_doc_csv")
        two.download_button("Empty table (CSV)", (",".join(item.name for item in exchange.CONTRACTS[name].items) + "\n").encode(), release_file_name(f"{name}_template.csv"), "text/csv", key="exchange_doc_template")
        three.download_button("JSON schema", json.dumps(exchange.json_schema(name), indent=2).encode(), f"{name}.schema.json", "application/json", key="exchange_doc_schema")


def _systems(workspace: str, username: str) -> None:
    known, every, aside = exchange.sources(workspace), exchange.runs(workspace), exchange.waiting(workspace)
    if len(known):
        rows = []
        for row in known.to_dict("records"):
            own = every[every["source"] == row["source"]]
            good = own[own["status"].str.startswith("Complete")]
            rows.append({"System": row["source"], "State": exchange.state_of(row, own, int((aside["source"] == row["source"]).sum())), "Product and version": row["product"], "Environment": row["environment"], "Answers for the data": row["steward"],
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
                                  help="Settings, counts and states. No record values except the newest time of change, and no names of people.")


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
    column, since = exchange.next_extract(workspace, name, source)
    if since:
        st.caption(f"For the next extract, ask the system only for rows with {column} from {since} on. One day of overlap is in it; repeated rows change nothing. An extract of changes is not a whole extract.")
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
    asks = f"{tag}_{source}"  # An answer belongs to one table of one system.
    # The sign and the zone are asked for only when the table does not settle them.
    kinds = {name: item.kind for name in picked for item in contract.items if item.name == name}
    in_text = any(isinstance(value, str) and ("." in value or "," in value) for name, column in picked.items() if kinds[name] == exchange.DECIMAL for value in table[column])
    no_zone = any(_no_zone(value) for name, column in picked.items() if kinds[name] == exchange.TIME for value in table[column])
    mark = a.selectbox("Decimal sign in text numbers", [".", ","], index=None, placeholder="Choose", key=f"exchange_mark_{asks}") if in_text else "."
    order = b.selectbox("Dates are written", list(exchange.DATE_ORDERS), key=f"exchange_order_{asks}")
    zone = c.selectbox("Time zone of times without one", TIME_ZONES, index=None, placeholder="Choose", key=f"exchange_zone_{asks}") if no_zone else "UTC"
    whole = st.checkbox("This table is the whole extract: a stored record that is not in it is marked as missing (never deleted)", key=f"exchange_whole_{asks}")
    if not mark or not zone:
        st.info("Choose the " + " and the ".join(text for text, value in (("decimal sign", mark), ("time zone", zone)) if not value) + ". The table does not say it.")
        return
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


def _no_zone(value: Any) -> bool:
    if isinstance(value, str):
        return bool(re.search(r"\d:\d\d", value)) and not re.search(r"(?:[zZ]|[+-]\d\d:?(?:\d\d)?)\s*$", value)
    return isinstance(value, datetime) and value == value and value.tzinfo is None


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
        kinds = [isinstance(value, (int, float)) and not isinstance(value, bool) for value in table[column] if value is not None and value == value]
        for row in result.index:
            old, new = result.at[row, column], edited.at[row, column]
            blank = old is None or old != old
            if (new is None or new == "") if blank else str(old) == str(new):
                continue
            # A number is shown with a point, so a point that is typed over it is a decimal point, whatever sign the texts of this table use.
            number = all(kinds) and bool(kinds) if blank else isinstance(old, (int, float)) and not isinstance(old, bool)
            result.at[row, column] = float(new) if number and re.fullmatch(r"[+-]?\d+\.\d+", str(new).strip()) else new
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
    two.download_button("Records (CSV)", safe_csv(table, index=False).encode("utf-8-sig"), release_file_name(f"{name}.csv"), "text/csv", key="exchange_records_csv")


LOSSES, PLACES, LOAD, DELIVERY, ORDER, CHART, REPAIR = "Production losses and OEE", "Lost time by site, area or line", "Capacity and bottleneck", "Supplier delivery", "Should an item be ordered now?", "Control chart of a measurement", "MTBF and MTTR of a machine"


def _system_for(contract: str, known: pd.DataFrame, place: Any) -> str:
    leads = [row["source"] for row in known.to_dict("records") if contract in json.loads(row["leads_json"] or "[]")]
    names = list(known["source"])
    return place.selectbox(f"{exchange.CONTRACTS[contract].title} from", names, index=names.index(leads[0]) if leads else 0, key=f"exchange_from_{contract}_{leads}")


def _from_shifts(machine: str, first: date, last: date, zone: str, begins: Any) -> tuple[dict[str, Any], list[Any]]:
    """The planned time from the shifts of a machine, when the person asks for it, and the times of these shifts."""
    if not st.checkbox("Work out the planned time from the shifts", key=f"exchange_by_shift_{machine}"):
        return {}, []
    one, two, three = st.columns(3)
    text = one.text_input("Shifts", placeholder="06:00-14:00/30, 14:00-22:00/30", help="Start, end and minutes of breaks. Take planned stops off as well: add them to the breaks.", key=f"exchange_shifts_{machine}")
    chosen = two.multiselect("Working days", calendar.WEEKDAYS, key=f"exchange_weekdays_{machine}")
    off = three.text_input("Days without production", placeholder="2026-04-10, 2026-04-11", key=f"exchange_days_off_{machine}")
    if not text or not chosen:
        st.info("Enter the shifts and choose the working days.")
        return {"Planned time (min)": None}, []
    try:
        closed = {date.fromisoformat(part.strip()) for part in off.split(",") if part.strip()}
    except ValueError:
        st.warning("Write days without production as 2026-04-10, with commas between them.")
        return {"Planned time (min)": None}, []
    try:
        times, minutes = calendar.shift_times(first, last, calendar.read_shifts(text), {calendar.WEEKDAYS.index(name) for name in chosen}, closed, zone, begins)
    except ValueError as exc:
        st.warning(str(exc))
        return {"Planned time (min)": None}, []
    st.caption(f"Planned time from the shifts: {minutes:,.0f} min.")
    return {"Shifts": text, "Working days": ", ".join(chosen), "Days without production": off, "Planned time (min)": minutes}, times


def _analyse(workspace: str, known: pd.DataFrame) -> None:
    st.markdown("#### Get a result from accepted records")
    question = st.selectbox("Question", [LOSSES, PLACES, LOAD, DELIVERY, ORDER, CHART, REPAIR], key="exchange_question")
    columns = st.columns(3)

    def load(contract: str, place: Any) -> analysis.Records:
        return analysis.current(workspace, contract, _system_for(contract, known, place))

    def values(records: analysis.Records, name: str) -> list[str]:
        return sorted({row[name] for row in records.rows if name in row})

    used, entered, work = [], {}, None
    zone, begins, clock = "UTC", calendar.MIDNIGHT, {}
    if question in (LOSSES, PLACES, REPAIR):
        kept, kept_begins = st.session_state.get("exchange_clock_kept", {}).get(workspace, (None, calendar.MIDNIGHT))  # Streamlit forgets a field that another question does not show.
        zone = columns[0].selectbox("Time zone of the plant", TIME_ZONES, index=TIME_ZONES.index(kept) if kept in TIME_ZONES else None, placeholder="Choose", key=f"exchange_plant_zone_{workspace}", help="Days begin and end in this time. Records are stored in UTC.")
        begins = columns[1].time_input("The production day begins at", kept_begins, step=900, key=f"exchange_day_begins_{workspace}")
        if not zone:
            st.info("Choose the time zone of the plant. Without it nobody knows where a day begins.")
            return
        st.session_state["exchange_clock_kept"] = {workspace: (zone, begins)}
        clock = {"Time zone": zone, "The production day begins at": f"{begins:%H:%M}"}

    of_day = f"_{zone}_{begins}"  # The proposed days change with the clock of the plant.

    def days(rows: list[dict[str, Any]], name: str) -> list[date]:
        # What ends exactly when a day begins belongs to the day before.
        return [calendar.production_day(pd.Timestamp(row[name]) - pd.Timedelta(seconds=1 if name == "ended_at" else 0), zone, begins) for row in rows if name in row]

    if question == LOSSES:
        made, stops = load("production_confirmation", columns[0]), load("downtime_event", columns[1])
        used, machines = [made, stops], values(made, "machine")
        if machines:
            machine = columns[2].selectbox("Machine", machines, key="exchange_machine")
            ends = days([row for row in made.rows if row.get("machine") == machine], "ended_at")
            if ends:
                first = columns[0].date_input("From", min(ends), key=f"exchange_first_{machine}{of_day}")
                last = columns[1].date_input("To the end of", max(ends), key=f"exchange_last_{machine}{of_day}")
                planned = columns[2].number_input("Planned production time in this period (min)", min_value=0.0, value=None, help="Shift time without breaks and planned stops.", key=f"exchange_planned_{machine}{of_day}_{first}_{last}")
                pattern, shifts = _from_shifts(machine, first, last, zone, begins)
                planned = pattern.pop("Planned time (min)", planned)
                if first > last:
                    st.warning("The period must end after it starts.")
                    return
                begin, finish = calendar.period(first, last, zone, begins)
                skus = sorted({row["sku"] for row in made.rows if row.get("machine") == machine and "ended_at" in row and begin < pd.Timestamp(row["ended_at"]) <= finish})
                cycles = {sku: columns[at % 3].number_input(f"Ideal cycle time of {sku} (min for one unit)", min_value=0.0, value=None, format="%.4f", key=f"exchange_cycle_{sku}") for at, sku in enumerate(skus)}
                entered = {"Machine": machine, **clock, "From": first, "To the end of": last, **pattern, "Planned time (min)": planned, **{f"Ideal cycle time of {sku} (min)": value for sku, value in cycles.items()}}
                if planned:
                    work = lambda: analysis.production_losses(made.rows, stops.rows, machine, begin, finish, planned, cycles, shifts)  # noqa: E731
    elif question == PLACES:
        stops, places = load("downtime_event", columns[0]), load("equipment", columns[1])
        used, begun = [stops, places], days(stops.rows, "started_at")
        level = columns[2].selectbox("Add up by", list(analysis.LEVELS), index=2, format_func=analysis.LEVELS.get, key="exchange_level")
        if begun and places.rows:
            first = columns[0].date_input("Stops from", min(begun), key=f"exchange_places_first{of_day}")
            last = columns[1].date_input("Stops to the end of", max(begun), key=f"exchange_places_last{of_day}")
            entered, work = {"Level": analysis.LEVELS[level], **clock, "From": first, "To the end of": last}, lambda: analysis.lost_time_by_place(stops.rows, places.rows, level, *calendar.period(first, last, zone, begins))
    elif question == LOAD:
        steps, demand = load("routing_step", columns[0]), load("demand", columns[1])
        used, days = [steps, demand], values(demand, "due_date")
        if days and steps.rows:
            first = columns[0].date_input("Due from", pd.Timestamp(days[0]).date(), key="exchange_load_first")
            last = columns[1].date_input("Due to", pd.Timestamp(days[-1]).date(), key="exchange_load_last")
            due = {row["sku"] for row in demand.rows if str(first) <= row["due_date"] <= str(last)}
            centres = sorted({row["work_centre"] for row in steps.rows if row["sku"] in due})
            free = {name: columns[at % 3].number_input(f"Available time of {name} in this period (min)", min_value=0.0, value=None, help="Shift time of all its machines, without planned stops.", key=f"exchange_free_{name}_{first}_{last}") for at, name in enumerate(centres)}
            entered = {"Due from": first, "Due to": last, **{f"Available time of {name} (min)": value for name, value in free.items()}}
            work = (lambda: analysis.work_centre_load(steps.rows, demand.rows, first, last, free)) if free and None not in free.values() else None
    elif question == DELIVERY:
        orders = load("purchase_order_line", columns[0])
        used, day = [orders], columns[1].date_input("Due by", key="exchange_due")
        entered, work = {"Due by": day}, (lambda: analysis.supplier_delivery(orders.rows, day)) if orders.rows else None
    elif question == ORDER:
        items, stock, orders = load("item", columns[0]), load("stock_balance", columns[1]), load("purchase_order_line", columns[2])
        used, skus = [items, stock, orders], values(items, "sku")
        if skus:
            sku = columns[0].selectbox("Item", skus, key="exchange_item")
            asked = {"Mean demand for one day": columns[1], "Standard deviation of the demand for one day": columns[2], "Cost of placing one order": columns[0], "Cost of holding one unit for one year": columns[1], "Service factor z (1.645 is about 95 %)": columns[2]}
            measured = columns[0].checkbox("Take the lead time and its spread from the received orders", key=f"exchange_measured_{sku}")
            today = columns[1].date_input("Day of the decision", datetime.now(timezone.utc).date(), key="exchange_decision_day")
            window = int(columns[2].number_input("Count deliveries of the last (days)", min_value=1, max_value=36500, value=365, key="exchange_delivery_window"))
            entered = {"Item": sku, "Lead time from": "Received orders" if measured else "Item", "Day of the decision": today, "Count deliveries of the last (days)": window, **{label: place.number_input(label, min_value=0.0, value=None, key=f"exchange_ask_{sku}_{label}") for label, place in asked.items()}}
            numbers = [entered[label] for label in asked]
            if None not in numbers:
                item = next(row for row in items.rows if row["sku"] == sku)
                work = lambda: analysis.replenishment(item, stock.rows, orders.rows, *numbers, as_of=today, from_deliveries=measured, within_days=window)  # noqa: E731
    elif question == CHART:
        found = load("inspection_result", columns[0])
        used, skus = [found], values(found, "sku")
        if skus:
            sku = columns[1].selectbox("Product", skus, key="exchange_chart_sku")
            what = columns[2].selectbox("Characteristic", sorted({row["characteristic"] for row in found.rows if row["sku"] == sku}), key=f"exchange_chart_what_{sku}")
            entered, work = {"Product": sku, "Characteristic": what}, lambda: analysis.control_chart(found.rows, sku, what)
    else:
        jobs = load("maintenance_order", columns[0])
        used, machines = [jobs], values(jobs, "machine")
        if machines:
            machine = columns[1].selectbox("Machine", machines, key="exchange_repair_machine")
            begun = days([row for row in jobs.rows if row["machine"] == machine], "started_at") or [pd.Timestamp.now(tz="UTC").date()]
            first = columns[0].date_input("Jobs from", min(begun), key=f"exchange_repair_first_{machine}{of_day}")
            last = columns[1].date_input("Jobs to the end of", max(begun), key=f"exchange_repair_last_{machine}{of_day}")
            hours = columns[2].number_input("Operating hours in this period (h)", min_value=0.0, value=None, key=f"exchange_hours_{machine}{of_day}_{first}_{last}")
            entered = {"Machine": machine, **clock, "From": first, "To the end of": last, "Operating hours (h)": hours}
            if hours:
                work = lambda: analysis.repair_figures(jobs.rows, machine, *calendar.period(first, last, zone, begins), hours)  # noqa: E731
    if work is None:
        empty = [exchange.CONTRACTS[part.origin["kind"]].title for part in used if not part.rows]
        st.info(f"No accepted records yet: {', '.join(empty)}." if empty else "Enter the missing values. They are not in the records and are never assumed.")
        return
    try:
        result = work()
    except ValueError as exc:
        st.warning(str(exc))
        return
    st.dataframe(pd.DataFrame([(name, f"{value:,.6g}" if isinstance(value, float) else str(value)) for name, value in result.figures.items()], columns=["Figure", "Value"]), hide_index=True, width="stretch")
    for note in result.notes:
        st.warning(note)
    if len(result.table):
        st.dataframe(result.table.head(SHOWN), hide_index=True, width="stretch")
    st.caption(f"Rule: {result.rule}")
    st.info(f"Check before acting: {result.check}")
    if gone := sum(part.gone for part in used):
        st.caption(f"{gone:,} records that the last whole extract no longer had are left out.")
    st.download_button("Result with its records and rule (Excel)", analysis.report(result, used, entered, made_at=exchange._now(), release=release()), "record_result.xlsx", key="exchange_result_xlsx")


def _history(workspace: str, known: pd.DataFrame) -> None:
    every = exchange.runs(workspace)
    if every.empty:
        return
    with st.expander(f"Runs: {len(every):,}"):
        counts = pd.DataFrame([json.loads(text) for text in every["counts_json"]])
        shown = pd.concat([every[["run_id", "started_at", "ended_at", "source", "contract", "contract_version", "status", "actor", "correlation_id", "table_sha256", "message"]], counts], axis=1)
        st.dataframe(shown.head(SHOWN), hide_index=True, width="stretch")
        st.download_button("Runs (CSV)", safe_csv(shown, index=False).encode("utf-8-sig"), release_file_name("exchange_runs.csv"), "text/csv", key="exchange_runs_csv")
        run_id = st.selectbox("Reconciliation of run", every["run_id"], key="exchange_reconcile")
        row = every.set_index("run_id").loc[run_id]
        if row["status"] == "Failed":
            st.error(row["message"])
        else:
            _show(json.loads(row["counts_json"]), json.loads(row["totals_json"]))
