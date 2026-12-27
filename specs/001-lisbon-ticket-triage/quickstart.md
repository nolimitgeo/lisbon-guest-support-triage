# Quickstart

From the repository root, use the existing environment.

```sh
.venv/bin/python -m airbnb_ai_agent_team 'Lisbon Stranded Guest Tickets (16 Nov 2026).csv'
.venv/bin/python -m pytest -q
```

Expect 60 JSON lines, including six with `handoff_to_safety_agent` and a guest notice draft. Tests compare each decision with the reviewed CSV and exercise safety precedence, uncertainty and routine routing.
