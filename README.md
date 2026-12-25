# Airbnb AI Agent Team

A portfolio project: an Airbnb scenario where a team of AI agents handles rebooking, refunds and safety escalations.

Status: workspace set up. The spec and the agents come next.

## Setup

Needs [uv](https://docs.astral.sh/uv/) and Git. uv installs the right Python version if it is missing.

```bash
uv sync
uv run pytest
```

## How it is built

The project uses [Spec Kit](https://github.com/github/spec-kit). Open Claude Code in this folder and work through `/speckit-constitution`, `/speckit-specify`, `/speckit-plan`, `/speckit-tasks` and `/speckit-implement`.
