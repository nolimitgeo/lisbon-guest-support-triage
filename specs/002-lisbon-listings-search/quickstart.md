# Quickstart

Run from the repository root with the project's Python environment.

```sh
uv sync --locked
uv run --locked python -m airbnb_ai_agent_team.listings_server
uv run --locked pytest -q
```

Use the module command as a stdio MCP server in your client. The server loads both CSVs at startup. The optional positional argument selects another listings CSV, and `--tickets PATH` selects another ticket CSV. Both defaults are the Lisbon 16 Nov 2026 exports in the working directory.

Call `search_open_listings` with the arguments in the [contract](contracts/search-open-listings.md). Choose dates, party size, bedrooms, and a nightly price cap that match the inventory loaded in your simulator. The results include an `instant_book` field for each matching listing.

In a non-safety test scenario, choose a listing ID from the results and call `hold_booking` in the same server process. The next search excludes the held listing. See the [hold contract](contracts/hold-booking.md) for error cases and hold lifetime.

Use a non-safety fixture ticket ID from your loaded export for `lookup_reservation` and read its `total_paid`. Submit one cent above it to `issue_refund` to verify the cap. The exact amount can then succeed as a simulation. A repeat simulated refund for the ticket fails until the standalone server restarts.

Call `message_host` with a known host ID from your fixture and a synthetic message such as “Local simulator check.” Expect `status: "logged"` and a log entry on the server's stderr. See the [message contract](contracts/message-host.md) for validation and logging details.

The [local tests](../../tests/test_listings_server.py) exercise the same steps with generated data and without model inference.
