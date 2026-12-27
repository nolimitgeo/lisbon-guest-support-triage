# CLI contract

Invoke `python -m airbnb_ai_agent_team CSV_PATH` or use `airbnb-ai-agent-team CSV_PATH` after the package entry point has been refreshed. Required CSV headers are `ticket_id`, `guest_message` and `guest_requested`. Optional `safety_uncertain` accepts true, false or blank, ignoring case and surrounding spaces. Extra columns are ignored. Each output line is a JSON object with the ticket ID and a [decision](../data-model.md). Invalid input produces an error on stderr and a nonzero exit. Invoking the installed command without arguments keeps the starter greeting.
