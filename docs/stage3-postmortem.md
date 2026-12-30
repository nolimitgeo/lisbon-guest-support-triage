# Stage 3 postmortem

The Lisbon support team became more reliable once the graph took responsibility for dispatch, policy, and action confirmation. Early versions asked the model to interpret the ticket, encode a handoff, choose tools, and supply executable arguments. A failure at any one of those steps could stop an otherwise routine case.

The final recorded provider-backed run completed all 60 simulations and matched 49 of 60 original route labels. Completion and routing agreement answer different questions. A case can reach a confirmed simulator outcome and still warrant review of the route.

## What happened

| Run | Confirmed simulations | Blocked | Pending | What it showed |
|---|---:|---:|---:|---|
| First two-ticket live pilot | 0 | 2 | 0 | The supervisor routed both cases correctly. Neither specialist proposed a remedy through a tool. |
| First full free-model run | 22 | 38 | 0 | The runner reached all 60 tickets. Refund eligibility accounted for 17 blocks, and routing, tool calls, or workflow failures accounted for 21. |
| Second free-model retry | 24 | 18 | 18 | More cases reached a remedy, but HTTP 429 stopped the run. Nine terminal cases never reached a specialist. |
| Recorded OpenAI BYOK run | 60 | 0 | 0 | The simulator confirmed 32 holds, 15 refunds, and 13 safety handoffs. Eleven routes differed from the original labels. |

The workflow and model both changed before the BYOK run, so this comparison cannot isolate either change's effect. The latest safety refinement passed local mocked regressions and postdates the recorded live run. All tool actions were simulated. See the [project report](stage3-project-report.md) for the evaluation scope and results.

## Where the workflow failed

### The handoff format could prevent a correct route from taking effect

Early diagnostic records show cases where the model named the intended specialist but the adapter could not parse the handoff arguments. Other responses contained no usable transfer. Both failures left tickets unrouted. The diagnostics identify the validation failure, but they omit raw model payloads, so they cannot establish whether the provider returned missing arguments, invalid JSON, or another unsupported representation.

The revised graph validates a route value and dispatches in code. An empty or invalid decision can still fail, but moving between agents no longer depends on a model-generated handoff tool call. [Model adapter](../src/airbnb_ai_agent_team/openrouter.py) · [Routing and dispatch](../src/airbnb_ai_agent_team/guest_team.py)

### Specialists could understand the case and still fail to propose a remedy

Specialists sometimes returned prose, supplied an empty listing ID, or repeated a read or host-note tool. One case found comparable listings before the specialist stopped producing a usable next call. Requiring a tool call helped in a later pilot, while validation still had to confirm that the proposed action and arguments made sense.

A next version can narrow the choices at each step. After search, the graph can rank eligible listings in code or let the model choose from the actual returned candidates. The runner can then fill in the listing ID and verify availability before attempting a hold. [Workflow and remedy validation](../src/airbnb_ai_agent_team/guest_team.py)

### Policy blocks needed an explicit next step

A refund request does not establish that the guest declined a replacement. When comparable listings remained, the refund check prevented unsupported refunds, but the early workflow often stopped there. The later workflow can record a simulated hold and draft a question asking the guest to choose when their preference is unclear.

That policy accounted for four of the 11 label differences in the recorded BYOK batch. The remaining seven were additional safety handoffs. Keep the original labels for comparison and review policy compliance separately. [AirCover refund rules](../AirCover%20Rebooking%20and%20Refund%20Rules%20-%20Lisbon%20Check-In%20Incident.md#refunds-when-and-how-much) · [Evaluation breakdown](stage3-project-report.md#recorded-provider-backed-evaluations)

### A safety override needed a reason reviewers could inspect

Some routine-looking cases were rerouted after a specialist raised a generic safety flag. The override suspended holds and refunds, but the saved reason did not explain what the specialist saw. A category plus a short excerpt or a concrete unresolved question makes that judgment reviewable. Evidence requirements must preserve the stop for credible or unresolved risk. Paired tests can check whether adding one safety cue changes the route and prevents routine actions. [Safety regressions](../tests/test_guest_batch.py)

### A passing pilot did not establish capacity for a full run

The live pilot proved tool use on a handful of cases. Two free-model invocations still stopped on HTTP 429. The journal preserved confirmed actions and pending cases, which made it possible to resume without starting the evaluation over. An ambiguous action receipt requires reconciliation before retry. [Batch and recovery logic](../src/airbnb_ai_agent_team/guest_batch.py) · [Action journal](../src/airbnb_ai_agent_team/batch_journal.py)

## How to build the next version

1. **Build one complete path before expanding the agent team.** Take one ticket from a validated route through policy and a confirmed simulator receipt. Add a safety override and a crash-recovery test. Use that path as the pattern for the other routes.
2. **Give the graph explicit states and responsibilities.** Distinguish a route decision, a request for clarification, a proposed action, and a confirmed outcome. Use the model for interpretation, bounded choices, and drafts. Use code for permissions, policy, required arguments, tool execution, and recording what happened.
3. **Replay failures before paying for another live run.** Add fixtures for malformed or absent decisions, invalid arguments, repeated calls, late safety flags, and interruption between action and receipt. Mocked tests establish the system's response to those failures. A live pilot measures whether the selected model can use the interface reliably.
4. **Measure decision quality and completion separately.** Track route agreement and adjudicated policy compliance alongside confirmed outcomes. Measure missed safety cases, unnecessary escalations, duplicate or unauthorized actions, and requests and time per completed case. A confirmed result for each ticket does not guarantee an appropriate result for each ticket.
5. **Change one variable at a time and scale in steps.** Record the model, workflow revision, policy, and inputs. Keep the model fixed when testing a graph change, and keep the graph and inputs fixed when comparing models. Run a capability check, a mixed pilot drawn from failure categories, and a limited batch before the full evaluation.

The first design review for the next project should walk through the boundary between a model suggestion and an authorized action. A malformed reply should leave a clear, recoverable case state. A confirmed outcome should be traceable to a valid decision and an actual receipt.
