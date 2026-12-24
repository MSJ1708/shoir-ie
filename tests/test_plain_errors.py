"""Error messages on the screen are written for the user, not for a programmer."""
import json
import re
from pathlib import Path

import pytest

from durable_account_store import WorkspaceConflict
from shoir_plain_errors import plain_reason


@pytest.mark.parametrize("error, words", [
    (ValueError("Choose a date column."), "Choose a date column."),
    (PermissionError("Only the owner can do this."), "Only the owner can do this."),
    (WorkspaceConflict("Another device saved first."), "Another device saved first."),
    (KeyError("Temp"), "Temp is missing."),
])
def test_a_message_written_for_the_user_is_shown_as_it_is(error, words):
    assert plain_reason(error) == words


def test_a_message_of_a_library_is_not_shown():
    with pytest.raises(json.JSONDecodeError) as caught:
        json.loads("{")
    for error in (caught.value, TypeError("unsupported operand type(s) for +: 'int' and 'str'"), ValueError("")):
        assert "Check the input and try again" in plain_reason(error)
        assert "operand" not in plain_reason(error) and "line 1" not in plain_reason(error)


def test_no_screen_joins_a_python_error_name_and_its_text():
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r"st\.(error|warning)\(.*\{type\((exc|e|error)\)\.__name__\}: \{")
    found = [f"{f.name}:{i}" for f in [*root.glob("*.py"), *root.glob("pages/*.py")] for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if pattern.search(line)]
    assert found == []
