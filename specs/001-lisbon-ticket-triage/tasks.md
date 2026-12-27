# Tasks: Lisbon ticket triage

## Setup

- [X] T001 Verify the existing Python entry point, smoke test and ignore rules in `pyproject.toml`, `tests/test_smoke.py` and `.gitignore`.

## Foundational

- [X] T002 Verify case evidence and CSV expectations in `specs/001-lisbon-ticket-triage/research.md`.

## User Story 1 - Prioritize guest safety

- [X] T003 [US1] Test policy conditions, escalation instructions and uncertain cases in `tests/test_triage.py`.
- [X] T004 [US1] Implement safety-first routing and model fields `Ticket.guest_message`, `Ticket.safety_uncertain`, `Decision.outcome`, `Decision.safety_reasons`, `Decision.action` and `Decision.guest_notice` from `data-model.md` in `src/airbnb_ai_agent_team/triage.py`.

## User Story 2 - Route routine lockouts

- [X] T005 [US2] Test routine routing and all 60 expected outcomes in `tests/test_triage.py`.
- [X] T006 [US2] Implement remedy routing using `Ticket.guest_requested` from `data-model.md` in `src/airbnb_ai_agent_team/triage.py`.
- [X] T007 [US2] Implement CSV mode and `Ticket.ticket_id` from `data-model.md` in `src/airbnb_ai_agent_team/__init__.py`.

## Validation

- [X] T008 Verify the CLI and update progress and usage in `README.md`.
