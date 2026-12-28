# Feature Specification: Lisbon listings search

## User Scenarios & Testing

### User Story 1 - Find eligible listings

As a rebooking operator, I want to find listings from the Lisbon snapshot that cover the full stay, fit the party and bedroom needs, and stay within the price ceiling.

**Independent test**: Query the real export. Compare the returned IDs to the rows that satisfy all constraints and verify each result's instant-book flag.

### User Story 2 - Hold an available listing

As a rebooking operator, I want a local hold to remove the selected listing from future searches in the same server process.

**Acceptance evidence**: FR-005 and FR-006 map to [T005 and T006](tasks.md#user-story-2---hold-an-available-listing).

### User Story 3 - Look up the original reservation

As a support operator, I want to retrieve the original reservation details and amount paid from the ticket export.

**Acceptance evidence**: FR-007 maps to [T007](tasks.md#user-story-3---look-up-the-original-reservation).

### User Story 4 - Simulate a capped refund

As a support operator, I want each simulated refund to use the same total paid as reservation lookup, with one successful refund per ticket per server process.

**Acceptance evidence**: FR-008 maps to [T008 and T009](tasks.md#user-story-4---simulate-a-capped-refund).

### User Story 5 - Log a simulated host message

As a support operator, I want to record a message for a host in the local simulator so I can exercise the workflow without contacting the host.

**Acceptance evidence**: FR-009 maps to [T010 and T011](tasks.md#user-story-5---log-a-simulated-host-message).

### User Story 6 - Simulate a safety handoff

As a support operator, I want the first tool call on a safety signal to return a clearly simulated with-human status without authorizing a remedy.

**Acceptance evidence**: FR-010 maps to [T012 and T013](tasks.md#user-story-6---simulate-a-safety-handoff).

### Edge Cases

An exact date, capacity, bedroom, or price boundary qualifies. A held or booked listing fails even if instant booking is enabled. A valid search may return zero results. Invalid requests and bad source files produce errors.

## Requirements

- **FR-001**: Load and validate the local export before serving search requests.
- **FR-002**: Return source listings whose status is available, whose dates cover the full stay, and whose capacity, bedroom count, and nightly price satisfy the request.
- **FR-003**: Include the original listing ID and instant-book flag for each returned listing.
- **FR-004**: Validate the stay, party size, bedroom count, and price ceiling.
- **FR-005**: Initialize availability from the export. A local hold changes an available listing to `on_hold` and excludes it from subsequent searches in that server process.
- **FR-006**: Reject holds for unknown or unavailable listings. The hold tool description must prohibit calls on safety tickets before `handoff_to_safety_agent`.
- **FR-007**: Look up original reservation details and total paid by exact ticket ID in the supplied ticket export. Unknown IDs produce an error.
- **FR-008**: Record at most one simulated refund per ticket in a server process. Reject an amount above the looked-up total paid without recording a refund. The refund tool description must prohibit calls on safety tickets before `handoff_to_safety_agent`.
- **FR-009**: Log one local entry for a known host ID and nonblank message, and return a confirmation. Reject unknown IDs and invalid values without logging a host message. No host delivery occurs.
- **FR-010**: Describe safety handoff as the first tool to call when any safety signal appears. Validate a known ticket ID and nonblank reason, then return a simulated with-human status. The call must leave inventory and safety-ticket refund restrictions unchanged, and must never route a real ticket.

## Success Criteria

- Results match the real CSV predicates and exclude held and booked listings.
- Automated tests verify exact boundaries, unmatched requests, invalid input, and the MCP tool interface.
- A successful hold excludes only that listing from subsequent searches. Failed holds leave search results unchanged.
- Lookup and refund agree on the ticket's total paid. Over-cap refunds fail, and simultaneous or repeated requests cannot bypass the cap.
- A successful host-message call logs the ID and supplied body once and returns a confirmation without the body. Failed calls produce no host-message entry.

## Scope limits

Search, holds, lookup, and refunds run locally. The hold tool accepts only a listing ID, so its safety wording is a caller requirement. The refund tool rejects tickets classified as safety because the server cannot verify handoffs. Durable holds and refund records, cross-process coordination, verified handoff state, and live booking or payment integrations are outside this feature.
