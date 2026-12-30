# Data and public submission

The project owner confirmed that the guest records are fictional and may be submitted. That confirmation covers the guest records. The origin and redistribution rights of the listings export, scenario policy text, and banner artwork haven’t been verified.

| Material | Public submission scope |
|---|---|
| Code, manifests, and tests | Include runner and simulator code, dependency files, ignore rules, and synthetic tests. See [test fixtures](../tests/conftest.py). |
| Documentation and results | Include the [aggregate project report](stage3-project-report.md), documentation, and technical debt. Use counts and aggregate cost instead of per-ticket transcripts, drafts, or run artifacts. |
| Original ticket export | Already tracked. Its 60 guest records are the owner-confirmed fictional data. The local Stage 3 copy is byte-for-byte identical. The runner uses the tracked default, and the duplicate remains local. |
| Listings export, scenario policy, and banner | Already tracked. The listings export has 450 rows and includes listing and host identifiers and accommodation descriptions. Confirm source and publication rights before redistributing any of these materials separately or including them in a new public release bundle. |
| Credentials and run artifacts | Keep `.env` files, provider keys, and `.lisbon-runs/` local. The latter can contain per-ticket outcomes, evidence excerpts, unsent drafts, diagnostics, and SQLite action receipts. Build environments and test caches also stay local. |

## Reproduce the local checks

Run `uv run --locked pytest -q`. The tests generate synthetic ticket and listing CSVs in temporary directories, use synthetic identifiers and messages, and mock provider inference. They exercise the local simulator without credentials or access to the original exports. These test fixtures verify behavior. They are a separate dataset from the recorded 60-ticket evaluation.

For a standalone release whose input provenance is fully controlled, package newly authored fixtures based on the same schema and document their authorship and license. The generated test cases provide a starting point. A separate demo runner could select those inputs and its own pilot cases. Excluding a tracked input from a new commit leaves it in existing repository history. No history rewrite or source-data removal is part of this submission.
