# Implementation Plan: Lisbon ticket triage

**Spec** [spec.md](spec.md)

## Technical Context

Use the existing Python 3.12 package and pytest environment. A standard-library classifier takes the message and stated request. The existing CLI reads CSV and prints a JSON decision per ticket. The classifier accepts an explicit unresolved-safety signal from an operator, supported in CSV via an optional field.

## Constitution Check

The repository contains the unratified constitution template. There are no project-specific gates to apply before or after design.

## Project Structure

- `src/airbnb_ai_agent_team/triage.py` holds the classifier and result type.
- `src/airbnb_ai_agent_team/__init__.py` retains the installed command and adds CSV mode.
- `tests/test_triage.py` checks the incident corpus and behavior with synthetic examples.

## Design

[Source verification](research.md), [data model](data-model.md), [CLI contract](contracts/cli.md), and [quickstart](quickstart.md).
