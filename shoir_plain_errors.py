"""Say why something did not work in words that a user can act on."""
from __future__ import annotations

import dis
from pathlib import Path

_APP = Path(__file__).resolve().parent


def _raised_by_the_app(error: BaseException) -> bool:
    """Whether a ``raise`` statement in this app's own code made the error.

    The kind of an error does not tell: Python and the libraries raise ValueError and KeyError too, and an operation in our
    code (``row["Temp"]``, ``float("x")``) fails with their words. An error that was never raised has no origin: its text counts.
    """
    if isinstance(error, AssertionError):
        return False  # A check of the program itself.
    trace = error.__traceback__
    if trace is None:
        return type(error) is not KeyError and (
            type(error) in (ValueError, PermissionError, RuntimeError, LookupError) or type(error).__module__.startswith(("shoir_", "durable_", "industrial_", "workspace_")))
    while trace.tb_next is not None:
        trace = trace.tb_next
    code = trace.tb_frame.f_code
    file = Path(code.co_filename).resolve()
    if _APP not in file.parents or "site-packages" in file.parts:
        return False
    return dis.opname[code.co_code[trace.tb_lasti]] == "RAISE_VARARGS"


def plain_reason(error: BaseException) -> str:
    """The message of an error that the app wrote for the user, or a plain sentence for one that Python or a library made.

    The text of a library means nothing to a user, so only the kind of error is given, for support.
    """
    text = str(error.args[0] if isinstance(error, KeyError) and error.args else error).strip()
    if _raised_by_the_app(error) and text:
        cause = error.__cause__ or error.__context__
        while cause is not None:  # Our sentence around the words of a library, perhaps through several of our own errors.
            if len(str(cause)) >= 8 and str(cause) in text and not _raised_by_the_app(cause):
                text = text.replace(str(cause), plain_reason(cause))
            cause = cause.__cause__ or cause.__context__
        return text if " " in text or not isinstance(error, KeyError) else f"{text} is missing."
    if isinstance(error, KeyError) and text and len(text) <= 60 and not text.startswith("_") and not any(sign in text for sign in "[](){}:"):
        return f"{text} is missing."  # A column or an entry that the table does not have.
    return f"an unexpected problem ({type(error).__name__}). Check the input and try again. If it stays, tell support what you were doing."
