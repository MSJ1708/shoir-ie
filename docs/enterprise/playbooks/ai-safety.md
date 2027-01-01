# Test the AI features before a change ships (playbook 17.15)

The AI service is off until an API key and the owner's approval exist. Every step below runs with a stand-in model
(`tests/test_ai_client.py`); no request leaves the machine.

## What the model may receive

1. Read `docs/enterprise/AI_GOVERNANCE_AND_EVALUATION.md`. The instructions are made from the app's own texts and the plan.
2. Customer records, file contents and earlier chat turns go in as the user's or the assistant's words, never in the instructions.
3. The model gets no tools, so it cannot act: it can only write text, which is shown as AI text.

## Steps for a change to a prompt or to what is sent

1. Write the injection case first: text that orders the model to ignore its rules, placed in a record, a file, a heading and an
   earlier answer.
2. Add it to `tests/test_ai_client.py` and check that the request's instructions are unchanged and the hostile text is only in
   the messages.
3. Check isolation: sign in two made-up accounts and check that nothing of one appears in the request of the other.
4. Check the size bounds with a very wide and a very long file.
5. Check that an answer that cannot be produced shows a reason, not an invented answer.
6. Run `PYTHONPATH=. python -m pytest -q tests/test_ai_client.py tests/test_copilot_and_catalogue.py`.

## What these tests do not show

A stand-in cannot say whether a real model obeys a hostile instruction in the messages. Before the service is turned on for
customers, the owner approves a run against the real model with the cases above, and each answer is read by a person.
