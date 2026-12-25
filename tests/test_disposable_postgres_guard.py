"""The PostgreSQL tests drop and create databases, so they must refuse every address that could reach another server."""
import pytest
from disposable_postgres import checked_parts

GOOD = "postgresql://postgres:postgres@127.0.0.1:5433/shoir_test"


def test_the_disposable_database_is_accepted(monkeypatch):
    for name in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"):
        monkeypatch.delenv(name, raising=False)
    assert checked_parts(GOOD).port == 5433


@pytest.mark.parametrize("url", [
    GOOD + "?host=db.example.com", GOOD + "?hostaddr=192.0.2.1", GOOD + "?dbname=prod", GOOD + "?service=live", GOOD + "?",
    GOOD + "#x", GOOD.replace("127.0.0.1", "db.example.com"), GOOD.replace("127.0.0.1", "127.0.0.1,db.example.com"),
    "postgresql://u@localhost:5432,db.example.com:5432/shoir_test", "postgresql://u@db.example.com,x@localhost/shoir_test",
    "postgresql://u@[::1]:5432,db.example.com/shoir_test", GOOD + "\n", GOOD.replace("shoir_test", "%70rod"),
    GOOD.replace("shoir_test", "prod"), "host=db.example.com dbname=shoir_test", "",
])
def test_an_address_that_can_reach_another_server_is_refused(url):
    with pytest.raises(AssertionError):
        checked_parts(url)


@pytest.mark.parametrize("name", ["PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"])
def test_a_variable_that_redirects_the_connection_is_refused(monkeypatch, name):
    monkeypatch.setenv(name, "x")
    with pytest.raises(AssertionError):
        checked_parts(GOOD)
