# UPI Phase 2 — Semantic Engine Integrity & Execution Graph Reliability

**Status:** IMPLEMENTED — TECHNICALLY VERIFIED — PENDING PO UAT
**Engine:** 1.3.0 · manifest `SCHEMA 2` · `GRAPH_VERSION 5` · record `upi-semantic/1` · reachability `upi-reachability/1`
**Date:** 2026-12-03 · **Workspace:** `C:\Projects\upi` · **Reference repos:** `C:\Projects\pmo` (`e4fa4acc`), `C:\Projects\strategic-game` (`e500046`) — read-only for this work
**Machine-readable results:** `docs/UPI-PHASE2-VERIFICATION-RESULTS.json`

---

## 1. Scope

Resolve the semantic-integrity defects carried from Phase 1 before any adaptive-routing work:

1. providers must actually execute and be reported truthfully (installed / available / operational / previously-executed);
2. the HTTP and cross-layer execution graph must be built from evidence, not guesses;
3. production reachability must be exposed as labelled static evidence;
4. index freshness must be provable (stale, orphaned, incompatible records; full vs incremental);
5. structural integrity must be reported separately from semantic coverage and execution completeness.

Not in scope (and not started): Phase 3 adaptive ranking, ranking-weight configuration, packaging, deployment, any write to the reference repositories.

## 2. Inputs and reference check

| Briefed input | Found at | Note |
|---|---|---|
| `AGENTS.md` | repository root | read |
| `SKILL.md` | repository root | read |
| `PHASE-0-BOOTSTRAP-REPORT.md` | `docs/` (not repository root) | path differs from the brief |
| `docs/UPI-ENGINE-CONSOLIDATION-REPORT.md` | present | read |
| `docs/UPI-ENGINE-ISSUE-REGISTER.md` | present | updated (see §9) |
| `docs/UPI-CANONICAL-BASELINE-REPORT.md` | present | read |
| `docs/UPI-SOURCE-TO-FEATURE-TRACEABILITY.md` | present | updated |
| `docs/UPI-BENCHMARK-BASELINE.md` | present | read; baseline aggregate reproduced |
| "UPI 1.2.0 FOPX PM Integration Findings" | **not found under that title** | nearest evidence used: `pmo/docs/architecture/UPI-PHASE3-DEEP-CODE-INTELLIGENCE-REPORT.md`; recorded as CFG-06; nothing invented |

Both reference repositories were treated as read-only. Their HEADs are unchanged (`e4fa4acc`, `e500046`). Both carry large pre-existing uncommitted working trees (PMO 615 entries, SG 302 entries, including application source); these were not created, modified or reverted by this work. Architecture artifacts under `pmo/docs/architecture/` acquired new mtimes during the session; none contains this session's task text and one predates the session — recorded as OPS-06 pending operator confirmation.

## 3. Execution model

Five parallel subagents were dispatched with exclusive file ownership (providers; execution graph; reachability; index freshness; independent verification), with the main agent retaining integration ownership of `upi.py`, the shipped configuration and the final documentation.

- Agents 1 and 2 completed their edits but their reports were lost to a provider "fetch failed" (179 / 120 tool uses). Their changes were re-verified from the tree: both modules compile, the test files exist and pass, and independent evidence was captured (real C# execution; HTTP-chain checks). No claim in this report rests only on an agent's lost narrative (OPS-07).
- Agent 3 reached the 150-turn cap after writing `reachability.py` and `execution_flow.py`; the integration owner wired the result into the router and verified it.
- Agent 4 reached the 150-turn cap mid-way; the integration owner completed the freshness tests (`tests/test_phase2_index_integrity.py`) against the functions Agent 4 had landed.
- Agent 5's independent verification suite (`tests/test_phase2_verification.py`) asserts the historical defects fail-then-pass.

## 4. Changes by area

| Area | Files | Change |
|---|---|---|
| Engine lifecycle | `upi.py` | Provider status plumbing, content fingerprints, cache audit (purge/backfill), unresolved classification, semantic publication/coverage reporting, `structural_integrity` vs `semantic_coverage` in `validate`, labelled reachability block in `route`, engine 1.3.0 / graph 5 |
| Providers | `semantic_cs.py`, `semantic_ts.py`, `semantic/csharp/Program.cs`, `semantic/typescript/analyze.mjs` | `provider_status(cfg, root)`, `PROVIDER_VERSION "1.3.0"`, runtime version probes, fingerprint inputs, degradation kinds and remediation, records stamped with provider version |
| Execution graph | `execution_graph.py` | Segment-aware endpoint matching with literal-segment preference, template/`{}` normalisation, HTTP-method matching, direction-preserving endpoint bridging |
| Reachability | `reachability.py` (new, ~1.6k lines), `execution_flow.py` | `production_reachability()` — entry points, route registrations, active/lazy/test-only/retired/shared classification from imports, exports and JSX render evidence; deterministic, non-writing, degrades to an explained empty structure |
| Router consumption | `upi.py` | `semantic_intelligence` now carries provider status, coverage, limits, unresolved classification and explicit `semantic_complete`/`execution_path_complete = false`; task-scope manifests and Markdown carry a `upi-reachability/1` section |
| Configuration | `upi_config.json`, `config/upi_config.schema.json` | `.tmp` excluded from indexing; semantic section documents per-provider fingerprint invalidation |
| Tests | `tests/test_phase2_*.py` (5 new modules) | 62 new tests (89 total) |
| Docs | this report + three verification reports + register, traceability, architecture, configuration reference, README, tests/README | Phase-2 evidence and dispositions |

## 5. Before / after evidence

| Measure | Phase 1 (1.2.0) | Phase 2 (1.3.0) | Evidence |
|---|---|---|---|
| `providers_available` | configuration-derived; empty while edges existed | `["csharp"]` from loaded fresh records + reported status | snapshot `20261202T220510-28c1c3a` |
| INDEX wording | could claim heuristic-only with compiler edges | `operational — csharp (69 semantic edges: 66 compiler-confirmed, 3 inferred)` | generated `INDEX.md` |
| C# provider | requirement documented, execution unverified | real build + execution (SDK 11.0.100); 21/21 eligible files; 69 edges | `UPI-SEMANTIC-PROVIDER-VERIFICATION.md` |
| TS provider | silent absence | `installed` / `available: false`, `degradation.kind=typescript-missing`, remediation | same |
| Deleted source | could leave cached record and edge | record purged, edges gone, `validate` warnings `[]` | `test_deleted_source_leaves_no_semantic_edge_and_purges_record` |
| Full vs incremental | unproven | identical semantic edge tuples on the same final tree | `test_full_and_incremental_index_agree_on_semantic_edges` |
| Validate | structural only | `structural_integrity` (ok) + `semantic_coverage` (70 %, limits, unresolved, explicit false completeness) | `upi.py validate` |
| Reachability | not exposed | `upi-reachability/1` block in every route manifest; `runtime_proven: false` | `route` output |
| Tests | 27 | 89 (all passing, 17.2 s) | test run |
| Benchmark decisions | 26/26 recall, 48 selected, 2609 tokens | identical per-scenario rows | `.tmp` artifacts; §7 |
| Routing latency (warm) | ~0.18–0.28 s baseline routes | 0.335 / 0.286 / 0.301 s (median 0.301) on a five-file `focused` route | §7 |
| Engine/graph version | 1.2.0 / 4 | 1.3.0 / 5 (forces deliberate re-index) | manifest |

## 6. Semantic evidence

Canonical snapshot `20261202T220510-28c1c3a`: 53 files, 532 symbols, 172 graph edges, 263 edges after semantic merge, 69 semantic edges (66 compiler-confirmed, 3 inferred), coverage 21/30 eligible files (70 %), unresolved 18 — all `external-dependency` (fixture projects without a containing `.csproj`). C# record health: 21 cached, 21 fresh, 0 stale/orphaned/incompatible/legacy. TypeScript: 9 eligible, 0 recorded, degradation `typescript-missing`.

`validate` exits 0 with `structural_integrity.ok = true` and `semantic_coverage.semantic_complete = false`, `execution_path_complete = false`. The index is coherent; semantic knowledge is explicitly incomplete. That distinction is the Phase-2 contract.

## 7. Routing and benchmark

Route evidence (Rule E): task `"Inspect semantic provider cache audit"`, budget 16 000 (source cap 9 600), `--no-write`, `planning_state: focused`, `route_confidence: medium` ("Selected files have operation-specific terms or source relationships"), snapshot `20261202T220510-28c1c3a`, `index_updated: false`, no deferred critical files or symbols, 5 selected files, 7 606 / 9 600 source tokens, `hard_budget_enforced: true`. Manifest path: none written (`write=False`); the same shape is written to `docs/architecture/task-scopes/` for CLI routes. `semantic_edges_indexed` 263, `semantic_edges_used` 31. Reachability summary: 9 entry points, 1 route registration, 27 inactive candidates, 0 active (this repository has no rendered UI chain), `runtime_proven: false`.

Benchmark (`benchmarks/run_benchmark.py`, neutral fixture, budget 16 000): 5 scenarios, 26/26 expected files found, 48 selected, weighted recall 1.0, precision 0.5417, macro precision 0.6714, module accuracy 5/5, 0 budget violations, 0 zero-recall routes, 2 609 source-reading tokens — identical per-scenario rows to the Phase-1 baseline (`docs/UPI-BENCHMARK-BASELINE.md`). The raw `retrieval_sha256` differs (`c0e90f30…` vs `fc431d2d…`) solely because the payload includes `engine_sha256`; the engine changed, the decisions did not (BENCH-07).

## 8. Performance measurements

| Measure | Value | Condition |
|---|---|---|
| Indexed files / symbols | 53 / 532 | canonical repo snapshot |
| Semantic edges by confidence | 66 compiler-confirmed, 57 statically-extracted, 140 inferred | edge stats |
| Provider coverage | C# 100 % (21/21); TS 0 % (9 eligible) | canonical repo |
| Unresolved by classification | external-dependency 18 | canonical repo |
| Full index duration | 5.3 s | Phase-1-equivalent tree, warm NuGet cache |
| Incremental refresh duration | 1.1 s (0 parsed, graph rebuilt on version bump) | version-bump refresh |
| Route latency | median 0.301 s (0.286–0.335) | warm, 5-file route |
| Source-reading tokens | 7 606 of 9 600 (route); 2 609 total (benchmark) | hard cap |
| Token accounting | `estimated:chars/3.5` | `tiktoken` unavailable (CONF-03) |

The historical 107 s FOPX PM full-index figure is not compared: different corpus, provider set and machine.

## 9. Issue dispositions

See `docs/UPI-ENGINE-ISSUE-REGISTER.md` (change log 2026-12-03). Headline: SEM-01 → `FIXED-PHASE2` (real execution); SEM-02/SEM-03/SEM-05/SEM-10 → `PARTIAL-PHASE2` with named residuals; SEM-11 and IDX-06…IDX-10 added and `FIXED-PHASE2`; BENCH-07, CFG-06, OPS-06, OPS-07 added. No entry was closed on a claimed-but-unobserved result.

## 10. Acceptance gate matrix

| Gate | Result | Basis |
|---|---|---|
| Existing coverage preserved | PASS | Phase-1 modules 27 tests retained and passing |
| All UPI tests pass | PASS | 89/89, exit 0 |
| C# provider executes | PASS | build + run, 21 records, 66 compiler-confirmed edges |
| TypeScript provider executes | **PARTIAL** | driver reports installed/available=false with remediation; no local `typescript` package exists in the target tree, so no TS analysis could run |
| Provider metadata accurate | PASS | differing installed/available/operational states verified |
| Stale records detected and invalidated | PASS | deletion purge test; version-incompatible and provider-scoped invalidation tests |
| Semantic relationships consumed during routing | PASS | `semantic_edges_used = 31` |
| Generic HTTP execution relationships verified | **PARTIAL** | 12 unit tests over template/placeholder/method/direction; a read-only check on PMO (agent-observed: 28 client→controller `CALLS_API_ENDPOINT`, 0 reversed) was not reproduced by integration |
| Reachability evidence available | PASS | route block + 15 unit tests; FOPX regression observed by the verification agent |
| Deleted files leave no stale relationships | PASS | deletion verified; rename is handled as delete+add by the scan contract and covered structurally, not by a semantic-rename test |
| Full and incremental equivalent | PASS (tested fixture) | identical edge tuples; not proven for every corpus |
| Clean-clone reproducibility | PASS | see §11 |
| Zero hard-budget violations | PASS | benchmark 0; route under cap |
| Zero benchmark leakage | PASS | neutrality tests |
| Zero Graphify dependencies | PASS | runtime-tree scan |
| Reference repos unchanged | PASS (HEADs) / UNKNOWN (dirty trees) | HEADs unchanged; pre-existing uncommitted work untouched; provenance of new architecture-artifact mtimes unconfirmed (OPS-06) |

## 11. Repository state and commit

Two local commits (no remote, no push):

- `6474b55` — engine, providers, graph, reachability, tests, default configuration/schema, tests/README.
- the commit that adds this report set (register, traceability, architecture/configuration docs, README/AGENTS status, machine-readable results) — `git log` for `docs: add Phase 2 semantic integrity evidence`.

Clean-clone verification (executed against `6474b55`, scratch clone, no shared state): `init` exit 0 in 17.3 s (cold: analyser rebuilt, no cache; the warm figure is 5.3 s), `validate` exit 0, route `focused` with 7 467 / 9 600 source tokens and `hard_budget_enforced: true`, `providers_available ["csharp"]`, reachability schema `upi-reachability/1` with `runtime_proven: false`, and the full suite 89/89 OK in 15.8 s. The scratch clone was deleted after verification.

Generated knowledge under `docs/architecture/` remains untracked except `CURRENT.json`/`INDEX.md` policy unchanged from Phase 1; snapshots and semantic caches stay ignored.

## 12. Known limitations

1. TypeScript semantic edges remain absent until an analysed application provides its own `typescript` package; the provider now says so instead of failing silently.
2. Unresolved facts are classified but not resolved; they are never promoted to edges.
3. Dependency-only staleness of an unchanged file is not detected by a content-keyed cache (SEM-03 residual).
4. Reachability is a static hypothesis; runtime rendering and DI wiring are not proven.
5. The sealed Phase-3 scenarios were not re-run; no recall/precision target is claimed or met.
6. Reference-repository architecture-artifact activity could not be attributed (OPS-06); operator confirmation requested.

## 13. Next steps (not started)

Product Owner UAT of Phase 2; disposition of OPS-06; Phase 3 (adaptive ranking) only on explicit instruction.

---

**SEMANTIC ENGINE INTEGRITY — PENDING PO ACCEPTANCE.**
