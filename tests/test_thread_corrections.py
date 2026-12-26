"""The Digital Thread shows only links that the data hold, and a wrong entry can be removed and put back."""
from __future__ import annotations

import copy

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


def edge_ids():
    return {edge["edge_id"] for edge in st.session_state["global_thread_edges"]}


def tables(monkeypatch, *frames):
    monkeypatch.setattr(thread, "_safe_workspace_frames", lambda: [("Orders", frame) for frame in frames])


def rows(*lines, columns=("Machine", "Product", "OrderID")):
    return pd.DataFrame(lines, columns=list(columns))


def traced(name, kind="Asset"):
    """Names of machines, products and orders that a trace lists, from every entry with this name."""
    starts = [node["node_id"] for node in st.session_state["global_thread_nodes"] if (node["node_type"], node["name"]) == (kind, name)]
    lists = [sorted(node["name"] for node in thread.trace_from(start) if node["node_type"] in {"Asset", "Product", "Order"} and node["name"] != name) for start in starts]
    assert lists and all(one == lists[0] for one in lists)
    return lists[0]


def new_session():
    """What a customer has after the browser was closed: only the record file."""
    st.session_state.clear()
    st.session_state["current_user"] = "alice"
    thread.ensure_thread_state("alice")
    assert thread._restore_thread_from_canonical_store("alice")


def test_only_values_of_the_same_row_are_linked():
    thread.sync_workspace_to_thread("alice")
    assert links() == {("M1", "P1"), ("M2", "P2"), ("M2", "P3"), ("P1", "A-1"), ("P2", "A-2"), ("P3", "A-3"), ("M1", "A-1"), ("M2", "A-2"), ("M2", "A-3")}


def test_links_that_an_earlier_version_made_up_go_away():
    thread.sync_workspace_to_thread("alice")
    nodes = {node["name"]: node["node_id"] for node in st.session_state["global_thread_nodes"]}
    made_up = thread._upsert_edge(nodes["Orders"], nodes["P3"], "canonical process to product")
    thread._store("alice", [], [st.session_state["global_thread_edges"][-1]])
    assert layer.canonical_relationships_frame("alice")["relation"].str.startswith("canonical").any()
    thread.sync_workspace_to_thread("alice")
    assert made_up not in edge_ids()
    new_session()
    assert made_up not in edge_ids()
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
    count = len(at.session_state["global_thread_nodes"])
    at.text_input(key="global_thread_new_name").set_value("M9").run()
    for _ in range(2):
        at.button(key="global_thread_add_node").click().run()
        assert not at.exception and len(at.session_state["global_thread_nodes"]) == count + 1
    assert any("already" in item.value for item in at.info) and any("one table" in item.value for item in at.caption)


MIXED = [("M1", "P1", "A1"), ("M2", "P1", "A2"), ("M2", "P2", "A3")]


@pytest.mark.parametrize("reopened", [True, False])
def test_what_was_removed_in_one_browser_is_not_brought_back_by_another(reopened):
    import copy

    thread.sync_workspace_to_thread("alice")
    link = next(edge["edge_id"] for edge in st.session_state["global_thread_edges"] if edge["relation"].startswith("product and order"))
    other = copy.deepcopy({key: st.session_state[key] for key in st.session_state})
    thread.remove_from_thread("alice", nodes=[("Asset", "M2", "Orders")], edges=[link])
    st.session_state.clear()
    st.session_state["current_user"] = "alice"
    if reopened:
        for key, value in other.items():
            st.session_state[key] = value
    thread.sync_workspace_to_thread("alice")
    assert "M2" not in names("Asset") and link not in edge_ids()
    new_session()
    assert "M2" not in names("Asset") and link not in edge_ids()
    thread.put_back("alice", nodes=[("Asset", "M2", "Orders")])
    assert ("M2", "P2") in links() and link not in edge_ids()


def test_a_link_only_this_browser_knows_comes_back_with_its_entry():
    import copy

    thread.sync_workspace_to_thread("alice")
    nodes = {node["name"]: node["node_id"] for node in st.session_state["global_thread_nodes"]}
    other = copy.deepcopy({key: st.session_state[key] for key in st.session_state})
    thread.remove_from_thread("alice", nodes=[("Product", "P1", "Orders")])
    for key, value in other.items():
        st.session_state[key] = value
    link = thread._upsert_edge(nodes["P1"], nodes["A-3"], "replaces", metadata={"by_hand": True})
    thread.sync_workspace_to_thread("alice")
    assert "P1" not in names() and link not in edge_ids()
    thread.put_back("alice", nodes=[("Product", "P1", "Orders")])
    assert link in edge_ids()


def test_an_entry_put_back_while_the_store_was_away_stays(monkeypatch):
    thread.sync_workspace_to_thread("alice")
    thread.remove_from_thread("alice", nodes=[("Asset", "M2", "Orders")])
    with monkeypatch.context() as away:
        away.setattr(thread, "_store", lambda *a, **k: 1 / 0)
        assert thread.put_back("alice", nodes=[("Asset", "M2", "Orders")]) is False
    thread.sync_workspace_to_thread("alice")
    assert "M2" in names("Asset") and ("M2", "P2") in links()
    new_session()
    assert "M2" in names("Asset") and ("M2", "P2") in links()


def test_nothing_is_written_when_the_removals_cannot_be_read(monkeypatch):
    monkeypatch.setattr(thread, "_take_over_removals", lambda owner: 1 / 0)
    thread.sync_workspace_to_thread("alice")
    assert "M1" in names() and layer.canonical_entities_frame("alice").empty


@pytest.mark.parametrize("fresh", [False, True])
def test_the_link_of_a_corrected_row_goes_away(monkeypatch, fresh):
    tables(monkeypatch, rows(*MIXED))
    thread.sync_workspace_to_thread("alice")
    nodes = {node["name"]: node["node_id"] for node in st.session_state["global_thread_nodes"]}
    by_hand = thread._upsert_edge(nodes["A1"], nodes["A2"], "participates in", metadata={"by_hand": True})
    thread.sync_workspace_to_thread("alice")
    if fresh:
        st.session_state.clear()
        st.session_state["current_user"] = "alice"
    tables(monkeypatch, rows(("M1", "P2", "A1"), *MIXED[1:]))
    thread.sync_workspace_to_thread("alice")
    assert ("M1", "P1") not in links() and ("M1", "P2") in links()
    new_session()
    assert ("M1", "P1") not in links() and {("M1", "P2"), ("M2", "P1")} <= links() and by_hand in edge_ids()


def test_a_name_that_left_the_table_says_so(monkeypatch):
    thread.sync_workspace_to_thread("alice")
    tables(monkeypatch, ORDERS[ORDERS["Machine"] == "M2"])
    thread.sync_workspace_to_thread("alice")
    status = {node["name"]: node["status"] for node in st.session_state["global_thread_nodes"]}
    assert status["M1"] == status["P1"] == thread.NOT_IN_TABLE and status["M2"] == status["Load (kg)"] == "Observed"
    tables(monkeypatch, ORDERS)
    thread.sync_workspace_to_thread("alice")
    assert not [node for node in st.session_state["global_thread_nodes"] if node["status"] == thread.NOT_IN_TABLE]


def test_two_tables_of_one_module_both_count(monkeypatch):
    tables(monkeypatch, rows(("M1", "P1", "A1")), rows(("M5", "P5", "A5")))
    for _ in range(2):
        thread.sync_workspace_to_thread("alice")
    assert {("M1", "P1"), ("M5", "P5")} <= links() and thread.NOT_IN_TABLE not in {node["status"] for node in st.session_state["global_thread_nodes"]}


def test_a_trace_does_not_join_two_rows(monkeypatch):
    tables(monkeypatch, rows(*MIXED))
    thread.sync_workspace_to_thread("alice")
    assert traced("M1") == ["A1", "P1"], "order A2 was made on M2"
    assert traced("P1", "Product") == ["A1", "A2", "M1", "M2"]
    assert traced("A3", "Order") == ["M2", "P2"], "an order leads back to its machine"
    process = next(node["node_id"] for node in st.session_state["global_thread_nodes"] if node["node_type"] == "Process")
    assert {"M1", "M2", "P2", "A3"} <= {node["name"] for node in thread.trace_from(process)}


def test_a_trace_goes_on_after_a_link_made_by_hand(monkeypatch):
    tables(monkeypatch, rows(*MIXED))
    thread.sync_workspace_to_thread("alice")
    lot = thread._upsert_node("Material", "Lot 7", "manual:alice", "")
    machine = next(node["node_id"] for node in st.session_state["global_thread_nodes"] if node["name"] == "M1")
    thread._upsert_edge(lot, machine, "used at", metadata={"by_hand": True})
    assert traced("Lot 7", "Material") == ["A1", "M1", "P1"]


def test_an_emptied_thread_stays_empty(monkeypatch):
    thread.sync_workspace_to_thread("alice")
    thread.remove_from_thread("alice", nodes=[thread._entry(node) for node in st.session_state["global_thread_nodes"]])
    new_session()
    assert names() == set() and st.session_state["global_thread_removed"]["nodes"]


def test_rows_with_a_blank_a_second_column_and_a_repeated_heading(monkeypatch):
    tables(monkeypatch, rows(("M1", None, "A1")))
    thread.sync_workspace_to_thread("alice")
    assert links() == {("M1", "A1")}
    tables(monkeypatch, rows(("M1", "P1", "M7"), columns=("Machine", "Product", "Backup Machine")))
    thread.sync_workspace_to_thread("alice")
    assert {("M1", "P1"), ("M7", "P1")} <= links()
    assert [edge["relation"] for edge in st.session_state["global_thread_edges"] if "Backup" in edge["relation"]] == ["asset and product in the same row (Backup Machine, Product)"]
    tables(monkeypatch, rows(("M1", "M9", "P1"), columns=("Machine", "Machine", "Product")))
    thread.sync_workspace_to_thread("alice")
    assert {("M1", "P1"), ("M9", "P1")} <= links() and "Machine" not in names("Asset")


def test_blanks_and_number_formats_do_not_make_names(monkeypatch):
    tables(monkeypatch, rows((" ", 10.0, "A1"), ("M2 ", None, "A2"), ("M2", 12.0, "nan")))
    thread.sync_workspace_to_thread("alice")
    assert names("Asset") == {"M2"} and names("Product") == {"10", "12"} and names("Order") == {"A1", "A2"}
    assert links() == {("10", "A1"), ("M2", "A2"), ("M2", "12")}


def test_what_a_long_table_leaves_out_is_said(monkeypatch):
    tables(monkeypatch, rows(*[(f"M{i}", "P1", "A1") for i in range(60)]))
    thread.sync_workspace_to_thread("alice")
    said = next(node["metadata"]["left_out"] for node in st.session_state["global_thread_nodes"] if node["node_type"] == "Dataset")
    assert said == ["60 names of the kind Asset, 40 taken"] and len(names("Asset")) == 40
    tables(monkeypatch, rows(*[(f"M{i}", "P1", "A1") for i in range(59, -1, -1)]))
    thread.sync_workspace_to_thread("alice")
    assert thread.NOT_IN_TABLE not in {node["status"] for node in st.session_state["global_thread_nodes"]}, "M5 is in the table, only further down"
    tables(monkeypatch, rows(*[(f"M{i % 20}", f"P{i // 20}", "A1") for i in range(400)]))
    thread.sync_workspace_to_thread("alice")
    said = next(node["metadata"]["left_out"] for node in st.session_state["global_thread_nodes"] if node["node_type"] == "Dataset")
    assert said == ["400 pairs of Machine and Product, 200 linked"]


def test_a_table_with_repeated_row_labels_is_linked(monkeypatch):
    part = rows(("M1", "P1", "A1"))
    tables(monkeypatch, pd.concat([part, rows(("M7", None, "A7"))]))
    thread.sync_workspace_to_thread("alice")
    assert links() == {("M1", "P1"), ("M1", "A1"), ("P1", "A1"), ("M7", "A7")}


def test_headings_that_look_like_numbered_ones_stay_apart(monkeypatch):
    tables(monkeypatch, rows(("M1", "M2", "M3"), columns=("Machine", "Machine", "Machine (2)")))
    thread.sync_workspace_to_thread("alice")
    assert names("Asset") == {"M1", "M2", "M3"}
    assert list(thread._single_headings(pd.DataFrame([[1, 2, 3, 4]], columns=["A", "A", "A (2)", "A"])).columns) == ["A", "A (3)", "A (2)", "A (4)"]


def test_a_put_back_keeps_its_links_when_another_browser_syncs():
    thread.sync_workspace_to_thread("alice")
    thread.remove_from_thread("alice", nodes=[("Asset", "M2", "Orders")])
    other = {key: copy.deepcopy(value) for key, value in st.session_state.items()}
    thread.put_back("alice", nodes=[("Asset", "M2", "Orders")])
    for key, value in other.items():
        st.session_state[key] = value
    thread.sync_workspace_to_thread("alice")
    new_session()
    assert {("M2", "P2"), ("M2", "P3"), ("M2", "A-2")} <= links()


def test_a_sync_from_another_page_takes_out_the_links_of_a_corrected_row(monkeypatch):
    tables(monkeypatch, rows(("M1", "P1", "A1")))
    thread.sync_workspace_to_thread("alice")
    st.session_state.clear()  # A new session that has not opened the thread.
    st.session_state["current_user"] = "alice"
    tables(monkeypatch, rows(("M3", "P1", "A1")))
    thread.sync_workspace_to_thread("alice")
    new_session()
    assert links() == {("M3", "P1"), ("M3", "A1"), ("P1", "A1")} and traced("A1", "Order") == ["M3", "P1"]
    assert {node["status"] for node in st.session_state["global_thread_nodes"] if (node["node_type"], node["name"]) == ("Asset", "M1")} == {thread.NOT_IN_TABLE}


def test_a_removal_made_while_the_store_was_away_is_written_later(monkeypatch):
    thread.sync_workspace_to_thread("alice")
    with monkeypatch.context() as away:
        away.setattr(thread, "_store", lambda *a, **k: 1 / 0)
        assert thread.remove_from_thread("alice", nodes=[("Asset", "M2", "Orders")]) is False
        thread.sync_workspace_to_thread("alice")
        assert st.session_state["_thread_store_away"] is True
    thread.sync_workspace_to_thread("alice")
    assert st.session_state["_thread_store_away"] is False
    new_session()
    assert "M2" not in names("Asset")


def test_a_link_by_hand_is_found_from_both_ends(monkeypatch):
    tables(monkeypatch, rows(("M1", "P1", "A1"), ("M2", "P2", "A3")))
    thread.sync_workspace_to_thread("alice")
    find = {node["name"]: node["node_id"] for node in st.session_state["global_thread_nodes"]}
    thread._upsert_edge(find["M1"], find["A3"], "depends on", metadata={"by_hand": True})
    assert traced("A3", "Order") == ["M1", "M2", "P2"], "M1 is listed, but what shares a row with M1 is not"


def test_a_day_is_named_without_a_time():
    assert thread._names(pd.Series([pd.Timestamp("2026-01-01"), pd.Timestamp("2026-01-02 06:30")])).tolist() == ["2026-01-01", "2026-01-02 06:30:00"]


def test_a_link_text_of_the_user_is_not_taken_for_a_made_up_one():
    assert not thread._made_up({"relation": "canonical part to order"})
    assert not thread._made_up({"relation": "canonical process to product", "metadata": {"by_hand": True}})
    assert thread._made_up({"relation": "canonical process to product"})
