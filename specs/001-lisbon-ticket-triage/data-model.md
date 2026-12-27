# Data model

- `Ticket.ticket_id` is a nonblank reporting reference.
- `Ticket.guest_requested` is free text and may be empty.
- `Ticket.guest_message` is free text. Missing or blank evidence triggers safety review.
- `Ticket.safety_uncertain` is an optional boolean input, default false. True forces a safety route.
- `Decision.outcome` is rebooking, refund or safety.
- `Decision.safety_reasons` contains the applicable evidence categories, with an empty list for routine results.
- `Decision.action` and `Decision.guest_notice` are present on safety results and null for routine results. The action is a local handoff instruction.
