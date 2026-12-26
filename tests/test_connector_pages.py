"""Conformance of the REST and OData connectors: pages, passing failures, duplicates and stated totals, on a real HTTPS server."""
from __future__ import annotations

import http.server
import json

import pytest

import shoir_connector_guard as guard
import shoir_enterprise_layer as ent
from tests.test_connector_stand_in_server import certificate, sample, server  # noqa: F401 - fixtures


def rows(first, last):
    return [{"Order": number, "Qty": 10 * number} for number in range(first, last + 1)]


@pytest.fixture
def pages(server, monkeypatch):  # noqa: F811
    """Answers by address. A list is given out one after the other, and its last one again and again."""
    answers, waits = {}, []

    def get(self):
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        found = answers[self.path]
        status, headers, answer = (found.pop(0) if len(found) > 1 else found[0]) if isinstance(found, list) else found
        body = json.dumps(answer).encode()
        self.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    monkeypatch.setattr(server.RequestHandlerClass, "do_GET", get)
    monkeypatch.setattr(ent, "_wait", waits.append)
    server.answers, server.waits = answers, waits
    assert issubclass(server.RequestHandlerClass, http.server.BaseHTTPRequestHandler)
    return server


def seen(running):
    return [path for path, _ in running.seen]


@pytest.mark.parametrize("protocol, first, second", [
    ("REST", (200, {"Link": '</a?page=2>; rel="next", </a?page=2>; rel="last"'}, rows(1, 5)), (200, {"Link": '</a>; rel="prev"'}, rows(6, 8))),
    ("ODATA", (200, {}, {"@odata.context": "x", "value": rows(1, 5), "@odata.nextLink": "a?page=2"}), (200, {}, {"@odata.context": "x", "value": rows(6, 8)})),
    ("ODATA", (200, {}, {"d": {"results": rows(1, 5), "__next": "/a?page=2"}}), (200, {}, {"d": {"results": rows(6, 8)}})),
    ("REST", (200, {}, {"count": 8, "next": "/a?page=2", "previous": None, "results": rows(1, 5)}), (200, {}, {"count": 8, "next": None, "previous": "/a", "results": rows(6, 8)})),
    ("REST", (200, {}, {"data": rows(1, 5), "links": {"self": "/a", "next": "/a?page=2", "last": "/a?page=2"}}),
     (200, {}, {"data": rows(6, 8), "links": {"self": "/a?page=2", "prev": "/a", "last": "/a?page=2"}})),
    ("REST", (200, {}, {"items": rows(1, 5), "links": [{"rel": "next", "href": "/a?page=2"}], "hasMore": True}), (200, {}, {"items": rows(6, 8), "links": [], "hasMore": False})),
    ("REST", (200, {}, {"records": rows(1, 5), "totalSize": 8, "done": False, "nextRecordsUrl": "/a?page=2"}), (200, {}, {"records": rows(6, 8), "totalSize": 8, "done": True})),
])
def test_all_pages_are_read(pages, protocol, first, second):
    pages.answers.update({"/a": first, "/a?page=2": second})
    result = sample(pages, "/a", protocol)
    assert result["frame"]["Order"].tolist() == [1, 2, 3, 4, 5, 6, 7, 8] and seen(pages) == ["/a", "/a?page=2"]
    assert result["complete"] is True and "8 record(s) from the REST endpoint, from 2 pages" in result["detail"]


def test_the_key_goes_to_no_other_server(pages, monkeypatch):
    monkeypatch.setattr(ent, "_connector_secret", lambda *_: "synthetic-key")
    port = pages.server_port
    for address in ("https://elsewhere.example.com/a", "//elsewhere.example.com/a", f"http://api.example.com:{port}/b", "https://api.example.com/b", f"https://u:p@api.example.com:{port}/b"):
        pages.seen.clear()
        pages.answers["/a"] = (200, {}, {"data": rows(1, 5), "next": address})
        result = sample(pages, "/a")
        assert pages.seen == [("/a", "Bearer synthetic-key")] and result["records"] == 5
        assert result["complete"] is False and "at another address, so it was not followed" in result["detail"]
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": f"https://api.example.com:{port}/b"}), "/b": (200, {}, {"data": rows(6, 7), "next": None})})
    assert sample(pages, "/a")["records"] == 7


def test_an_internal_address_is_refused_on_a_later_page_too(pages, monkeypatch):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b"}), "/b": (200, {}, {"data": rows(6, 7)})})
    looked_up = []

    def look_up(*_, **__):
        looked_up.append(1)
        if len(looked_up) > 1:
            raise guard.ConnectorBlocked("The endpoint must resolve to a public internet address.")
        return "127.0.0.1"

    monkeypatch.setattr(guard, "public_address", look_up)
    result = sample(pages, "/a")
    assert seen(pages) == ["/a"] and result["complete"] is False and "public internet address" in result["detail"]


@pytest.mark.parametrize("following, words", [("/a", "same as one before"), ("/a?again=1", "same as one before")])
def test_a_source_that_goes_in_circles_ends(pages, following, words):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": following}), "/a?again=1": (200, {}, {"data": rows(1, 5), "next": "/a?again=2"})})
    result = sample(pages, "/a")
    assert result["records"] == 5 and result["complete"] is False and words in result["detail"] and len(pages.seen) <= 2


def test_endless_pages_and_the_sample_limit(pages, monkeypatch):
    for number in range(9):
        pages.answers[f"/a?page={number}"] = (200, {}, {"data": rows(5 * number + 1, 5 * number + 5), "next": f"/a?page={number + 1}"})
    cut = sample(pages, "/a?page=0", limit=7)
    assert cut["records"] == 7 and cut["complete"] is False and len(pages.seen) == 2 and "sample limit" in cut["detail"]
    monkeypatch.setattr(ent, "MAX_PAGES", 3)
    result = sample(pages, "/a?page=0")
    assert result["records"] == 15 and result["complete"] is False and "At most 3 pages" in result["detail"] and "Only the first 3 pages" in result["detail"]
    monkeypatch.setattr(ent, "MAX_READ_BYTES", 10)
    assert sample(pages, "/a?page=0")["records"] == 5


def test_a_passing_failure_is_tried_again(pages):
    pages.answers.update({"/a": [(503, {}, {}), (200, {}, {"data": rows(1, 5), "next": "/b"})], "/b": [(429, {"Retry-After": "4"}, {}), (200, {}, {"data": rows(6, 7), "next": None})]})
    result = sample(pages, "/a")
    assert result["records"] == 7 and result["complete"] is True and seen(pages) == ["/a", "/a", "/b", "/b"]
    assert 0.5 <= pages.waits[0] <= 1 and pages.waits[1] == 4


@pytest.mark.parametrize("answer, requests", [((503, {}, {}), 3), ((429, {"Retry-After": "3600"}, {}), 1), ((500, {}, {}), 1), ((401, {}, {}), 1), ((200, {}, {"error": "expired"}), 1)])
def test_a_page_that_stays_away_leaves_the_pages_before_it(pages, answer, requests):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b"}), "/b": answer})
    result = sample(pages, "/a")
    assert result["status"] == "Healthy" and result["records"] == 5 and result["complete"] is False
    assert "Page 2 could not be read" in result["detail"] and seen(pages).count("/b") == requests
    pages.seen.clear()
    alone = sample(pages, "/b")
    assert alone["status"] == "Read Error" and alone["records"] == 0 and len(pages.seen) == requests


def test_the_total_of_the_source_is_compared(pages):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "total": 9, "next": "/b"}), "/b": (200, {}, {"data": rows(6, 7), "total": 9, "next": None})})
    result = sample(pages, "/a")
    assert result["complete"] is False and "states 9 records in all, and 7 were received" in result["detail"]
    pages.answers["/a"], pages.answers["/b"] = [(200, {}, {"data": rows(1, 5), "total": total, "next": following}) for total, following in ((5, "/b"), (5, None))]
    pages.answers["/b"] = (200, {}, {"data": rows(6, 7), "total": 5, "next": None})
    more = sample(pages, "/a")
    assert more["complete"] is False and "states 5 records in all, and 7 were received" in more["detail"]


def test_a_record_on_two_pages_is_reported_and_kept(pages):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b"}), "/b": (200, {}, {"data": rows(5, 7), "next": None})})
    result = sample(pages, "/a")
    assert result["records"] == 8 and result["complete"] is False and "1 record(s) stand on more than one page" in result["detail"]


@pytest.mark.parametrize("answer", [
    {"data": rows(1, 5), "nextPageToken": "abc"}, {"data": rows(1, 5), "next": 2}, {"data": rows(1, 5), "next": "tomorrow"}, {"data": rows(1, 5), "next": "/b", "links": {"next": "/c"}},
])
def test_a_next_page_without_one_address_is_not_guessed(pages, answer):
    pages.answers["/a"] = (200, {}, answer)
    result = sample(pages, "/a")
    assert len(pages.seen) == 1 and result["complete"] is False and "Only the first page was read" in result["detail"]


def test_one_record_with_a_next_field_is_not_a_page(pages):
    pages.answers["/a"] = (200, {}, {"order": 7, "lines": rows(1, 2), "next": "/a?order=8"})
    assert sample(pages, "/a")["records"] == 1 and len(pages.seen) == 1


def test_later_pages_do_not_hide_that_the_start_is_missing(pages):
    pages.answers.update({"/a?page=2": (200, {}, {"data": rows(6, 9), "next": "/a?page=3", "prev": "/a"}), "/a?page=3": (200, {}, {"data": rows(10, 11), "next": None})})
    assert sample(pages, "/a?page=2")["complete"] is False
    pages.answers.update({"/a?limit=5": (200, {}, {"data": rows(1, 5), "total": 7, "next": "/b"}), "/b": (200, {}, {"data": rows(6, 7), "total": 7, "next": None})})
    assert sample(pages, "/a?limit=5")["complete"] is True


LAST = [
    {"data": rows(6, 8), "links": {"self": "/a?page=2", "last": "/a?page=9", "next": None}}, {"data": rows(6, 8), "last_page_url": "/a?page=9", "next_page_url": None},
    {"data": rows(6, 8), "links": [{"rel": "last", "href": "/a?page=9"}]},
]


@pytest.mark.parametrize("second", [(200, {}, answer) for answer in LAST] + [(200, {"Link": '</a>; rel="first", </a?page=9>; rel="last"'}, {"data": rows(6, 8), "next": None})])
def test_a_last_page_that_was_not_read_is_not_forgotten(pages, second):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/a?page=2"}), "/a?page=2": second})
    result = sample(pages, "/a")
    assert result["records"] == 8 and result["complete"] is False


@pytest.mark.parametrize("first, second, whole", [
    ({"page": 1}, {"page": 3}, False), ({"page": 1}, {"page": 2}, True), ({"offset": 0}, {"offset": 10}, False), ({"offset": 0}, {"offset": 5}, True),
    ({"meta": {"pageNumber": 0}}, {"meta": {"pageNumber": 1}}, True), ({"from": 1, "to": 5}, {"from": 6, "to": 8}, True), ({"from": 1, "to": 5}, {"from": 7, "to": 9}, False),
])
def test_stated_page_numbers_and_offsets_leave_no_gap(pages, first, second, whole):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b", **first}), "/b": (200, {}, {"data": rows(6, 8), "next": None, **second})})
    result = sample(pages, "/a")
    assert result["records"] == 8 and result["complete"] is whole


def test_common_page_formats_are_recognised(pages):
    def laravel(number, records):
        return {"current_page": number, "data": records, "first_page_url": "/a", "from": records[0]["Order"], "last_page": 2, "last_page_url": "/b", "next_page_url": "/b" if number == 1 else None,
                "path": "/a", "per_page": 5, "prev_page_url": "/a" if number == 2 else None, "to": records[-1]["Order"], "total": 8}

    def spring(number, records):
        return {"_embedded": {"orders": records}, "_links": {"next": {"href": "/b"}} if number == 0 else {"prev": {"href": "/a"}},
                "page": {"size": 5, "totalElements": 8, "totalPages": 2, "number": number}}

    for first, second in ((laravel(1, rows(1, 5)), laravel(2, rows(6, 8))), (spring(0, rows(1, 5)), spring(1, rows(6, 8)))):
        pages.answers.update({"/a": (200, {}, first), "/b": (200, {}, second)})
        assert sample(pages, "/a")["complete"] is True
        assert sample(pages, "/b")["complete"] is False  # Only the second page.
    unknown = spring(1, rows(1, 5))
    unknown["_links"] = {"next": {"href": "/b"}}
    pages.answers.update({"/a": (200, {}, unknown), "/b": (200, {}, spring(2, rows(6, 8)))})
    assert sample(pages, "/a")["complete"] is False  # Page 1 can be the second one.
    pages.answers.update({"/a?limit=5": (200, {}, {"count": 8, "next": "/b", "results": rows(1, 5)}), "/b": (200, {}, {"count": 8, "next": None, "results": rows(6, 8)})})
    assert sample(pages, "/a?limit=5")["complete"] is True


def test_the_last_address_may_be_written_in_another_way(pages):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "links": {"next": "/a?page%5Bnumber%5D=2", "last": "/a?page[number]=2"}}),
                          "/a?page%5Bnumber%5D=2": (200, {}, {"data": rows(6, 8), "links": {"next": None, "last": "/a?page[number]=2"}})})
    assert sample(pages, "/a")["complete"] is True


def test_commas_in_texts_are_no_values(pages, monkeypatch):
    monkeypatch.setattr(ent, "MAX_READ_VALUES", 100)
    pages.answers["/a"] = (200, {}, {"data": [{"Order": 1, "Note": 'He said "a, b", {c}, [d]' * 40}], "total": 1})
    assert sample(pages, "/a")["complete"] is True


@pytest.mark.parametrize("second", [{}, {"faults": [{"text": "quota"}]}, {"messages": [{"text": "quota"}]}, {"data": {"items": rows(6, 8)}}])
def test_a_later_answer_with_another_layout_adds_no_records(pages, second):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b"}), "/b": (200, {}, second)})
    result = sample(pages, "/a")
    assert result["records"] == 5 and result["complete"] is False and "another layout" in result["detail"]


def test_an_empty_last_page_is_no_other_layout(pages):
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b"}), "/b": (200, {}, {"data": [], "next": None})})
    assert sample(pages, "/a")["complete"] is True


def test_faulty_and_deeply_nested_answers_keep_the_first_page(pages):
    pages.answers["/a"] = (200, {}, {"data": rows(1, 5), "next": "https://[bad/x"})
    result = sample(pages, "/a")
    assert result["records"] == 5 and result["complete"] is False
    deep: list = []
    for _ in range(900):
        deep = [deep]
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 5), "next": "/b"}), "/b": (200, {}, {"data": [{"x": deep}]})})
    monkey = json.loads

    def loads(text, *args, **options):
        if len(text) > 1500:
            raise RecursionError
        return monkey(text, *args, **options)

    guard.json.loads = loads
    try:
        result = sample(pages, "/a")
    finally:
        guard.json.loads = monkey
    assert result["records"] == 5 and "Page 2 could not be read" in result["detail"]


def test_a_small_answer_cannot_become_a_huge_table(pages, monkeypatch):
    pages.answers["/a"] = (200, {}, {"data": [{f"c{n}": 1 for n in range(3000)}] + [{}] * 9999})
    result = sample(pages, "/a", limit=10_000)
    assert result["records"] == 0 and "too many different fields" in result["detail"]
    monkeypatch.setattr(ent, "MAX_READ_VALUES", 60)
    pages.answers.update({"/a": (200, {}, {"data": rows(1, 9), "next": "/b"}), "/b": (200, {}, {"data": [{"x": [{}] * 60}]})})
    kept = sample(pages, "/a")
    assert kept["records"] == 9 and kept["complete"] is False and "too many values" in kept["detail"]


def test_the_sample_limit_is_named_when_it_ends_the_reading(pages):
    pages.answers["/a"] = (200, {}, {"data": rows(1, 5), "next": "/b"})
    result = sample(pages, "/a", limit=5)
    assert len(pages.seen) == 1 and result["complete"] is False and "sample limit was reached" in result["detail"]


def test_a_name_with_colons_would_not_meet_another_customer():
    from shoir_enterprise_integration import _registry_key

    assert ent.workspace_key("x::y", "z") != ent.workspace_key("x", "y::z") and ent.workspace_key("x:", "z") != ent.workspace_key("x", ":z")
    assert _registry_key("k", "x::y", "z") != _registry_key("k", "x", "y::z")
    assert ent.workspace_key("Tenant-A") == "c51d49f4773740810cf0ffdc5c4fb6a5"  # Stored keys stay as they are.


def test_the_same_content_is_stored_once(pages):
    pages.answers["/a"] = (200, {}, {"data": rows(1, 5), "total": 5})
    first, second = sample(pages, "/a"), sample(pages, "/a")
    assert first["artifact_id"] == second["artifact_id"]
    pages.answers["/a"] = (200, {}, {"data": rows(1, 6), "total": 6})
    third = sample(pages, "/a")
    pages.answers["/a"] = (200, {}, {"data": rows(1, 5), "total": 5})
    assert sample(pages, "/a")["artifact_id"] == first["artifact_id"] == ent.list_artifacts("tenant-a", "dataset_snapshot").iloc[0]["artifact_id"]  # Newest on top.
    pages.answers["/a"] = (200, {}, {"data": rows(1, 6), "total": 6})
    other = ent.fetch_connector_sample("tenant-b", "CONN-1", "REST", f"https://api.example.com:{pages.server_port}/a", timeout=5)
    assert len({first["artifact_id"], third["artifact_id"], other["artifact_id"]}) == 3
    with ent._local_connect() as conn:
        kept = conn.execute("SELECT artifact_type, count(*) FROM shoir_ent_artifacts GROUP BY artifact_type").fetchall()
    assert {kind: number for kind, number in kept} == {"dataset_snapshot": 3, "connector_schema_mapping": 3}  # Five reads.


def test_the_time_limit_holds_for_all_pages_together(pages, monkeypatch):
    clock = iter(range(0, 10_000, 25))
    monkeypatch.setattr(ent.time, "monotonic", lambda: next(clock))
    for number in range(9):
        pages.answers[f"/a?page={number}"] = (200, {}, {"data": rows(5 * number + 1, 5 * number + 5), "next": f"/a?page={number + 1}"})
    result = sample(pages, "/a?page=0")
    assert 0 < result["records"] < 45 and result["complete"] is False and "time limit" in result["detail"]


def test_a_text_that_never_ends_does_not_stop_the_app():
    """The first way of leaving texts out took 24 s for 1.6 MB and grew with the square of the length. It held up every customer."""
    import random
    import time

    start = time.monotonic()
    ent._without_texts(b"[" + b"," * 1_500_001 + b'"' + b'\\"' * 1_700_000)
    assert time.monotonic() - start < 2  # Usually 0.02 s.
    source = random.Random(2)
    for _ in range(300):
        words = ["".join(source.choice('a,[{"\\}]') for _ in range(source.randint(0, 9))) for _ in range(source.randint(0, 6))]
        value = {word: [word, 1, {"x": None}] for word in words}
        body = json.dumps(value, ensure_ascii=False).encode()
        # For each word a list, an object and two commas; around them one object and the commas between the words.
        expected = 4 * len(value) + 1 + max(0, len(value) - 1)
        assert ent._count_values(ent._without_texts(body)) == expected
