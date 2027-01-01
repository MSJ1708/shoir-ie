"""From accepted records to a result: production losses, lost time by place, supplier delivery, replenishment, control chart, repair figures.

The records come from ``shoir_record_exchange``; the formulas are the shared ones in ``shoir_target_engines``. What a record
does not hold (planned time, ideal cycle, demand, operating hours) is asked for, never assumed. Rows that cannot be used are
counted. Every result names its records, its rule and what a person must check before acting.
"""
from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Mapping, Sequence

import pandas as pd

import shoir_record_exchange as exchange
from shoir_target_engines import analyze_mtbf_mttr, analyze_spc_individuals, calculate_oee, plan_inventory_policy

Record = Mapping[str, Any]


@dataclass
class Result:
    title: str
    figures: dict[str, Any]
    rule: str
    check: str
    table: pd.DataFrame = field(default_factory=pd.DataFrame)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Records:
    """The current records of one kind from one system. Those that the last whole extract no longer had are left out."""

    rows: list[dict[str, Any]]
    gone: int
    origin: dict[str, Any]


def current(workspace: str, contract: str, source: str, *, db_path: str = exchange.DB) -> Records:
    found = exchange.stored_values(workspace, contract, source, db_path=db_path)
    rows = [values for values, missing, _run in found if not missing]
    return Records(rows, len(found) - len(rows), {"kind": contract, "contract": exchange.CONTRACTS[contract].version, "system": source, "records": len(rows), "last_runs": sorted({run for _values, _missing, run in found})})


def _time(text: str) -> pd.Timestamp:
    return pd.Timestamp(text)


def _refuse(count: int, what: str) -> None:
    if count:
        raise ValueError(f"{count:,} {what}")


def _span(stop: Record) -> tuple[pd.Timestamp, pd.Timestamp]:
    start = _time(stop["started_at"])
    return start, _time(stop["ended_at"]) if "ended_at" in stop else start + pd.Timedelta(minutes=stop["downtime"])


def _minutes_within(stop: Record, windows: Sequence[tuple[pd.Timestamp, pd.Timestamp]]) -> float:
    """The downtime of a stop that lies in some stretches of time. Downtime shorter than its span counts as spread evenly over it."""
    start, end = _span(stop)
    if start == end:
        return stop["downtime"] if any(first <= start < last for first, last in windows) else 0.0
    inside = math.fsum(max(0.0, (min(end, last) - max(start, first)).total_seconds()) for first, last in windows)
    return stop["downtime"] * (inside / (end - start).total_seconds())


def production_losses(confirmations: Sequence[Record], stops: Sequence[Record], machine: str, start: pd.Timestamp, end: pd.Timestamp, planned_minutes: float, cycles: Mapping[str, float], shifts: Sequence[tuple[pd.Timestamp, pd.Timestamp]] = ()) -> Result:
    """OEE of one machine in one period. ``cycles`` holds the ideal minutes for one unit of each product.

    With ``shifts``, their start and end, a stop counts only as far as it lies in a shift.
    """
    if not start < end:
        raise ValueError("The period must end after it starts.")
    if not 0 < planned_minutes <= (end - start).total_seconds() / 60 + 1e-9:
        raise ValueError("The planned production time must be above zero and fit into the period.")
    own = [row for row in confirmations if row.get("machine") == machine]
    _refuse(sum("ended_at" not in row for row in own), "confirmations of this machine have no end time, so nobody knows whether they belong to the period.")
    _refuse(sum("started_at" in row and _time(row["started_at"]) < end < _time(row["ended_at"]) for row in own), "confirmations end after the period. Choose a period that holds them whole.")
    made = [row for row in own if start < _time(row["ended_at"]) <= end]
    _refuse(sum("started_at" in row and _time(row["started_at"]) < start for row in made), "confirmations began before the period. Choose a period that holds them whole.")
    if not made:
        raise ValueError("No confirmation of this machine ends in the period.")
    if len({row["unit_of_measure"] for row in made}) > 1:
        raise ValueError("The confirmations use several units of measure. Units, boxes and kilograms cannot be added.")
    unknown = sorted({row["sku"] for row in made} - {sku for sku, value in cycles.items() if value and math.isfinite(value) and value > 0})
    if unknown:
        raise ValueError(f"Enter the ideal cycle time of: {', '.join(unknown[:10])}.")
    halted = [row for row in stops if row["machine"] == machine]
    _refuse(sum("started_at" not in row for row in halted), "stops of this machine have no start time, so nobody knows whether they belong to the period.")
    spans = sorted((*_span(row), index) for index, row in enumerate(halted))
    inside = [(first, last, halted[index]) for first, last, index in spans if first < end and last > start]
    _refuse(sum(first < start or last > end for first, last, _row in inside), "stops cross the edge of the period. Choose a period that holds them whole.")
    _refuse(sum(later[0] < earlier[1] for earlier, later in zip(inside, inside[1:])), "stops overlap another one, so their time would be counted twice.")
    _refuse(sum("ended_at" in row and row["downtime"] > (last - first).total_seconds() / 60 + 1 for first, last, row in inside), "stops last longer than the time between their start and end.")
    unplanned = [row for _first, _last, row in inside if row.get("planned") != "yes"]
    lost = [_minutes_within(row, shifts) if shifts else row["downtime"] for row in unplanned]
    good = math.fsum(row["good_qty"] for row in made)
    total = good + math.fsum(row.get("scrap_qty", 0.0) for row in made)
    if total <= 0:
        raise ValueError("The confirmations hold no units.")
    ideal = math.fsum((row["good_qty"] + row.get("scrap_qty", 0.0)) * cycles[row["sku"]] for row in made)
    down = math.fsum(lost)
    breaks = math.fsum((last - first).total_seconds() / 60 for first, last in shifts) - planned_minutes if shifts else 0.0
    if breaks > 1e-6 and down >= planned_minutes:
        raise ValueError(f"The stops take {down:,.0f} min of the shifts, but only {planned_minutes:,.0f} min are planned, because {breaks:,.0f} min are breaks. The shifts do not say when the breaks are, so take them out of the downtime or enter the planned time yourself.")
    oee = calculate_oee(planned_minutes, down, ideal / total, total, good)
    reasons: Counter[str] = Counter()
    for row, minutes in zip(unplanned, lost):
        if minutes:
            reasons[row.get("reason", "No reason recorded")] += minutes
    table = pd.DataFrame([{"Reason": reason, "Downtime (min)": minutes, "Share of downtime (%)": minutes / down * 100} for reason, minutes in sorted(reasons.items(), key=lambda item: (-item[1], item[0])) if down])
    notes = []
    if (outside := math.fsum(row["downtime"] for row in unplanned) - down) > 1e-6:
        notes.append(f"{outside:,.0f} min of unplanned stops lie outside the shifts. They are not counted.")
    if breaks > 1e-6 and down:
        notes.append("The shifts do not say when the breaks are. A stop during a break counts as lost time, so availability can be too low.")
    if shifts and (extra := sum(not any(first < _time(row["ended_at"]) <= last for first, last in shifts) for row in made)):
        notes.append(f"{extra:,} confirmations end outside the shifts. Their units count, but that time is not in the planned time, so performance can be too high.")
    if nameless := sum("machine" not in row for row in confirmations):
        notes.append(f"{nameless:,} confirmations of this system name no machine. They are not in this result, and some can belong to this machine.")
    if short := sum("ended_at" in row and row["downtime"] < (last - first).total_seconds() / 60 - 1 for first, last, row in inside):
        notes.append(f"{short:,} stops have less downtime than the time between their start and end. The recorded downtime is used.")
    if left := len(inside) - len(unplanned):
        notes.append(f"{left:,} planned stops are not counted as downtime. The planned production time must already leave them out.")
    if unsaid := sum("planned" not in row for row in unplanned):
        notes.append(f"{unsaid:,} stops do not say whether they were planned. They count as unplanned.")
    if blank := sum("scrap_qty" not in row for row in made):
        notes.append(f"{blank:,} confirmations hold no scrap quantity. It counts as zero, so quality can be too high.")
    if oee["performance_pct"] > 100:
        notes.append("Performance is above 100 %. The ideal cycle time is too long, or stops or units were recorded wrongly. The value is not cut.")
    return Result("Production losses and OEE", {"OEE (%)": oee["oee_pct"], "Availability (%)": oee["availability_pct"], "Performance (%)": oee["performance_pct"], "Quality (%)": oee["quality_pct"],
                  "Planned time (min)": planned_minutes, "Unplanned downtime (min)": down, "Units": total, "Good units": good},
                  "OEE = availability × performance × quality. Availability = (planned time − unplanned downtime) ÷ planned time. Performance = ideal time of all units ÷ running time. Quality = good ÷ all units. A confirmation belongs to the period in which it ends.",
                  "Compare the planned time and the ideal cycle time with the shift plan and the machine data before you decide on a loss.", table, notes)


LEVELS = {"facility": "Site", "area": "Area", "line": "Line", "machine": "Machine"}


def lost_time_by_place(stops: Sequence[Record], equipment: Sequence[Record], level: str, start: pd.Timestamp, end: pd.Timestamp) -> Result:
    """Unplanned downtime of every machine, added up to its line, area or site."""
    if not start < end:
        raise ValueError("The period must end after it starts.")
    if not equipment:
        raise ValueError("There is no equipment list, so nobody knows which machine belongs to which line, area or site.")
    _refuse(sum("started_at" not in row for row in stops), "stops have no start time, so nobody knows whether they belong to the period.")
    levels = list(LEVELS)[:list(LEVELS).index(level) + 1]
    place = {row["machine"]: row for row in equipment}
    inside = sorted(((*_span(row), row) for row in stops), key=lambda item: (item[2]["machine"], item[0], item[1]))
    inside = [(first, last, row) for first, last, row in inside if first < end and (last > start or first >= start)]
    several = sorted({row["machine"] for *_, row in inside} & {name for name, count in Counter(row["machine"] for row in equipment).items() if count > 1})
    if several:
        raise ValueError(f"The equipment list has more than one machine named {', '.join(several[:5])}, and a stop does not say which one stood still. Give each machine its own name.")
    _refuse(sum(a[2]["machine"] == b[2]["machine"] and b[0] < a[1] for a, b in zip(inside, inside[1:])), "stops overlap another one of the same machine, so their time would be counted twice.")
    _refuse(sum("ended_at" in row and row["downtime"] > (last - first).total_seconds() / 60 + 1 for first, last, row in inside), "stops last longer than the time between their start and end.")
    unplanned = [row for *_, row in inside if row.get("planned") != "yes"]
    if not unplanned:
        raise ValueError("There is no unplanned stop in this period.")

    def where(machine: str) -> tuple[str, ...]:
        if machine not in place:
            parts = ["Not in the equipment list", *[""] * (len(levels) - 1)]
            return (*parts[:-1], machine) if level == "machine" else tuple(parts)
        return tuple(place[machine].get(name, f"No {name} recorded") for name in levels)

    minutes: Counter[tuple[str, ...]] = Counter()
    count: Counter[tuple[str, ...]] = Counter()
    reasons: dict[tuple[str, ...], Counter[str]] = {}
    for row in unplanned:
        spot = where(row["machine"])
        lost = _minutes_within(row, [(start, end)])
        minutes[spot] += lost
        count[spot] += 1
        reasons.setdefault(spot, Counter())[row.get("reason", "No reason recorded")] += lost
    total = math.fsum(minutes.values())
    rows, order = [], sorted(minutes, key=lambda spot: (-minutes[spot], spot))
    for spot in order:
        reason, most = min(reasons[spot].items(), key=lambda item: (-item[1], item[0]))
        rows.append({**{LEVELS[name]: part for name, part in zip(levels, spot)}, "Stops": count[spot], "Downtime (min)": minutes[spot], "Share of downtime (%)": minutes[spot] / total * 100 if total else 0.0, "Largest reason": reason, "Its downtime (min)": most})
    notes = []
    if absent := sorted({row["machine"] for row in unplanned} - set(place)):
        notes.append(f"{len(absent):,} machines are not in the equipment list: {', '.join(absent[:10])}. Their time is shown on its own and belongs to no site.")
    if left := len(inside) - len(unplanned):
        notes.append(f"{left:,} planned stops are not counted.")
    if unsaid := sum("planned" not in row for row in unplanned):
        notes.append(f"{unsaid:,} stops do not say whether they were planned. They count as unplanned.")
    if silent := len(set(place) - {row["machine"] for *_, row in inside}):
        notes.append(f"{silent:,} machines of the list have no stop in this period. They can have run without a stop, or nobody recorded it.")
    if crossing := sum(first < start or last > end for first, last, _row in inside):
        notes.append(f"{crossing:,} stops cross the edge of the period. Only their time inside it is counted.")
    if short := sum("ended_at" in row and row["downtime"] < (last - first).total_seconds() / 60 - 1 for first, last, row in inside):
        notes.append(f"{short:,} stops have less downtime than the time between their start and end. The recorded downtime is used.")
    return Result("Lost time by place", {"Stops": len(unplanned), "Downtime (min)": total, "Most time lost at": " / ".join(part for part in order[0] if part)},
                  "The unplanned downtime of each machine is added up to its place in the equipment list. A stop that crosses the edge of the period counts with its part inside.",
                  "These are machine minutes, not lost output. One stop of a bottleneck can cost more than long stops elsewhere, and machines that stand still together are all counted.", pd.DataFrame(rows), notes)


def supplier_delivery(lines: Sequence[Record], as_of: date) -> Result:
    """Each supplier's lines that were due by ``as_of``: complete and on time, accepted share, lead time."""
    rows, undated = [], sum("promised_date" not in row for row in lines)
    _refuse(sum("received_date" in row and "received_qty" not in row for row in lines), "lines have a receipt date but no received quantity, so nobody knows whether they are complete.")
    if lines and not any("received_qty" in row for row in lines):
        raise ValueError("No order line says how much was received. Bring in the received quantity, with 0 for lines that did not arrive.")
    unproven = 0
    for supplier in sorted({row["supplier"] for row in lines}):
        own = [row for row in lines if row["supplier"] == supplier]
        due = [row for row in own if "promised_date" in row and date.fromisoformat(row["promised_date"]) <= as_of]
        unproven += sum(row.get("received_qty", 0) > 0 and "received_date" not in row for row in due)
        kept = [row for row in due if row.get("received_qty", 0.0) >= row["ordered_qty"] and "received_date" in row and row["received_date"] <= row["promised_date"]]
        checked = [row for row in own if row.get("received_qty", 0) > 0 and "accepted_qty" in row]
        waits = [(date.fromisoformat(row["received_date"]) - date.fromisoformat(row["order_date"])).days for row in own if "order_date" in row and "received_date" in row]
        rows.append({"Supplier": supplier, "Lines due": len(due), "Complete and on time": len(kept), "Complete and on time (%)": len(kept) / len(due) * 100 if due else None,
                     "Accepted share, mean of lines (%)": statistics.fmean(row["accepted_qty"] / row["received_qty"] for row in checked) * 100 if checked else None, "Lines inspected": len(checked),
                     "Lead time, mean (day)": statistics.fmean(waits) if waits else None, "Lead time, standard deviation (day)": statistics.stdev(waits) if len(waits) > 1 else None, "Lines with a lead time": len(waits)})
    table = pd.DataFrame(rows)
    if table.empty or not table["Lines due"].sum():
        raise ValueError("No order line with a promised date was due by this day.")
    notes = [f"{undated:,} lines have no promised date and are not judged."] if undated else []
    if unproven:
        notes.append(f"{unproven:,} received lines have no receipt date. They count as not on time, because nothing shows that they were.")
    if blank := sum("received_qty" not in row and "promised_date" in row and date.fromisoformat(row["promised_date"]) <= as_of for row in lines):
        notes.append(f"{blank:,} due lines have no received quantity. They count as not received.")
    if few := [row["Supplier"] for row in rows if 0 < row["Lines due"] < 20]:
        notes.append(f"Fewer than 20 lines were due from {', '.join(few[:5])}{' and others' if len(few) > 5 else ''}: a percentage from so few lines can change a lot with the next one.")
    due_total, kept_total = int(table["Lines due"].sum()), int(table["Complete and on time"].sum())
    return Result("Supplier delivery", {"Lines due": due_total, "Complete and on time": kept_total, "Complete and on time (%)": kept_total / due_total * 100},
                  "A line is complete and on time when the whole ordered quantity arrived by the promised date. One receipt date for each line: with several deliveries it must be the last. Lead time = receipt date − order date, in calendar days.",
                  "Ask the supplier and your receiving staff about late lines before you judge: the promised date may have been moved by agreement.", table, notes)


FEWEST_DELIVERIES = 5


def delivery_days(lines: Sequence[Record], as_of: date, within_days: int) -> tuple[list[int], list[str]]:
    """Days from order to receipt of the deliveries of one item, and what was left out.

    Only order lines that arrived in full in the last ``within_days`` days count. Lines of one order that arrive on
    one day are one delivery.
    """
    found, part, undated, outside = set(), 0, 0, 0
    for row in lines:
        if row.get("received_qty", 0) <= 0:
            continue
        if "order_date" not in row or "received_date" not in row:
            undated += 1
        elif 0 <= (as_of - date.fromisoformat(row["received_date"])).days < within_days:
            if row["received_qty"] < row["ordered_qty"]:
                part += 1
            else:
                found.add((row["order_id"], row["supplier"], row["order_date"], row["received_date"]))
        else:
            outside += 1
    left_out = [f"{count:,} received order lines {why}. They are not in the lead time." for count, why in ((undated, "have no order date or no receipt date"), (part, "arrived only in part"), (outside, f"arrived before the last {within_days:,} days or after {as_of}")) if count]
    if len(who := {supplier for _order, supplier, _placed, _received in found}) > 1:
        left_out.append(f"The deliveries come from {len(who)} suppliers. If you order from one of them, its own lead time can be shorter or longer.")
    return sorted((date.fromisoformat(received) - date.fromisoformat(placed)).days for _order, _supplier, placed, received in found), left_out


def replenishment(item: Record, stock: Sequence[Record], lines: Sequence[Record], mean_demand: float, demand_deviation: float, order_cost: float, holding_cost: float, service_factor: float, *, as_of: date, from_deliveries: bool = False, within_days: int = 365) -> Result:
    """Should this item be ordered now? Stock that is free to use plus what is on order, against the reorder point.

    ``from_deliveries`` takes the lead time and its spread from the orders received in the ``within_days`` days up to
    ``as_of``, not from the item.
    """
    sku, unit = item["sku"], item["unit_of_measure"]
    took, left_out = delivery_days([row for row in lines if row["sku"] == sku], as_of, within_days)
    if from_deliveries and len(took) < FEWEST_DELIVERIES:
        raise ValueError(f"{len(took)} complete deliveries of {sku} arrived in the {within_days:,} days up to {as_of}. At least {FEWEST_DELIVERIES} are needed to see how much the lead time varies. " + " ".join(left_out))
    if not from_deliveries and "lead_time" not in item:
        raise ValueError(f"The item {sku} has no lead time.")
    lead, spread = (statistics.fmean(took), statistics.stdev(took)) if from_deliveries else (item["lead_time"], 0.0)
    own, ordered = [row for row in stock if row["sku"] == sku], [row for row in lines if row["sku"] == sku]
    if not own:
        raise ValueError(f"There is no stock record of {sku}. No record is not the same as no stock.")
    _refuse(sum("usable_qty" not in row for row in own), "stock records of this item do not say what is free to use.")
    strange = sorted({row["unit_of_measure"] for row in (*own, *ordered)} - {unit})
    if strange:
        raise ValueError(f"The item is kept in {unit}, but records also use {', '.join(strange)}. Different units cannot be added.")
    _refuse(sum("received_date" in row and "received_qty" not in row for row in ordered), "order lines of this item have a receipt date but no received quantity, so nobody knows what is still to come.")
    if ordered and not any("received_qty" in row for row in lines):
        raise ValueError("No order line says how much was received, so old orders would count as still to come. Bring in the received quantity, with 0 for open lines.")
    open_lines = [max(0.0, row["ordered_qty"] - row.get("received_qty", 0.0)) for row in ordered]
    waiting = math.fsum(max(0.0, row["received_qty"] - row["accepted_qty"]) for row in ordered if "received_qty" in row and "accepted_qty" in row)
    policy = plan_inventory_policy(mean_demand, demand_deviation, lead, order_cost, holding_cost, service_factor_z=service_factor, lead_time_stddev_days=spread)
    usable, coming, point = math.fsum(row["usable_qty"] for row in own), math.fsum(open_lines), policy["reorder_point_units"]
    position, amount = usable + coming, 0.0
    if position <= point:
        lot = policy["economic_order_quantity_units"]
        amount = max(lot * (math.floor((point - position) / lot + 1e-9) + 1), item.get("minimum_order_qty", 0.0))  # So many lots that the position ends above the reorder point.
        pack = item.get("pack_qty", 0.0)
        amount = math.ceil(amount / pack - 1e-9) * pack if pack > 0 else float(math.ceil(amount - 1e-9))
    notes = [f"{waiting:g} {unit} were received but not accepted. They are not counted as stock."] if waiting else []
    if from_deliveries:
        if len(took) < 20:
            notes.append(f"The spread of the lead time comes from {len(took)} deliveries only and is uncertain.")
        notes += left_out
    elif len(took) >= FEWEST_DELIVERIES:
        notes.append(f"The lead time of the item, {lead:g} days, counts as fixed. The {len(took)} complete deliveries of the {within_days:,} days up to {as_of} took {took[0]} to {took[-1]} days, {statistics.fmean(took):.1f} on average. Take the lead time from the deliveries to hold stock for that.")
    longest = max(took) if from_deliveries else lead
    late = [(as_of - date.fromisoformat(row["order_date"])).days for row, still in zip(ordered, open_lines) if still > 0 and "order_date" in row]
    if late := [age for age in late if age > longest]:
        notes.append(f"{len(late):,} order lines are open for longer than {'the longest of these deliveries' if from_deliveries else 'the lead time'}, {longest:g} days; the oldest for {max(late):,} days. If they are really late, the lead time is longer than the one used here and the reorder point is too low. Their quantity counts as on order. Close them in the source system if nothing more will come.")
    if undated := sum(still > 0 and "order_date" not in row for row, still in zip(ordered, open_lines)):
        notes.append(f"{undated:,} open order lines have no order date, so nobody can see whether they are late.")
    if blank := sum("received_qty" not in row for row in ordered):
        notes.append(f"{blank:,} order lines have no received quantity. They count as still to come in full.")
    if not ordered:
        notes.append("There is no order line of this item. If orders exist that were not brought in, the proposal is too high.")
    if amount > 2 * policy["economic_order_quantity_units"]:
        notes.append("The proposed quantity is more than twice the cheapest one, because of the smallest order, the pack or a large shortage.")
    return Result("Replenishment", {"Decision": "Order now" if amount else "No order needed now", "Proposed quantity": amount, "Free to use": usable, "On order": coming, "Stock position": position, "Reorder point": point,
                  "Safety stock": policy["safety_stock_units"], "Cheapest order quantity": policy["economic_order_quantity_units"], "Unit": unit, "Lead time (day)": lead, "Standard deviation of the lead time (day)": spread},
                  "Order when free stock + open orders ≤ reorder point: the cheapest quantity, as often as needed to end above the reorder point, then the smallest order and full packs. " + policy["formula"], "The proposal is not an order. " + policy["warning"] + " Check shelf life, budget and open orders.", pd.DataFrame(), notes)


def control_chart(results: Sequence[Record], sku: str, characteristic: str) -> Result:
    """Individuals chart of one measured characteristic of one product, in the order of measuring."""
    own = [row for row in results if row["sku"] == sku and row["characteristic"] == characteristic and "measured_value" in row]
    _refuse(sum("inspected_at" not in row for row in own), "measurements have no time. A control chart needs their order.")
    units = sorted({row.get("value_unit", "") for row in own})
    if len(units) > 1 or units == [""]:
        raise ValueError("The measurements need one and the same unit. Found: " + (", ".join(unit or "none" for unit in units) or "no measurements") + ".")
    own.sort(key=lambda row: _time(row["inspected_at"]))
    chart = analyze_spc_individuals([row["measured_value"] for row in own], unit=units[0]) if own else None
    if chart is None:
        raise ValueError("There are no measurements of this characteristic.")
    outside = set(chart["individuals_signal_observations"])
    table = pd.DataFrame([{"Order": at, "Inspection": row["inspection_id"], "Time (UTC)": row["inspected_at"], f"Value ({units[0]})": row["measured_value"], "Outside the limits": "Yes" if at in outside else ""} for at, row in enumerate(own, 1)])
    notes = []
    jumps = chart["moving_range_signal_end_observations"]
    if jumps:
        notes.append(f"Large jumps from one measurement to the next at: {', '.join(map(str, jumps[:20]))}. The spread changed there, even where the values are inside the limits.")
    if len({row["inspected_at"] for row in own}) < len(own):
        notes.append("Several measurements have the same time. Their order, and so the limits, is not certain.")
    if len({row.get("machine", "") for row in own}) > 1:
        notes.append("The measurements come from several machines. One chart for all can hide a difference between them.")
    if len(own) < 20:
        notes.append(f"Limits from only {len(own)} measurements are rough. About 20 to 25 are usual.")
    return Result("Control chart", {"Measurements": len(own), "Outside the limits": len(outside), "Large jumps between two": len(jumps), f"Mean ({units[0]})": chart["mean"], f"Lower control limit ({units[0]})": chart["individuals_lcl"], f"Upper control limit ({units[0]})": chart["individuals_ucl"]},
                  chart["formula"], "Control limits say what the process does, not what the customer accepts. " + chart["warning"], table, notes)


def repair_figures(jobs: Sequence[Record], machine: str, start: pd.Timestamp, end: pd.Timestamp, operating_hours: float) -> Result:
    """MTBF and MTTR of one machine from its corrective jobs that began in the period."""
    if not start < end:
        raise ValueError("The period must end after it starts.")
    own = [row for row in jobs if row["machine"] == machine and row["kind"] == "corrective"]
    _refuse(sum("started_at" not in row for row in own), "corrective jobs have no start time, so nobody knows whether they belong to the period.")
    own = [row for row in own if start <= _time(row["started_at"]) < end]
    if not 0 < operating_hours <= (end - start).total_seconds() / 3600 + 1e-9:
        raise ValueError("The operating hours must be above zero and fit into the period.")
    if not own:
        raise ValueError("There is no corrective job of this machine in the period. Without a failure there is no mean time between failures.")
    _refuse(sum("repair_time" not in row for row in own), "corrective jobs have no repair time.")
    found = analyze_mtbf_mttr(operating_hours, [row["repair_time"] for row in own])
    codes = Counter(row.get("failure_code", "No code recorded") for row in own)
    table = pd.DataFrame([{"Failure code": code, "Failures": count, "Repair time (h)": math.fsum(row["repair_time"] for row in own if row.get("failure_code", "No code recorded") == code)} for code, count in sorted(codes.items(), key=lambda item: (-item[1], item[0]))])
    notes = ["Fewer than 5 failures: the mean time between failures is very uncertain."] if len(own) < 5 else []
    return Result("Repair figures", {"Failures": len(own), "MTBF (h)": found["mtbf_hours"], "MTTR (h)": found["mttr_hours"], "Availability estimate (%)": found["steady_state_availability_estimate_pct"]},
                  found["formula"], "A job belongs to the period in which it begins. " + found["warning"], table, notes)


def work_centre_load(steps: Sequence[Record], demand: Sequence[Record], first: date, last: date, available: Mapping[str, float]) -> Result:
    """The time that the demand of a period needs at each work centre, against the time that is there."""
    if first > last:
        raise ValueError("The period must end after it starts.")
    wanted = [row for row in demand if first <= date.fromisoformat(row["due_date"]) <= last and row["demand_qty"] > 0]
    if not wanted:
        raise ValueError("No demand is due in this period.")
    needed: Counter[str] = Counter()
    for row in wanted:
        needed[row["sku"]] += row["demand_qty"]
    bare = sorted(set(needed) - {row["sku"] for row in steps})
    if bare:
        raise ValueError(f"No routing for: {', '.join(bare[:10])}. The load would be too low without it.")
    running: Counter[str] = Counter()
    setting: Counter[str] = Counter()
    notes = []
    for sku, good in sorted(needed.items()):
        own = [row for row in steps if row["sku"] == sku]
        units = {row["unit_of_measure"] for row in (*own, *(row for row in wanted if row["sku"] == sku))}
        if len(units) > 1:
            raise ValueError(f"Routing and demand of {sku} use several units: {', '.join(sorted(units))}.")
        try:
            order = [float(row["step"]) for row in own]
        except ValueError:
            order = [math.nan]
        if not all(map(math.isfinite, order)) or len(set(order)) < len(order):
            raise ValueError(f"The steps of {sku} need numbers, each used once, so that their order is clear.")
        own.sort(key=lambda row: float(row["step"]), reverse=True)
        amount = good  # From the last step back to the first: what a step must start with to deliver enough good units.
        for row in own:
            share = row.get("yield_pct", 100.0)
            if not 1 < share <= 100:
                raise ValueError(f"The yield of {sku}, step {row['step']}, is {share:g} %. It must be above 1 and at most 100. A share such as 0.95 must be brought in as 95.")
            amount = amount / (share / 100)
            running[row["work_centre"]] += amount * row["run_time"]
            if row.get("setup_time", 0) > 0:
                if not row.get("lot_qty", 0) > 0:
                    raise ValueError(f"{sku}, step {row['step']}, has a set-up time but no lot size, so the number of set-ups is not known.")
                setting[row["work_centre"]] += math.ceil(amount / row["lot_qty"] - 1e-9) * row["setup_time"]
    centres = sorted(set(running) | set(setting))
    unknown = [name for name in centres if not (available.get(name) or 0) > 0]
    if unknown:
        raise ValueError(f"Enter the available time of: {', '.join(unknown[:10])}.")
    rows = [{"Work centre": name, "Running (min)": running[name], "Set-up (min)": setting[name], "Needed (min)": running[name] + setting[name], "Available (min)": float(available[name]),
             "Load (%)": (running[name] + setting[name]) / available[name] * 100, "Missing (min)": max(0.0, running[name] + setting[name] - available[name])} for name in centres]
    rows.sort(key=lambda row: (-row["Load (%)"], row["Work centre"]))
    over = [row["Work centre"] for row in rows if row["Missing (min)"] > 1e-9]
    if blank := sum("yield_pct" not in row for row in steps if row["sku"] in needed):
        notes.append(f"{blank:,} steps have no yield. They count as 100 %, so the load can be too low.")
    if len(rows) > 1 and rows[0]["Load (%)"] - rows[1]["Load (%)"] < 5:
        notes.append(f"{rows[0]['Work centre']} and {rows[1]['Work centre']} are less than 5 points apart. The bottleneck can move with the mix or a small stop.")
    return Result("Capacity and bottleneck", {"Bottleneck": rows[0]["Work centre"], "Its load (%)": rows[0]["Load (%)"], "Work centres above 100 %": ", ".join(over) or "None", "Demand lines": len(wanted), "Products": len(needed)},
                  "Needed time = units started × time for one unit + set-ups × set-up time. Units started grow backwards through the yield of each later step. Load = needed ÷ available time. The bottleneck has the highest load.",
                  "A load below 100 % does not prove that every due date can be met: the order of the work, waiting and transport are not in it. Check it with the scheduler.", pd.DataFrame(rows), notes)


def report(result: Result, records: Sequence[Records], entered: Mapping[str, Any], *, made_at: str, release: str) -> bytes:
    """The result as an Excel file, with its records, its rule and the values that a person entered."""
    import io

    from shoir_safe_export import excel_writer

    rows = [("Result", result.title), ("Made at (UTC)", made_at), ("Application release", release), *result.figures.items(), ("Rule", result.rule), ("Check before acting", result.check), *(("Note", note) for note in result.notes)]
    output = io.BytesIO()
    with excel_writer(output) as writer:
        pd.DataFrame(rows, columns=["What", "Value"]).to_excel(writer, sheet_name="Result", index=False)
        if len(result.table):
            result.table.to_excel(writer, sheet_name="Details", index=False)
        pd.DataFrame([(name, str(value)) for name, value in entered.items()], columns=["Entered by a person", "Value"]).to_excel(writer, sheet_name="Entered values", index=False)
        pd.DataFrame([{**part.origin, "last_runs": ", ".join(part.origin["last_runs"][-20:]), "left out, no longer in the source": part.gone} for part in records]).to_excel(writer, sheet_name="Records", index=False)
    return output.getvalue()

