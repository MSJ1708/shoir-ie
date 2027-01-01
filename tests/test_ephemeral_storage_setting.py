"""The opt-in for local-only storage is read as written, and is off unless someone turns it on."""
import pytest

import durable_account_store as store


@pytest.mark.parametrize("value", ["1", "true", "TRUE", " yes ", "On"])
def test_these_values_turn_the_opt_in_on(monkeypatch, value):
    monkeypatch.setenv("SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE", value)
    assert store.ephemeral_local_storage_allowed() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "enabled", "2"])
def test_anything_else_leaves_it_off(monkeypatch, value):
    monkeypatch.setenv("SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE", value)
    assert store.ephemeral_local_storage_allowed() is False


def test_it_is_off_when_nothing_is_set(monkeypatch):
    monkeypatch.delenv("SHOIR_ALLOW_EPHEMERAL_LOCAL_STORAGE", raising=False)
    assert store.ephemeral_local_storage_allowed() is False
