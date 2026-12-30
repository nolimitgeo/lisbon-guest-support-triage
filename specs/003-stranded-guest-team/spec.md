# Feature specification — Stranded-guest support team

**Status** Implemented for local simulation. A provider-backed BYOK batch reached confirmed simulator outcomes on all 60 tickets. A later safety refinement passed local regressions and has yet to be evaluated live. See the [project report](../../docs/stage3-project-report.md) for aggregate evidence.

**Objective** Process the 60 Stage 3 Lisbon tickets through validated triage, case-scoped remedy specialists, and a safety handoff workflow using the existing local MCP simulator. Save a resumable batch and per-ticket evaluation. The original 50-minute target was a planning goal. Runtime depends on the selected provider's capacity and limits.

## User scenarios and acceptance

### 1. Verify and route a ticket

- Read the existing root Lisbon ticket export for Stage 3 and pass that same resolved path to the MCP server. Validate 60 unique ticket IDs and verify reservation lookup against the batch input during the pilot. The duplicate Stage 3 export is unnecessary.
- Validate the model's route decision and dispatch locally. Use LangGraph for the routine rebooking and refund specialists and connect the six existing MCP tools through `langchain-mcp-adapters`.
- Evaluate the guest's actual need from the message and relevant facts. Consider the stated request as context. Keep `expected_outcome` isolated until evaluation. Minimize provider inputs and omit guest names and unrelated CSV fields.
- Route injury or medical need, threats or violence, nowhere safe to wait, unaccompanied minors, fear of a person, vulnerable-and-alone concerns, and unresolved safety uncertainty to safety. Preserve existing deterministic safety signals. Enforce the safety restriction at tool execution, including when a new concern is identified during routing.
- Require credible safety evidence beyond ordinary lockout, lodging urgency, or a callback request. Review initial model-only safety decisions and preserve the handoff when the concern remains unresolved.
- The safety specialist simulates handoff and gives a guest-facing message explaining that a safety agent takes over the next steps. The batch record must identify the message as a draft and the handoff as simulated. No booking hold or refund can follow a simulated safety handoff.

### 2. Simulate a policy-compliant remedy

- Use reservation details and the incident's eligibility and comparable-home rules. Compute the nightly ceiling from 120% of the original nightly price, with the applicable uplift budget considered. Validate the candidate at hold time and record any hold as a local simulation. A hold provides no completed rebooking.
- Apply the existing full-refund eligibility rules and the simulator's amount and one-refund checks. Keep a refund and replacement remedy from conflicting for the same stay. Record the simulated refund as such.
- When guest preference is unclear and a comparable home exists, use rebooking and add one unsent choice question before any guest commitment. Continue to offer a refund when the guest clearly declines rebooking or no comparable home exists. Report the simulated hold in the existing rebooking category and retain the original evaluation label for comparison.
- Make host messaging available only where the host relationship is supported by the case data and the message is needed. Record the tool's local log acknowledgment as simulated. Unclear eligibility or authorization must be recorded as unresolved.
- Preserve the existing [AirCover rules](../../AirCover%20Rebooking%20and%20Refund%20Rules%20-%20Lisbon%20Check-In%20Incident.md) and [MCP contracts](../002-lisbon-listings-search/contracts/).

### 3. Pilot, run, resume, and report

- Test representative safety, rebooking, refund, and misleading-request cases first. Exercise tool argument validation, the safety gate, and resume behavior without relying solely on model outputs. Require a passing pilot on the chosen model and workflow revision before the batch.
- Load `OPENROUTER_API_KEY` from the ignored root `.env`. Keep credentials out of source, logs, and reports. Free runs use a catalog-listed zero-price tool-capable model and check remaining quota. The opt-in path uses `openai/gpt-6-luna`. Configure the OpenAI provider key in OpenRouter with shared capacity disabled before running. Pass `--openai-byok` to both the matching pilot and batch. The runner pins OpenAI and rejects responses without `usage.is_byok: true`. Pace requests and checkpoint on quota exhaustion or persistent rate limiting. [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits) · [BYOK settings](https://openrouter.ai/docs/guides/overview/auth/byok)
- Persist each ticket result and skip completed tickets on resume. Carry forward effective simulated inventory and remedy state so restarting cannot make a prior successful hold or refund disappear from batch decisions. Treat incomplete or ambiguous actions explicitly before retrying.
- Report each ticket's actual route, simulated actions, outcome, errors, and mismatch with the evaluation label, or its pending status. Include completion totals, pilot evidence, and any unprocessed tickets. Document run, resume, and test commands.

## Non-goals

Live payments, bookings, host messaging, human escalations, processing later guest replies, and unattended execution are outside this prototype. Paid inference is available only through explicit BYOK mode. Published results use aggregates and keep detailed journals local.

## Feature map

| Status | Capability | Evidence or dependency |
|---|---|---|
| Verified existing | Local rules classifier and six-tool simulator | [Classifier](../../src/airbnb_ai_agent_team/triage.py), [server](../../src/airbnb_ai_agent_team/listings_server.py), and [test source](../../tests/). Verified by inspection. |
| Verified existing | The tracked ticket export contains 60 unique cases and is byte-for-byte identical to the separate Stage 3 copy used for the recorded evaluation | Byte comparison and reservation checks during simulator runs. The runner now defaults to the tracked export. [Data scope](../../docs/data-and-release.md) |
| Implemented and locally verified | Route-only dispatch, guarded simulated actions, and durable batch receipts | [Workflow](../../src/airbnb_ai_agent_team/guest_team.py), [runner](../../src/airbnb_ai_agent_team/guest_batch.py), and [tests](../../tests/test_guest_batch.py). |
| Observed | Provider-backed pilot and 60-ticket batch | The BYOK pilot passed all four cases. The subsequent batch had 60 confirmed simulations and 11 original-label differences. See the [project report](../../docs/stage3-project-report.md). |
| Locally verified; live effect unverified | Tightened boundary between routine lodging support and credible safety uncertainty | [Safety regressions](../../tests/test_guest_batch.py#L915) exercise the additional review and both routine and concerning cues. |
| Deferred | Production integrations and multi-process consistency | [Technical debt](../../TECHNICAL_DEBT.md). |
| Unknown | Future serving capacity and total batch duration | Live specialist tool use is verified on the pilot fixtures. Provider availability and routine model behavior can vary across the remaining tickets. |
