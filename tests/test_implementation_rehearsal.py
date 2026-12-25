"""A rehearsal of the implementation method (CUSTOMER_TRUST_AND_LIFECYCLE.md) with a made-up customer.

It covers the stages that software can cover: profile and clean the data, map it, check the calculation against numbers
worked out by hand, save it, go back after a wrong save, compare, and leave with all data. People, contracts, training, the
acceptance test by users and the account service are not in it.
"""
from __future__ import annotations

import io
import zipfile

import pandas as pd
import pytest

import shoir_data_dictionary as dictionary
from shoir_data_export import build_export, check_export
from shoir_excel_studio import import_notes, process_uploaded_workbook
from shoir_records import acting_for, connect_records
from workspace_persistence import load_user_workspace, save_user_workspace

PACK = "Discrete manufacturing"
# Order 102 is in the file twice, and the title above the table is what a customer's own export often has.
BASELINE = b"""Made-up customer: week 1

Order No,Press,Units made,NG qty,Downtime (h)
101,P1,100,5,1.5
102,P1,200,10,0.5
102,P1,200,10,0.5
103,P2,100,9,2
"""
AFTER = b"Order No,Press,Units made,NG qty,Downtime (h)\n201,P1,250,5,1\n202,P2,250,10,0.5\n"


def imported(raw: bytes) -> tuple[pd.DataFrame, list[str]]:
    result = process_uploaded_workbook(raw, "week.csv", make_files=False)
    sheet, table = next(iter(result["cleaned_sheets"].items()))
    return table, import_notes(result["audits"][sheet])


def defect_rate(canonical: pd.DataFrame) -> float:
    missing, report = dictionary.pack_report(canonical, PACK)
    assert missing == []
    return float(report.set_index("Measure").loc["Defect rate", "Value"])


def test_the_rehearsal_from_first_file_to_exit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = str(tmp_path / "workspace.db")

    # Stage 9, data profiling: the title is gone. The double row is kept and pointed out, because only the customer knows
    # whether it is a mistake. This customer says that it is.
    week_1, notes = imported(BASELINE)
    assert len(week_1) == 4 and any("1 row(s) repeat" in note for note in notes)
    week_1 = week_1.drop_duplicates(ignore_index=True)
    assert [str(value) for value in week_1["Order No"]] == ["101", "102", "103"]

    # Stages 11 and 12, configuration and validation: 24 defects in 400 units is 6 %, worked out by hand.
    canonical, mapping = dictionary.to_canonical(week_1, PACK)
    assert defect_rate(canonical) == pytest.approx(6.0)
    assert canonical[dictionary.PREFIX + "downtime"].tolist() == [90.0, 30.0, 120.0], "hours become minutes"
    assert not mapping.empty

    # Stage 11, set-up: the table is saved, and it comes back the same after a restart. The account service is not in this test.
    accepted = {"week_table": week_1, "accepted_defect_rate": 6.0}
    assert save_user_workspace("customer-a", accepted, db)
    after_restart: dict = {}
    assert load_user_workspace("customer-a", after_restart, db)
    pd.testing.assert_frame_equal(after_restart["week_table"], week_1)

    # Stage 15, the way back. First the full export of the present state, checked.
    with acting_for("customer-a"), connect_records() as conn:
        conn.execute("CREATE TABLE line_events (machine TEXT, minutes REAL)")
        conn.execute("INSERT INTO line_events VALUES ('P1', 90)")
    content, manifest = build_export("customer-a", {"current_user": "customer-a", "authenticated": True, **after_restart})
    assert check_export(content) == []
    assert {"week_table", "line_events"} <= {item.get("item") for item in manifest["files"]}
    # Then a wrong file is saved over the good table. The defect column is missing, so no rate is given, and the good one is gone.
    wrong, _ = imported(b"Order No,Press,Units made\n1,P1,10\n")
    assert save_user_workspace("customer-a", {**after_restart, "week_table": wrong}, db)
    overwritten: dict = {}
    assert load_user_workspace("customer-a", overwritten, db)
    missing, report = dictionary.pack_report(dictionary.to_canonical(overwritten["week_table"], PACK)[0], PACK)
    assert missing == ["defect_qty"] and report["Value"].isna().all()
    # The table is brought back from the export, by importing its file and saving again.
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        saved_file = archive.read(next(item["path"] for item in manifest["files"] if item.get("item") == "week_table"))
    brought_back, _ = imported(saved_file)
    assert save_user_workspace("customer-a", {**overwritten, "week_table": brought_back}, db)
    final: dict = {}
    assert load_user_workspace("customer-a", final, db)
    assert len(final["week_table"]) == 3 and defect_rate(dictionary.to_canonical(final["week_table"], PACK)[0]) == pytest.approx(6.0)

    # Stage 17, benefits: 15 defects in 500 units is 3 %, so 3 points less. Only this data says so, not a promise.
    assert 6.0 - defect_rate(dictionary.to_canonical(imported(AFTER)[0], PACK)[0]) == pytest.approx(3.0)

    # Another customer has none of it.
    stranger: dict = {}
    load_user_workspace("customer-b", stranger, db)
    assert "week_table" not in stranger and "accepted_defect_rate" not in stranger
