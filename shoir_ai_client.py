"""The one place where the app asks a hosted language model a question.

The service is off unless the owner adds an API key and installs the ``anthropic`` package. It returns text only: it
gets no tools, runs no calculation and changes no data. Callers must handle a missing answer.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Mapping, NamedTuple, Sequence

MODEL = "claude-sonnet-5"
MAX_TOKENS = 4000  # the model's own reasoning counts towards this limit
MAX_MESSAGES = 20
MAX_CHARACTERS = 20_000
TIMEOUT_SECONDS = 60.0
AI_LABEL = "*Written by an AI model. It has not run a calculation. Check it before you use it.*"

_log = logging.getLogger(__name__)


class ModelReply(NamedTuple):
    """The answer, or the reason why there is none. Both are empty when the service is not set up."""

    text: str = ""
    problem: str = ""


def conversation(history: Sequence[Mapping[str, Any]], prompt: str) -> list[dict[str, str]]:
    """Return the latest messages in the form the service accepts: it must start with the user and end with ``prompt``."""
    messages = [
        {"role": str(item["role"]), "content": str(item["content"])[:MAX_CHARACTERS]}
        for item in history
        if item.get("role") in ("user", "assistant") and str(item.get("content") or "").strip()
    ]
    question = {"role": "user", "content": str(prompt)[:MAX_CHARACTERS]}
    if not messages or messages[-1] != question:
        messages.append(question)
    messages = messages[-MAX_MESSAGES:]
    while messages[0]["role"] != "user":
        messages.pop(0)
    return messages


def _api_key() -> str:
    import streamlit as st

    try:
        return str(st.secrets["anthropic"]["api_key"]).strip()
    except Exception:  # Streamlit raises different errors for a missing file, section and key.
        return ""


def ask_model(system: str, messages: Sequence[Mapping[str, str]]) -> ModelReply:
    """Ask the model once. A failure is logged without the question or the key, and named in ``problem``."""
    api_key = _api_key()
    if not api_key:
        return ModelReply()
    try:
        import anthropic
    except ImportError:
        _log.warning("An AI key is set, but the anthropic package is not installed.")
        return ModelReply(problem="The AI service is not installed.")
    try:
        response = anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=1).messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=list(messages),
            output_config={"effort": "low"},
        )
    except anthropic.RateLimitError:
        return ModelReply(problem="The AI service is busy. Try again in a minute.")
    except anthropic.APIStatusError as error:
        _log.warning("The AI service refused a request with status %s.", error.status_code)
        return ModelReply(problem="The AI service refused the request.")
    except anthropic.APIConnectionError:
        return ModelReply(problem="The AI service did not answer.")
    except Exception as error:  # for example an SDK version that does not know a parameter
        _log.warning("The AI request failed: %s", type(error).__name__)
        return ModelReply(problem="The AI service could not be used.")

    if response.stop_reason == "refusal":
        return ModelReply(problem="The AI model declined this question.")
    # The answer can start with a thinking block, so take every text block instead of the first block.
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        return ModelReply(problem="The AI model gave no answer.")
    if response.stop_reason == "max_tokens":
        text += "\n\n*This answer was cut off because it was too long.*"
    # An image address in the answer would make the reader's browser contact another site.
    return ModelReply(text=re.sub(r"!\[", "[", text) + "\n\n" + AI_LABEL)
