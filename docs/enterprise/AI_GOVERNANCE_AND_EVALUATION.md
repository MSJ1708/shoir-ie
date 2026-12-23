# AI governance and evaluation

Dated 2026-12-23. Code: `shoir_ai_client.py`, `shoir_research_ai.py`, `shoir_copilot_orchestrator.py`. Tests: `tests/test_ai_client.py`, `tests/test_copilot_and_catalogue.py`.

## Position

- The hosted model service is **off** unless the owner adds an API key and installs the `anthropic` package. Turning it on is paid and needs the owner's approval. Without it the Copilot uses fixed rules and names them; it does not pretend to be a model.
- The client returns text only. It gets no tools, runs no calculation and changes no data. Callers must handle a missing answer (`ModelReply.problem`).
- Every model answer carries the label "Written by an AI model. It has not run a calculation. Check it before you use it."
- Limits: 20 messages, 20,000 characters, 4,000 output tokens, 60-second timeout.
- What is sent: the customer's own question and recent messages. The research request holds column names but no values (tested). The privacy policy names the provider; this report does not change it.

## Controls tested

- The request gives the model no tools (`test_the_request_gives_the_model_no_tools`); no key means no request.
- A failure is named and the question is not logged; a refusal is not shown as an answer; a cut-off answer says so.
- An answer cannot load a picture from another site (markdown image syntax is broken).
- The conversation starts with the user, holds the question once, and is shortened from the start when long.
- The research request holds column names but no values.
- Tool routing in the Copilot keeps its own word list (`resolve_chat_tool_route`); entitlement checks still apply to the module it opens.

## Not done

- No evaluation set, no accuracy or hallucination measurement and no red-team test against the live model, because that needs a paid key. Any accuracy figure would be invented; none is given.
- No prompt-injection test through uploaded tables beyond the fact that the model has no tools.
- No per-account usage cap or cost record (see `FINOPS_AND_PERFORMANCE_REPORT.md`).
