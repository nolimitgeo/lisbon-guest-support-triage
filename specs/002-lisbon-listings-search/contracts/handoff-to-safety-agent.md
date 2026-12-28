# MCP simulated safety handoff contract

Call `handoff_to_safety_agent` first when any safety signal appears. It requires an exact `ticket_id` from the local ticket export and a nonblank string `reason`. Callers may flag any known ticket, including one the classifier routed elsewhere.

The result is `{"ticket_id": "<source ticket ID>", "status": "simulated_with_human"}`. It represents the ticket as with a human for the simulation. The reason is validated and is omitted from the result. The tool does not save the reason, persist handoff state, contact a person, or route a ticket to a queue. Unknown, blank, missing, and wrong-type inputs produce an MCP error.

The response is not proof of a real handoff and cannot authorize a hold or refund. The existing refund block for tickets classified as safety continues after this call. Holds accept only a listing ID, so the caller remains responsible for withholding booking actions on safety tickets. The live safety agent decides any remedy after a genuine handoff.
