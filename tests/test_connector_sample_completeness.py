"""A connector sample must hold the records of the answer, and say when it is only a part of them."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import shoir_enterprise_layer as ent

ROWS = [{"Order": number, "Qty": 10 * number} for number in range(1, 6)]


@pytest.fixture
def read(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def run(payload, protocol="REST", limit=1000):
        monkeypatch.setattr(ent.connector_guard, "guarded_get", lambda *_, **__: SimpleNamespace(status=200, json=lambda: payload))
        return ent.fetch_connector_sample("tenant-a", "CONN-1", protocol, "https://api.example.com/orders", limit=limit)
    return run


@pytest.mark.parametrize("payload", [
    ROWS, {"data": ROWS}, {"results": ROWS}, {"@odata.context": "$metadata#Orders", "value": ROWS}, {"value": ROWS},
    {"d": {"results": ROWS}}, {"d": ROWS}, {"@odata.count": 5, "value": ROWS},
])
def test_every_known_layout_gives_one_row_for_each_record(read, payload):
    result = read(payload, "ODATA")
    assert result["status"] == "Healthy" and result["complete"] is True
    assert result["frame"]["Order"].tolist() == [1, 2, 3, 4, 5]
    assert "left out" not in result["detail"] and "more pages" not in result["detail"]


@pytest.mark.parametrize("payload", [
    {"value": ROWS, "@odata.nextLink": "https://api.example.com/orders?$skip=5"}, {"d": {"results": ROWS, "__next": "x"}},
    {"data": ROWS, "links": {"next": "x"}}, {"results": ROWS, "next": "x"}, {"data": ROWS, "has_more": True},
])
def test_a_first_page_is_not_shown_as_all_the_data(read, payload):
    result = read(payload)
    assert result["complete"] is False and "more pages" in result["detail"] and result["records"] == 5


def test_a_limit_that_cuts_the_answer_is_named(read):
    result = read(ROWS, limit=3)
    assert result["records"] == 3 and result["complete"] is False
    assert "held 5" in result["detail"] and "left out" in result["detail"]
    assert read(ROWS, limit=5)["complete"] is True


def test_one_object_and_an_empty_answer_stay_what_they_are(read):
    single = read({"sensor": "S1", "value": [1, 2, 3], "next": "tomorrow"})
    assert single["records"] == 1 and single["complete"] is True and single["frame"]["value"].tolist() == [[1, 2, 3]]
    assert read({"@odata.context": "x", "value": []}, "ODATA")["records"] == 0


def test_a_failed_read_is_never_complete(read):
    result = read("text")
    assert result["status"] == "Read Error" and result["complete"] is False
