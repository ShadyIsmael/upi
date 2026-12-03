# UPI benchmark — neutral orders-demo fixture

This directory holds a **regression baseline** for the canonical UPI router. It
is deliberately small, offline and exposed. It is **not** a blinded acceptance
benchmark and its scores must never be quoted as generalization evidence.

## Why the fixture is exposed

- The fixture (`fixtures/orders-demo/`) is a synthetic orders/catalog/billing
  repository written only for this repository. It needs no build: C# and
  TypeScript sources are parsed as text.
- `scenarios.json` contains the expected file sets. They are visible on purpose
  so the baseline is reproducible and reviewable. They were checked against the
  fixture source by hand and are **not** acceptance answers.
- The fixture's own `tools/upi/upi_config.json` keeps `critical_flows: {}` and
  contains only neutral module aliases/path rules. The expected file sets must
  never be copied into a shipped `upi_config.json`, and no critical flow is
  derived from these tasks. A router that only passes by matching a configured
  flow would therefore fail here rather than look better.
- Because both fixture and expectations are visible, the fixture measures
  regression stability and budget discipline, not blind task generalization.
  The independent, blinded Phase 2 / Phase 3 evidence is summarised in
  `docs/UPI-BENCHMARK-BASELINE.md`.

## Layout

```
benchmarks/
  fixtures/orders-demo/        synthetic repo (C# controllers/services/repositories + TS UI/API client)
  scenarios.json               5 tasks with source-verified expected file sets
  run_benchmark.py            harness (subprocess route, scoring, JSON + Markdown)
  results/                    generated baseline (committed for review)
```

## Run

Use a working Python 3.10+ interpreter explicitly (on hosts where bare `python`
is a Microsoft Store stub, pass the real path or use `UPI_PYTHON`):

```bash
python benchmarks/run_benchmark.py --python <path-to-python-3.10+>
```

On Windows the packaged launcher can be used instead:

```bash
python benchmarks/run_benchmark.py --use-ps1
```

Options: `--budget` (default 16000 from `scenarios.json`), `--scenario <id>`
(repeatable), `--output-prefix <path>`.

The harness:

1. copies the fixture to a fresh temporary directory (never indexes this
   repository or writes `docs/architecture/` here);
2. runs `upi.py init` through a subprocess;
3. runs `upi.py route --task <task> --budget 16000 --no-write` per scenario;
4. records primary module, planning state, route confidence, selected
   files/ranges/tokens, and scores recall/precision against the expectations;
5. writes `results/upi-benchmark-orders-demo.json` and `.md`.

## Determinism

`retrieval` in the JSON result contains only retrieval data: engine SHA-256,
fixture-tree SHA-256, scenario ordering (sorted by id), selected files (sorted
by path) and aggregate metrics. Two consecutive runs produce a byte-identical
`retrieval` payload and the same `retrieval_sha256`; only the separate
`runtime` block (wall clock, per-route seconds, interpreter path) differs.

## Phase 3.3-A isolated comparison harness

`phase33a_harness.py` is the reproducible, resumable harness used for the
Phase 3.3-A infrastructure smoke test. It is separate from the exposed
orders-demo regression harness above and does **not** replace it.

It compares two frozen UPI engine revisions over identical application source
snapshots:

```bash
python benchmarks/phase33a_harness.py \
  --engine baseline=0704ab8cbe2140946742c25fc9f3966f4d8e5512 \
  --engine candidate=edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b \
  --repository pmo=C:\Projects\pmo \
  --repository strategic-game=C:\Projects\strategic-game \
  --scenarios benchmarks/phase33a_smoke_scenarios.json \
  --typescript-5-source C:\Projects\pmo\apps\web-react\node_modules\typescript \
  --cache-dir C:\p33a\cache
```

Rules the harness enforces:

- Engines are extracted from `git archive <revision>`; the working tree and its
  uncommitted files are never used as a benchmark engine.
- Each repository is staged once and both engines receive a byte-identical copy;
  the materialized tree hash must equal the staged hash. Source repositories are
  only read. Embedded `tools/upi/upi.py` files are excluded; the canonical
  extracted `upi.py` is invoked.
- One index is created per compatible engine/repository/configuration/provider
  condition and verified with `upi.py validate`. Reuse requires a matching
  cache key and structural integrity. After a verified reuse, isolated source
  mtimes are aligned to the index metadata so a warm route does not re-parse
  unchanged files merely because the snapshot was copied.
- Every route is a subprocess with an explicit timeout. Timeouts and failures
  are recorded separately from successful warm routes.
- Full raw route manifests, enriched scoring inputs, per-scenario result files,
  and stdout/stderr logs are persisted immediately. `state.json` makes the run
  resumable.
- Cold index initialization is timed separately from warm routing. Median, P95
  and maximum warm-route latency use a deterministic nearest-rank percentile.
- Hard-budget evidence is recorded for every successful route, including
  infrastructure-only routes that carry no retrieval labels. The check verifies
  that source reading does not exceed the available cap and that the available
  cap does not exceed 60% of the requested budget.
- `--no-resume` forces a fresh index; the default resumes only verified work.

`benchmark_scoring.py` performs only bounded, independently labeled scoring.
It never reads the routing engine and never influences a route. Labels must be
supplied by a separate scenario file; the smoke scenarios in
`phase33a_smoke_scenarios.json` are infrastructure-only and contain no answers.

The public regression tests for both modules are `tests/test_benchmark_scoring.py`
and `tests/test_phase33a_harness.py`. A deterministic, machine-readable scoring
check is available without any repository access:

```bash
python benchmarks/phase33a_scoring_verification.py --output scoring-verification.json
```

## Fixture design

- Modules: `orders` (backend `Orders.*` + `features/orders`), `catalog`
  (`Catalog.*` + `features/catalog`), `billing` (`Billing.*`),
  `shared-contracts` (`frontend/src/shared`).
- Dependency hops: frontend form → API client → controller → application
  service → repository, plus `OrderPlacementService → ProductPricingService`
  (orders → catalog) and `ProductPicker → products.ts → ProductPricingService`.
- Sensitive/build outputs are not present; the fixture is pure source.
