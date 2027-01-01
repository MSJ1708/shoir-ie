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
    {"data": {"orders": {"nodes": ROWS, "pageInfo": {"hasNextPage": False, "startCursor": "a", "endCursor": "b"}}}},
    {"jsonapi": {"version": "1.0"}, "data": ROWS, "links": {"first": "x", "last": "x", "next": None}},
    {"_embedded": {"orders": ROWS}, "_links": {"self": {"href": "x"}, "first": {"href": "x"}}, "page": {"size": 20, "totalElements": 5, "totalPages": 1, "number": 0}},
    {"current_page": 1, "data": ROWS, "from": 1, "to": 5, "last_page": 1, "path": "x", "first_page_url": "x", "next_page_url": None, "per_page": 15, "total": 5},
    {"object": "list", "url": "/v1/orders", "has_more": False, "data": ROWS}, {"took": 3, "timestamp": "x", "requestId": "y", "code": 0, "message": "OK", "data": ROWS, "total": 5},
    {"@odata.context": "x", "@Microsoft.Dynamics.CRM.totalrecordcount": -1, "@com.sap.x": "y", "value": ROWS},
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


@pytest.mark.parametrize("payload", [
    {"data": ROWS, "total": 5, "totalPages": 3}, {"data": ROWS, "page": 1, "totalPages": 9, "next": None}, {"data": ROWS, "truncated": True, "next": None},
    {"data": ROWS, "success": False, "next": None}, {"data": ROWS, "status": "partial", "next": None}, {"data": ROWS, "page": 2, "hasMore": False},
    {"data": ROWS, "hasPrevious": True, "next": None}, {"data": ROWS, "previous": "x", "next": None}, {"data": ROWS, "start": 100, "total": 5},
    {"data": ROWS, "from": 101, "total": 5}, {"data": ROWS, "pageIndex": 3, "next": None}, {"data": ROWS, "page": 2.0, "next": None},
    {"data": ROWS, "page": "2 of 3", "next": None}, {"data": ROWS, "remaining": 4, "next": None}, {"code": 500, "message": "fail", "data": ROWS, "total": 5},
    {"data": {"type": "SO", "total": 5, "items": ROWS}}, {"detail": "Not authorised"},
    {"@odata.context": "x", "@odata.error": "timeout", "value": ROWS}, {"data": ROWS, "numberOfElements": 9, "next": None},
    {"data": ROWS, "links": [{"rel": "next", "href": "x"}], "hasMore": False}, {"data": ROWS, "from": 1, "next": None},
    {"@odata.context": "x", "@Microsoft.Dynamics.CRM.morerecords": True, "value": ROWS}, {"@odata.context": "x", "@truncated": True, "value": ROWS},
    {"data": ROWS, "links": {"self": "p1", "last": "p9", "next": None}}, {"data": ROWS, "first_page_url": "p1", "last_page_url": "p9", "next_page_url": None},
    {"@odata.context": "x", "@Core.PartialResult": True, "value": ROWS},
    {"@odata.context": "x", "@Microsoft.Dynamics.CRM.totalrecordcountlimitexceeded": True, "value": ROWS}, {"data": ROWS, "__more": 4, "next": None}, {"data": ROWS, "from": 1, "to": 900, "next": None}, {"data": ROWS, "numberOfElements": 3, "next": None},
    {"data": ROWS, "links": [{"rel": ["next"]}], "next": None}, {"data": ROWS, "link": [{"relation": "next"}], "next": None},
    {"data": ROWS, "page": {"number": 1}, "next": None}, {"data": ROWS, "offset": 100, "total": 5}, {"orders": {"1": ROWS[0], "2": ROWS[1]}}, {"columns": ["a"], "rows": [[1], [2]]}, {"data": None}, {"data": "a,b"},
])
def test_no_answer_is_called_complete_without_proof(read, payload):
    assert read(payload)["complete"] is False


def test_the_header_of_an_order_does_not_disappear_without_a_word(read):
    detail = read({"type": "sales", "status": "open", "version": 3, "total": 5, "items": ROWS})["detail"]
    assert "not in the table: type, status, version" in detail
    detail = read({"metadata": {"plant": "P1"}, "etag": "x", "page": 1, "total": 5, "items": ROWS})["detail"]
    assert "not in the table: metadata, etag, page" in detail


def test_an_answer_that_the_server_calls_a_part_is_not_complete(read, monkeypatch):
    assert read({"data": ROWS, "total": 5})["complete"] is True
    answer = SimpleNamespace(status=206, link="", json=lambda: {"data": ROWS, "total": 5})
    monkeypatch.setattr(ent.connector_guard, "guarded_get", lambda *_, **__: answer)
    result = ent.fetch_connector_sample("tenant-a", "c", "REST", "https://api.example.com/orders")
    assert result["status"] == "Healthy" and result["complete"] is False


@pytest.mark.parametrize("query", ["?%24top=5", "?take=5", "?page[size]=5", "?anything=5", "?$filter=a", "?$top=5", "?limit=5", "?a=1&per_page=5", "?pageSize=5", "?offset=0"])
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


GONE, SHORT = "(address not kept)", " (shortened)"


@pytest.mark.parametrize("endpoint, kept", [
    ("postgresql://reader:MARK@db.example.com:5432/plant", "postgresql://reader@db.example.com:5432/plant" + SHORT),
    ("postgresql://reader:MARK/1#a?b@db.example.com/plant", GONE), ("postgresql://reader:12/MARK@db.example.com/plant", GONE),
    ("https://u:MARK/1@api.example.com/x", GONE), ("https://u:12/MARK/@api.example.com/x", GONE), ("postgresql://MARK9:@h/x", "postgresql://MARK9@h/x" + SHORT),
    ("https://MARK@api.example.com/x", "https://api.example.com/x" + SHORT), ("mqtts://MARK@h:8883", "mqtts://h:8883" + SHORT), ("mongodb://MARK@h", "mongodb://h" + SHORT),
    ("https://u:MARK@api.example.com/x?token=MARK", "https://api.example.com/x?token=***" + SHORT),
    ("https://api.example.com/x?sig=MARK&$top=5&subscription-key=MARK&code=123456&auth=MARK&limit=MARK&MARK=1&user=MARK-0123456789-0123456789-0123456789",
     "https://api.example.com/x?sig=***&$top=5&subscription-key=***&code=***&auth=***&limit=***&MARK=1&user=***" + SHORT),
    ("https://api.example.com/x?MARK", "https://api.example.com/x?***" + SHORT), ("https://api.example.com/x#MARK", "https://api.example.com/x" + SHORT),
    ("https://api.example.com/x?MARK4711=1", "https://api.example.com/x?***" + SHORT),
    ("reader:MARK@db.example.com/x", GONE), ("jdbc:postgresql://u:MARK@h/x", "jdbc:postgresql://u@h/x" + SHORT),
    ("jdbc:sqlserver://h;user=u;password=MARK", "jdbc:sqlserver://h" + SHORT), ("jdbc:oracle:thin:u/MARK@h", GONE),
    ("'postgresql://u:MARK@h/x'", "postgresql://u@h/x" + SHORT), ("DATABASE_URL=postgresql://u:MARK@h/x", GONE),
    ("postgresql:/u:MARK@h/x", GONE), ("postgresql://u:MARK", GONE), ("Server=db;Pwd=a MARK;Database=x", "Server=db;Pwd=***;Database=x" + SHORT),
    ('Server=db;Password="a;User=MARK"', "Server=db;Password=***" + SHORT), ("host=u:MARK", "host=***" + SHORT),
    ("host=db password='a\\' MARK' user=u", "host=db password=*** user=u" + SHORT),
    ("sk-MARK", GONE), ("eyJhbGci.eyJzdWIi.MARK", GONE), ("MARK", GONE),
    ("https://api.example.com:8443/users/me@other.example", GONE), ("postgresql://db.example.com/x?application_name=a@other.example", GONE),
    ("https://api.example.com/x%40other.example", GONE), ("https://sap.example.com/API;x=0002/X", GONE),
])
def test_an_address_is_kept_without_its_password_and_never_used_again(endpoint, kept):
    stored = ent.redact_connector_endpoint(endpoint)
    assert stored == kept and ent.redact_connector_endpoint(stored) == stored and not ent.connector_address_is_whole(stored)
    assert "MARK" not in stored.replace("MARK=1", "").replace("MARK9", ""), "a name of a setting, and a user of a database, are kept"


@pytest.mark.parametrize("endpoint", [
    "https://api.example.com:8443/v1/orders?$top=5&$select=id,qty&plant=1000&date=2026-01-05", "https://sap.example.com/API;v=0002/X?sap-client=100",
    "https://api.example.com/Orders(1)/Lines", "https://h./x", "https://österreich.example/x", "postgresql://reader@db.example.com/plant?sslmode=require",
    "jdbc:oracle:thin:@h:1521:ORCL", "opc.tcp://plc-1.example.com:4840/line", "mqtts://[::1]:8883", "plc-01:4840", "db.example.com/x",
    "Server=db\\SQL1;Database=x", "host=db port=5432 dbname=x user=reader",
])
def test_an_ordinary_address_stays_whole(endpoint):
    assert ent.redact_connector_endpoint(endpoint) == endpoint and ent.connector_address_is_whole(endpoint)


def test_only_a_reference_is_stored_and_never_a_pasted_token(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for typed, stored in (("eyJ-pasted-token", ""), ("env:SHOIR_CONNECTOR_PLANT_TOKEN", "env:SHOIR_CONNECTOR_PLANT_TOKEN")):
        ent.test_connector_profile("tenant-a", "Plant", "REST", "REST", "https://api.example.com", typed)
        assert ent.connector_health_frame("tenant-a")["secret_ref"].tolist() == [stored]


def test_an_error_text_does_not_repeat_the_password():
    address = "postgresql://reader:MARK/1@db.example.com/plant"
    for text in (f"could not parse {address}", 'invalid port number: "MARK"', "missing password=MARK", "Failed to parse 'u:MARK'"):
        assert "MARK" not in ent._error_text(ValueError(text))


@pytest.mark.parametrize("text, words", [
    ('could not translate host name "x" to address', "name of the server was not found"), ('FATAL: password authentication failed for user "x"', "refused the user name"),
    ("connection timed out", "did not answer"), ('column "token" does not exist', 'no column "token"'), ("SSL error: certificate verify failed", "certificate"),
    ("canceling statement due to statement timeout", "took too long"), ("could not resolve column reference", "No more is shown"), ("canceling statement due to user request", "was stopped"), ('relation "my table" does not exist', 'no table "my table"'),
    ("Temporary failure in name resolution", "not found"), ("sorry, too many clients already", "no free connection"),
    ("operator does not exist: text = integer", "two kinds of values"), ('relation "طلبات" does not exist', "no table"),
])
def test_a_common_error_of_a_server_is_explained(text, words):
    assert words in ent._error_text(RuntimeError(text))


@pytest.mark.parametrize("protocol, endpoint", [
    ("REST", "https://api.example.com/users/me@other.example"), ("REST", "https://u:PW@api.example.com/x"), ("REST", "https://api.example.com/x?sig=PW"),
    ("SQL", "postgresql://u:PW@db.example.com/x"), ("MQTT", "mqtts://u:PW@h.example.com:8883"), ("REST", "https://api.example.com/x"),
])
def test_only_a_whole_address_can_run_on_a_schedule(monkeypatch, tmp_path, protocol, endpoint):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ent, "check_rest_connector", lambda *_: ("Healthy", 1.0, "ok"))
    for name in ("_connector_sql_test", "_connector_mqtt_test"):
        monkeypatch.setattr(ent, name, lambda *_: ("Healthy", 1.0, "ok", 0))
    tested = ent.test_connector_profile("tenant-a", "Plant", protocol, protocol, endpoint)
    assert tested["status"] == "Healthy"
    if endpoint == "https://api.example.com/x":
        assert ent.schedule_connector_sync("tenant-a", tested["connector_id"], 60)
        return
    with pytest.raises(ValueError, match="cannot run on a schedule"):
        ent.schedule_connector_sync("tenant-a", tested["connector_id"], 60)
    kept = ent.connector_health_frame("tenant-a")["endpoint"].iloc[0]
    assert ent.test_connector_profile("tenant-a", "Plant", protocol, protocol, kept)["status"] == "Configuration Error"


def test_an_address_that_was_kept_without_its_secret_is_not_sent(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ent.connector_guard, "guarded_get", lambda *_, **__: pytest.fail("sent"))
    result = ent.test_connector_profile("tenant-a", "Plant", "REST", "REST", "https://api.example.com/x?sig=***")
    assert result["status"] == "Configuration Error" and "without its secret" in result["detail"]


def test_a_long_address_is_not_cut_into_another_one():
    from shoir_160 import connector_profile

    assert connector_profile("Plant", "REST", "https://api.example.com/" + "a" * 400 + "?sig=MARK", "owner")["endpoint"] == GONE
    assert ent.redact_connector_endpoint('""') == ""
