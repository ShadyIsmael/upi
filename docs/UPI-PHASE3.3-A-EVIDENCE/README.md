# Phase 3.3-A evidence

This directory contains machine-readable and raw evidence for the Phase 3.3-A
benchmark-infrastructure recovery. It is **not** acceptance evidence and the
40-scenario Phase 3.2 benchmark was not run.

| Path | Purpose |
|---|---|
| `canonical-run/phase33a-infrastructure-results.json` | Canonical baseline/candidate smoke results |
| `canonical-run/phase33a-infrastructure-results.cold-run.json` | Cold-index results captured before the warm resume pass |
| `canonical-run/state.json` | Resumable completion state, keyed by engine, repository, source snapshot hash and scenario |
| `canonical-run/indexes/` | Per-engine/per-repository index metadata, including cached index reuse |
| `canonical-run/providers/` | `upi.py status` provider reports |
| `canonical-run/raw/` | Full raw route manifests plus enriched manifests |
| `canonical-run/results/` | Per-scenario result records |
| `canonical-run/logs/` | Complete subprocess stdout/stderr |
| `canonical-run/reuse-probes/` | Extra warm route and before/after `docs/architecture` hashes |
| `canonical-run/scoring-verification.json` | 11 deterministic scoring cases |
| `reuse-demo/` | Separate deterministic resume run on a synthetic repository |
| `route/` | Task route manifest and rendered Markdown used before source inspection |
| `execution-attempts/attempt-01/` | Preserved earlier long-path failure |
| `execution-attempts/attempt-02-snapshot-drift/` | Preserved earlier non-identical PMO snapshots |

The canonical run is reproducible with the command in
`../../benchmarks/README.md`. `--no-resume` forces cold indexing; the default
resumes only work whose engine revision, repository, source snapshot hash and
scenario id all match a persisted `ok` record. The checked-in canonical
results are the output of a verified resume pass: the per-scenario route
records are from the cold run, while the index block and reuse probes show the
warm reuse. The pre-resume document is kept as
`canonical-run/phase33a-infrastructure-results.cold-run.json`.

All paths inside route manifests and scores are repository-relative and
case-normalized. Application repositories are copied read-only; their embedded
`tools/upi/upi.py` is never invoked.
