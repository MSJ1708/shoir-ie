"""The Digital Thread finds the saved studies, decisions and experiments of the signed-in account, and of nobody else."""
import pytest
import streamlit as st

import industrial_experience as experience
import industrial_platform as platform
import shoir_digital_thread as thread
import shoir_records as records


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    st.session_state.clear()
    yield
    st.session_state.clear()


def fill(owner, tag):
    with records.acting_for(owner):
        experience.ensure_experience_db()
        platform.init_platform_db()
        with records.connect_records("enterprise_full_workspace.db") as conn:
            conn.execute("INSERT INTO experience_research_studies(study_id,research_id,title,methodology,owner,created_at,updated_at) VALUES(?,?,?,?,?,'t','2026-01-02')", (f"S-{tag}", f"R-{tag}", f"Study {tag}", "DOE", owner))
            conn.execute("INSERT INTO experience_decisions(decision_id,title,module,status,owner,created_at,updated_at) VALUES(?,?,?,?,?,'t','2026-01-02')", (f"D-{tag}", f"Decision {tag}", "Packing", "Approved", owner))
            conn.execute("INSERT INTO platform_decisions(decision_id,title,module,created_by,created_at,status) VALUES(?,?,?,?,'2026-01-03','Proposed')", (f"P-{tag}", f"Platform decision {tag}", "Layout", owner))
            conn.execute("INSERT INTO platform_experiments(experiment_id,name,module,created_by,created_at) VALUES(?,?,?,?,'2026-01-04')", (f"E-{tag}", f"Run {tag}", "Simulation", owner))
            # Rows of somebody else that were written into this account's file by mistake must not be taken, in any of the four tables.
            conn.execute("INSERT INTO experience_decisions(decision_id,title,module,status,owner,created_at,updated_at) VALUES(?,?,?,?,?,'t','2026-01-02')", (f"D-other-{tag}", "Not mine", "Packing", "Approved", "mallory"))
            conn.execute("INSERT INTO experience_research_studies(study_id,research_id,title,methodology,owner,created_at,updated_at) VALUES(?,?,?,?,?,'t','2026-01-02')", (f"S-other-{tag}", "R-x", "Not mine", "DOE", "mallory"))
            conn.execute("INSERT INTO platform_decisions(decision_id,title,module,created_by,created_at,status) VALUES(?,?,?,?,'2026-01-03','Proposed')", (f"P-other-{tag}", "Not mine", "Layout", "mallory"))
            conn.execute("INSERT INTO platform_experiments(experiment_id,name,module,created_by,created_at) VALUES(?,?,?,?,'2026-01-04')", (f"E-other-{tag}", "Not mine", "Simulation", "mallory"))
            conn.commit()


def test_all_four_kinds_are_found_for_the_account_and_only_for_it():
    fill("alice", "a")
    fill("bob", "b")
    with records.acting_for("alice"):
        studies, decisions, problems = thread._discover_experience_records("alice")
    assert problems == []
    assert sorted((row["study_id"], row["title"], row["methodology"], row["module"]) for row in studies) == [
        ("E-a", "Run a", "Platform experiment run", "Simulation"), ("S-a", "Study a", "DOE", "")]
    assert sorted((row["decision_id"], row["title"], row["module"], row["status"]) for row in decisions) == [
        ("D-a", "Decision a", "Packing", "Approved"), ("P-a", "Platform decision a", "Layout", "Proposed")]
    with records.acting_for("bob"):
        assert [row["study_id"] for row in thread._discover_experience_records("alice")[0]] == [], "bob's file holds nothing of alice"
        assert sorted(row["decision_id"] for row in thread._discover_experience_records("bob")[1]) == ["D-b", "P-b"]


def test_a_kind_that_cannot_be_read_is_said_and_does_not_hide_the_others():
    fill("alice", "a")
    with records.acting_for("alice"):
        with records.connect_records("enterprise_full_workspace.db") as conn:
            conn.execute("ALTER TABLE platform_experiments RENAME COLUMN created_by TO made_by")
        studies, decisions, problems = thread._discover_experience_records("alice")
    assert [row["study_id"] for row in studies] == ["S-a"] and sorted(row["decision_id"] for row in decisions) == ["D-a", "P-a"]
    assert problems == ["The saved experiments could not be read (OperationalError)."]


def test_an_account_that_never_opened_those_screens_has_nothing_to_report():
    with records.acting_for("carol"):  # No table of the research or decision screens exists in this file.
        studies, decisions, problems = thread._discover_experience_records("carol")
    assert (studies, decisions, problems) == ([], [], [])


def test_a_sync_makes_nodes_of_them_and_the_screen_says_what_was_missing():
    fill("alice", "a")
    st.session_state["current_user"] = "alice"
    with records.acting_for("alice"):
        thread.sync_workspace_to_thread("alice")
    names = {(node["node_type"], node["name"]) for node in st.session_state[thread._keys()["nodes"]]}
    assert {("Experiment", "Study a"), ("Experiment", "Run a"), ("Decision", "Decision a"), ("Decision", "Platform decision a")} <= names
    assert st.session_state["_thread_read_problems"] == []
