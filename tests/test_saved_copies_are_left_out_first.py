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


def test_a_sheet_the_workbook_does_not_hold_is_not_a_copy_of_it():
    """Review of 886b5035, finding 1. An import writes its table under industrial_workbook_current_df and leaves the workbook as
    it was, so two names being present says nothing about one holding the other. Only a sheet that is inside the workbook's own
    text is a copy of it."""
    orders, shown, other = frame(2_000, 10, seed=11), frame(2_000, 10, seed=12), frame(4_000, 10, seed=13)
    state = {"industrial_workbook": {"Orders": orders}, "industrial_workbook_current_df": shown, "customer_other_df": other}
    sizes = {k: len(snapshot.build_snapshot({k: v}, snapshot.is_identity_key, 10**9)[0]) for k, v in state.items()}
    assert sizes["customer_other_df"] > sizes["industrial_workbook_current_df"]
    # Room for the workbook and the other table, not for all three: leaving the sheet out alone would be enough. The sheet is held
    # nowhere else, so it competes by size like any value and the largest goes. Treated as a copy of the workbook it would go
    # first (and would not be put back, because the other table fills the room), and the table in it would be lost.
    text, too_large = build(state, limit=sizes["industrial_workbook"] + sizes["customer_other_df"] + 5_000)
    assert too_large == ["customer_other_df"], too_large
    assert '"industrial_workbook_current_df"' in text


def test_the_main_shared_name_is_the_one_that_stays_whatever_order_the_session_was_built_in():
    """Review of 886b5035, finding 2. The readers of the shared dataset (shoir_lineage.data_context and the model registry) look
    at SHARED_TABLE_KEYS[0] only. Which name stayed used to depend on which page had run first."""
    table = "t" * 60_000
    other = "o" * 70_000
    for order in (SHARED_TABLE_KEYS, tuple(reversed(SHARED_TABLE_KEYS)), SHARED_TABLE_KEYS[2:] + SHARED_TABLE_KEYS[:2]):
        state = {key: table for key in order}
        state["customer_other_df"] = other
        text, too_large = build(state, limit=len(table) + len(other) + 5_000)  # room for the table once, and for the other value
        assert SHARED_TABLE_KEYS[0] not in too_large, (order, too_large)
        assert sorted(too_large) == sorted(SHARED_TABLE_KEYS[1:]), (order, too_large)
        assert other in text


def test_a_sheet_that_nothing_else_holds_comes_back_before_a_copy_of_a_table_that_is_still_saved():
    """QA verification of 71906e32, finding 1. A sheet is left out first because the workbook holds it. When the workbook has to
    go as well, the sheet is the only place its table is saved, and it must come back before a copy of a table that another
    name still holds, even though that copy is the smaller one and used to be put back first.

    Sizes, in bytes of stored text (the stored form adds a few dozen bytes a name): sheet 80,000; workbook = the sheet and
    100,000 more = 180,000; main shared name 60,000; its copy, unified_data, 60,000; the other table 150,000. All together
    530,000.
    """
    sheet, main_name = "s" * 80_000, SHARED_TABLE_KEYS[0]
    state = {
        "industrial_workbook": [sheet, "w" * 100_000], "industrial_workbook_current_df": sheet,
        main_name: "t" * 60_000, "unified_data": "t" * 60_000, "customer_other_df": "o" * 150_000,
    }
    # Limit 300,000. The copies go first, the larger first: the sheet (450,000 left), the copy of the main name (390,000). That is
    # still over, so the largest value that is held once goes: the workbook (210,000). Room is 90,000. The sheet is 80,000 and is
    # now held nowhere else: it comes back (290,000). The copy of the main name, 60,000, no longer fits (350,000).
    text, too_large = build(state, limit=300_000)
    assert too_large == ["industrial_workbook", "unified_data"], too_large
    assert '"industrial_workbook_current_df"' in text and sheet in text
    # Limit 360,000: the same two copies and the workbook go (210,000), the sheet comes back (290,000), and then the copy of
    # the main name fits too (350,000). Only the workbook is left out. The room that is left is still used.
    text, too_large = build(state, limit=360_000)
    assert too_large == ["industrial_workbook"], too_large
    assert '"unified_data"' in text and '"industrial_workbook_current_df"' in text


def test_an_earlier_version_that_looks_like_another_never_comes_back_before_a_sheet_that_nothing_else_holds():
    """Review of d96ae3e8, note 1. Two earlier versions with the same large text count as copies of each other. When both are
    out, neither is the only place a customer's table is saved, so neither may take the room of the sheet that is.

    Sizes, in bytes of stored text: workbook = the sheet (130,000) and 100,000 more = 230,000; the two earlier versions 60,000
    each (the stored form adds a few dozen bytes). Limit 140,000: everything goes, and there is room for the sheet (130,000) or for
    one earlier version (60,000) and not for the sheet after it (190,000). The sheet is the only place its table is saved, so it
    is the one that comes back.
    """
    sheet = "s" * 130_000
    earlier = {
        f"{snapshot.EARLIER_PREFIX}table#aaa": {"__type__": "kept", "value": "e" * 60_000},
        f"{snapshot.EARLIER_PREFIX}table#bbb": {"__type__": "kept", "value": "e" * 60_000},
    }
    state = {"industrial_workbook": [sheet, "w" * 100_000], "industrial_workbook_current_df": sheet}
    text, too_large, *_ = snapshot.build_snapshot(state, snapshot.is_identity_key, 140_000, earlier)
    assert '"industrial_workbook_current_df"' in text and sheet in text
    assert sorted(too_large) == sorted(["industrial_workbook", *earlier]), too_large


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


def test_an_import_after_the_workbook_page_was_opened_keeps_the_shared_dataset_over_the_limit(db, monkeypatch):
    """Review of 886b5035, findings 1 and 2 through the save the product makes. The workbook page was opened first, so its
    two names come first in the session; a file is then imported under all five names and another table is larger than the
    import. After the next sign-in the shared dataset must still be there under its main name."""
    from shoir_lineage import data_context

    imported, other, shown = frame(1_200, 16, seed=2), frame(2_600, 16, seed=3), frame(20, 3, seed=4)
    state: dict = {"industrial_workbook_current_df": shown, "industrial_workbook": {"Sheet1": shown}}
    activate_dataset(state, imported, source="orders.csv", sheet="CSV", file_hash="abc")
    state["customer_other_df"] = other
    assert list(state)[:2] == ["industrial_workbook_current_df", "industrial_workbook"]  # the page came first

    def size(value) -> int:
        return len(snapshot.build_snapshot({"k": value}, snapshot.is_identity_key, 10**9)[0])

    room = size(other) + size(imported) + size({"Sheet1": shown}) + 100_000  # the import once, with the other table and the workbook
    assert size(other) + 5 * size(imported) > room  # the control: the import held under five names does not fit
    monkeypatch.setattr(wp, "MAX_SNAPSHOT_BYTES", room)

    restored, status = save_and_sign_in_again(db, state)
    assert status["state"] == "saved"
    assert "customer_other_df" in restored and restored["customer_other_df"].shape == other.shape
    assert SHARED_TABLE_KEYS[0] not in status["left_out"]
    assert restored[SHARED_TABLE_KEYS[0]].shape == imported.shape
    described = data_context(restored)
    assert described["data_state"] != "No shared dataset" and described["table_rows"] == len(imported)


def test_a_sheet_the_workbook_page_shows_is_saved_when_the_workbook_has_to_go(db, monkeypatch):
    """QA verification of 71906e32, finding 1, through the save the product makes. An import is held under five names, the
    workbook page then shows one sheet of a larger workbook, and there is another table. The workbook does not fit with the
    rest; the sheet does, and used to be left out as well while copies of the import were saved: the customer lost the sheet.
    """
    imported, shown, unseen, other = frame(600, 12, 1), frame(1_400, 12, 2), frame(1_700, 12, 3), frame(1_800, 12, 4)
    state: dict = {}
    activate_dataset(state, imported, source="orders.csv", sheet="CSV", file_hash="abc")
    state["industrial_workbook"] = {"Shown": shown, "Unseen": unseen}
    state["industrial_workbook_current_df"] = shown.copy()
    state["customer_other_df"] = other

    def size(value) -> int:
        return len(snapshot.build_snapshot({"k": value}, snapshot.is_identity_key, 10**9)[0])

    full = len(snapshot.build_snapshot(state, snapshot.is_identity_key, 10**12)[0])
    limit = int(full * 0.55)
    # The controls. The import, the sheet and the other table fit together. The import, the workbook and the other table do not,
    # so the workbook has to go. And the whole workspace is well over the limit.
    assert size(imported) + size(shown) + size(other) < limit
    assert size(imported) + size({"Shown": shown, "Unseen": unseen}) + size(other) > limit
    assert full > limit + 3 * size(imported)
    monkeypatch.setattr(wp, "MAX_SNAPSHOT_BYTES", limit)

    restored, status = save_and_sign_in_again(db, state)
    assert status["state"] == "saved"
    assert "industrial_workbook" in status["left_out"]
    assert "industrial_workbook_current_df" not in status["left_out"]
    assert restored["industrial_workbook_current_df"].shape == shown.shape  # the sheet is the only copy of that table
    assert restored["customer_other_df"].shape == other.shape
    assert restored[SHARED_TABLE_KEYS[0]].shape == imported.shape
    assert len(snapshot.build_snapshot(state, snapshot.is_identity_key, limit)[0]) <= limit
