![Lisbon guest support banner with terracotta rooftops, a tiled doorway, and a suitcase](docs/assets/readme-banner.png)

# Airbnb AI Agent Team

A portfolio project: an Airbnb scenario where a team of AI agents handles rebooking, refunds and safety escalations.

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

The reviewed corpus has 34 rebookings, 20 refunds and six safety cases.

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
