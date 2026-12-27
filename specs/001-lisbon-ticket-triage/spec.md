# Feature Specification: Lisbon ticket triage

**Created**: 2026-12-27

**Status**: Local starter

## User Scenarios & Testing

### User Story 1 - Prioritize guest safety (P1)

As an incident operator, I need safety signals in guest messages to take precedence so a live Trust and Safety agent takes over.

**Independent test**: Submit a refund request that describes an injury. Expect safety, an immediate handoff instruction and guest notice, with no refund or booking hold. Repeat with unresolved safety and a rebooking request.

### User Story 2 - Route routine lockouts (P2)

As an incident operator, I need routine cases routed according to the guest's desired remedy, including requests mislabeled as callback or other.

**Independent test**: Classify a callback requesting a new room and an angry rebooking request as rebooking. Classify a message asking for money back as refund.

### Edge Cases

- Safety cues can appear alongside either remedy or a callback.
- A frustrated guest may use figurative language. A callback or anger alone does not establish a safety concern.
- If safety remains unclear, route to a live safety agent. Keep routine routing in the context of this stranded-guest incident.

## Requirements

- **FR-001**: Assess the guest message for safety before considering the requested remedy.
- **FR-002**: Escalate injury or medical need, threat or violence, nowhere safe to wait, an unaccompanied minor, or stated fear of a person. Record a vulnerable guest alone as a broader cue from Mark's discussion and unresolved safety as a separate reason for human review.
- **FR-003**: Route safety cases to a live Trust and Safety agent immediately and provide guest-facing takeover wording. Block refund and booking holds before handoff. The live agent decides the remedy after handoff.
- **FR-004**: For routine tickets, use the remedy in the message and the stated request. This incident's routine callback or other requests fall under rebooking when lodging is still needed or options are being explored.
- **FR-005**: The starter produces local routing decisions and a guest notice draft. It uses the supplied CSV as an evaluation set. Ticket IDs and expected labels must never determine classification.

### Key Entities

- **Ticket**: One stranded-guest message, its stated request, and a reference for reporting.
- **Decision**: A route, any safety reasons, and a handoff instruction and guest notice for safety.

## Success Criteria

- **SC-001**: Match all 60 independently reviewed CSV labels, with 34 rebooking, 20 refund and six safety decisions.
- **SC-002**: All six safety cases and any unresolved safety case produce a safety handoff instruction and guest notice.
- **SC-003**: Routine callback and angry examples go to the remedy indicated by their messages.

## Scope and Assumptions

This is a local incident triage starter. Live queue delivery, guest messaging, listings, eligibility and payments require separate integrations. Rule coverage is limited to the English incident messages and similar wording. The case review in research.md records the evidence and gaps.
