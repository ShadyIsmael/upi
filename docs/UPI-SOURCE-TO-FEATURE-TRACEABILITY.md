# UPI Source-to-Feature Traceability

**Date:** 2026-12-02 · **Baseline:** UPI 1.2.0 (`C:\Projects\pmo\tools\upi`, HEAD `29a795a7`)
**Provenance labels:** `VERBATIM` — byte-identical to the baseline · `MODIFIED` — baseline code with neutralisation only · `NEW` — written for the consolidation · `REWRITTEN` — new implementation of an existing artefact's intent · `EXCLUDED` — deliberately not carried.

SHA-256 values are of the committed (LF-normalised) content; `.gitattributes` pins `eol=lf` so checkouts hash identically.

## 1. Engine and helpers

| Feature | File | Provenance | SHA-256 | Notes |
|---|---|---|---|---|
| CLI, indexing lifecycle, manifest publish/validate, config hash, parsing, heuristic graph, ranking, budget, critical-flow gate | `upi.py` | MODIFIED | `ad7216e30f887d8e6b49e426b0f08fda5fbfd6bdac26742c7982d3c03149182a` | Handoff owner/rules de-projectised (see §1 note); engine versions, ranking, budget and gate logic unchanged |
| Execution-flow discovery (relation weights, bounded BFS frontier, test exclusion) | `execution_flow.py` | VERBATIM | `4a5a078b4adaf4e7cb640f03f38e1ed20f5636b86819bcce5d0e4fcd4c2fa7ba` | Generic `/features/` frontend heuristic retained |
| Windows launcher and interpreter discovery | `upi.ps1` | VERBATIM | `5cfe5d6e2b157f3f450982c3f7b80d5b9224273f63a12da1674f9390f033977d` | UPI_PYTHON → python/python3/py −3 → local runtime; skips `WindowsApps` |
| Semantic merge, confidence tiers, cross-layer synthesis, snapshot indexes | `execution_graph.py` | MODIFIED | `90c7798fe41ca1d2d1603b73dd7ef6ae2fc3dd913437634f7333784a67cea1d9` | Generic 30-rule layer table + `execution_graph.layer_rules`; extension-based language subset; project-path removal |
| C# provider driver | `semantic_cs.py` | MODIFIED | `50b22c1699e61941f3c9db2ca20d1387e807f2d90e4448e6a31145dcc6511f69` | `project_namespaces → --namespace-prefixes`; project auto-discovery; cache unchanged |
| TypeScript provider driver | `semantic_ts.py` | MODIFIED | `b7d7c12ec0fa6a69ce6338638935dafb770abd6fbc03b56a9018f9f7c01094f3` | `app_dir` default `.` + tsconfig discovery; no product app path |
| C# analyser — shared models | `semantic/csharp/Analyzer.cs` | VERBATIM | `2fccde65b8bcfc19f62a5ac22217d0bde9eb2c41e6fa7a33ce639fae5f6e7648` | — |
| C# analyser — CLI/orchestration | `semantic/csharp/Program.cs` | MODIFIED | `17b7efe0ce04acff1b3213a1969d6dceaa603646fa3665b855ca0bbb80e04975` | `NEXUS.Api` +1000 preference removed; `--namespace-prefixes`; deterministic bin ranking |
| C# analyser — Roslyn semantics | `semantic/csharp/SemanticAnalyzer.cs` | MODIFIED | `2461a46fbde9b7f2a174ad76265af104d81f15003a1a0cfc8bf2bded3f86ce0a` | Optional namespace prefixes; empty = no constraint |
| C# analyser project | `semantic/csharp/UpiSemantic.csproj` | VERBATIM | `e9a6be01efbf9336d956bd9b521e1ce4604c626785f763cbe7e8b7c56837971d` | net10.0, Microsoft.CodeAnalysis.CSharp 4.14.0 |
| TypeScript analyser | `semantic/typescript/analyze.mjs` | MODIFIED | `a9729fb01f951f6b21d689722ad1a731154219eeec19a9d3d08eed2a291e665c` | `appDir` default `.` + discovery; fetch records resolve the analysing/api-client file, not a fixed path |
| Neutral default configuration | `upi_config.json` | NEW | `5b4d14f04fe87b626707fdb3b65d22dbb06951c50bffd4e6bd40dc6d96bdf454` | 11 generic modules, `critical_flows {}`, no project paths/aliases |
| Configuration JSON Schema | `config/upi_config.schema.json` | NEW | — | Draft-07, `x-upi.configHashKeys`, validation notes |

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
| Unit/regression suite | `tests/test_upi.py` (19), `tests/test_regression.py` (8) | REWRITTEN | Neutral `orders` fixtures; equivalent coverage of the 18 baseline tests plus contamination/neutrality/degradation/determinism/exit-code regressions |
| Test-only configuration | `tests/fixtures/upi_config.test.json` | NEW | Complete neutral config; two test-only flows (`order_status_update`, `order_report_update`); never installed into a project |
| Suite documentation | `tests/README.md` | NEW | Run instructions and non-acceptance caveat |
| Neutral benchmark fixture | `benchmarks/fixtures/orders-demo/**` (27 source files + fixture config) | NEW | Synthetic C#/TS repository, heuristic-only config, `critical_flows {}` |
| Benchmark scenarios | `benchmarks/scenarios.json` | NEW | 5 exposed regression expectations |
| Benchmark harness | `benchmarks/run_benchmark.py` | NEW | Subprocess init+route, budget 16000, deterministic retrieval payload |
| Recorded results | `benchmarks/results/upi-benchmark-orders-demo.{json,md}` | NEW | Retrieval SHA-256 `fc431d2d…` reproduced on consecutive runs |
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
