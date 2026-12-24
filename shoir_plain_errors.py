"""Say why something did not work in words that a user can act on."""
from __future__ import annotations


def plain_reason(error: BaseException) -> str:
    """The message of an error that was written for the user, or a plain sentence for one that was not.

    ValueError, PermissionError and RuntimeError carry the app's own messages. Other errors come from Python or a library:
    their text means nothing to a user, so only the kind is given, for support.
    """
    if isinstance(error, KeyError):
        return f"{error.args[0]} is missing." if error.args else "a needed column or value is missing."
    # Subclasses, such as UnicodeDecodeError, are a library's own, unless this app defines them.
    ours = type(error).__module__.startswith(("shoir_", "durable_", "industrial_", "workspace_"))
    if (ours or type(error) in (ValueError, PermissionError, RuntimeError, LookupError)) and str(error).strip():
        return str(error)
    return f"an unexpected problem ({type(error).__name__}). Check the input and try again. If it stays, tell support what you were doing."
