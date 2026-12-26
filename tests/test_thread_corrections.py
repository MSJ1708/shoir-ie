"""The Digital Thread shows only links that the data hold, and a wrong entry can be removed and put back."""
from __future__ import annotations

import pandas as pd
import pytest
import streamlit as st

import shoir_digital_thread as thread
import shoir_enterprise_layer as layer

ORDERS = pd.DataFrame({"Machine": ["M1", "M2", "M2"], "Product": ["P1", "P2", "P3"], "OrderID": ["A-1", "A-2", "A-3"], "Load (kg)": [5, 6, 7]})


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(thread, "_safe_workspace_frames", lambda: [("Orders", ORDERS)])
    st.session_state.clear()
    st.session_state["current_user"] = "alice"
    thread.ensure_thread_state("alice")
    yield
    st.session_state.clear()


def names(kind=None):
    return {node["name"] for node in st.session_state["global_thread_nodes"] if kind in (None, node["node_type"])}


def links():
    known = {node["node_id"]: node for node in st.session_state["global_thread_nodes"]}
    return {(known[edge["source_id"]]["name"], known[edge["target_id"]]["name"]) for edge in st.session_state["global_thread_edges"]
            if known[edge["source_id"]]["node_type"] in {"Asset", "Product", "Order"} and known[edge["target_id"]]["node_type"] in {"Asset", "Product", "Order"}}


def new_session():
    """What a customer has after the browser was closed: only the record file."""
    st.session_state.clear()
    st.session_state["current_user"] = "alice"
    thread.ensure_thread_state("alice")
    assert thread._restore_thread_from_canonical_store("alice")


def test_only_values_of_the_same_row_are_linked():
    thread.sync_workspace_to_thread("alice")
    assert links() == {("M1", "P1"), ("M2", "P2"), ("M2", "P3"), ("P1", "A-1"), ("P2", "A-2"), ("P3", "A-3")}


def test_links_that_an_earlier_version_made_up_go_away():
    thread.sync_workspace_to_thread("alice")
    nodes = {node["name"]: node["node_id"] for node in st.session_state["global_thread_nodes"]}
    thread._upsert_edge(nodes["M1"], nodes["P3"], "canonical asset to product")
    thread._store("alice", [], [st.session_state["global_thread_edges"][-1]])
    assert layer.canonical_relationships_frame("alice")["relation"].str.startswith("canonical").any()
    thread.sync_workspace_to_thread("alice")
    assert ("M1", "P3") not in links()
    new_session()
    assert ("M1", "P3") not in links()
    assert not layer.canonical_relationships_frame("alice")["relation"].str.startswith("canonical").any()


def test_links_that_rest_on_the_module_only_are_marked():
    thread._upsert_node("Decision", "Buy a press", "d1", "Orders")
    thread.sync_workspace_to_thread("alice")
    status = {edge["relation"]: edge["status"] for edge in st.session_state["global_thread_edges"]}
    assert status["supports decision"] == status["feeds model"] == "Inferred"


def test_a_removed_entry_stays_away_until_it_is_put_back():
    thread.sync_workspace_to_thread("alice")
    before = names(), len(st.session_state["global_thread_edges"])
    assert thread.remove_from_thread("alice", nodes=[("Asset", "M2", "Orders")]) is True
    assert "M2" not in names("Asset") and not any("M2" in pair for pair in links())
    thread.sync_workspace_to_thread("alice")
    assert "M2" not in names("Asset")
    assert "M2" not in set(layer.canonical_entities_frame("alice")["name"]) and "M2" in set(layer.canonical_entities_frame("alice", include_removed=True)["name"])
    new_session()
    assert "M2" not in names("Asset")
    thread.sync_workspace_to_thread("alice")
    assert "M2" not in names("Asset"), "the removal is known after the browser was closed"
    thread.put_back("alice", nodes=[("Asset", "M2", "Orders")])
    assert (names(), len(st.session_state["global_thread_edges"])) == before
    assert {node["status"] for node in st.session_state["global_thread_nodes"] if node["name"] == "M2"} == {"Observed"}
    assert "M2" in set(layer.canonical_entities_frame("alice")["name"])


def test_a_removed_name_found_through_another_column_leaves_no_loose_links(monkeypatch):
    thread.sync_workspace_to_thread("alice")
    thread.remove_from_thread("alice", nodes=[("Asset", "M2", "Orders")])
    monkeypatch.setattr(thread, "_safe_workspace_frames", lambda: [("Orders", ORDERS.rename(columns={"Machine": "Equipment"}))])
    thread.sync_workspace_to_thread("alice")
    present = {node["node_id"] for node in st.session_state["global_thread_nodes"]}
    assert "M2" not in names("Asset") and all({edge["source_id"], edge["target_id"]} <= present for edge in st.session_state["global_thread_edges"])


def test_one_link_can_be_removed():
    thread.sync_workspace_to_thread("alice")
    nodes = {node["name"]: node["node_id"] for node in st.session_state["global_thread_nodes"] if node["node_type"] != "Asset"}
    edge = next(edge for edge in st.session_state["global_thread_edges"] if edge["source_id"] == nodes["P2"] and edge["target_id"] == nodes["A-2"])
    thread.remove_from_thread("alice", edges=[edge["edge_id"]])
    thread.sync_workspace_to_thread("alice")
    assert ("P2", "A-2") not in links() and {"P2", "A-2"} <= names()
    new_session()
    thread.sync_workspace_to_thread("alice")
    assert ("P2", "A-2") not in links()
    thread.put_back("alice", edges=[edge["edge_id"]])
    assert ("P2", "A-2") in links()


def test_another_account_keeps_its_entry():
    thread.sync_workspace_to_thread("alice")
    st.session_state.clear()
    st.session_state["current_user"] = "bob"
    thread.sync_workspace_to_thread("bob")
    thread.remove_from_thread("bob", nodes=[("Asset", "M1", "Orders")])
    assert "M1" not in set(layer.canonical_entities_frame("bob")["name"])
    st.session_state.clear()
    st.session_state["current_user"] = "alice"
    assert "M1" in set(layer.canonical_entities_frame("alice")["name"])


def test_a_sync_after_reopening_does_not_double_the_links():
    thread.sync_workspace_to_thread("alice")
    count = len(st.session_state["global_thread_edges"])
    new_session()
    assert len(st.session_state["global_thread_edges"]) == count
    thread.sync_workspace_to_thread("alice")
    assert len(st.session_state["global_thread_edges"]) == count


def test_a_sync_without_tables_keeps_what_was_entered_by_hand(monkeypatch):
    monkeypatch.setattr(thread, "_safe_workspace_frames", lambda: [])
    thread._upsert_node("Asset", "Press", "manual:alice", "")
    thread._upsert_node("Product", "Door", "manual:alice", "")
    thread.sync_workspace_to_thread("alice")
    assert names() == {"Press", "Door"}


def test_the_removed_entries_are_saved_and_the_ticks_are_not():
    from workspace_persistence import _excluded

    assert not _excluded("global_thread_removed")
    assert _excluded("global_thread_remove_nodes") and _excluded("global_thread_back_edges")


def test_a_trace_leaves_nothing_out():
    start = thread._upsert_node("Process", "Line", "x")
    for number in range(30):
        thread._upsert_edge(start, thread._upsert_node("Asset", f"M{number}", "x"), "uses")
    assert len(thread.trace_from(start)) == 31


def test_the_screen_removes_and_puts_back(tmp_path):
    from streamlit.testing.v1 import AppTest

    def screen():
        import pandas as pd
        import streamlit as st

        import shoir_digital_thread as thread
        thread._safe_workspace_frames = lambda: [("Orders", pd.DataFrame({"Machine": ["M1", "M2"], "Product": ["P1", "P2"]}))]
        thread.render_global_project_digital_thread("Global Project & Digital Thread", st.session_state["current_user"])

    st.session_state.clear()
    at = AppTest.from_function(screen, default_timeout=60)
    at.session_state["current_user"] = "carol"
    at.run()
    assert not at.exception
    at.multiselect(key="global_thread_remove_nodes").set_value([("Asset", "M2", "Orders")]).run()
    at.button(key="global_thread_remove").click().run()
    assert not at.exception and "M2" not in {node["name"] for node in at.session_state["global_thread_nodes"]}
    assert any("Removed" in item.value for item in at.success)
    at.multiselect(key="global_thread_back_nodes").set_value([("Asset", "M2", "Orders")]).run()
    at.button(key="global_thread_back").click().run()
    assert not at.exception and "M2" in {node["name"] for node in at.session_state["global_thread_nodes"]}
