# UPI Source-to-Feature Traceability

**Date:** 2026-12-03 · **Baseline:** UPI 1.2.0 (`C:\Projects\pmo\tools\upi`, HEAD `29a795a7`) · **Current:** UPI 1.3.1 Phase 2.1
**Provenance labels:** `VERBATIM` — byte-identical to the baseline · `MODIFIED` — baseline code with neutralisation and/or Phase-2 changes · `NEW` — written for the consolidation or Phase 2 · `REWRITTEN` — new implementation of an existing artefact's intent · `EXCLUDED` — deliberately not carried.

Phase-2.1 hashes replace the Phase-2 values for the files touched by the closure; untouched files keep their earlier hash.

SHA-256 values are of the committed (LF-normalised) content; `.gitattributes` pins `eol=lf` so checkouts hash identically.


## Release candidate correctness closure

Baseline: `f18cb918b772eba3516f6e14b057550e29ae42d3`. The inventory and hashes below retain their original Phase 2.1 provenance; they are not current release-candidate hashes.

| Requirements | Implementation | Focused evidence |
|---|---|---|
| ARC-01/02, NAV-02/05/06: advisory discovery, including from any indexed element | Generator in `upi.py`; fallback in `workflow.py`; opt-in contract in `integrations/workflow-contract.json`; otherwise no changes to existing advisory skill/adapters | Generated `INDEX.md` names lookup and relations, allows independent searching in any permitted module, and labels audit opt-in. CLI test resolves ordinary query, asset and folder IDs and branches without writing state. |
| INT-01/02/03, PERF-04: preserve incremental publication | `knowledge.build` returns its existing publish plan to `navigation.refresh`; the writer reuses clean spans and supplies dirty records and edges when appropriate. Full/fallback plans still publish without reuse. | Non-code edit publishes updated fingerprint with previous indexed spans and only the changed record dirty. Existing rename/deletion and recovery scenarios run in the focused navigation suite, not the full regression suite. |
| MEM-03/05/07, INT-03: combine source and knowledge changes coherently | `navigation.refresh` unions source deltas with the updated outcome and its outgoing link keys before committing one publication. | Combined refresh test reads back updated report, new fingerprint, and refreshed evidence on the existing link key. Existing report-only tests cover no source parse and stable canonical ID. |
| PERF-01/02/04: recover saved baseline evidence | `perf-final-pmo.json` and `single-final-{neutral,sg,pmo}.json` (unchanged Windows evidence, measured on baseline) | PMO: 2,584 indexed + 889 excluded = 3,473 accounted; structural validation passed with 62 warnings; warm lookup P95 172.845 ms (20), above 100 ms. Isolated non-code refresh median, 3 samples each: neutral 0.269 s, game 4.297 s, PMO 59.562 s, above 5 s. These are baseline results, not a post-fix performance claim. |
| AB-01 through AB-04: independent GitHub-based acceptance | Local candidate only; no GitHub push or deployment. | Still open: pin candidate on authorization; run 24 sealed pairs and six fresh repeats with comparable actual token telemetry, time to verified evidence, total time and independent correctness scoring. |

## 1. Engine and helpers

| Feature | File | Provenance | SHA-256 | Notes |
|---|---|---|---|---|
| CLI, indexing lifecycle, manifest publish/validate, config hash, parsing, heuristic graph, ranking, budget, critical-flow gate; Phase 2: provider status/fingerprints, cache audit, unresolved classification, semantic coverage, reachability wiring; Phase 2.1: coverage capped to indexed sources, engine 1.3.1 | `upi.py` | MODIFIED | `666f3c5fa43a3c8001be77115d35350efd87b6181fcd13cb01e52ff36422293f` | Handoff rules de-projectised; ranking, budget and gate logic unchanged; engine 1.3.1 / graph 5 |
| Execution-flow discovery (relation weights, bounded BFS frontier, test exclusion); Phase 2: `production_reachability()` delegation | `execution_flow.py` | MODIFIED | `af066f77435947e09d23de0fb81c2f5c7aff8cd7312f3ed80c5fed39f37fc7e4` | Generic `/features/` frontend heuristic retained |
| Static production reachability (entry points, routes, active/lazy/test-only/retired/shared, deterministic, non-writing) | `reachability.py` | NEW | `d3250ac36299a1a2e332e2ea23e3f9ec24204b3716708148255e531afd5d25b8` | Generic import/JSX mechanisms only; no application names; `upi-reachability/1` |
| Windows launcher and interpreter discovery | `upi.ps1` | VERBATIM | `5cfe5d6e2b157f3f450982c3f7b80d5b9224273f63a12da1674f9390f033977d` | UPI_PYTHON → python/python3/py −3 → local runtime; skips `WindowsApps` |
| Semantic merge, confidence tiers, cross-layer synthesis, snapshot indexes; Phase 2: segment-aware endpoint matching, placeholder normalisation, method matching, endpoint provenance | `execution_graph.py` | MODIFIED | `8bbd1b0e11416f96781102af9d6e4c80847ecb0fec1a7b76a23678895a1d7c01` | Generic 30-rule layer table + `execution_graph.layer_rules`; extension-based language subset; project-path removal |
| C# provider driver; Phase 2: `provider_status`, version probe, fingerprint, record version stamp; Phase 2.1: dependency-closure invalidation, build-config signature, removed-seed reanalysis | `semantic_cs.py` | MODIFIED | `23294d741312065f6ca44a6f74e15d5f18b0ecdade1b2148466594d550f27eb7` | `project_namespaces → --namespace-prefixes`; project auto-discovery; `PROVIDER_VERSION 1.3.1` |
| TypeScript provider driver; Phase 2: `provider_status`, node probe, fingerprint, degradation kinds; Phase 2.1: whole-program key over tsconfig closure and referenced projects | `semantic_ts.py` | MODIFIED | `46c9b631e3ee814a07a5cc23c3a71e0da6d08fde930c943e8ae515f04fa32384` | `app_dir` default `.` + tsconfig discovery; no product app path; `PROVIDER_VERSION 1.3.1` |
| C# analyser — shared models | `semantic/csharp/Analyzer.cs` | VERBATIM | `2fccde65b8bcfc19f62a5ac22217d0bde9eb2c41e6fa7a33ce639fae5f6e7648` | — |
| C# analyser — CLI/orchestration | `semantic/csharp/Program.cs` | MODIFIED | `05783e1a70da1daea148523233aff262d40e593a2c4051f901a3dfd780121191` | `NEXUS.Api` +1000 preference removed; `--namespace-prefixes`; deterministic bin ranking; Phase-2 provider version/diagnostic output |
| C# analyser — Roslyn semantics | `semantic/csharp/SemanticAnalyzer.cs` | MODIFIED | `2461a46fbde9b7f2a174ad76265af104d81f15003a1a0cfc8bf2bded3f86ce0a` | Optional namespace prefixes; empty = no constraint |
| C# analyser project | `semantic/csharp/UpiSemantic.csproj` | VERBATIM | `e9a6be01efbf9336d956bd9b521e1ce4604c626785f763cbe7e8b7c56837971d` | net10.0, Microsoft.CodeAnalysis.CSharp 4.14.0 |
| TypeScript analyser | `semantic/typescript/analyze.mjs` | MODIFIED | `8fffb9cd565e2a42fa11f5e5df70e42c9f9be7452ac6783e0f9d16f310f2156c` | `appDir` default `.` + discovery; fetch records resolve the analysing/api-client file, not a fixed path; Phase-2 version/diagnostic output |
| Neutral default configuration | `upi_config.json` | NEW | `25d71b99861bcf4ee36fc92db281e11150997d787a847675e5d0ce06c1ca73c5` | 11 generic modules, `critical_flows {}`, no project paths/aliases; Phase 2 adds `.tmp` exclusion and semantic fingerprint documentation |
| Configuration JSON Schema | `config/upi_config.schema.json` | NEW | `ccca69482fd89b9ee2f55ac1290772999b6dd46a31bcd101ca36b82490fc50a9` | Draft-07, `x-upi.configHashKeys`, validation notes; Phase-2 semantic fingerprint description |

**Removed literals (upi.py):** `apps/web-react/`, `apps/api/`, `/nexus.persistence/`, React/EF-specific handoff rules, task term `ef` → generic stack/extension-derived ownership and checks (see `UPI-CANONICAL-BASELINE-REPORT.md` §7).

## 2. Skill, rules and adapters

| Artefact | File | Provenance | Notes |
|---|---|---|---|
| Canonical skill | `SKILL.md` | REWRITTEN | Reconciled v1.2 semantic/graph/config semantics + v1.1 budget/flow discipline; all project examples removed |
| Operating rules | `AGENTS.md` | REWRITTEN | Rules A–E, launcher caveats, canonical layout, Phase-1 status |
| Generic install guide | `adapters/generic/README.md` | NEW | Copy-one-directory installation |
| Cursor rule | `adapters/cursor/upi-architecture.mdc` | NEW | Always-on UPI-first summary |
| Kilo rule | `adapters/kilocode/upi-architecture.md` | NEW | Same content class |
| OpenCode skill adapter | `adapters/opencode/skills/universal-project-intelligence/SKILL.md` | NEW | Pointer to `<repo>/SKILL.md` (drift avoidance) |
| Codex/.agents skill adapter | `adapters/agents/skills/universal-project-intelligence/SKILL.md` | NEW | Pointer to `<repo>/SKILL.md` |

## 3. Tests and benchmarks

| Artefact | File(s) | Provenance | Notes |
|---|---|---|---|
| Portable test toolkit | `tests/upi_testkit.py` | NEW | Temp-workspace builder, config installer, CLI runner |
| Unit/regression suite | `tests/test_upi.py` (18), `tests/test_regression.py` (9) | REWRITTEN | Neutral `orders` fixtures; equivalent coverage of the baseline tests plus contamination/neutrality/degradation/determinism/exit-code regressions |
| Phase-2 provider tests | `tests/test_phase2_providers.py` (13) | NEW | Lifecycle metadata, degradation kinds, fingerprint stability, record classification, TS package-version handling |
| Phase-2 execution-graph tests | `tests/test_phase2_execution_graph.py` (12) | NEW | Endpoint matching, placeholder normalisation, method rejection, direction, ambiguity guards, full cross-layer chain |
| Phase-2 reachability tests | `tests/test_phase2_reachability.py` (15) | NEW | Entry/route discovery, active/lazy/test-only/orphan/shared classification, determinism, non-writing, degradation |
| Phase-2 freshness tests | `tests/test_phase2_index_integrity.py` (10) | NEW | Fingerprints, provider-scoped invalidation, cache purge/backfill, unresolved classification, structural-vs-semantic |
| Phase-2 independent verification | `tests/test_phase2_verification.py` (12) | NEW | Fail-on-old-defect regressions: providers_available, INDEX wording, deletion purge, full-vs-incremental, router consumption, neutrality, reachability contract |
| Phase-2.1 invalidation and coverage | `tests/test_phase21_semantic_invalidation.py` (12) | NEW | Dependency-closure invalidation, build-config conservative reanalysis, partial-record scoping, removed seeds, full-vs-incremental edge equality, coverage ≤100%, TS whole-program invalidation; analyzer entry points stubbed |
| Phase-2 machine-readable results | `docs/UPI-PHASE2-VERIFICATION-RESULTS.json` | NEW | Engine/host/index/provider/test/routing/benchmark metrics with explicit `not_verified` list |
| Test-only configuration | `tests/fixtures/upi_config.test.json` | NEW | Complete neutral config; two test-only flows (`order_status_update`, `order_report_update`); never installed into a project |
| Suite documentation | `tests/README.md` | NEW | Run instructions and non-acceptance caveat |
| Neutral benchmark fixture | `benchmarks/fixtures/orders-demo/**` (27 source files + fixture config) | NEW | Synthetic C#/TS repository, heuristic-only config, `critical_flows {}` |
| Benchmark scenarios | `benchmarks/scenarios.json` | NEW | 5 exposed regression expectations |
| Benchmark harness | `benchmarks/run_benchmark.py` | NEW | Subprocess init+route, budget 16000, deterministic retrieval payload |
| Recorded results | `benchmarks/results/upi-benchmark-orders-demo.{json,md}` | NEW | Routing decisions unchanged across engine 1.3.0 → 1.3.1 (26/26 recall, 0 budget violations); retrieval SHA-256 `c6225842…` includes the engine hash by design (BENCH-07) |
| Baseline narrative | `docs/UPI-BENCHMARK-BASELINE.md` | NEW | Contamination history, Phase 2/3 evidence, new baseline |

## 4. Excluded from the canonical source

| Artefact | Reason |
|---|---|
| `graphify_provider.py` | Graphify removed from the active path; no import exists in engine/analyzers |
| `benchmark.py`, `benchmark_flows.json` | Project-keyed cases and benchmark-derived flow templates (contamination) |
| `acceptance_phase3/**` (SEALED.json, scenarios, scorer) | Sealed acceptance material; regression-only, not engine |
| PMO/SG `upi_config.json` | Project vocabulary, paths, Arabic product terms, critical-flow templates |
| PMO/SG skill and rule copies | Contain project examples |
| `semantic/csharp/bin`, `obj`, caches, snapshots | Generated state (ignored) |

## 5. Strategic Game lineage

The SG 1.1.0 engine (`upi.py` 1,269 lines) is contained within the 1.2.0 engine. The only code unique to SG is `score_file` (foreign-module −35 penalty), whose behaviour is represented in the issue register (FLOW-02) rather than carried as code; SG's reported routing improvements were configuration changes (e.g. API-surface aliases), which are project vocabulary and deliberately not imported. The SG test file is byte-identical to the PMO baseline test file (SHA-256 `9ffc1067…`) and was rewritten for neutral fixtures.


## Phase 3 additions

| Feature | File | Provenance | Notes |
|---|---|---|---|
| Task intent and symbol discovery (Agent 1) | `upi.py` | NEW | discover_symbols, interpret_task_intent, operation_aware_lexical_match, compound_task_modules, alternative_seed_discovery |
| Evidence-based ranking (Agent 2) | `upi.py` | MODIFIED | rank_route_files accepts reachability_payload/semantic_edges; multi-evidence scoring |
| Adaptive execution-path discovery (Agent 3) | `execution_flow.py` | MODIFIED | adaptive_discover with iterative refinement, reachability gating, calibrated confidence |
| Intelligent context budget (Agent 4) | `upi.py` | MODIFIED | Layer-aware allocation, critical-symbol prioritization, declaration preservation, continuation plan |
| Confidence and readiness (Agent 5) | `upi.py` | MODIFIED | _calibrate_readiness with 4 dimensions, explainable reasons, missing evidence |
| Ranking/discovery/confidence config | `upi_config.json` | MODIFIED | ranking, discovery, confidence sections |
| Phase 3 regression tests | `tests/test_phase3_adaptive_routing.py` | NEW | 11 tests for Agents 1-3 |
