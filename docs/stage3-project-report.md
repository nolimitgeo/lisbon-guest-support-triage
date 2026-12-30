# Lisbon guest support simulation

The project evaluates an agent workflow on a 60-ticket check-in scenario. The project owner confirmed that the guest records are fictional. The latest recorded provider-backed batch completed all 60 tickets with **32 simulated holds, 15 simulated refunds, and 13 simulated safety handoffs**. It had zero blocked, pending, or unrouted tickets and no ambiguous action receipts. The batch matched **49 of 60 original route labels**. These are simulator results. No guest, host, or safety queue was contacted. See [data and public submission scope](data-and-release.md).

## Implementation and design choices

- **Local policy gates.** The Python baseline and six-tool MCP simulator use local ticket and listing exports. The Stage 3 runner checks safety before routine work. Rebooking checks the full stay, capacity, bedrooms, the 120% nightly cap, incident uplift budget, and availability at hold time. Refunds require a decline of rebooking or no comparable home. The runner prevents conflicting remedies for the same stay. [Incident policy](../AirCover%20Rebooking%20and%20Refund%20Rules%20-%20Lisbon%20Check-In%20Incident.md) · [Policy execution](../src/airbnb_ai_agent_team/guest_team.py)
- **Validated routing.** Route decisions replace model-generated handoff tool calls that could fail while parsing empty arguments. Routine specialists still use case-scoped tools. The adapter rejects malformed calls, salvages valid duplicates of the same read-only request where safe, and uses bounded retries. When the guest's remedy preference is unclear and a comparable home exists, the runner records a simulated hold and drafts one question offering replacement or refund. [Model adapter](../src/airbnb_ai_agent_team/openrouter.py) · [Workflow](../src/airbnb_ai_agent_team/guest_team.py)
- **Recoverable batches and explicit provider choice.** SQLite records action intents and receipts. Recovery restores confirmed simulator state and skips terminal cases. Ambiguous receipts stop recovery. Free-only OpenRouter inference remains available. The opt-in GPT-6 Luna path restricts routing to OpenAI and checks that OpenRouter confirms BYOK before using a reply. A matching pilot gates each new batch. [Batch runner](../src/airbnb_ai_agent_team/guest_batch.py) · [Journal](../src/airbnb_ai_agent_team/batch_journal.py)

## Recorded provider-backed evaluations

| Attempt | Confirmed simulations | Blocked | Pending | Observation |
|---|---:|---:|---:|---|
| Early Liquid free batch | 3 | 5 | 52 | Stopped on HTTP 429 after 33 requests |
| First full Liquid free retry | 22 | 38 | 0 | Processed all tickets. The refund gate accounted for 17 blocks. Routing, tool calls, or workflow failures accounted for 21. |
| Second Liquid free retry | 24 | 18 | 18 | Stopped on HTTP 429 after 179 requests. Nine terminal cases never reached a specialist. |
| GPT-6 Luna via OpenRouter BYOK | 60 | 0 | 0 | All 211 responses verified as BYOK. Two rejected tool responses recovered within the run. |

The BYOK batch followed a passing four-ticket pilot. Provider-reported batch usage was approximately **$0.0134 in OpenAI inference cost and $0 in OpenRouter fees**. Four evaluation differences came from the rebooking-first policy for unclear guest intent. Seven came from additional safety handoffs. The original labels were retained. The totals reconcile saved ticket outcomes with simulator receipts and BYOK usage metadata. Per-ticket journals and drafts are excluded from the public report.

## Local verification of the current revision

- **162 tests passed** with synthetic exports, mocked inference, and local simulator sessions. Coverage includes safety precedence, tool validation, refund and hold safeguards, BYOK verification, pilot gating, and recovery after interruption. The suite emits a LangGraph agent factory deprecation warning. [Batch regressions](../tests/test_guest_batch.py) · [Simulator tests](../tests/test_listings_server.py)
- A separate **60-ticket mocked exercise**, before the latest safety refinement, produced 38 holds, 16 refunds, and six handoffs with zero blocked or unrouted cases. Four routes differed from the original labels under the rebooking-first policy.
- **The latest safety refinement has only local verification.** Mocked regressions keep a handoff for alarming ambiguity, resolve analogous routine cases through rebooking or refund, and still allow a concrete hazard to override the remedy. The recorded BYOK batch predates this refinement. [Safety regressions](../tests/test_guest_batch.py)

## Remaining limits

One incident fixture and one completed BYOK batch establish prototype behavior on that evaluation set. Safety accuracy on unseen or multilingual cases, provider reliability, and the live effect of the latest safety rules remain unverified. The runner can resume after throttling, while durable cooldown and account-wide pacing remain open. The simulator has no verified human handoff, live payments or bookings, guest reply workflow, or distributed idempotency. [Technical debt and design decisions](../TECHNICAL_DEBT.md)
