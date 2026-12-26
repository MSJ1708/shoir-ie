"""All screens decide with the shared data dictionary what a column is about."""
from __future__ import annotations

import pandas as pd
import pytest

import shoir_commercial as commercial
import shoir_excel_studio as studio
from shoir_digital_thread import _names_a_thing, thread_type
from shoir_industrial_workbook import infer_semantic_roles


@pytest.mark.parametrize(("name", "studio_word", "thread_word"), [
    ("Department", "—", ""), ("Partner", "—", ""), ("Work Center", "Asset", "Asset"), ("Item Cost", "Cost", "Cost"),
    ("Downtime (min)", "Maintenance", "Maintenance"), ("Order Date", "Time", ""), ("Plant", "Site", "Asset"), ("Created", "Time", ""),
    ("Water m3", "—", "Energy"), ("Employee ID", "Workforce", "Workforce"),
])
def test_whole_words_decide_on_every_screen(name, studio_word, thread_word):
    assert studio._canonical_entity_hint(name) == studio_word
    assert thread_type(name)[0] == thread_word
    row = infer_semantic_roles(pd.DataFrame(columns=[name])).iloc[0]
    assert row["Suggested Role"] == (thread_word or "Dataset")
    assert (row["Confidence"] > 0) == bool(thread_word)


@pytest.mark.parametrize(("names", "entity"), [
    (("MachineID", "AssetID", "EquipmentId", "machineno", "Workstation", "WorkCell", "workcentre"), "Asset"),
    (("OrderID", "WorkOrderID", "workorder", "orderno", "work_orders"), "Order"), (("ProductID", "partno", "itemcode", "skucode"), "Product"),
    (("EmployeeID", "OperatorID", "operatorname"), "Workforce"), (("MaterialID", "rawmaterial"), "Material"), (("totalcost", "unitprice", "UnitCost"), "Cost"),
    (("EnergyKWh", "energykwh"), "Energy"), (("scraprate", "yieldpct", "Rework"), "Quality"), (("downtimemin", "DowntimeMin"), "Maintenance"),
    (("Department", "Online", "Partition", "Outline", "Casino", "Valid", "Deadline", "Partner", "Headline"), ""),
])
def test_headings_written_as_one_word(names, entity):
    assert {name: thread_type(name)[0] for name in names} == dict.fromkeys(names, entity)


def test_only_columns_that_name_a_thing_do_so():
    named = ("Machine", "MachineID", "Machine 2", "Order No", "SKU Name", "Assigned Machine", "Batch", "Operation", "Node", "Node ID", "BOM", "Machine IDs", "MachineIDs", "OrderNum", "Order Ref", "Equipment Tag", "Machine Label", "Product Barcode", "Employee Badge", "Order Line Machine")
    other = ("Machine Speed", "Order Value", "Product Weight", "Employee Age", "Order Line", "Order Line No", "Number of orders", "Order Qty", "Machine Hours", "Line (m)", "Name", "Impact")
    assert [name for name in named if not _names_a_thing(name)] == [] and [name for name in other if _names_a_thing(name)] == []


def test_the_studio_proposes_fields_of_the_dictionary():
    rows = studio._excel_semantic_mapping(pd.DataFrame(columns=["Machine", "Order Date", "Department"]))
    assert [(row["Canonical field"], row["Confidence"]) for row in rows] == [("machine", "High"), ("timestamp", "Medium"), ("", "Low")]
    assert not any(row["Approved"] for row in rows)


def test_commercial_labels():
    assert [commercial._canonical_field(name) for name in ("Order Qty", "Weekly demand", "Item Cost", "Revenue", "Department", "Order Date")] == \
        ["Quantity", "Demand", "Cost", "Unmapped", "Unmapped", "Order Date"]


def _thread():
    import pandas as pd
    import streamlit as st

    import shoir_digital_thread as thread

    frame = pd.DataFrame({"Machine": ["M1", "M2"], "Department": ["Paint", "Press"], "Order Qty": [14, 15], "OrderID": ["A-1", "A-2"], "Machine Speed": [1200, 1300]})
    thread._safe_workspace_frames = lambda: [("Orders", frame)]
    thread.sync_workspace_to_thread("alice")
    st.dataframe(thread.node_frame())


def test_the_thread_holds_names_and_not_quantities(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import shoir_digital_thread as thread

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(thread, "_safe_workspace_frames", thread._safe_workspace_frames)
    at = AppTest.from_function(_thread, default_timeout=60)
    at.session_state["current_user"] = "alice"
    at.run()
    assert not at.exception, [item.value for item in at.exception]
    nodes = at.dataframe[0].value
    names = nodes.groupby("node_type")["name"].apply(set).to_dict()
    assert names["Asset"] == {"M1", "M2"} and names["Order"] == {"A-1", "A-2"} and "Product" not in names
