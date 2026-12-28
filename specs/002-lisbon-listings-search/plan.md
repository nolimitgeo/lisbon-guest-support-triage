# Implementation Plan: Lisbon listings search

Implement an independent FastMCP stdio module in `src/airbnb_ai_agent_team/listings_server.py`. Load the CSV during server construction, before accepting requests. Validate requests with the tool schema and cross-field date checks. Test the tool with an in-process FastMCP client using the actual export and small fixtures.

The constitution remains an unratified template. A process-local inventory holds listing status separately from the source CSV. A lock makes the availability check and hold atomic and gives each search a consistent view. See [research](research.md), [data model](data-model.md), the [search contract](contracts/search-open-listings.md), the [hold contract](contracts/hold-booking.md), and the [quickstart](quickstart.md).

Load the ticket export once and share its reservation lookup between the read-only lookup tool and the refund simulator. A separate lock makes duplicate-refund prevention atomic within a process. See the [lookup contract](contracts/lookup-reservation.md) and the [refund contract](contracts/issue-refund.md).

Build the host ID set from both exports during startup. The [message tool](contracts/message-host.md) logs validated messages using Python logging and returns a small confirmation.

The [safety handoff tool](contracts/handoff-to-safety-agent.md) uses the same ticket lookup as the reservation and refund tools. It returns a simulated status without recording a verified handoff or modifying remedy state.

The [feature specification](spec.md) defines FR-001 through FR-010. The [task list](tasks.md) preserves the search implementation tasks and links FR-005 through FR-010 to the individual MCP tests.
