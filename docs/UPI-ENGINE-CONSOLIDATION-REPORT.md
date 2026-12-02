# UPI Engine Consolidation Report — Phase 1

**Date:** 2026-12-02 · **Repository:** `C:\Projects\upi` · **Engine:** UPI 1.2.0, manifest `SCHEMA 2`, `GRAPH_VERSION 4`
**Status:** `CANONICAL ENGINE CONSOLIDATION — PENDING PO ACCEPTANCE` (technical verification complete; Product Owner acceptance not claimed)

---

## 1. Scope and constraints

Consolidation only: reconcile the FOPX PM and Strategic Game UPI lineages into one canonical engine, neutral configuration, skill definition, test suite and benchmark baseline. No routing optimisation, no application changes, no deployment.

| Constraint | Honoured |
|---|---|
| Reference repos read-only | Yes — no write/stage/commit there. Their working trees changed independently during the task (PMO HEAD advanced `29a795a7` → `e4fa4acc`; Strategic Game `b8a4f1c` → `e500046`); none of those changes were made by this work. Copied content is pinned by SHA-256 in the baseline report. |
| No application business-logic change | Yes — no application repo touched. |
| No database access | Yes. |
| No application test changes | Yes — only the UPI engine's own tests were rewritten. |
| No modification of installed skills | Yes — adapters are repository files only; nothing installed. |
| No migrations/deployment | Yes. |
| No external source uploads | Yes — everything local; no network install. |
| No destructive Git operations | Yes — one local root commit, no push, no reset/clean. |
| No permission bypasses | Yes. |
| No comprehensive Phase 4 optimisation | Yes — ranking/budget engine logic unchanged. |
| No remote repository creation/push | Yes — local commit only. |

## 2. Source selection

**FOPX PM UPI 1.2.0 is canonical.** Its engine is a strict superset of Strategic Game 1.1.0: semantic providers/execution graph, symbol-level ranges, task-focused excerpts, execution completeness and graph v4 are absent from 1.1.0. SG's only unique code (`score_file`, foreign-module −35 penalty) is superseded by PMO ranking and is recorded as issue FLOW-02, not carried. SG's reported routing improvements were project configuration (API aliases), excluded as project vocabulary. Full provenance hashes: `UPI-CANONICAL-BASELINE-REPORT.md`.

## 3. Consolidated capabilities

| Area | Result |
|---|---|
| Engine | `upi.py` 1.2.0: init/refresh/route/validate/status/watch/explain; manifest gating via engine/schema/graph/config hash; atomic snapshot publish; heuristic graph; exact-symbol/IDF ranking; 60% hard source cap with `fit_ranges_to_budget`, `deferred_critical_files`/`deferred_symbols`; critical-flow gate preserved (flows empty). |
| Execution flow | `execution_flow.py` verbatim: weighted bounded BFS frontier, test exclusion. |
| Semantic layer | `execution_graph.py` + C# (Roslyn) and TypeScript (compiler API) providers preserved; record schema `upi-semantic/1`; confidence tiers `compiler-confirmed` / `statically-extracted` / `inferred`; unresolved facts recorded, never guessed; cross-layer synthesis retained with generic layer heuristics configurable via `execution_graph.layer_rules`. |
| Configuration | Neutral default `upi_config.json` (11 generic modules, `critical_flows {}`, no TS aliases, no project paths), JSON Schema `config/upi_config.schema.json`, full reference `docs/UPI-CONFIGURATION-REFERENCE.md`; project override at `tools/upi/upi_config.json` (replacement semantics). |
| Skill/integration | One canonical `SKILL.md` (v1.2 semantics + v1.1 budget discipline), canonical `AGENTS.md`, thin pointer adapters for generic/Codex/.agents/OpenCode/Cursor/Kilo; no deployment. |
| Tests | Rewritten neutral suite: 27 tests (19 unit/behaviour + 8 regression), test-only fixture config with two test-only flows; offline, temp-dir isolated. |
| Benchmark | Neutral 27-file fixture, 5 scenarios, deterministic harness; exposed expectations are regression-only, never router config. |

## 4. Removed dependencies and contamination

- **Graphify:** no provider file, import, config key or harness reference in the active tree; historical evaluation remains only in the Phase 0 document.
- **Benchmark contamination:** zero critical flows, benchmark flow archives or acceptance harness in the source. The former 98.1% recall / 100% precision claim is documented as invalid (answer-key contamination). Runtime-source contamination is guarded by a regression test.

## 5. Project-coupling neutralised

`apps/web-react/`, `apps/api/`, `nexus.persistence`, `NEXUS.Api` assembly bias, NEXUS namespace constraint, fixed `client.ts` endpoint attribution, React/EF handoff rules and product task terms were replaced by configuration (`semantic.typescript.app_dir`, `semantic.csharp.project_namespaces`, `execution_graph.layer_rules`) or generic derivation (module path rules, extensions). Details: baseline report §7 and traceability §1.

## 6. Verification record

Environment: Windows 10.0.26300, Python 3.12.14
(`C:\Users\shady\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe`); bare `python` is a Store stub. Git root commit `e2b9020`, 68 files, 12,746 insertions.

| Check | Command | Result |
|---|---|---|
| Syntax | `python -m py_compile upi.py execution_flow.py execution_graph.py semantic_cs.py semantic_ts.py` | exit 0 |
| TS analyser syntax | `node --check semantic/typescript/analyze.mjs` | exit 0 |
| Unit + regression suite | `python -m unittest discover -s tests -p "test_*.py" -v` | **27 tests, OK** (5.95 s worktree; 7.78 s archived tree; 6.36 s clean clone) |
| Neutral benchmark (3 trees) | `python benchmarks/run_benchmark.py --python <py>` | recall **100% (26/26)**, precision **54.17% (26/48)**, macro precision 67.14%, module accuracy **5/5**, 0 budget violations, 0 zero-recall, 2,609 source tokens; `retrieval_sha256 = fc431d2d…` identical in worktree, `git archive` tree and clean clone |
| Benchmark identity | engine/fixture hashes over LF-normalised bytes | engine `ad7216e3…`, fixture `e252444f…` in all three trees |
| Exit codes (temp fixture) | init / validate / refresh / route / status | 0 / 0 / 0 / 0 / 0 (27 files, engine 1.2.0, graph 4, schema 2) |
| Semantic degradation | same fixture with `semantic` disabled | init 0, route 0, validate 0 (heuristic-only) |
| Override precedence | project `tools/upi/upi_config.json` vs packaged default | override wins; packaged default unchanged (frontend present, flows `{}`) |
| Clean-checkout | `git clone` of `e2b9020` → suite + benchmark | 27 tests OK; retrieval hash identical |
| Graphify/contamination scan | grep over runtime sources | zero matches (`graphify`, `benchmark_flows`, `acceptance_phase3`) |
| Project vocabulary scan | grep over shipped source/config | only historical docs and the regression test's forbidden-token list |
| Unverified | C# analyser build | Not verified — host has .NET SDK 11 but the build attempt failed on a denied `obj/` write and absent NuGet index; no artifacts committed. TS provider was exercised end-to-end by the semantic lane (503 records, 56,981 relations, 573 endpoints, 0 errors) against a read-only reference repo with a temp cache. |

## 7. Acceptance gates

| Gate | Result |
|---|---|
| One canonical engine | Met — PMO 1.2.0, project coupling removed |
| Provenance documented | Met — baseline report, traceability, hashes |
| No active Graphify dependency | Met |
| No benchmark contamination restored | Met — default flows empty, harness/answer key excluded |
| Project configs isolated | Met — neutral default; reference configs not imported |
| Existing valid UPI tests pass or failures documented | Met — original 18 were PMO-coupled; equivalent 19-test coverage now passes, plus 8 regressions |
| Neutral-fixture init/index/route/validate | Met |
| Reproducible dependencies | Met — engine stdlib-only; provider prerequisites documented and optional |
| First local Git commit | Met — `e2b9020` |
| Reference repos unmodified by this task | Met — no writes performed (their trees changed independently) |

## 8. Unresolved issues

All pre-existing findings are preserved in `docs/UPI-ENGINE-ISSUE-REGISTER.md`, including: semantic-provider prerequisites and cache staleness (SEM-01…SEM-07), foreign-module gate and cross-module recall (FLOW-01/02), oversized/generated-file ranking and budget admission (RANK-01/02), false-confidence routes (RANK-05), docs not indexed (FLOW-04), runtime-DI unproven (SEM-06), benchmark targets unmet (BENCH-04), config test coupling resolved, and C# build unverified.

## 9. Canonical structure

Flat repository root: engine + launcher + neutral config; `execution_flow.py`, `execution_graph.py`, `semantic_cs.py`, `semantic_ts.py`; `semantic/{csharp,typescript}`; `config/`, `adapters/`, `tests/`, `benchmarks/`, `docs/`; `SKILL.md`, `AGENTS.md`, `README.md`. See `UPI-CORE-ARCHITECTURE.md`.

## 10. Local commit

**First local commit:** `e2b9020` — `feat: consolidate canonical UPI 1.2.0 engine` (68 files, 12,746 insertions; no push, no remote configured). This report is committed in a follow-up documentation commit so the engine commit ID remains accurate and stable.

## 11. Product Owner UAT status

Tooling/architecture consolidation only; no product behaviour, UI or acceptance claim.

**`CANONICAL ENGINE CONSOLIDATION — PENDING PO ACCEPTANCE.`**
