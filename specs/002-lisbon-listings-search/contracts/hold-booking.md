# MCP hold tool contract

`hold_booking` takes one required string, `listing_id`. Supply the exact ID from the local export. If the listing is available, the tool changes its status to `on_hold` and returns `{"listing_id": "<source ID>", "status": "on_hold"}`. Subsequent searches from any client connected to that server process exclude it.

A blank, missing, non-string, or unknown ID produces an MCP error. A listing already held or booked also produces an error. If two clients try to hold the same listing concurrently, only one succeeds. Failed requests leave inventory unchanged.

The tool must never be called on a safety ticket before `handoff_to_safety_agent`. The caller enforces that rule because the tool receives only a listing ID. A [simulated handoff](handoff-to-safety-agent.md) does not authorize a hold. The live safety agent decides any booking action after a genuine handoff.

The hold covers the whole listing and lasts until the server restarts. It stays in memory, leaves the export intact, and has no effect on live booking systems.
