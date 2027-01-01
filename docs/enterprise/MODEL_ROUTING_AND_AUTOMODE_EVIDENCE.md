# Model, effort and AutoMode evidence

## Update 2026-12-25: what the routing records show

Read from AutoMode's own record file for this session (572 lines). No extra model call was made.

| Question | Finding |
|---|---|
| Did AutoMode ever change the model by itself? | **Yes, for a limited time.** From 17:49 to 20:52 UTC on 24 December, 386 main-session requests were configured as Opus 5.6, sent as Sonnet 5.5 and answered by Sonnet 5.5. The answering model is reported with the response, so this is evidence of routing, not only of a setting. |
| Did it change the effort? | **Asked for, not proven.** It asked for medium (2), high (367) and max (17). The answer does not report the effort that was used, so only the request is known. |
| Did it follow its own floor for critical work? | No. It rated security and persistence work as critical and still sent it to Sonnet 5.5 at high effort. |
| Did it raise the effort of helper agents? | No. For 62 helper requests the wish was high or xhigh, and medium was sent (`effortApplied` false). |
| Is it routing now? | **No evidence that it is.** The file has no line after 20:52 UTC on 24 December. Since 20:57 the session record shows Opus 5.6 at medium effort, which is the session's own setting. That configured and last served model are equal does not prove routing. |

Status: **automatic model routing was observed once and is not active now; automatic effort routing is not verified.** Nothing in
the plugin, ECC or the billing settings was changed. Critical work stays on the session's own model.

Scope: the browser cloud session `session_0124YZ6ZcDN7f7u6p68Gj2e7`, read on 23 December 2026. Source of each fact is
named. Nothing here is estimated; where the session does not show a value, it says so.

## Account and billing safety (v7 section 1.1, 1.6)

| Question | Answer | Source |
|---|---|---|
| Authenticated through the Claude subscription, not an API key or another provider? | The session runs on `anthropic_cloud`, started from claude.ai (`origin: web_claude_ai`). No API key, gateway or provider variable was set or read. | Session record (`get_session`) |
| Extra usage ("overage") in use? | No: `isUsingOverage: false`. The weekly limit state was `allowed_warning` (near the limit, not blocked). | Session record |
| Any billing or credit setting changed? | No. | This session's commands |
| The `cost_usd` field in the session record | An analytic estimate of API-equivalent cost. It is not a charge, and the billing page was not visible from here. | Session record; v7 section 1.7 |

## Models and effort actually used

| Item | Value | Source |
|---|---|---|
| Model the session is configured for | `claude-opus-5-6` | Session record |
| Effort the session is set to | `medium` (`ultracode` unavailable) | Session record |
| Model that last served a turn | `claude-sonnet-5-5` | Session record, `last_served_model` |
| Requests logged by AutoMode in this session | 190 | AutoMode records |
| ...sent as Sonnet 5.5 at `high` effort | 153 (152 answered by Sonnet 5.5) | AutoMode records |
| ...sent as Opus 5.6 at `medium` effort | 37 (all answered by Opus 5.6) | AutoMode records |
| Judge calls made by AutoMode | 12, all Haiku 5.5 and all successful | AutoMode records |

What this means:

- Most of the main session's requests were routed to **Sonnet 5.5 at high effort**, not Opus 5.6. That includes work on
  persistence, SQL guards and calculations. The router also recorded one escalation to Opus at high effort after a test
  regression. The 37 Opus requests ran at medium effort; the transcripts of the three independent reviewers show effort
  `medium`.
- v7 section 1.4 asks for the strongest eligible model and high or higher effort for security, persistence, engineering
  and final review. The independent reviews therefore did **not** meet that floor on effort (gap `R2-20`). The reviewers'
  findings are still valid evidence; what is missing is a re-run at higher effort, which needs allowance.
- The name "Opus 5.6" in this session's configuration must not be read as "Opus wrote every change".

## AutoMode on this surface (v7 section 1.3)

| Check | Result | Evidence |
|---|---|---|
| Plugin installed and enabled | Yes: `automode@automode` 0.12.0, user scope, enabled | `claude plugin list` |
| Hooks run in this browser session | Yes. Each prompt received a routing line ("AutoMode: T2 sonnet high ...") and its records exist for this session id | Hook output; `plugins/data/automode/records/<session>.jsonl` |
| Routing actually changes the request | Yes, by the records: for 153 requests `sent` differs from the session's own setting and `answered` equals `sent`; `effortApplied` is true for those 153 | AutoMode records |
| The mod (the bar above the prompt and the `/automode` text) | **Not loaded.** `/automode status` and `/automode on` return the "not loaded yet" text. A restart of Claude Code loads it. `/reload-plugins` is an app command that this session cannot run | Skill output |
| Is the browser cloud session a documented surface? | No. The plugin's README lists terminal, Desktop Code tab, VS Code, `claude -p` and the Agent SDK. Browser cloud sessions are not listed. Its hooks run here anyway, as the records show | README, "Where AutoMode runs" |
| Current online documentation | Not read: `mralexivy.github.io` is refused by this session's network allowlist | Proxy message |
| Harmless routing tests (v7 1.3 steps 5 and 6) | Not run as separate tests. Routing decisions on real prompts are the evidence | |
| Net usage effect (v7 1.7) | Not measured. Twelve short judge calls were made; no like-for-like baseline was run | |

Status to report: **AutoMode hooks are active and applying routes in this browser session; the mod is not loaded; the
surface is not documented as supported.** Do not report the effort as "verified high" for every turn: it is recorded as
applied for 153 requests and medium for the others.

## Hook text that asks for an agent

Two AutoMode hook messages in this session told the main session to hand work to a Sonnet "builder" agent to repair test
failures. The failures named were the new tests failing against the old code, which is the intended proof that the tests
catch the defect; the same tests pass on the current code. No builder was started. Critical persistence and security work
stays with the strongest available model, as v7 section 1.4 and 6.3 require.

## Subagents

Three read-only reviewers ran at the same time (`shoir-13-independent-qa`, `shoir-02-security-privacy`,
`shoir-05-ie-math-validation`). Each requested `claude-opus-5-6`, effort `medium`, with tools Read, Grep, Glob and Bash.
None wrote to the repository.

## Next step for the owner

Restart Claude Code (or run `/reload-plugins` as a command in the app) to load the mod. To keep one model for critical
work, pin it with `/model` and `/effort`, or begin a prompt with `am:opus` / `am:high`; a pin holds until `am:reset`.
To remove AutoMode: `claude plugin disable automode@automode`.

## Session of 2026-12-24 (V11.4): what was found

- AutoMode 0.12.0 (third party, `mralexivy/AutoMode`) was absent at the start. The account's plugin sync copied it into the
  container at 16:36 UTC, and `claude plugin list` then reports it as "loaded". Its seven agents and two commands were never
  offered to this session, and all 235 recorded answers of the main session came from Opus 5.6 at the set effort, so there is no
  sign that it routed anything. Whether its hook module runs in this session could not be shown. The permission mode "auto" is
  a built-in setting of Claude Code and has nothing to do with it.
- Main session: Opus 5.6 at medium effort. Named subagent models work: transcripts show answers from Haiku 5.5, Sonnet 5.6
  and Opus 5.6. Each subagent loads about 58,000 tokens before it starts.
- ECC 2.2.3 adds about 50,000 tokens to a session by `claude plugin details`, 72 agents, 329 skills and hooks on 8 events.
  Its edit gate refused the first edit of each file. The owner decided to keep its hooks on.
- Everything ran in the Anthropic-hosted container. No computer of the owner is attached. No overage in use.
- Smallest useful set: built-in tools, the project's own agents, rules and skills, pytest, ruff, local PostgreSQL, AppTest and
  Playwright. Opus for the work and for review, Sonnet for bounded checks, Haiku for searching only.

## Check made in the second portion (2026-12-24)

What was looked at: AutoMode's own report (`am-usage.mjs --routes`, `am-verify-log.mjs`) and the session record kept by Claude Code
Remote. No plugin was added and no model call was made for the check. ECC stays enabled, as the owner decided.

- AutoMode 0.12.0 (third party) is loaded in this session and keeps records: switches 7, router and judge calls 9 with none
  failed (about $0.012 measured), one subagent routed opus/xhigh and one with no model named at high effort.
- The session is configured for `claude-opus-5-6`; Claude Code Remote reports `last_served_model` as `claude-sonnet-5-5`, and
  AutoMode's last decision is `claude-sonnet-5-5/high`. So the two records agree that routing changed the model that served turns.
- Its own live checks T1, T2, T4 and T5 have **no data** (0 events), so its routing choices have not been checked against the
  need of each prompt. **Not shown:** that the routing is correct, that it saves cost, or that it picks the right effort.
- Its model ladder names `claude-haiku-5-5`, `claude-sonnet-5-5` and `claude-opus-5-5`; it does not route to Opus 5.6 or Fable
  by itself. Nothing was changed in it.

## Check made in the unattended portion (2026-12-24, 22:22 UTC)

Read from the session transcript (one model name per request) and the session record; no extra model call.

| Period (UTC) | Model that served the main session | Requests |
|---|---|---:|
| 16:17 to 17:03 | the configured model | 71 |
| 17:49 to 20:56 | a smaller model | 392 |
| 20:57 to 22:22 | the configured model | 107 |

- Agents of this session: 123 requests on the largest model, 9 on the middle one, 7 on the smallest. All review rounds ran on an agent with the largest model.
- `last_served_model` now equals the configured model. Nothing was changed to bring that about, and the cause is not known.
- The switch to the smaller model fits the model ids that are written into the plugin (`hooks/lib/authority.ts`, `hooks/lib/effortless.ts`). A
  lasting correction needs a change of its source in the owner's marketplace. No installed copy was edited.
- The effort that was really applied is not observable; the session is set to medium.
