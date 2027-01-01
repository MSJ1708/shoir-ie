"""Screens must not say more than the page does (CLAUDE.md: no invented results; never say something is saved unless it was).

On 2026-12-29 all 96 app modules were opened in the real app, through global search, and everything a person can read on
them was checked for claims. Four were found that the page did not back, and a fifth (the digital twin) on a read of the code
afterwards. Each test below opens the screen in the real app, signed in as a synthetic user, and does a second interaction,
because some faults show only on the rerun.

* Experiment Lab said "Research records are persistent" whatever the storage was (the same page says saves reach the
  managed database "when it is configured"), and showed an internal note, "No placeholder action strip".
* The Lean 5S scorecard showed status words that were typed in and contradicted the scores (4.2 "Needs Action" beside
  4.1 "Compliant").
* Green IE & Sustainability called a list of typed values "Carbon Auditing", a "Life Cycle Assessment (LCA)" and "ISO 50001
  Compliance". It computes none of these; the status words are the user's own labels.
* The Live Industrial Digital Twin called a table of stored values a "Connected Digital Twin" with a "Live State" tab, said to
  "synchronize a real source", and answered its button with "Twin snapshot synchronized" while storing an empty snapshot. No
  live source exists, and nothing but that button could fill the table.
* "Set-up checks passed: 100%" did not say what is checked (tables exist and four built-in functions work), and could be read
  as a test of the engineering results.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def open_app(monkeypatch, tmp_path):
    """Open a module in the real app with the account service replaced; everything is restored afterwards."""
    import durable_account_store

    monkeypatch.syspath_prepend(str(ROOT / ".claude" / "skills" / "shoir-app-check" / "scripts"))
    monkeypatch.setattr(durable_account_store, "_edge_call", durable_account_store._edge_call)  # so that monkeypatch puts it back
    monkeypatch.chdir(tmp_path)
    try:
        yield lambda name, **options: __import__("open_module").open_module(name, **options)
    finally:
        sys.modules.pop("open_module", None)


def shown(at) -> str:
    """Everything on the page that a person can read: text, metrics with their help notes, buttons, tables."""
    kinds = ("title", "header", "subheader", "markdown", "caption", "info", "success", "warning", "error", "text")
    parts = [str(e.value) for kind in kinds for e in getattr(at, kind)]
    parts += [f"{m.label} {m.value} {m.help or ''}" for m in at.metric]
    parts += [b.label for b in at.button] + [t.label for t in at.tabs]
    parts += [d.value.to_csv() for d in at.dataframe]
    return "\n".join(parts)


def rerun(at):
    module = at.session_state["selected_module"]
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.session_state["selected_module"] == module
    return at


def test_the_research_workspace_claims_no_persistence_and_shows_no_internal_note(open_app):
    at = open_app("Experiment Lab")
    assert not at.exception, [e.value for e in at.exception]
    for page in (shown(at), shown(rerun(at))):
        assert "0 saved studies" in page, "the count of what is stored is still shown"
        assert "Research records are persistent" not in page
        assert "No placeholder action strip" not in page


def test_the_5s_scorecard_shows_the_gap_to_target_and_no_typed_status(open_app):
    at = open_app("Lean Manufacturing & Shop Floor Operations")
    assert not at.exception, [e.value for e in at.exception]
    for _ in range(2):
        table = next(d.value for d in at.dataframe if "5S Pillar" in d.value.columns)
        assert "Compliance Status" not in table.columns
        # Target 5.0 less each audit score: 5.0 - 4.5, 5.0 - 4.2, 5.0 - 4.8, 5.0 - 3.9, 5.0 - 4.1.
        assert table["Gap to Target"].tolist() == pytest.approx([0.5, 0.8, 0.2, 1.1, 0.9])
        rerun(at)
    assert "Sample data. These scores do not come from an audit of your site." in shown(at)


def test_the_sustainability_page_says_it_is_a_register_and_still_takes_a_new_machine(open_app):
    at = open_app("Green IE & Sustainability")
    assert not at.exception, [e.value for e in at.exception]
    page = shown(at)
    for claim in ("Carbon Auditing", "Life Cycle Assessment (LCA)", "ISO 50001 Energy Profiling", "ISO 50001 Compliance", "ISO 50001 Tracker", "Full CRUD Customization"):
        assert claim not in page, claim
    assert "it is not a life cycle assessment as ISO 14040 and ISO 14044 define one" in page
    assert "it does not assess ISO 50001" in page
    assert "⚡ Energy Use" in page and "♻️ Material Circularity" in page

    # A second interaction: a machine is added through the form, with the review label chosen by the user.
    status = next(s for s in at.selectbox if s.label == "Your Review Status")
    assert "does not check any standard" in (status.help or "")
    status.select("Review Required")
    next(b for b in at.button if b.label == "📥 Register Energy Profile").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    energy = next(d.value for d in at.dataframe if "Machine Unit" in d.value.columns)
    assert "ISO 50001" not in energy.columns and "Review Status" in energy.columns
    added = energy[energy["Machine Unit"] == "Hydraulic Extruder B"]
    assert added["Review Status"].tolist() == ["Review Required"]
    # Daily kWh = kWh per hour x 24 x load factor = 64.5 x 24 x 0.85 = 1315.8.
    assert added["Daily kWh (24h)"].tolist() == pytest.approx([1315.8])
    rerun(at)


def test_the_set_up_check_figure_says_what_it_checks(open_app):
    at = open_app("Quality Engineering & Reliability")
    assert not at.exception, [e.value for e in at.exception]
    assert "(tables exist and four built-in functions work; engineering results are not tested)" in shown(at)
    at.button(key="shoir_shell_trust").click().run()
    assert not at.exception, [e.value for e in at.exception]
    metric = next(m for m in at.metric if m.label == "Set-up checks passed")
    assert metric.help == "Tables exist and four built-in functions return the expected value. This does not test engineering results."


def test_the_twin_screen_claims_no_live_source_and_builds_its_state_from_the_readings_that_were_stored(open_app):
    at = open_app("Live Industrial Digital Twin")
    assert not at.exception, [e.value for e in at.exception]
    for page in (shown(at), shown(rerun(at))):
        assert "Connected Digital Twin" not in page and "Live State" not in page
        assert "synchroniz" not in page.lower(), "nothing is synchronized from anywhere"
        assert "Stored twin state" in page and "No live source is connected" in page
        assert "Update twin state from stored readings" in page and "No twin state is stored yet" in page

    def update():
        at.button(key="ent_twin_sync").click().run()
        assert not at.exception, [e.value for e in at.exception]
        return shown(at)

    def snapshots():
        tables = [d.value for d in at.dataframe if "snapshot_id" in d.value.columns]
        return tables[0] if tables else []

    # Nothing is stored: it says so, and adds no snapshot.
    page = update()
    assert "Nothing was updated: no readings are stored yet." in page and "Twin state updated" not in page
    assert "No snapshot has been added yet" in page and len(snapshots()) == 0

    # Store the three sample readings (CNC-01 temperature 65 and vibration 2.4, Packing-01 temperature 72), then update.
    at.button(key="twin_update").click().run()
    assert not at.exception and "Stored 3 new reading(s)" in " ".join(str(s.value) for s in at.success)
    page = update()
    assert "Twin state updated: 2 asset(s) from 3 stored reading(s)." in page
    state = next(d.value for d in at.dataframe if "Temperature · time" in d.value.columns).set_index("Asset")
    assert state["Temperature"].to_dict() == {"CNC-01": 65.0, "Packing-01": 72.0}
    assert state.loc["CNC-01", "Vibration"] == 2.4 and state["Vibration"].isna().tolist() == [False, True]
    assert len(snapshots()) == 1

    # The same readings again: the state already matches, so no second snapshot. A rerun keeps the state.
    assert "already matches the 3 usable stored reading(s)" in update() and len(snapshots()) == 1
    rerun(at)
    assert len(snapshots()) == 1 and any("Temperature · time" in d.value.columns for d in at.dataframe)
