"""V7-104: the tools that the prompt names come up in search, and open only on a plan that includes them.

The lowest plan of each is written out here (from the module register), not computed with the code under test.
"""
from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest


def results_app():
    import streamlit as st

    from shoir_application_shell import _render_tool_results
    from shoir_tool_registry import find_tool

    _render_tool_results(find_tool(st.session_state["query"])[:1], st.session_state["tier"], lambda tool_id: "open_" + tool_id)


def results(query: str, tier: str) -> AppTest:
    page = AppTest.from_function(results_app, default_timeout=60)
    page.session_state["query"], page.session_state["tier"] = query, tier
    page.run()
    assert not page.exception
    return page


@pytest.mark.parametrize("query, tool_id, name, lowest, one_below", [
    ("bottleneck", "T025", "Bottleneck and Constraint Analyzer", "Mid-Tier Pro", "Starter"),
    ("safety stock", "T055", "Inventory Policy Optimizer", "Mid-Tier Pro", "Starter"),
    ("discrete event simulation", "T071", "Discrete-Event Simulation", "Enterprise", "Professional"),
    ("research report", "T090", "Research Report and Methods Builder", "Research Pack", "Enterprise Plus"),
])
def test_a_named_tool_is_found_and_needs_its_plan(query, tool_id, name, lowest, one_below):
    open_on = results(query, lowest)
    assert [(button.key, button.label) for button in open_on.button] == [("open_" + tool_id, f"Open · {name}")]

    locked = results(query, one_below)
    assert not locked.button
    assert [caption.value for caption in locked.caption] == [f"🔒 {name} · Requires {lowest}"]
