"""Review of 1ee3361c, finding 2: a copy of a table must not be what keeps the table itself out of the saved workspace.

The saved workspace has a size limit and leaves out the largest item when it is over. The app keeps the table that was imported
last under five names, and the Industrial Workbook page keeps the sheet it shows beside the sheets. Each name is stored on its
own, so the copies took the room and a customer's other table, or the workbook itself, was the one that went. Now a copy goes
first, and only when the workspace is over its limit; a workspace that fits is saved as it was.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import workspace_persistence as wp
import workspace_snapshot as snapshot
from shoir_lineage import SHARED_TABLE_KEYS, activate_dataset

OWNER = "synthetic-owner-a"


def build(state: dict, limit: int):
    text, too_large, unsupported, secret = snapshot.build_snapshot(state, snapshot.is_identity_key, limit)
    assert not unsupported and not secret
    return text, too_large


def frame(rows: int, measures: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    data = {"id": np.arange(rows), "line": rng.choice(list("ABCDEFGH"), rows)}
    for i in range(measures):
        data[f"m{i:02d}"] = np.round(rng.uniform(0, 1000, rows), 3)
    return pd.DataFrame(data)


# --------------------------------------------------------------------------- the rule, on plain values

def test_a_copy_is_left_out_before_a_value_that_is_held_only_once():
    copy_text, other = "x" * 60_000, "y" * 70_000
    state = {"first": copy_text, "second": copy_text, "third": copy_text, "other": other}
    assert sum(len(v) for v in state.values()) == 250_000
    text, too_large = build(state, limit=200_000)
    # Before: the largest, "other", went. Now one copy goes and the value that exists once stays.
    assert too_large == ["second"]
    assert other in text and text.count(copy_text) == 2


def test_nothing_is_left_out_when_the_workspace_fits_even_if_a_value_is_stored_under_two_names():
    copy_text = "x" * 60_000
    text, too_large = build({"first": copy_text, "second": copy_text}, limit=1_000_000)
    assert too_large == [] and text.count(copy_text) == 2


def test_small_values_that_look_alike_are_not_treated_as_copies():
    """Many names hold the same short text (a flag, a count). Losing a name there saves nothing and loses the name."""
    state = {f"flag_{i}": "z" * 1_000 for i in range(5)}
    state["big"] = "b" * 5_000
    text, too_large = build(state, limit=7_000)
    assert too_large == ["big"], too_large  # the largest, as before
    assert all(f"flag_{i}" in text for i in range(5))


def test_copies_that_fit_again_after_a_larger_value_went_are_put_back():
    copy_text = "c" * 100_000
    state = {"kept": copy_text, "copy_1": copy_text, "copy_2": copy_text, "huge": "h" * 300_000}
    text, too_large = build(state, limit=350_000)
    assert too_large == ["huge"] and text.count(copy_text) == 3


def test_the_sheet_the_workbook_shows_goes_before_the_workbook_and_not_when_it_is_all_there_is():
    sheet = frame(3_000, 10, seed=5)
    both = {"industrial_workbook": {"Orders": sheet}, "industrial_workbook_current_df": sheet.copy()}
    one_size = len(snapshot.build_snapshot({"industrial_workbook_current_df": sheet}, snapshot.is_identity_key, 10**9)[0])
    # Room for one of the two. The workbook is a little larger than the sheet, so the old rule left the workbook out.
    text, too_large = build(both, limit=int(one_size * 1.5))
    assert too_large == ["industrial_workbook_current_df"] and '"industrial_workbook"' in text
    # With no workbook beside it the sheet is the only copy of that table. It competes like any other value: the largest go and
    # the sheet stays. (Treated as a copy it would go first, and would not fit back after the 150 KB value went.)
    state = {"industrial_workbook_current_df": "s" * 100_000, "large_table": "l" * 150_000, "middle_table": "m" * 120_000}
    kept, too_large = build(state, limit=200_000)
    assert too_large == ["large_table", "middle_table"] and "industrial_workbook_current_df" in kept


def test_an_earlier_version_still_goes_before_a_copy():
    copy_text = "x" * 60_000
    earlier = {f"{snapshot.EARLIER_PREFIX}table#abc": {"__type__": "kept", "value": "e" * 20_000}}
    state = {"first": copy_text, "second": copy_text}
    text, too_large, *_ = snapshot.build_snapshot(state, snapshot.is_identity_key, 135_000, earlier)
    assert too_large == [f"{snapshot.EARLIER_PREFIX}table#abc"], too_large
    assert text.count(copy_text) == 2


# --------------------------------------------------------------------------- the app, through the save the product makes

@pytest.fixture
def db(tmp_path) -> str:
    return str(tmp_path / "workspace_states.db")


def save_and_sign_in_again(db: str, session: dict) -> tuple[dict, dict]:
    assert wp.save_user_workspace(OWNER, session, db) is True
    restored: dict = {}
    wp.restore_user_workspace(OWNER, restored, db)
    return restored, session.get(wp.SAVE_STATUS, {})


def test_an_import_kept_under_five_names_does_not_push_another_table_out(db, monkeypatch):
    monkeypatch.setattr(wp, "MAX_SNAPSHOT_BYTES", 1_500_000)
    imported, other = frame(1_200, 16, seed=2), frame(14_000, 6, seed=3)
    state: dict = {}
    activate_dataset(state, imported, source="orders.csv", sheet="CSV", file_hash="abc")
    assert set(SHARED_TABLE_KEYS) <= set(state)
    state["customer_other_df"] = other

    def size(key: str) -> int:
        return len(snapshot.build_snapshot({key: state[key]}, snapshot.is_identity_key, 10**9)[0])

    # The control: the other table fits with the import held once, and not with it held five times.
    assert size("customer_other_df") + size(SHARED_TABLE_KEYS[0]) < 1_500_000 - 100_000
    assert size("customer_other_df") + 5 * size(SHARED_TABLE_KEYS[0]) > 1_500_000

    restored, status = save_and_sign_in_again(db, state)
    assert status["state"] == "saved"
    assert "customer_other_df" in restored and restored["customer_other_df"].shape == other.shape
    assert not [name for name in status["left_out"] if name not in SHARED_TABLE_KEYS]  # only copies of the import were left out
    held = [key for key in SHARED_TABLE_KEYS if key in restored]
    assert held and len(held) < len(SHARED_TABLE_KEYS)  # the import itself is still in the workspace
    assert all(restored[key].shape == imported.shape for key in held)


def _workbook_page():
    from shoir_industrial_workbook import render_industrial_workbook

    render_industrial_workbook("Enterprise", "synthetic-owner-a")


def test_opening_the_industrial_workbook_page_does_not_push_the_workbook_out(db):
    """The reviewer's case: a workbook of 30,000 rows is 4.3 MB alone; the page then also keeps the sheet it shows, and the
    workbook, being a little larger, was the one left out. At the next sign-in the page showed its 4 x 4 demo sheet."""
    from streamlit.testing.v1 import AppTest

    orders = frame(30_000, 16, seed=1)
    alone, status = save_and_sign_in_again(db, {"industrial_workbook": {"Orders": orders}})
    assert "industrial_workbook" in alone and not status["left_out"]  # the control: it fits by itself

    app = AppTest.from_function(_workbook_page, default_timeout=300)
    app.session_state["industrial_workbook"] = {"Orders": orders}
    app.session_state["industrial_workbook_formulas"] = {"Orders": {}}
    app.run()
    assert not app.exception
    session = app.session_state.to_dict()
    assert isinstance(session["industrial_workbook_current_df"], pd.DataFrame)  # the page keeps the sheet it shows

    restored, status = save_and_sign_in_again(db, session)
    assert status["state"] == "saved"
    assert "industrial_workbook" in restored and restored["industrial_workbook"]["Orders"].shape == orders.shape
    assert status["left_out"] == ["industrial_workbook_current_df"]  # only the copy of the sheet went
