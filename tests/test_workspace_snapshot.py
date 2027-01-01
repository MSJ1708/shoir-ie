"""A saved workspace must come back exactly, and must never carry sign-in state."""
from __future__ import annotations

import datetime as dt
import json
import math
import tracemalloc

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings, strategies as st
from hypothesis.extra import pandas as pdst

import workspace_snapshot as snapshot


def round_trip(value):
    return snapshot.unpack(json.loads(json.dumps(snapshot.pack(value), allow_nan=False)))


FRAMES = {
    "tiny, missing and infinite numbers": pd.DataFrame({"p": [1e-20, np.nan, np.inf, -np.inf, 0.1 + 0.2]}),
    "text with gaps": pd.DataFrame({"name": ["pump", None, "قطعة"]}),
    "nanosecond dates": pd.DataFrame({"t": pd.to_datetime(["2026-01-01T00:00:00.123456789", None], format="ISO8601")}),
    "time zone": pd.DataFrame({"t": pd.to_datetime(["2026-01-01", "2026-06-01", None]).tz_localize("Asia/Riyadh")}),
    "durations": pd.DataFrame({"d": pd.to_timedelta([1, None, 90_000_000_000], unit="ns")}),
    "ordered categories": pd.DataFrame({"r": pd.Categorical(["low", "high"], ["low", "high", "unused"], ordered=True)}),
    "nullable integers": pd.DataFrame({"n": pd.array([1, None, 3], dtype="Int64"), "b": [True, False, True]}),
    "large integers": pd.DataFrame({"n": [2**62, -(2**62)]}),
    "mixed cells": pd.DataFrame({"x": [{"q": 1}, [1, 2], dt.date(2026, 1, 1)]}),
    "repeated column names": pd.DataFrame([[1, 2.5], [3, 4.5]], columns=["qty", "qty"]),
    "number and text column names": pd.DataFrame([[1, 2]], columns=[2026, "total"]),
    "two-level index and columns": pd.DataFrame(
        [[1, 2], [3, 4]],
        index=pd.MultiIndex.from_tuples([("A", 1), ("A", 2)], names=["line", "shift"]),
        columns=pd.MultiIndex.from_tuples([("oee", "plan"), ("oee", "actual")]),
    ),
    "date index": pd.DataFrame({"v": [1.5, 2.5]}, index=pd.to_datetime(["2026-01-01", "2026-01-03"])),
    "stepped range index": pd.DataFrame({"v": [1, 2]}, index=pd.RangeIndex(10, 14, 2)),
    "no rows": pd.DataFrame({"a": pd.Series(dtype=float), "b": pd.Series(dtype=str)}),
    "nothing at all": pd.DataFrame(),
    "numbered columns": pd.DataFrame(np.eye(2)),
}


@pytest.mark.parametrize("frame", FRAMES.values(), ids=FRAMES.keys())
def test_frames_come_back_exactly(frame):
    pd.testing.assert_frame_equal(round_trip(frame), frame, check_exact=True, check_freq=False)


@settings(max_examples=60, deadline=None)
@given(pdst.data_frames([
    pdst.column("f", dtype=float), pdst.column("i", dtype="int64"), pdst.column("b", dtype=bool),
    pdst.column("s", elements=st.text(max_size=8), dtype=object),
]))
def test_any_simple_frame_comes_back_exactly(frame):
    pd.testing.assert_frame_equal(round_trip(frame), frame, check_exact=True)


@pytest.mark.parametrize("value", [
    None, True, 3, 1e-300, float("inf"), "نص", b"\x00\xff", dt.date(2026, 1, 2), dt.time(3, 4, 5, 6),
    dt.datetime(2026, 1, 2, 3, 4, 5, 6), dt.timedelta(days=1, microseconds=7), pd.Timestamp("2026-01-02T03:04:05"),
    (1, "a"), {1, 2}, [1, [2]], {"a": {"b": (1,)}}, {1: "one", (2, 3): "pair"},
], ids=repr)
def test_values_keep_their_type(value):
    result = round_trip(value)
    assert result == value and type(result) is type(value)


def test_arrays_series_and_nan():
    array = np.arange(6, dtype="float32").reshape(2, 3)
    restored = round_trip(array)
    assert restored.dtype == array.dtype and (restored == array).all()
    series = pd.Series([1.5, np.nan], index=["a", "b"], name="load")
    pd.testing.assert_series_equal(round_trip(series), series)
    assert math.isnan(round_trip(float("nan")))


def build(state, limit=10**6):
    text, too_large, unsupported, _ = snapshot.build_snapshot(state, snapshot.is_identity_key, limit)
    return json.loads(text), too_large, unsupported


def restore(payload):
    return snapshot.read_snapshot(payload, snapshot.is_identity_key)


SENSITIVE = {
    "remote_session_token": "tok-1", "subscription_expires_at": "2026-01-01", "user_tier": "Enterprise Plus Tier",
    "role": "Admin", "is_admin": True, "mfa_verified": True, "decision_approved": True, "conn_token": "sap-secret",
    "renewal_session_token": "tok-2", "expired_renewal_reference": "TX-1", "_shoir_anything": 1, "apiKey": "k",
    "openai_api_key": "k",
}


@pytest.mark.parametrize("key", SENSITIVE)
def test_sign_in_state_and_secrets_are_neither_saved_nor_restored(key):
    payload, _, _ = build({key: SENSITIVE[key], "note": "kept"})
    assert key not in payload and payload["note"] == "kept"
    # Snapshots already stored by earlier releases do contain them.
    values, unread = restore({key: snapshot.pack(SENSITIVE[key]) if key != "conn_token" else "sap-secret", "note": "kept"})
    assert values == {"note": "kept"} and not unread


def test_secrets_inside_saved_tables_of_settings_are_dropped():
    payload, _, _ = build({"connector": {"name": "WMS", "api_key": "k-1", "bearerToken": "t", "max_tokens": 400}})
    assert snapshot.unpack(payload["connector"]) == {"name": "WMS", "max_tokens": 400}


def test_pending_table_edits_are_not_applied_a_second_time():
    edits = {"edited_rows": {}, "added_rows": [{"SKU": "NEW"}], "deleted_rows": []}
    payload, _, _ = build({"editor": edits, "note": "kept"})
    assert "editor" not in payload
    assert restore({"editor": snapshot.pack(edits)})[0] == {}


def test_a_pressed_button_in_an_old_snapshot_is_not_pressed_again():
    values, _ = restore({"approve_order": True, "include_scrap": False, "onboarded": True})
    assert values == {"include_scrap": False, "onboarded": True}
    # Ticked boxes in a new snapshot are restored: buttons were left out when it was written.
    assert restore({snapshot.VERSION_KEY: snapshot.SNAPSHOT_VERSION, "include_scrap": True})[0] == {"include_scrap": True}
    # An earlier release opened a new snapshot and saved it again, with its pressed buttons.
    assert restore({snapshot.VERSION_KEY: 2, "approve_order": True})[0] == {}


def test_one_value_that_cannot_be_stored_does_not_stop_the_others():
    payload, too_large, unsupported = build({"figure": object(), "note": "kept", "limit": float("inf")})
    assert unsupported == ["figure"] and not too_large
    assert payload["note"] == "kept" and snapshot.unpack(payload["limit"]) == math.inf


def test_only_the_largest_item_is_left_out_when_the_workspace_is_too_big():
    payload, too_large, _ = build({"huge": "x" * 5000, "medium": "y" * 800, "note": "kept"}, limit=1500)
    assert too_large == ["huge"] and set(payload) >= {"medium", "note"}
    text, *_ = snapshot.build_snapshot({"a": "ع" * 400, "b": "z"}, snapshot.is_identity_key, 500)
    assert len(text.encode("utf-8")) <= 500


def test_an_item_that_cannot_be_read_is_reported_and_the_rest_is_restored():
    broken = {"__type__": "from-the-future", "value": 1}
    values, unread = restore({"broken": broken, "note": "kept"})
    assert values == {"note": "kept"} and unread == {"broken": broken}


def test_what_is_left_out_is_named():
    state = {"api_password": "pw", "empty_token": "", "connector": {"name": "WMS", "tokens": ["t"], "secret": ""}, "note": "kept"}
    _, _, _, secret = snapshot.build_snapshot(state, snapshot.is_identity_key, 10**6)
    assert secret == ["api_password", "connector › tokens"]


def test_a_badly_decoded_text_does_not_stop_saving():
    payload, *_ = build({"import": "caf\ud83d", "\udc00": 1, "note": "كاف"})
    assert payload["import"] == "caf\ud83d" and payload["note"] == "كاف"
    text = snapshot.build_snapshot({"import": "caf\ud83d", "note": "كاف"}, snapshot.is_identity_key, 10**6)[0]
    assert "كاف".encode() in text.encode("utf-8")


def test_items_kept_from_another_release_count_towards_the_limit():
    kept = snapshot.keep_aside({"plan": {"__type__": "from-the-future", "value": "x" * 5000}})
    text, too_large, *_ = snapshot.build_snapshot({"note": "kept"}, snapshot.is_identity_key, 1000, kept)
    assert len(text.encode()) <= 1000 and too_large == list(kept)


def test_a_kept_item_returns_to_its_own_name_when_that_is_free():
    plan, other = {"__type__": "dict", "value": {"a": 1}}, {"__type__": "from-the-future"}
    kept = snapshot.keep_aside({"plan": plan, "other": other})
    assert snapshot.reopen_kept({**kept, "other": 5}) == ({"plan": plan, "other": 5}, {k: v for k, v in kept.items() if "other" in k})
    assert snapshot.reopen_kept({"kept:": 1, "kept:x#1": "not json", "note": 2}) == ({"note": 2}, {"kept:": 1, "kept:x#1": "not json"})


def test_an_earlier_version_of_records_never_returns_under_the_old_name():
    earlier = snapshot.keep_aside({"records:mes_events": {"__type__": "records", "value": "old"}}, snapshot.EARLIER_PREFIX)
    payload, kept = snapshot.reopen_kept({"note": 1, **earlier})
    assert payload == {"note": 1} and kept == earlier
    assert [*snapshot.earlier_records(kept, "records:").values()] == [("mes_events", {"__type__": "records", "value": "old"})]


def test_earlier_versions_are_left_out_before_anything_in_use():
    earlier = snapshot.keep_aside({"records:mes_events": "x" * 300}, snapshot.EARLIER_PREFIX)
    text, too_large, *_ = snapshot.build_snapshot({"table": "y" * 600}, snapshot.is_identity_key, 900, earlier)
    assert too_large == list(earlier) and "y" * 600 in text


def test_a_small_snapshot_cannot_reserve_much_memory():
    wide = {"__type__": "ndarray", "value": ["w" * 1000] + [""] * 50_000, "dtype": "<U1000", "shape": [50_001]}
    # The column labels are listed, as the writer does; a range that is longer than its labels is refused.
    empty = {"__type__": "dataframe", "exact": 1, "value": json.dumps({"columns": list(range(15_000)), "index": [], "data": []}),
             "dtypes": ["object"] * 15_000, "index": {"names": [None], "range": [0, 0, 1]},
             "columns": {"names": [None], "range": [0, 15_000, 1]}}
    old = {"__type__": "dataframe", "value": json.dumps({"columns": list(range(15_000)), "index": [], "data": []})}
    tracemalloc.start()
    values, unread = restore({"wide": wide, "one": empty, "two": empty, "three": old, "note": "kept"})
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert set(unread) == {"wide", "two", "three"} and values["note"] == "kept" and values["one"].shape == (0, 15_000)
    assert peak < 150_000_000


def test_a_table_with_too_many_columns_is_named_when_saving(monkeypatch):
    monkeypatch.setattr(snapshot, "MAX_COLUMNS", 10)
    payload, _, unsupported = build({"a": pd.DataFrame([range(6)]), "b": pd.DataFrame([range(6)]), "note": "kept"})
    assert unsupported == ["b"] and {"a", "note"} <= set(payload)
    assert restore({"a": payload["a"]})[0]["a"].shape == (1, 6)


def test_ordinary_text_arrays_come_back_unchanged():
    for items in (["a", "bb", ""], ["x" * 40] * 20, ["نص", "text"], ["long " * 10, "s"]):
        array = np.array(items)
        assert_same = snapshot.unpack(json.loads(json.dumps(snapshot.pack(array))))
        assert assert_same.dtype == array.dtype and assert_same.tolist() == items


def frame_item(dtype, **more):
    return {**snapshot.pack(pd.DataFrame({"a": ["x"] * 300})), "dtypes": [dtype], **more}


@pytest.mark.parametrize("item", [
    frame_item("<U1000000"), frame_item("S1000000"), frame_item("V1000000"),
    {**snapshot.pack(pd.Series(["x"] * 300)), "frame": frame_item("<U1000000")},
    {**snapshot.pack(np.array(["x"] * 300)), "dtype": "<U1000000"},
    {**snapshot.pack(np.array([1.0] * 300)), "dtype": "V1000000"},
    {**snapshot.pack(np.array([1.0] * 300)), "dtype": "f8,(1000000,)f8"},
], ids=str)
def test_a_forged_type_name_cannot_reserve_memory(item):
    tracemalloc.start()
    values, unread = restore({"forged": item})
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 5_000_000
    assert not values and unread == {"forged": item}


def test_texts_in_arrays_come_back():
    array = np.array(["short", "a much longer text than the others"])
    restored = round_trip(array)
    assert restored.dtype == array.dtype and (restored == array).all()


def test_an_earlier_release_can_open_a_new_snapshot():
    frame = pd.DataFrame({"SKU": ["A", "B"], "Demand": [10.5, 20.0], "Day": pd.to_datetime(["2026-01-01", "2026-01-02"])})
    stored = snapshot.pack(frame)
    pd.testing.assert_frame_equal(snapshot._unpack_legacy_frame(stored), frame)


def test_buttons_are_recognised_in_the_running_app():
    """Guards the use of Streamlit internals: this fails if an upgrade changes them."""
    from streamlit.testing.v1 import AppTest

    def app():
        import pandas as pd
        import streamlit as st

        import workspace_snapshot

        st.button("Approve", key="approve_order")
        st.checkbox("Include scrap", key="include_scrap")
        st.text_input("Note", key="note")
        with st.form("f"):
            st.form_submit_button("Send", key="send_form")
        st.data_editor(pd.DataFrame({"a": [1]}), key="editor", num_rows="dynamic")
        st.session_state["found"] = sorted(workspace_snapshot.pressed_widget_keys(st.session_state))
        st.session_state["text"] = workspace_snapshot.build_snapshot(
            st.session_state, workspace_snapshot.is_identity_key, 10**6)[0]

    at = AppTest.from_function(app).run()
    at.checkbox(key="include_scrap").check()
    at.button(key="approve_order").click().run()
    assert not at.exception
    assert at.session_state["found"] == ["approve_order", "send_form"]
    saved = json.loads(at.session_state["text"])
    assert saved["include_scrap"] is True and "approve_order" not in saved and "editor" not in saved


def test_a_cleared_field_does_not_make_buttons_part_of_the_workspace():
    """Streamlit forgets the kind of a widget whose value was cleared. All buttons were then saved, and restoring one is an error."""
    from streamlit.testing.v1 import AppTest

    def app():
        import streamlit as st

        import workspace_snapshot

        # Before the widgets are drawn, as at a save at the top of a page.
        st.session_state["text"] = workspace_snapshot.build_snapshot(
            st.session_state, workspace_snapshot.is_identity_key, 10**6)[0]
        st.button("Approve", key="approve_order")
        st.number_input("Hours", value=None, key="hours")
        st.file_uploader("Receipt", key="receipt")

    at = AppTest.from_function(app).run()
    at.number_input(key="hours").set_value(7.0).run()
    at.number_input(key="hours").set_value(None).run()
    saved = json.loads(at.session_state["text"])
    assert saved["hours"] is None
    assert "approve_order" not in saved and "receipt" not in saved


def test_an_earlier_version_stays_when_leaving_out_a_large_value_is_enough():
    earlier = snapshot.keep_aside({"records:mes_events": "x" * 100}, snapshot.EARLIER_PREFIX)
    text, too_large, *_ = snapshot.build_snapshot({"big": "y" * 5000, "small": "z"}, snapshot.is_identity_key, 1200, earlier)
    assert too_large == ["big"], too_large
    assert next(iter(earlier)) in text


def test_a_stored_table_with_short_rows_is_refused_before_it_is_padded():
    """R2-03. One wide row and many empty rows is a few KB; read as a table it was rows x columns cells.

    Working: 1,000 columns x 2,000 rows = 2,000,000 cells (about 150 MB when read) from a 27 KB value.
    """
    columns, rows = 1_000, 2_000
    body = {"columns": list(range(columns)), "index": list(range(rows)), "data": [[0] * columns] + [[] for _ in range(rows - 1)]}
    stored = {"__type__": "dataframe", "value": json.dumps(body)}
    assert len(stored["value"]) < 30_000
    ctr = snapshot._columns_left.set([snapshot.MAX_COLUMNS])
    try:
        with pytest.raises(snapshot.Unsupported):
            snapshot._unpack_legacy_frame(stored)
        full = {**stored, "value": json.dumps({**body, "data": [[0] * columns for _ in range(3)], "index": [0, 1, 2]})}
        assert snapshot._unpack_legacy_frame(full).shape == (3, columns)
    finally:
        snapshot._columns_left.reset(ctr)


def test_a_stored_table_with_no_rows_but_a_long_index_is_refused_before_it_is_padded():
    """R2-03, found in review. An empty ``data`` list has no short row to find, but 2,000 index entries x 1,000
    columns would still be padded to 2,000,000 cells. A frame with no columns and four rows is real and still opens."""
    columns, rows = 1_000, 2_000
    bomb = {"__type__": "dataframe", "value": json.dumps({"columns": list(range(columns)), "index": list(range(rows)), "data": []})}
    no_columns = {"__type__": "dataframe", "value": json.dumps({"columns": [], "index": [0, 1, 2, 3], "data": []})}
    ctr = snapshot._columns_left.set([snapshot.MAX_COLUMNS])
    try:
        with pytest.raises(snapshot.Unsupported):
            snapshot._unpack_legacy_frame(bomb)
        assert snapshot._unpack_legacy_frame(no_columns).shape == (4, 0)
    finally:
        snapshot._columns_left.reset(ctr)


def test_a_nested_row_index_is_refused_before_one_row_is_repeated():
    """Found in review. One row and an index holding one list of 2,000 entries: pandas repeats the row 2,000 times."""
    columns, rows = 1_000, 2_000
    body = {"columns": list(range(columns)), "index": [list(range(rows))], "data": [[0] * columns]}
    ctr = snapshot._columns_left.set([snapshot.MAX_COLUMNS])
    try:
        with pytest.raises(snapshot.Unsupported):
            snapshot._unpack_legacy_frame({"__type__": "dataframe", "value": json.dumps(body)})
    finally:
        snapshot._columns_left.reset(ctr)


def test_a_multi_index_with_labels_of_different_lengths_is_refused_before_it_is_padded():
    """Found in review. ``MultiIndex.from_tuples`` pads short labels to the widest, so uneven labels cost wide x many."""
    details = {"names": [None, None], "multi": True}
    uneven = [["a", "b"]] + [["x"]] * 3
    with pytest.raises(snapshot.Unsupported):
        snapshot._rebuild_index(uneven, details)
    even = snapshot._rebuild_index([["a", "b"], ["c", "d"]], details)
    assert list(even) == [("a", "b"), ("c", "d")]


def test_a_range_index_must_be_as_long_as_the_rows_it_labels():
    """Found in review. A range of 100,000,000 with no rows is a 0.2 KB value that became a 100-million-row frame."""
    details = {"names": [None], "range": [0, 100_000_000, 1]}
    with pytest.raises(snapshot.Unsupported):
        snapshot._rebuild_index([], details)
    assert list(snapshot._rebuild_index([0, 1, 2], {"names": [None], "range": [0, 3, 1]})) == [0, 1, 2]


@pytest.mark.parametrize("name", ["S", "U", "V", "<U0", "bytes", "<S0", "|V0"])
def test_text_and_bytes_types_with_no_width_are_refused_for_columns(name):
    """Found in review. A type with no width takes the width of the longest cell for every cell."""
    with pytest.raises(ValueError):
        snapshot._data_type(name)
    for fine in ("object", "int64", "float64", "bool", "str", "datetime64[ns]", "category"):
        assert snapshot._data_type(fine) == fine


def test_an_array_of_text_is_charged_the_width_of_its_longest_text():
    """Found in review. 30,000 one-letter cells and one of 100,000 letters, stored as type "U", became 12 GB.

    Working: the width is 4 bytes x 100,000 = 400,000 per cell, x 30,001 cells = 12.0 GB, against an allowance of
    64 bytes per cell plus 16 per letter: 64 x 30,001 + 16 x 130,000 = about 4 MB.
    """
    items = ["a"] * 30_000 + ["x" * 100_000]
    with pytest.raises(ValueError):
        snapshot.unpack({"__type__": "ndarray", "dtype": "U", "shape": [len(items)], "value": items})
    ok = snapshot.unpack({"__type__": "ndarray", "dtype": "<U3", "shape": [3], "value": ["a", "bb", "ccc"]})
    assert ok.tolist() == ["a", "bb", "ccc"]


def test_the_levels_of_a_multi_index_are_counted_against_the_column_allowance():
    """Found in review. One label of 100,000 parts with 100,000 names built 100,000 levels (15 s)."""
    ctr = snapshot._columns_left.set([snapshot.MAX_COLUMNS])
    try:
        with pytest.raises(snapshot.Unsupported):
            snapshot._rebuild_index([], {"names": [None] * 100_000, "multi": True})
        two = snapshot._rebuild_index([["a", "b"]], {"names": [None, None], "multi": True})
        assert list(two) == [("a", "b")]
    finally:
        snapshot._columns_left.reset(ctr)
