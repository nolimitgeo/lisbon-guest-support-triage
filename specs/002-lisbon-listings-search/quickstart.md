# Quickstart

Run from the repository root with the project's Python environment.

```sh
uv sync --locked
uv run --locked python -m airbnb_ai_agent_team.listings_server
uv run --locked pytest -q
```

Use the module command as a stdio MCP server in your client. The server loads both CSVs at startup. The optional positional argument selects another listings CSV, and `--tickets PATH` selects another ticket CSV. Both defaults are the Lisbon 16 Nov 2026 exports in the working directory.

Call `search_open_listings` with the arguments in the [contract](contracts/search-open-listings.md). For example, search from 2026-11-16 to 2026-11-21 with party size 2, minimum bedrooms 1, and a nightly cap of 87.05 EUR. The results include `LST-100004` with `instant_book: false`.

In that same server process, call `hold_booking` with `{"listing_id": "LST-100004"}` in a non-safety test scenario and repeat the search. The result no longer includes that listing. See the [hold contract](contracts/hold-booking.md) for error cases and hold lifetime.

Call `lookup_reservation` with `{"ticket_id": "LIS-TKT-0004"}` to see an example booking with a total paid of EUR 168.00. Call `issue_refund` with `{"ticket": "LIS-TKT-0004", "amount": 168.01}` to verify that an over-cap request fails. An amount of 168.00 can then succeed as a simulation. Any further request for that ticket fails until restart.

Call `message_host` with `{"host_id": "HOST-4001", "message": "Test of the local simulator."}`. Expect `status: "logged"` and a log entry on the server's stderr. See the [message contract](contracts/message-host.md) for validation and logging details.
