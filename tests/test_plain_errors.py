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


def _caught(action):
    with pytest.raises(Exception) as caught:
        action()
    return caught.value


def test_who_raised_the_error_decides_and_not_its_kind():
    import numpy as np
    import pandas as pd
    from industrial_platform import upsert_entities
    from shoir_adoption_engine import evaluate_engineering_function
    table = pd.DataFrame({"Temp": [1, 2]})
    # Written by the app: shown as it is, with nothing added.
    assert plain_reason(_caught(lambda: evaluate_engineering_function("TAKTTIME", [480, 0]))) == "Demand cannot be zero for TAKTTIME."
    assert plain_reason(_caught(lambda: upsert_entities(table, "asset", "Asset ID"))) == "Asset ID not found"
    # A column that the table does not have.
    assert plain_reason(_caught(lambda: table["Load"])) == "Load is missing."
    # The words of Python and of libraries say nothing to a user.
    for action in (lambda: table[["Load", "Speed"]], lambda: table[["Temp", "Load"]], lambda: np.ones(3) + np.ones(2), lambda: float("abc"), lambda: pd.DataFrame({"a": [1]}, index=[0]).reindex(columns=["a"]).set_axis(["a", "b"], axis=1)):
        assert plain_reason(_caught(action)).startswith("an unexpected problem (")


def test_our_sentence_around_the_words_of_a_library_keeps_only_ours():
    from shoir_adoption_engine import evaluate_engineering_function  # Its own errors have no library text in them.

    def read():
        try:
            float("abc")
        except ValueError as error:
            evaluate_engineering_function(f"READ {error}", [])
    shown = plain_reason(_caught(read))
    assert "could not convert" not in shown.lower() and shown.startswith("Unknown engineering function: READ")
    # A failed check of the program itself, as if it stood in one of the app's files.
    check = compile("assert False, 'x > 0'", str(Path(__file__).resolve().parents[1] / "shoir_example.py"), "exec")
    assert "x > 0" not in plain_reason(_caught(lambda: exec(check, {})))

    # Through two sentences of our own, as if they stood in one of the app's files.
    nested = """
try:
    try:
        float("abc")
    except ValueError as error:
        raise ValueError(f"Step A: {error}")
except ValueError as error:
    raise ValueError(f"Step B: {error}")
"""
    code = compile(nested, str(Path(__file__).resolve().parents[1] / "shoir_example.py"), "exec")
    shown = plain_reason(_caught(lambda: exec(code, {})))
    assert shown.startswith("Step B: Step A: ") and "could not convert" not in shown
    assert "_state" not in plain_reason(_caught(lambda: {}["_state"]))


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
