# MCP refund simulation contract

`issue_refund` takes `ticket`, the exact string ID from the local ticket export, and a numeric EUR `amount`. The server reads `total_paid` from the same reservation lookup used by `lookup_reservation`. An amount must be finite, at least EUR 0.01, and in whole cents. Success returns `ticket_id`, the simulated `amount` as a two-decimal EUR string, and `status: "simulated"`.

An amount above `total_paid` produces an MCP error and records nothing. The caller can retry with a valid amount. The first successful refund closes the ticket for refund purposes, including partial refunds. Later refund requests for the same ticket fail. A process-local lock ensures concurrent requests cannot both record a refund.

The tool cannot run on a safety ticket before `handoff_to_safety_agent`. The existing classifier identifies safety-routed tickets from the stored message. They remain blocked after a [simulated handoff](handoff-to-safety-agent.md) because this server cannot verify real handoff completion. The caller remains responsible for safety and remedy eligibility, including uncertainty from outside the export. The tool does not link listing holds to reservations or verify whether a stay was rebooked.

Refund records are in memory, shared by clients of the same process, and cleared on restart. The cap and duplicate protection do not extend across processes or restarts. No payment system is connected.
