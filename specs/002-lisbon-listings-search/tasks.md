# Tasks: Lisbon listings search

## Setup

- [X] T001 Inspect the export and record assumptions in `specs/002-lisbon-listings-search/research.md`.

## User Story 1 - Find eligible listings

- [X] T002 [US1] Test real-export matching, boundaries, and validation in `tests/test_listings_server.py`.
- [X] T003 [US1] Implement the listing snapshot and MCP search in `src/airbnb_ai_agent_team/listings_server.py` using the contract in `specs/002-lisbon-listings-search/contracts/search-open-listings.md`.

## Validation

- [X] T004 Verify startup, the MCP interface, and the test suite using `specs/002-lisbon-listings-search/quickstart.md`.

## User Story 2 - Hold an available listing

- [X] T005 [US2] Verify FR-005 for [hold_booking](contracts/hold-booking.md). [test_hold_hides_only_matching_listing_for_other_sessions_and_keeps_csv](../../tests/test_listings_server.py#L124) checks the `on_hold` response, visibility across clients, CSV preservation, and reset on restart.
- [X] T006 [US2] Verify FR-006 in [tests/test_listings_server.py](../../tests/test_listings_server.py): [test_failed_hold_leaves_search_unchanged](../../tests/test_listings_server.py#L163) checks invalid and unavailable IDs, [test_hold_hides_only_matching_listing_for_other_sessions_and_keeps_csv](../../tests/test_listings_server.py#L124) checks the published safety restriction, and [test_concurrent_holds_have_one_winner](../../tests/test_listings_server.py#L175) checks competing requests.

## User Story 3 - Look up the original reservation

- [X] T007 [US3] Verify FR-007 for [lookup_reservation](contracts/lookup-reservation.md): [test_lookup_reservation_uses_export_and_matches_refund_cap](../../tests/test_listings_server.py#L291) verifies the actual export fields and shared total paid, [test_lookup_rejects_unknown_or_blank_ids](../../tests/test_listings_server.py#L321) verifies input errors, and [test_missing_and_malformed_ticket_export_fail_at_startup](../../tests/test_listings_server.py#L330) checks invalid sources.

## User Story 4 - Simulate a capped refund

- [X] T008 [US4] Verify the cap and safety conditions of FR-008 for [issue_refund](contracts/issue-refund.md): [test_refund_over_cap_is_rejected_and_exact_cap_succeeds](../../tests/test_listings_server.py#L192) verifies the safety description and that an over-cap failure leaves the ticket eligible for a valid retry. [test_refund_blocks_all_safety_tickets_in_export](../../tests/test_listings_server.py#L233) verifies rejection for all six safety cases, and [test_invalid_refund](../../tests/test_listings_server.py#L224) verifies input errors.
- [X] T009 [US4] Verify the one-refund-per-ticket rule in FR-008: [test_partial_and_repeated_refunds_across_sessions](../../tests/test_listings_server.py#L251) verifies duplicate rejection and restart behavior, and [test_concurrent_refunds_cannot_exceed_ticket_cap](../../tests/test_listings_server.py#L269) verifies that only one concurrent request succeeds and the recorded amount stays within the cap.

## User Story 5 - Log a simulated host message

- [X] T010 [US5] Verify the FR-009 success path for [message_host](contracts/message-host.md). [test_message_host_logs_known_host_without_echoing_body](../../tests/test_listings_server.py#L340) verifies IDs from both exports, one local log entry, and a confirmation without the message body.
- [X] T011 [US5] Verify FR-009 input handling. [test_message_host_rejects_invalid_input_without_logging](../../tests/test_listings_server.py#L379) checks blank, unknown, missing, and wrong-type inputs and confirms no host message is logged.

## User Story 6 - Simulate a safety handoff

- [X] T012 [US6] Verify FR-010 for [handoff_to_safety_agent](contracts/handoff-to-safety-agent.md). [test_safety_handoff_returns_only_simulated_status](../../tests/test_listings_server.py#L391) checks tool priority, the simulated response, and caller escalation of a routine-classified ticket. [test_safety_handoff_rejects_invalid_input](../../tests/test_listings_server.py#L422) checks input validation.
- [X] T013 [US6] Verify the remedy restrictions in FR-010. [test_simulated_handoff_leaves_inventory_unchanged_and_refund_blocked](../../tests/test_listings_server.py#L431) checks that inventory remains unchanged, the hold description gives no authorization from this response, and the safety-ticket refund is still blocked.

## Out of scope

The completed tasks cover the local simulation. They do not claim runtime safety enforcement for hold calls, verified handoffs, persistent or shared refund and hold state across server processes, live booking or payment operations, or host delivery.
