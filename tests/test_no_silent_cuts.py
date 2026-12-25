"""A part of a table must not pass for the whole table, on the screen or in a check."""
from __future__ import annotations

import io
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import shoir_enterprise_ops as ops
import shoir_excel_studio as studio

ROOT = Path(__file__).resolve().parents[1]


def test_a_secret_after_row_5000_is_found():
    values = ["plain"] * 6000
    values[5999] = "password=made-up-value"
    found = studio._excel_security_scan({"Sheet1": pd.DataFrame({"Note": values})})
    assert [(row["Field"], row["Indicator"]) for row in found] == [("Note", "Connection string")]


def test_personal_values_are_counted_and_not_estimated():
    values = [f"user{number}@example.test" for number in range(4000)] + ["none"] * 6000
    found = studio._privacy_scan({"Sheet1": pd.DataFrame({"Contact": values})})
    assert [row["Estimated matches"] for row in found] == [4000]


def test_drift_uses_every_row():
    rng = np.random.default_rng(1)
    old, new = pd.DataFrame({"x": rng.normal(100, 30, 9000)}), pd.DataFrame({"x": rng.normal(110, 30, 9000)})
    row = ops.infer_data_intelligence(new, old).set_index("Column").loc["x"]
    assert row["Drift % vs prior"] == pytest.approx(100 * (new["x"].mean() / old["x"].mean() - 1))


def test_no_drift_in_percent_when_the_earlier_mean_is_zero():
    old, new = pd.DataFrame({"x": [-1.0, 1.0] * 10}), pd.DataFrame({"x": [1.0, 2.0] * 10})
    assert pd.isna(ops.infer_data_intelligence(new, old).set_index("Column").loc["x", "Drift % vs prior"])


@pytest.mark.parametrize("rows, noted", [(100, False), (101, True)])
def test_a_document_that_is_read_in_part_says_so_in_its_text(rows, noted):
    book = io.BytesIO()
    pd.DataFrame({"n": range(rows)}).to_excel(book, index=False)
    text = ops._extract_upload_text(SimpleNamespace(name="book.xlsx", getvalue=book.getvalue))
    assert ("Only the first 100 of 101 rows" in text) is noted


def _tables():
    import pandas as pd
    from shoir_table_view import show_first

    show_first(pd.DataFrame({"n": range(1200)}), 1000, hide_index=True)
    show_first(pd.DataFrame({"n": range(1000)}), 1000, hide_index=True)


def test_a_shortened_table_on_the_screen_says_so():
    at = AppTest.from_function(_tables).run()
    assert not at.exception
    assert [len(item.value) for item in at.dataframe] == [1000, 1000]
    assert [item.value for item in at.caption] == ["Showing the first 1,000 of 1,200 rows."]


def test_no_screen_shortens_a_table_by_itself():
    found = [f"{path.name}:{number}" for path in [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]
             for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if re.search(r"dataframe\(.*\.head\(\d+\)", line)]
    assert not found, "Use shoir_table_view.show_first"


def test_a_hundred_personal_values_are_reported_in_a_long_column():
    values = [f"user{number}@example.test" for number in range(5000)] + ["none"] * 60_000
    assert [row["Estimated matches"] for row in studio._privacy_scan({"S": pd.DataFrame({"Contact": values})})] == [5000]
    assert studio._privacy_scan({"S": pd.DataFrame({"Contact": values[:5] + ["none"] * 60_000})}) == []


def test_no_drift_in_percent_when_the_earlier_mean_is_only_rounding():
    old, new = pd.DataFrame({"x": [-0.1, 0.1 + 1e-17, -0.3, 0.1, 0.2] * 4}), pd.DataFrame({"x": [1.0, 2.0] * 10})
    old.iloc[0, 0] += 1e-16
    for earlier in (old, pd.DataFrame({"x": [-1.0, 1.0000001] * 10}), pd.DataFrame({"x": [-1.0, 1.01] * 10})):
        assert pd.isna(ops.infer_data_intelligence(new, earlier).set_index("Column").loc["x", "Drift % vs prior"])


def test_named_row_labels_are_in_the_report():
    import industrial_platform as platform

    frame = pd.DataFrame({"Machine": ["M1", "M2"], "Qty": [1, 2]}).groupby("Machine").sum()
    assert list(platform._report_parts("T", frame, 30)[0][1].columns) == ["Machine", "Qty"]
