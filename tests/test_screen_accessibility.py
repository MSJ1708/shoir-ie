"""What the browser accessibility check found: the chart and code box rules that keep it passing."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import streamlit
from streamlit.testing.v1 import AppTest

import shoir_visual_system

ROOT = Path(__file__).resolve().parents[1]


def drawn(monkeypatch, frame) -> dict:
    charts = []
    monkeypatch.setattr(streamlit, "altair_chart", lambda chart, **_: charts.append(chart))
    shoir_visual_system.line_chart(frame)
    return charts[0].to_dict()


def test_no_screen_uses_the_chart_with_the_unnamed_empty_layer():
    screens = [*ROOT.glob("*.py"), *ROOT.glob("pages/*.py")]
    assert screens
    assert [path.name for path in screens if re.search(r"\bst\.line_chart\(", path.read_text(encoding="utf-8"))] == []


def test_every_layer_has_all_its_points_without_the_pointer(monkeypatch):
    frame = pd.DataFrame({"Stock": [5.0, 4.0], "Stock with shocks": [5.0, 1.0]}, index=pd.Index([1, 2], name="Period"))
    spec = drawn(monkeypatch, frame)
    assert [layer["mark"]["type"] for layer in spec["layer"]] == ["line", "point"]
    assert not any("transform" in layer for layer in spec["layer"])  # a filter would leave a layer empty
    rows = next(iter(spec["datasets"].values()))
    assert [row["series"] for row in rows] == ["Stock", "Stock", "Stock with shocks", "Stock with shocks"]
    assert [row["value"] for row in rows] == [5.0, 4.0, 5.0, 1.0]
    encoding = spec["layer"][0]["encoding"]
    assert (encoding["x"]["type"], encoding["x"]["title"]) == ("quantitative", "Period")


def test_text_labels_keep_their_order_and_a_dotted_column_name_is_drawn(monkeypatch):
    frame = pd.DataFrame({"Rate [ppm] v1.2": [3, 1, 2]}, index=pd.Index(["B", "A", "C"], name="sample_id"))
    spec = drawn(monkeypatch, frame)
    encoding = spec["layer"][0]["encoding"]
    assert encoding["x"]["type"] == "ordinal" and encoding["x"]["sort"] is None and encoding["x"]["title"] == "Sample id"
    assert encoding["y"]["field"] == "value" and encoding["y"]["title"] == "Rate [ppm] v1.2"
    assert [row["x"] for row in next(iter(spec["datasets"].values()))] == ["B", "A", "C"]


def test_a_long_series_is_drawn():
    def screen():
        import pandas

        from shoir_visual_system import line_chart

        line_chart(pandas.DataFrame({"Value": range(12_000)}, index=pandas.date_range("2026-01-01", periods=12_000, freq="h")))

    at = AppTest.from_function(screen).run(timeout=60)
    assert not at.exception


def test_code_boxes_wrap_so_that_none_scrolls_sideways():
    rule = re.search(r'\[data-testid="stCode"\][^{]*\{([^}]*)\}', shoir_visual_system.SHOIR_CSS)
    assert rule and "pre-wrap" in rule.group(1)
