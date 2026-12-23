"""Shop-floor buttons act only on work orders that exist."""
from __future__ import annotations

from test_customer_records import edge, open_module, press, sign_in  # noqa: F401

MES = "Manufacturing Execution System"


def test_orders_can_be_changed_only_after_one_was_created(edge):  # noqa: F811
    at = open_module(sign_in("tenant-a"), MES)
    assert at.button(key="mes_transition").disabled and at.button(key="mes_record_event_v2").disabled
    press(at, "Create & Release")
    assert at.selectbox(key="mes_selected_wo").options == ["WO-NEW"]
    at.selectbox(key="mes_lifecycle").select("Running")
    at.button(key="mes_transition").click().run()
    assert not at.exception and not at.error
    at.selectbox(key="mes_event_type").select("GOOD")
    at.number_input(key="mes_event_qty").set_value(5.0)
    at.button(key="mes_record_event_v2").click().run()
    assert not at.exception and not at.error
    tables = "".join(frame.value.to_csv() for frame in at.dataframe)
    assert "Running" in tables and "GOOD" in tables
