![Lisbon guest support banner with terracotta rooftops, a tiled doorway, and a suitcase](docs/assets/readme-banner.png)

# Airbnb AI Agent Team

A portfolio project: an Airbnb scenario where a team of AI agents handles rebooking, refunds and safety escalations.

[Stage 3 project report](docs/stage3-project-report.md) covers aggregate provider-backed results, local verification, and remaining limitations. See [technical debt](TECHNICAL_DEBT.md) for open decisions and [data and publication scope](docs/data-and-release.md) for fixture provenance.

## Triage workflow

1. **Read tickets.** The local CLI reads a CSV with a ticket ID, the guest’s message, and their stated request. An operator can set the optional `safety_uncertain` field to `true` when safety is unclear.
2. **Check safety first.** English text rules and the uncertainty flag can route a ticket to safety even if the guest asks for a refund or rebooking. For other tickets, the classifier uses the message and stated request to choose a remedy route.
3. **Write a decision.** The CLI prints one JSON line per ticket. Safety decisions include reason codes, a handoff instruction for a live safety agent, and a draft guest notice.

The current starter runs locally. Live queue delivery, guest messaging, booking actions, and refund execution still require integrations.

## Run local triage

From the repository root, with the existing Python environment:

```bash
.venv/bin/python -m airbnb_ai_agent_team 'Lisbon Stranded Guest Tickets (16 Nov 2026).csv'
.venv/bin/python -m pytest -q
```

The original evaluation labels contain 34 rebookings, 20 refunds, and six safety cases. The current local classifier deliberately sends one additional case to safety because of alarming ambiguity. The original labels are preserved for comparison.

See the [Spec Kit feature](specs/001-lisbon-ticket-triage/spec.md) and [case-by-case source review](specs/001-lisbon-ticket-triage/research.md).

## Search Lisbon listings

Run the local FastMCP server from the repository root with `uv run --locked python -m airbnb_ai_agent_team.listings_server`. The `search_open_listings` tool filters listings by dates, party size, bedrooms, availability, and the caller's nightly price cap. The `hold_booking` tool removes a listing from future searches in that server process. See the [search contract](specs/002-lisbon-listings-search/contracts/search-open-listings.md), [hold contract](specs/002-lisbon-listings-search/contracts/hold-booking.md), and [quickstart](specs/002-lisbon-listings-search/quickstart.md).

The server also reads the Lisbon ticket export. `lookup_reservation` retrieves original booking details, including the total paid. `issue_refund` uses that same cap to record a simulated refund in memory. See the [reservation lookup contract](specs/002-lisbon-listings-search/contracts/lookup-reservation.md) and [simulated refund contract](specs/002-lisbon-listings-search/contracts/issue-refund.md).

## Run the MCP server

From the repository root, use this command to start the local stdio server. It also works as the launch command in a stdio MCP client configuration.

```bash
uv run --locked python -m airbnb_ai_agent_team.listings_server
```

To register the server in Codex, run this from the repository root.

```bash
codex mcp add lisbon-guest-support -- uv --directory "$PWD" run --locked python -m airbnb_ai_agent_team.listings_server
```

The command saves the current repository path so Codex can launch the server and find both CSV exports from any working directory. If you move the checkout, update the registration from its new root. Run `codex mcp list` to check that `lisbon-guest-support` is enabled.

To register the server in Claude Code, run this from the repository root.

```bash
claude mcp add --transport stdio --scope local lisbon-guest-support -- uv --directory "$PWD" run --locked python -m airbnb_ai_agent_team.listings_server
```

This registration is private to your Claude Code configuration for this checkout. Open Claude Code in this project to use the tools. The command saves the current repository path so the server can find both CSV exports. If you move the checkout, register it again from its new root. Run `claude mcp list` from the project to check the connection.

### MCP tool descriptions

These are the descriptions exposed by the server’s MCP `list_tools` response.

#### `handoff_to_safety_agent`

```text
Call this tool first when any safety signal appears.

Returns a simulated with-human status only. No person is contacted,
no real ticket is routed, and no verified handoff is recorded.
```

#### `hold_booking`

```text
Place an available listing on hold in the local server inventory.

This tool must never be called on a safety ticket before handoff_to_safety_agent.
The live safety agent decides any booking action after handoff.
A simulated handoff does not authorize a hold.
```

#### `issue_refund`

```text
Record one simulated EUR refund for a local ticket ID.

This tool cannot run on a safety ticket before handoff_to_safety_agent.
The live safety agent decides any refund after handoff. This server
cannot verify handoff, so safety-routed tickets remain blocked even
after a simulated handoff.
```

#### `lookup_reservation`

```text
Look up original booking details and the EUR total paid by Lisbon ticket ID.
```

#### `message_host`

```text
Log a simulated message for a host from the local exports. No message is sent.
```

#### `search_open_listings`

```text
Search the local inventory for available listings within a nightly EUR cap.

Use YYYY-MM-DD dates with checkout after check-in. Party size must
be positive and bedrooms is a nonnegative minimum.
```

The handoff tool returns `simulated_with_human` without recording a verified handoff. The caller enforces the hold safety rule because `hold_booking` receives only a listing ID and cannot check ticket or handoff state. `issue_refund` blocks tickets classified as safety even after a simulated handoff.

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Git. uv installs the right Python version if it is missing.

```bash
uv sync
uv run pytest
```

## How it is built

The project uses [Spec Kit](https://github.com/github/spec-kit). Open Codex in this folder and work through `$speckit-constitution`, `$speckit-specify`, `$speckit-plan`, `$speckit-tasks` and `$speckit-implement`.

## Run the Stage 3 support team

The Stage 3 batch uses the existing repository-root Lisbon ticket export and passes that same file to the MCP simulator. A separate Stage 3 copy is unnecessary. Deterministic safety signals go straight to simulated handoff. Otherwise the runner validates the model's triage decision before checking the decline evidence and local inventory. Refunds require a decline of rebooking or no comparable home. When the guest's intent is unclear and a comparable home exists, rebooking is the outcome and a confirmed simulated hold gets an unsent draft asking the guest to choose between the replacement and a refund. Routine LangGraph specialists still use tools to review the case and propose remedies. A final safety review can suspend a routine proposal before the runner applies its local policy checks. All tool actions are simulations. The batch does not process later guest replies.

Safety decisions distinguish evidence of a hazard or credible uncertainty from routine facts such as a lockout, a callback request, or a need for lodging tonight. Ambiguous language suggesting immediate harm can trigger a safety handoff. An initial model-only safety decision is reviewed again, and an unresolved review preserves the handoff. A specialist whose proposed rationale cites only a recognized routine fact can correct the evidence or continue with the ordinary remedy. The latest safety refinement has passed local regressions. The recorded provider-backed batch used the prior safety rules.

Set `OPENROUTER_API_KEY` in the ignored root `.env`. Run the representative pilot first using the repository's Python environment.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m airbnb_ai_agent_team.guest_batch --pilot --output .lisbon-runs/stage3-pilot
.venv/bin/python -m airbnb_ai_agent_team.guest_batch --output .lisbon-runs/stage3
```

Tests generate synthetic CSVs in temporary directories and use mocked inference with local MCP sessions. The live pilot uses OpenRouter to check safety, rebooking, and refund cases. To select another catalog-listed tool-capable free model, pass `--model '<model-id>:free'` on the pilot and use a new output pair, such as `stage3-alt-pilot` and `stage3-alt`. The batch requires a passing sibling pilot named with the `-pilot` suffix and uses its model. A catalog-listed model can still be unavailable or rate-limited. [OpenRouter free request limits](https://openrouter.ai/docs/api-reference/limits)

Rerun the batch command with the same output directory and workflow to resume. The journal binds the inputs, runner source, dependency lock, and model. A changed workflow requires a fresh output pair and a passing sibling pilot for that revision. Keep older journals and reports as evaluation records.

The journal skips terminal tickets and restores confirmed simulator state before provider preflight. Pending tickets reuse a previously validated route within the same journal, with safety still taking precedence. If a confirmed routine remedy precedes a saved host-note intent that was never attempted, recovery completes that local note once. Ambiguous receipts stop recovery. Daily quota exhaustion or a persistent HTTP 429 leaves unfinished tickets pending. Results, journals, and unsent safety drafts stay local in `.lisbon-runs`.

The report counts terminal unrouted cases separately. In the journal, `model_diagnostics` records validated and resumed decisions, rejected responses, and redacted specialist calls. Empty decisions get one additional model request within existing limits. A second empty reply or an invalid decision blocks the case. Rejected specialist calls retain their existing bounded correction. The batch exit status reports unmet evaluation outcomes including route mismatches, while the report displays the actual simulated action receipts.

For an opt-in OpenAI BYOK run, configure the OpenAI provider key in OpenRouter for `openai/gpt-6-luna` and disable shared capacity for that model. The runner authenticates with `OPENROUTER_API_KEY`, restricts routing to OpenAI, and rejects any response that lacks `usage.is_byok: true`. Configure the provider-side restriction before sending requests. Response verification occurs after OpenRouter responds. Use the `--openai-byok` flag on both the matching pilot and batch, with journals separate from free runs.

```sh
.venv/bin/python -m airbnb_ai_agent_team.guest_batch --pilot --openai-byok --output .lisbon-runs/stage3-luna-byok-pilot
.venv/bin/python -m airbnb_ai_agent_team.guest_batch --openai-byok --output .lisbon-runs/stage3-luna-byok
```

BYOK inference can incur OpenAI usage charges. The pilot is capped at 20 requests per invocation. The batch retains the ten-request limit per ticket.
