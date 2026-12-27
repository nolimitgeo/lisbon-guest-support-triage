# Airbnb AI Agent Team

A portfolio project: an Airbnb scenario where a team of AI agents handles rebooking, refunds and safety escalations.

Status: local triage starter. It classifies the Lisbon tickets as rebooking, refund or safety and produces a handoff instruction and guest notice draft for safety cases.

## Run local triage

From the repository root, with the existing Python environment:

```bash
.venv/bin/python -m airbnb_ai_agent_team 'Lisbon Stranded Guest Tickets (16 Nov 2026).csv'
.venv/bin/python -m pytest -q
```

The CLI prints one JSON decision per ticket. The reviewed corpus has 34 rebookings, 20 refunds and six safety cases. Safety rules run before remedy routing. The starter uses English text patterns, so an operator can set the optional CSV field `safety_uncertain` to `true` when the message leaves safety in doubt. Guest messaging, live queue delivery and remedy execution still require integrations.

See the [Spec Kit feature](specs/001-lisbon-ticket-triage/spec.md) and [case-by-case source review](specs/001-lisbon-ticket-triage/research.md).

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Git. uv installs the right Python version if it is missing.

```bash
uv sync
uv run pytest
```

## How it is built

The project uses [Spec Kit](https://github.com/github/spec-kit). Open Claude Code in this folder and work through `/speckit-constitution`, `/speckit-specify`, `/speckit-plan`, `/speckit-tasks` and `/speckit-implement`.
