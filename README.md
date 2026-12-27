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

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Git. uv installs the right Python version if it is missing.

```bash
uv sync
uv run pytest
```

## How it is built

The project uses [Spec Kit](https://github.com/github/spec-kit). Open Codex in this folder and work through `$speckit-constitution`, `$speckit-specify`, `$speckit-plan`, `$speckit-tasks` and `$speckit-implement`.
