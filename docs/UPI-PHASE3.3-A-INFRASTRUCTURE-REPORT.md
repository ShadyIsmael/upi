# UPI Phase 3.3-A Benchmark Infrastructure Report

**Status: PARTIAL COMPLETION - benchmark infrastructure is technically verified; the required local commit is blocked by repository permissions.**

This report covers benchmark infrastructure recovery only. The 40-scenario
Phase 3.2 held-out benchmark was **not** run, no new acceptance answer set was
created, and no routing behavior was changed. Results here are infrastructure
and regression evidence, not Product Owner acceptance.

## Scope

The task was to restore a reproducible, resumable comparison harness that can
run the frozen baseline and candidate engines over identical real-repository
snapshots, with bounded scoring, provider isolation, raw evidence, timeouts,
cold/warm timing and resume support. The work deliberately excluded the
acceptance benchmark itself, application changes, database access, routing
optimization and deployment.

## UPI route evidence

The mandatory repository route for this task was executed before source
inspection:

| Field | Value |
|---|---|
| Task text | UPI Phase 3.3-A benchmark infrastructure recovery: implement a reproducible resumable generic harness comparing frozen baseline 0704ab8 and candidate edb2d62 engine revisions on identical real-repository snapshots; scoring for critical file recall, unique qualified symbol recall capped at 100 percent, labeled precision, directed execution-hop completeness, false confidence, false implementation-ready and readiness coverage with raw numerators and denominators; median p95 max latency, hard budget, cold index vs warm route, per-scenario persistence, resume, timeouts; isolated Python dotnet Roslyn TypeScript 5.x provider environment; real pmo and strategic-game smoke routes; scoring regression tests. |
| Budget | 24,000 |
| Manifest | `docs/architecture/task-scopes/20261203T122511-upi-phase-3-3-a-benchmark-infrastructure-recovery--036db.json` |
| `planning_state` | `focused` |
| `route_confidence` | `medium` |
| Selected files / symbols | 10 / 48 |
| Source reading tokens | 6,247 of a 14,400 source cap |
| Deferred critical files / symbols | none |
| `deferred_critical_files` | `[]` |
| `deferred_symbols` | `[]` |

The route selected the C# semantic analyzer, the exposed orders-demo regression
fixture, and `tests/test_regression.py`. It did not select the new harness
because the harness files did not exist when the route ran. The selected files
and the new harness files were inspected directly; the route is recorded as
retrieval evidence, not as proof that the new harness is discoverable.

The route manifest and its rendered Markdown are copied into
`docs/UPI-PHASE3.3-A-EVIDENCE/route/` for review.

After the harness, scoring module and tests existed, the same task was routed
again on snapshot `20261203T140024-a774ac5`:

| Field | Value |
|---|---|
| Manifest | `docs/architecture/task-scopes/20261203T140049-upi-phase-3-3-a-benchmark-infrastructure-recovery--c095f.json` |
| `planning_state` | `focused` |
| `route_confidence` | `medium` |
| Selected files / symbols | 8 / 29 |
| Source reading tokens | 2,774 of a 9,600 source cap |
| Deferred critical files / symbols | none |

The second route selected `benchmarks/benchmark_scoring.py` and seven existing
implementation files, but still did not select `benchmarks/phase33a_harness.py`
or the new tests. The harness is therefore verified by direct inspection and
its own tests, not by router discovery. Both manifests are preserved in the
evidence directory.

After the implementation and final index refresh, a verification route was
also run:

| Field | Value |
|---|---|
| Task text | Verify the Phase 3.3-A benchmark infrastructure: inspect the resumable frozen-revision harness, independent scoring module and regression tests; confirm source snapshots, provider results, raw real-repository smoke manifests, index reuse and report evidence. |
| Budget | 16,000 |
| Manifest | `docs/architecture/task-scopes/20261203T144133-verify-the-phase-3-3-a-benchmark-infrastructure-in-de96e.json` |
| `planning_state` / `route_confidence` | `focused` / `medium` |
| Selected files / source tokens | 11 / 1,660 of a 9,600-token cap |
| Deferred critical files / symbols | none / none |
| Unresolved relationships | 8 partial-compilation relationships, all from the exposed orders-demo fixture: no containing `.csproj` was found for its `InvoiceRepository.cs`, `OrderRepository.cs`, `OrderReportsController.cs`, `IOrderReportService.cs`, `OrderReportService.cs`, `ProductRepository.cs`, `ProductPricingService.cs` and `OrderPlacementService.cs`. |

This route selected `benchmarks/benchmark_scoring.py` but not
`benchmarks/phase33a_harness.py`. The harness remains an explicit user-required
scope expansion and is covered by its focused tests and the raw real-repository
run; router discovery of that harness is not claimed.

## Frozen revisions

| Item | Revision |
|---|---|
| Baseline engine | `0704ab8cbe2140946742c25fc9f3966f4d8e5512` |
| Candidate engine | `edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b` |
| Engine version | `1.3.1` |
| Current repository HEAD | exactly the candidate revision |
| Working-tree engine under test | never used; both engines came from `git archive` |

The candidate archive excludes the uncommitted `upi.py` change and all
uncommitted test changes. The two new, uncommitted tests are
`test_missing_execution_layer_blocks_readiness_even_when_status_says_verified`
and `test_readiness_coverage_is_zero_without_assessable_evidence` in
`tests/test_phase3_adaptive_routing.py`. The separate uncommitted path
case-normalization assertion change in `tests/test_phase2_providers.py` is also
excluded. All are preserved and none are part of the frozen candidate.

Engine provenance was rechecked independently against Git:

| Source | `upi.py` SHA-256 |
|---|---|
| `git show 0704ab8:upi.py` | `666f3c5fa43a3c8001be77115d35350efd87b6181fcd13cb01e52ff36422293f` |
| `git show edb2d62:upi.py` | `cb243fff329d5b97fae7303e65f0edad9d6aa60bd7372038311efad26c88170d` |
| dirty working tree `upi.py` (not used) | `63333f0a68fae39d9c130220da1af3607971aa2c6d03064aaee7de2f6a6f162b` |

The recorded engine `upi_py_sha256` values in the canonical results equal the
first two hashes, so neither engine was extracted from the dirty worktree. The
C# analyzer built successfully for both engines (baseline 7.0 s, candidate
12.7 s, exit code 0, no timeout).

## Application snapshots

Both application repositories were used read-only. Each engine received its own
copy of the same source snapshot.

| Repository | Git HEAD | Working tree | Isolation |
|---|---|---|---|
| `pmo` | `9db35b11463cbdfc7f623b1aa4e0eb8664df1bf9` | dirty | private copy per engine |
| `strategic-game` | `e500046805676a03108130ef8fb8199204aa9053` | dirty | private copy per engine |

The PMO checkout advanced to HEAD `04231dcd85684e5e70e7094e3335e8f5e9018c4f`
in its own working tree while this task was running. The later resume pass
restaged it and produced the same source snapshot hash
`4919745538b4dce7c709092ed2b89d1888f3a5684408806545e0af27c3fbd9fa`, so the
committed content is byte-identical to what the cold run measured. The cold-run
copy records the earlier HEAD; the final results file records the later HEAD.

Snapshot rules:

- Each repository is staged **once per run** into
  `<cache>/source-snapshots/<repository>/repo`. Both engines receive a verbatim
  copy of that staged snapshot, and the materialized tree hash is recomputed and
  must equal the staged hash or the run aborts. This keeps the two engine inputs
  byte-identical even when an application checkout is being edited while the
  benchmark runs.
- Generated directories configured by each application (`node_modules`, `bin`,
  `obj`, `dist`, `build`, `coverage`, `docs`, `artifacts`, project-specific
  build folders) are excluded identically for both engines.
- Embedded `tools/upi/upi.py` and provider files are excluded from the copies.
  Only `tools/upi/upi_config.json` is retained. The canonical engine extracted
  from the frozen revision is invoked in every command.
- A file named `nul` in the PMO tree is a reserved Windows device name and
  cannot be copied. It is recorded in the snapshot metadata as a skipped entry.
- `pmo` declares TypeScript 5.9.3 and supplies its own package.
  `strategic-game` declares TypeScript 7.0.2; the harness supplies the PMO
  5.9.3 package at the same app-relative location so the compiler-API provider
  is comparable. The supplied package, declared version, source and tree hash
  are recorded.
- Source and dependency hashes are content-normalized for CRLF/LF differences.

## Harness design

`benchmarks/phase33a_harness.py` is independent of the exposed orders-demo
regression harness. `benchmarks/benchmark_scoring.py` is pure scoring and never
imports the router.

### Isolation and engine provenance

1. Resolve each requested revision with `git rev-parse`.
2. Extract it with `git archive` into a private cache directory.
3. Verify the extracted `upi.py` against `git show <revision>:upi.py`.
4. Record the archive SHA-256, engine fingerprint, `upi.py` SHA-256 and engine
   version.
5. Record the real application HEAD, dirty status and source snapshot hash.
6. Never invoke the application's embedded engine.

### Index and route lifecycle

1. Copy the application snapshot once per repository per run.
2. Materialize a verbatim copy of the staged snapshot per engine and verify the
   tree hash matches the staged hash.
3. Build the C# analyzer in the extracted engine with an explicit timeout.
4. Compute an index cache key from engine fingerprint, source snapshot hash,
   configuration hash and provider conditions.
5. On a cache hit, copy the verified index back, align the isolated source
   mtimes to the index metadata, and re-run `upi.py validate`. Reuse requires
   structural integrity. The alignment is applied only after the snapshot hash
   matched the cache key; without it, a copied snapshot looks changed to the
   router even when every byte is identical.
6. On a miss, run `upi.py init`, validate it, and persist the index and metadata.
7. Run `upi.py status` and persist provider reports.
8. Run each scenario as `upi.py route --task ... --budget ... --no-write` with
   an explicit subprocess timeout.
9. Hash `docs/architecture` before and after each route to detect index writes.
10. Persist the full raw manifest, an enriched scoring manifest, the per-scenario
    result, and complete stdout/stderr logs.
11. Write `state.json` after every scenario. A resumed run only reuses a
    scenario when the engine revision, repository, source snapshot hash and
    scenario id all match a persisted `ok` status.
12. Run one additional warm probe and record whether the index changed.

Cold index initialization is measured by the `init` subprocess. Warm routing is
measured by successful `route` subprocesses. Timeouts and failures are never
included in warm latency percentiles.

### Raw route enrichment

The route manifest does not carry qualified symbol identities or index-backed
directed hops. The harness adds them without changing the route:

- `semantic_symbols.jsonl` supplies `fqname` for a selected symbol when the
  heuristic `symbols.jsonl` record matches the selected file, name and line.
- `dependencies.jsonl` and `semantic_graph.jsonl` supply directed
  `from`/`to`/`relation` hops, restricted to selected files.
- The enriched manifest is stored beside the raw manifest. Scoring consumes the
  enriched manifest; the raw manifest remains untouched.

This enrichment is evidence assembly, not routing. It cannot add a file to the
selection and it cannot change a route decision.

## Scoring definitions

All scores are computed from deduplicated sets and are bounded to `[0, 1]`.
Numerators and denominators are retained. Ratios are never averaged after
rounding.

| Metric | Numerator | Denominator |
|---|---|---|
| Critical-file recall | unique critical reference paths selected | unique critical reference paths |
| Critical-symbol recall | unique critical reference symbols matched | unique critical reference symbols |
| Labeled precision | selected files judged `critical`, `relevant` or `supporting` | selected files that carry any relevance label |
| Applicable directed execution-hop completeness | required hops observed with the same `from`, `to` and `relation` | required hops with `applicable` not `false` |
| False-confidence cases | routes whose confidence exceeds the label ceiling | scenarios with an assessable ceiling |
| False implementation-ready cases | routes claiming ready when the label says not ready | scenarios with a boolean ready label |
| Readiness coverage | assessed readiness dimensions that are true | assessed readiness dimensions |
| Hard-budget violation | route where source tokens exceed the available cap, or the cap exceeds 60% of the requested budget | every route with a verified token plan |

Additional invariants:

- Windows paths are normalized to case-folded repository-relative POSIX paths.
- Absolute paths and paths escaping the repository are rejected.
- Duplicate file entries, duplicate symbols and duplicate hop evidence cannot
  increase a numerator.
- Overlapping or adjacent line ranges are merged; their lengths are never
  summed.
- A symbol outside every selected range is not counted as retrieved evidence.
- Hops require selected endpoints and, for symbol endpoints, symbol evidence.
- Non-applicable hops are counted separately and excluded from the denominator.
- A readiness field that is absent is reported as unassessable, never as a pass.
- Recall cannot exceed 100% even when the reference set repeats an identity.

## Regression tests

Focused tests were added and run with the repository's real Python interpreter:

```text
python -m unittest tests.test_benchmark_scoring tests.test_phase33a_harness -v
```

Result: **38 tests, OK** (`Ran 38 tests`, exit code 0).

A deterministic, machine-readable verification is also produced without any
repository access:

```text
python benchmarks/phase33a_scoring_verification.py \
  --output docs/UPI-PHASE3.3-A-EVIDENCE/canonical-run/scoring-verification.json
```

It executes 11 named cases and writes pass/fail plus observed values. Result:
`all_passed: true`, `passed_count: 11`, `case_count: 11`, exit code 0. The
canonical run document embeds that file under `scoring_verification`.

The suite covers complete, partial and zero retrieval; duplicate files and
symbols; overlapping ranges; irrelevant and unjudged selections; missing,
wrong-direction and non-applicable hops; false confidence; all-routes-
incomplete confidence; false and missed implementation-ready; readiness
coverage; hard-budget violations; nearest-rank latency; path rejection; raw
enrichment; and aggregate raw-count arithmetic.

The existing 101/119 full suites were **not** rerun because no engine source
changed in this task and the instruction was not to repeat them without cause.

## Canonical smoke run

### Verified prerequisites

- Python `3.12.14` was used through its explicit interpreter path because the
  `python` and `python3` PATH entries are Microsoft Store stubs.
- Node.js `v24.18.0` was available. TypeScript `5.9.3` was supplied to both
  isolated repository snapshots for the provider run.
- The host has .NET SDKs `10.0.302`, `10.0.404` and `11.0.100`; `dotnet
  --version` in the UPI checkout resolves to `11.0.100`. The exact SDK selected
  by the archived analyzer builds was not recorded. Both frozen revisions built
  their `net10.0` Roslyn analyzer successfully with exit code 0 and no timeout.

The canonical run used:

```text
python benchmarks/phase33a_harness.py \
  --engine baseline=0704ab8cbe2140946742c25fc9f3966f4d8e5512 \
  --engine candidate=edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b \
  --repository pmo=C:\Projects\pmo \
  --repository strategic-game=C:\Projects\strategic-game \
  --scenarios benchmarks\phase33a_smoke_scenarios.json \
  --output-dir docs\UPI-PHASE3.3-A-EVIDENCE\canonical-run \
  --cache-dir C:\p33a\cache \
  --typescript-5-source C:\Projects\pmo\apps\web-react\node_modules\typescript \
  --index-timeout 2400 --validate-timeout 900 \
  --route-timeout 300 --build-timeout 900
```

The short `C:\p33a\cache` root is intentional: Windows long-path failures were
observed in an earlier attempt that used a sandbox temp prefix. The earlier
failed attempt is preserved under
`docs/UPI-PHASE3.3-A-EVIDENCE/execution-attempts/attempt-01/`.

On this host `python` and `python3` are Microsoft Store stubs, so the run was
invoked with an explicit `--python <real interpreter>` argument
(Python 3.12.14). The PowerShell block under *Reproducing the smoke run* shows
the working form.

A second earlier invocation was rejected because PMO changed between the two
per-engine copies; its record is preserved under
`docs/UPI-PHASE3.3-A-EVIDENCE/execution-attempts/attempt-02-snapshot-drift/`.
The canonical harness now stages each repository once and aborts if a
materialized copy does not match the staged hash.

### Results

#### Cold index and warm route

Canonical run `20261203T130253Z` completed at `2026-12-03T13:35:45Z` with
exit code 0. The run document is
`docs/UPI-PHASE3.3-A-EVIDENCE/canonical-run/phase33a-infrastructure-results.json`;
the cold-state copy made before the resume pass is
`phase33a-infrastructure-results.cold-run.json`.

| Engine | Repository | Indexed files | Symbols | Edges | Cold index (s) | Warm route (s) | Selected files | Source tokens / cap | Planning state | Confidence |
|---|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `0704ab8` baseline | `pmo` | 1,938 | 15,396 | 78,350 | 788.3964 | 19.3394 | 17 | 9,593 / 9,600 | `needs-targeted-discovery` | `low` |
| `0704ab8` baseline | `strategic-game` | 178 | 1,875 | 2,454 | 50.3744 | 3.1011 | 16 | 9,584 / 9,600 | `needs-targeted-discovery` | `low` |
| `edb2d62` candidate | `pmo` | 1,938 | 15,396 | 78,350 | 577.8672 | 31.0077 | 15 | 9,572 / 9,600 | `focused` | `medium` |
| `edb2d62` candidate | `strategic-game` | 178 | 1,875 | 2,454 | 47.2481 | 4.4370 | 10 | 9,558 / 9,600 | `needs-targeted-discovery` | `low` |

All four routes returned `status: ok`, exit code 0, `timed_out: false`, and
`route` timeouts were not observed. Both engines produced identical structural
counts on each repository: the engine change did not alter index size.

Warm latency has one sample per engine/repository, so the harness reports
median = P95 = max for each row; the table shows that single measurement and no
distribution claim is made.

Hard-budget evidence: every route reports `available_source_budget: 9,600`,
which is exactly 60% of the requested 16,000, and measured source reading is
9,558–9,593 tokens. The harness records `budget.violation: false` for each row
and `budget_checks: 4`; no route exceeded its cap. This check is label
independent, so it applies to these infrastructure-only scenarios.

Providers were operational for all four engine/repository pairs:

| Engine | Repository | C# coverage | TypeScript coverage | Overall | Execution path complete |
|---|---|---|---|---:|---|
| baseline | `pmo` | 1,235 / 1,235 (100.0%) | 502 / 562 (89.3%) | 96.7% | `false` |
| baseline | `strategic-game` | 112 / 112 (100.0%) | 50 / 54 (92.6%) | 97.6% | `false` |
| candidate | `pmo` | 1,235 / 1,235 (100.0%) | 502 / 562 (89.3%) | 96.7% | `false` |
| candidate | `strategic-game` | 112 / 112 (100.0%) | 50 / 54 (92.6%) | 97.6% | `false` |

Both providers are reported `operational` and `semantic_complete: false`.
Execution-path completeness is not claimed; the provider reports do not
establish it.

The raw route manifests report 17,746 semantic graph edges used for each PMO
route and 845 for each Strategic Game route. Both providers contributed
nonzero records and edges to each index. The route reports combined semantic
edge consumption; it does not break consumed-edge counts down by provider.

The C# semantic analyzer built for both engines with exit code 0 and no
timeout: baseline `7.0012 s`, candidate `12.6656 s`.

#### Index reuse

Each cold run wrote its index snapshot:

| Engine | Repository | Index snapshot |
|---|---|---|
| baseline | `pmo` | `20261203T131800-6bacb5d` |
| baseline | `strategic-game` | `20261203T132049-c178cd7` |
| candidate | `pmo` | `20261203T133207-173ff4c` |
| candidate | `strategic-game` | `20261203T133524-482c935` |

During the cold run, an extra warm probe ran after each scenario. In all four
cases the route returned `status: ok`, `index_updated: false`, and identical
`docs/architecture` SHA-256 before and after; the probe route seconds were
19.4670 (baseline `pmo`), 2.5843 (baseline `strategic-game`), 30.2692
(candidate `pmo`) and 3.6230 (candidate `strategic-game`). The checked-in
`reuse-probes/` files reflect the later resume pass; the resume section below
reports those timings.

#### Resume verification

The checked-in canonical results file is the output of resume pass
`20261203T140013Z`, generated `2026-12-03T14:09:22Z`. All four indexes were
reused from the verified cache:

| Engine | Repository | `index.reused` | Reuse copy (s) | `validate` (s) | Mtime alignment | `validate` ok |
|---|---|---|---:|---:|---|---|
| baseline | `pmo` | `true` | 7.9373 | 4.4947 | 1,938 / 1,938 | `true` |
| baseline | `strategic-game` | `true` | 0.9064 | 1.2511 | 178 / 178 | `true` |
| candidate | `pmo` | `true` | 6.5054 | 4.7463 | 1,938 / 1,938 | `true` |
| candidate | `strategic-game` | `true` | 0.7546 | 1.2055 | 178 / 178 | `true` |

No route scenario was re-executed: each retained `index_updated: false` and
`index_reused_during_route: true`. The warm probes again left the
`docs/architecture` hash unchanged and took 20.9262 s (baseline `pmo`),
2.8860 s (baseline `strategic-game`), 28.6415 s (candidate `pmo`) and 4.2450 s
(candidate `strategic-game`). `budget_checks` is 4 with 0 violations.

The cold measurements in the table above come from the preserved cold-run copy,
because the resume document keeps the original per-scenario records while
replacing the index block with warm-reuse evidence.


## Reproducing the smoke run

```powershell
$py = "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
& $py benchmarks\phase33a_harness.py `
  --engine baseline=0704ab8cbe2140946742c25fc9f3966f4d8e5512 `
  --engine candidate=edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b `
  --repository pmo=C:\Projects\pmo `
  --repository strategic-game=C:\Projects\strategic-game `
  --scenarios benchmarks\phase33a_smoke_scenarios.json `
  --output-dir docs\UPI-PHASE3.3-A-EVIDENCE\canonical-run `
  --cache-dir C:\p33a\cache `
  --typescript-5-source C:\Projects\pmo\apps\web-react\node_modules\typescript
```

A second invocation with the same arguments resumes verified work and records
index reuse. `--no-resume` forces a fresh index and route.

## Known limitations

- The smoke scenarios are infrastructure-only and have no labels. Real-repo
  recall, precision, symbol, hop and readiness metrics are therefore **not
  measured** in this phase. The scoring tests use neutral synthetic labels and
  are the only correctness evidence for the scorer.
- The 40-scenario Phase 3.2 acceptance benchmark was not run. No acceptance
  target is claimed.
- A directed hop is credited only when it is present in the index evidence and
  both endpoints were selected. Static index edges are not runtime execution
  proof.
- `readiness_coverage` reports how much readiness was assessed, not whether the
  route passed. `implementation_ready` is scored separately.
- The C# analyzer and TypeScript compiler run under one host .NET/Node
  installation. Provider fingerprints and versions are recorded, but the
  harness does not sandbox the compilers themselves.
- The TypeScript 5.9.3 package supplied to Strategic Game is a deliberate
  comparability choice because that app declares 7.0.2 and the provider targets
  the 5.x compiler API.
- Files excluded by each application configuration and the PMO `nul` entry are
  not in the isolated snapshot. They are recorded in the snapshot metadata.
- No Product Owner manual UAT was performed.

## Product Owner UAT status

**PENDING.** Automated infrastructure verification is complete; acceptance and
manual UAT remain the Product Owner's decision.

## Workspace and local commit gate

The workspace write probe succeeded. The active filesystem permission profile
allows writes under `C:\Projects\upi` but exposes `C:\Projects\upi\.git` as
read-only. The sandbox approval category for expanding filesystem access is
configured to reject automatically, so there is no permitted route to enable
Git metadata writes in this run. No commit was created, and no commit ID is
available. The verified benchmark infrastructure remains in the working tree;
the mandatory local-commit gate therefore leaves the overall task at **PARTIAL
COMPLETION**.

The final UPI workspace refresh exited 0 and published snapshot
`20261203T144103-95faff3` (61 files, 771 symbols, 177 structural edges). Final
`validate` exited 0 with `ok: true`, zero structural errors and zero warnings.
That self-index reports C# operational and TypeScript installed but unavailable
in the UPI repository itself; the real-repository smoke indexes separately
verified both providers operational in all four engine/repository combinations.
