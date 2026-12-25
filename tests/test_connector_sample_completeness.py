"""A connector sample must hold the records of the answer, and say when it is only a part of them."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import shoir_enterprise_layer as ent

ROWS = [{"Order": number, "Qty": 10 * number} for number in range(1, 6)]


@pytest.fixture
def read(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def run(payload, protocol="REST", limit=1000, link="", query=""):
        monkeypatch.setattr(ent.connector_guard, "guarded_get", lambda *_, **__: SimpleNamespace(status=200, json=lambda: payload, link=link))
        return ent.fetch_connector_sample("tenant-a", "CONN-1", protocol, "https://api.example.com/orders" + query, limit=limit)
    return run


WHOLE = [
    {"@odata.context": "$metadata#Orders", "value": ROWS}, {"@odata.count": 5, "value": ROWS}, {"d": {"__count": "5", "results": ROWS}},
    {"hits": {"total": {"value": 5}, "hits": ROWS}}, {"data": {"orders": {"nodes": ROWS, "pageInfo": {"hasNextPage": False}}}},
    {"data": ROWS, "total": 5}, {"items": ROWS, "hasMore": False}, {"results": ROWS, "next": None, "count": 5},
    {"totalSize": 5, "done": True, "records": ROWS}, {"data": ROWS, "meta": {"pagination": {"next": None}}},
]
NOT_SAID = [
    ROWS, {"d": {"results": ROWS}}, {"d": ROWS}, {"response": {"items": ROWS}}, {"result": {"records": ROWS}}, {"feed": {"entry": ROWS}},
    {"QueryResponse": {"Customer": ROWS}}, {"data": {"orders": {"nodes": ROWS}}}, {"data": ROWS, "errors": ["timeout"], "hasMore": False},
    {"data": ROWS, "total": "about 5", "hasMore": False},
    {"data": ROWS}, {"results": ROWS}, {"value": ROWS}, {"items": ROWS}, {"orders": ROWS}, {"data": {"items": ROWS}}, {"_embedded": {"orders": ROWS}},
    {"type": "FeatureCollection", "features": ROWS}, {"data": [], "results": ROWS}, {"count": 5, "data": ROWS},
]


@pytest.mark.parametrize("payload, whole", [(item, True) for item in WHOLE] + [(item, False) for item in NOT_SAID])
def test_every_known_layout_gives_one_row_for_each_record(read, payload, whole):
    result = read(payload, "ODATA")
    assert result["status"] == "Healthy" and result["complete"] is whole
    assert result["frame"]["Order"].tolist() == [1, 2, 3, 4, 5]
    assert "left out" not in result["detail"] and "more pages" not in result["detail"]
    assert ("does not say whether" in result["detail"]) is not whole


@pytest.mark.parametrize("payload", [
    {"value": ROWS, "@odata.nextLink": "https://api.example.com/orders?$skip=5"}, {"d": {"results": ROWS, "__next": "x"}},
    {"data": ROWS, "links": {"next": "x"}}, {"results": ROWS, "next": "x"}, {"data": ROWS, "has_more": True},
    {"data": ROWS, "meta": {"pagination": {"next": "x"}}}, {"data": ROWS, "pagination": {"has_more": True}}, {"items": ROWS, "hasMore": True},
    {"data": ROWS, "next_cursor": "x"}, {"data": ROWS, "paging": {"next": "x"}}, {"results": ROWS, "info": {"next": "x"}},
    {"_embedded": {"orders": ROWS}, "_links": {"next": {"href": "x"}}}, {"d": ROWS, "next": "x"}, {"content": ROWS, "last": False},
    {"hits": {"total": {"value": 900}, "hits": ROWS}}, {"data": ROWS, "total": "1,234", "hasMore": False},
    {"@odata.count": 900, "value": ROWS}, {"d": {"__count": "900", "results": ROWS}}, {"data": ROWS, "total": 900}, {"count": 900, "results": ROWS},
    {"totalSize": 900, "done": False, "nextRecordsUrl": "x", "records": ROWS},
])
def test_a_first_page_is_not_shown_as_all_the_data(read, payload):
    result = read(payload)
    assert result["complete"] is False and "more pages" in result["detail"] and result["records"] == 5


def test_a_limit_that_cuts_the_answer_is_named(read):
    result = read(ROWS, limit=3)
    assert result["records"] == 3 and result["complete"] is False
    assert "held 5" in result["detail"] and "left out" in result["detail"]
    assert read({"data": ROWS, "total": 5}, limit=5)["complete"] is True


def test_one_object_and_an_empty_answer_stay_what_they_are(read):
    single = read({"sensor": "S1", "value": [1, 2, 3], "next": "tomorrow"})
    assert single["records"] == 1 and single["complete"] is True and single["frame"]["value"].tolist() == [[1, 2, 3]]
    assert read({"@odata.context": "x", "value": []}, "ODATA")["records"] == 0


def test_a_failed_read_is_never_complete(read):
    result = read("text")
    assert result["status"] == "Read Error" and result["complete"] is False


def test_a_next_page_in_the_link_header_is_seen(read):
    header = '<https://api.example.com/orders?page=2>; rel="next", <https://api.example.com/orders?page=9>; rel="last"'
    assert read(ROWS, link=header)["complete"] is False and read({"data": ROWS, "total": 5}, link=header)["complete"] is False
    assert read({"data": ROWS, "total": 5}, link='<https://api.example.com/orders?page=1>; rel="prev"')["complete"] is True


def test_the_link_header_reaches_the_answer(monkeypatch):
    guard = ent.connector_guard
    monkeypatch.setattr(guard, "public_address", lambda *_, **__: "192.0.2.1")
    monkeypatch.setattr(guard, "_https_get", lambda *_, **__: (200, "application/json", b"[]", "<x>; rel=next"))
    monkeypatch.setenv("SHOIR_CONNECTOR_ALLOWED_HOSTS", "api.example.com")
    assert guard.guarded_get("https://api.example.com/orders").link == "<x>; rel=next"


@pytest.mark.parametrize("payload", [{"error": {"code": 7, "message": "no"}}, {"errors": ["no"], "status": 1}, {"error": "expired", "data": []}])
def test_an_error_message_is_not_a_record(read, payload):
    result = read(payload)
    assert result["status"] == "Read Error" and result["records"] == 0 and result["complete"] is False


def test_an_order_with_its_lines_is_one_record(read):
    result = read({"order_id": 7, "lines": ROWS})
    assert result["records"] == 1 and result["complete"] is False and "does not say" in result["detail"]
    assert read({"machine": "M1", "errors": 3})["frame"]["errors"].tolist() == [3]


@pytest.mark.parametrize("query", ["?$top=5", "?limit=5", "?a=1&per_page=5", "?pageSize=5", "?offset=0"])
def test_a_part_that_was_asked_for_is_not_called_all(read, query):
    assert read({"@odata.context": "x", "value": ROWS}, query=query)["complete"] is False


def test_fields_beside_the_records_are_named(read):
    result = read({"machine": "M1", "data": ROWS})
    assert result["records"] == 5 and "not in the table: machine" in result["detail"]


def test_plain_values_two_lists_and_an_empty_answer(read):
    assert read({"data": [1, 2, 3]})["frame"]["value"].tolist() == [1, 2, 3]
    two = read({"_embedded": {"orders": ROWS, "customers": ROWS}})
    assert two["records"] == 1 and two["complete"] is False
    empty = read({})
    assert empty["records"] == 0 and empty["complete"] is False


@pytest.mark.parametrize("endpoint, kept", [
    ("postgresql://reader:MARK@db.example.com:5432/plant", "postgresql://reader@db.example.com:5432/plant"),
    ("postgresql://reader:MARK/1#a?b@db.example.com/plant", "postgresql://reader@db.example.com/plant"),
    ("postgresql://reader:12/MARK@db.example.com/plant", "postgresql://reader@db.example.com/plant"),
    ("https://MARK@api.example.com/x", "https://api.example.com/x"), ("https://u:MARK@api.example.com/x?token=MARK", "https://api.example.com/x?token=***"),
    ("https://u:MARK/1@api.example.com/x", None), ("https://api.example.com/users/@me", "https://api.example.com/users/@me"),
])
def test_an_address_is_kept_without_its_password(endpoint, kept):
    stored = ent.redact_connector_endpoint(endpoint)
    assert "MARK" not in stored and (kept is None or stored == kept)


def test_only_a_reference_is_stored_and_never_a_pasted_token(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for typed, stored in (("eyJ-pasted-token", ""), ("env:SHOIR_CONNECTOR_PLANT_TOKEN", "env:SHOIR_CONNECTOR_PLANT_TOKEN")):
        ent.test_connector_profile("tenant-a", "Plant", "REST", "REST", "https://api.example.com", typed)
        assert ent.connector_health_frame("tenant-a")["secret_ref"].tolist() == [stored]


def test_an_error_text_does_not_repeat_the_password():
    address = "postgresql://reader:MARK/1@db.example.com/plant"
    assert "MARK" not in ent._without_password(f'invalid port number: "MARK" in {address}', address)
