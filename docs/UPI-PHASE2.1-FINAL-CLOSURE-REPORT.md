# UPI Phase 2.1 — Semantic Integrity Final Closure

**Date:** 2026-12-03 · **Engine:** 1.3.1 (SCHEMA 2, GRAPH_VERSION 5, provider 1.3.1) · **Engine commit:** `0704ab8`
**Status:** `SEMANTIC ENGINE INTEGRITY — FINAL CLOSURE — PENDING PO ACCEPTANCE.`
Phase 2 was **not** accepted; this closure preserves every verified Phase 2 improvement and resolves the two open semantic-integrity gaps (SEM-02, SEM-03) without changing routing weights, ranking, or application repositories.

**Scope guard (from the brief):** no Graphify or hybrid retrieval; no application business-logic changes; no modifications to application repositories or their installed skills; no application database access; no application test changes; no destructive Git operations; no permission bypasses; no external uploads; no remote creation or push; no deployment; no Phase 3 implementation; no reachability-based ranking. Reference repositories `C:\Projects\pmo` and `C:\Projects\strategic-game` remained read-only.

---

## 1. What changed in engine 1.3.1

| Area | Change | Files |
|---|---|---|
| SEM-02 — TypeScript closure | The provider now executes against the analysed app's real TypeScript compiler (5.9.3 via the app's `node_modules`), and its records are consumed by `route`. TS 7.x is detected and rejected as `typescript-incompatible`; a missing compiler or Node degrades with a classified diagnostic; both states recover on re-run. | `semantic_ts.py`, `semantic/typescript/analyze.mjs` (unchanged this phase), `upi.py` (version) |
| SEM-03 — dependency-aware invalidation | `refresh` seeds from changed **and removed** sources, expands to the transitive reverse-dependency closure from prior loadable records, and re-analyses every unchanged dependent. Build-config changes (`*.csproj/.props/.targets/.sln`, `global.json`, NuGet files) force a conservative, explicitly reported full reanalysis. Every run records `reason`, `dependency_closure`, `conservative_reanalysis`. | `semantic_cs.py`, `semantic_ts.py` (whole-program key over the tsconfig closure and referenced projects) |
| Partial-record scoping | The prior design draft (`_incomplete_prior`) would have re-analysed the whole project whenever any permanent `partial-compilation` record existed (200 such records in PMO). It was removed before commit: per-file analysis means a partial record cannot corrupt a dependent's stored facts; partial coverage is already reported separately through `semantic_coverage`. Regression: `test_partial_prior_record_does_not_force_whole_project_reanalysis`. | `semantic_cs.py`, `tests/test_phase21_semantic_invalidation.py` |
| IDX-11 — coverage above 100 % | Found during integration: `validate` counted fresh cache records without intersecting them with the indexed file set, so a Strategic Game copy reported total coverage 106.0 % / C# 110.7 % (records for generated/unindexed sources). Coverage now counts `status_by_file ∩ indexed_paths` and cannot exceed 100 %. | `upi.py`, `tests/test_phase21_semantic_invalidation.py` |
| Tooling | `ENGINE_VERSION`/`PROVIDER_VERSION` → 1.3.1; suite 89 → 101 tests. | `upi.py`, providers, `tests/` |

No router scoring, module gate, budget, or ranking code was changed.

## 2. Provider execution evidence

**TypeScript, real compiler (fixture `.tmp/phase21/ts-closure`, evidence `results_131.json`):** 7 records written in one batch, 29 relations (27 compiler-resolved), 3 endpoint facts, 0 unresolved, 0 errors, 0 orphaned/stale/incompatible, elapsed 4.064 s, `full_reindex_reason: typescript-program-changed`; provider status `installed/available/operational`, TypeScript 5.9.3 loaded from `app/node_modules/typescript`, Node v24.18.0.

**Degradation and recovery matrix (stubbed Node entry points; real version probes):**

| Condition | Observed | Evidence |
|---|---|---|
| Supported compiler | `available: true`, `operational: true`, records produced | `results_131.json` |
| TypeScript 7.0.2 installed | `available: true`, `operational: false`, `degradation.kind: typescript-incompatible`, reason names the unsupported version | `results_ts7.json` |
| Node absent / not executable | `available: false`, `degradation.kind: node-missing` | `results_badnode.json` |
| Supported compiler restored | `operational: true` again, 1 record, previous failure retained in `last_run` | `results_recovery.json` |

**Consumption by routing:** fixture routes carry `semantic_intelligence.enabled: true` with indexed TS edges; real-repository manifests echo TS evidence through `execution-flow-evidence` / `semantic-symbol-match`; regression `test_router_consumes_semantic_evidence`.

**C# provider:** unchanged from Phase 2 (net10.0 Roslyn build, compiler-confirmed edges); re-exercised by the real-repository integration below (PMO 1 238/1 238 eligible files fresh, 26 546 C# edges).

## 3. Dependency-aware invalidation evidence

Regression suite `tests/test_phase21_semantic_invalidation.py` (12 tests, analyzer entry points stubbed): declaration change re-analyses unchanged dependents (A → {B, C} transitively); removed declaration re-analyses former consumers (`removed_seeds: 1`); build-config edit → `reason: build-config-changed`, `conservative_reanalysis: true`, whole project; partial prior record → scope `{A}`, `reason: content-changed`, no conservative flag; empty change list → no analyzer call; TS config/referenced-project/removed-source changes → `full_reindex_reason: typescript-program-changed`; full-scan vs incremental refresh produce identical semantic edge sets after a declaration-only change.

**Real repository (isolated PMO copy, 1 955 files):** incremental refresh after a change completes within the planning bound, records `reason`/closure stats, and `validate` stays exit 0; the build-config signature file is baseline-only and never forces repeated whole-project rebuilds.

**Performance (scratch corpus 321 files / 320 eligible, two order-swapped passes, `.tmp/phase21/perf/performance.json`):**

| Engine | Full scan | Incremental (1 edit) | Re-analysed | Reason |
|---|---|---|---|---|
| before `6474b55` | 15.85 s / 11.26 s / 8.62 s | 5.97 s / 5.20 s / 3.42 s | 1 file | — (no closure) |
| after 1.3.1 | 10.40 s / 10.00 s / 10.48 s | 6.06 s / 5.08 s / 5.7–6.1 s | 16 files | `dependency-closure` (15 dependents) |

Full-scan differences are within order/warm-cache variance. The incremental refresh is marginally slower because it now re-analyses the correct closure (16 files vs 1); at this corpus scale the per-file marginal cost is small and dominated by analyzer startup. Correctness improved; no unbounded regression observed.

## 4. Full-vs-incremental equivalence

Covered at fixture level by `EngineDependencyEquivalenceTest::test_full_and_incremental_agree_after_dependency_only_change` (identical `(from, to, relation)` edge tuples including the compiler-confirmed B→A and C→B calls), by `test_full_and_incremental_index_agree_on_semantic_edges` (Phase 2) and by the TS whole-program tests. Real-repository equality of edge sets between a clean full scan and an incremental refresh was **not** measured this phase; real-repository evidence is `refresh` followed by `validate` exit 0 (PMO and SG).

## 5. Real-repository integration (isolated copies)

Copies of PMO and SG were made under `.tmp/phase21/integration/prep/`; the only configuration delta on each copy was adding `docs/architecture` to `excluded_directories` so UPI does not index its own output (`copy-config-changes.json`). Reference configurations were byte-verified before copying (`reference-state/repo-state.json`). All indexing, routing and validation ran on the copies.

**PMO index:** 1 955 files, 15 618 symbols, 78 652 edges, snapshot `20261203T003628-6c9d75b`; validate exit 0; C# 1 238/1 238 (100 %), TS 509/561 (90.7 %), total 97.1 %; 200 unresolved facts, all classified `analyzer-limitation` (partial compilation).
**SG index:** 180 files, 1 953 symbols, 2 454 edges, snapshot `20261203T003236-71fae09`; validate exit 0; C# 112/112 (100 %), TS 51/54 (94.4 %), total 98.2 %; unresolved 200 (143 analyzer-limitation, 48 external-dependency, 9 dynamic-reference).

### 5.1 FOPX PM task routes (engine 1.3.1)

“Golden” columns are regression indicators reconstructed from stored Phase-3 evidence, not PO-approved acceptance criteria.

| Task | Planning state / confidence | Module | Files | Source tokens | Golden hits | Negative hits |
|---|---|---|---|---|---|---|
| Payment requests execution chain | needs-targeted-discovery / low | cost-management | 14 | 9 591 / 9 600 | 2 / 5 | 0 |
| Change Phase | needs-targeted-discovery / low | projects | 15 | 9 600 / 9 600 | 1 / 2 | 1 (`ProjectPhaseGateSideSheet.tsx`) |
| Project creation | needs-targeted-discovery / medium | projects | 18 | 9 600 / 9 600 | 1 / 3 | 0 |
| Document upload / versioning | needs-targeted-discovery / medium | documents | 27 | 9 594 / 9 600 | 2 / 3 | 0 |
| MPP import | focused / medium | project-planning | 18 | 9 597 / 9 600 | 2 / 2 | 0 |
| Permission Catalog sync | focused / medium | identity | 18 | 9 597 / 9 600 | 3 / 3 | 0 |
| Roles & Permissions admin | focused / medium | identity | 20 | 9 596 / 9 600 | 2 / 2 | 0 |

All 7 routes kept `hard_budget_enforced: true` with zero budget violations; manifests carry `providers_available: ["csharp","typescript"]` and a labelled `upi-reachability/1` block (`runtime_proven: false`).

### 5.2 Strategic Game task routes

| Task | Planning state / confidence | Module | Files | Source tokens |
|---|---|---|---|---|
| Economy | focused / medium | economy | 14 | 9 598 / 9 600 |
| API contract | focused / medium | countries | 13 | 9 600 / 9 600 |
| World map | focused / medium | world-map | 19 | 9 598 / 9 600 |

The API-contract alias margin is the known FLOW-01 residual (config mitigation remains valid); no configuration was added to the reference repositories.

## 6. Payment Requests — classification by stored evidence

Stored evidence contains the full chain: 88 `ProjectPaymentRequests.tsx → api/project-financials.ts` relations (compiler-confirmed, statically-extracted and inferred), frontend `/api/projects/${…}/payment-requests` calls, the TS client layer, and controller actions under `[Route("api/projects/{projectId:guid}/payment-requests")]`. The missing frontend/API-client hop is therefore **not** an extraction or graph-construction defect; the frontend files simply never entered the selected set (module gate + selection, manifest labels `semantic-symbol-match` flows with `needs-targeted-discovery`). Classification: **selection/module-gate deficiency** (with ranking), recorded as RANK-06 for Phase 3. Graph construction evidence: `execute` cross-layer synthesis reached the controller and workflow files that the route did select.

## 7. Change Phase — reachability by stored evidence

`upi-reachability/1` classifies `ProjectHeader.tsx → ChangePhaseSettings.tsx` as active (`rendered-by-active-file-conditionally`, reachable from `ProjectDetailPage` entry point via verified static imports). `ProjectPhaseGateSideSheet.tsx` is retired/inactive (`unrendered-component-export`, dependency-only; its named exports `PhaseGateRequirementCard`, `complianceStatusLabel` are imported elsewhere and remain legitimate). The route nevertheless selected the inactive sheet through dependency expansion (`RENDERS_COMPONENT`/`CALLS_FUNCTION`, same-module alias) and did not select `ProjectHeader.tsx` despite the task naming it — a ranking/selection deficiency, not a reachability-data defect. By instruction, reachability was not used to change ranking this phase.

## 8. Verification summary

| Check | Result |
|---|---|
| Full suite | **101 tests OK** (17.6 s, explicit interpreter, `cd tests`) |
| Benchmark (exposed regression scenarios) | 5 scenarios, 26/26 expected files, 48 selected, 0 budget violations, 0 zero-recall routes, 2 609 source tokens; retrieval SHA-256 `c6225842…` (hash includes engine hash by design, BENCH-07; per-scenario rows unchanged from 1.3.0) |
| Clean state | Clone assembled from `git ls-files` plus the two new files: init/validate/route exit 0, engine 1.3.1, 101 tests OK (18.0 s), route 5 files / 6 972 of 9 600 tokens |
| Graphify | Zero references in the runtime tree (guard test) |
| Benchmark leakage | Shipped config `critical_flows {}`, 0 aliases, no scenario task/answer strings in engine or shipped config (guard tests) |
| Hard budget | 10/10 real-repository routes ≤ available source budget; benchmark 0 violations |
| Repository integrity | `/c/Projects/upi` — only intended files changed. PMO HEAD `86fe5103` (609 dirty at capture; a 610th entry appeared during the session from concurrent external activity under `pmo/docs/audits/` and `task-scopes`), SG HEAD `e5000468` (318 dirty, 306 pre-existing, external edits during session). No file in either repository was written by this task; OPS-06 re-captured with operator confirmation requested |

## 9. Mandatory acceptance gates

| # | Gate | Result |
|---|---|---|
| 1 | Original 89 + new tests pass | PASS — 101 tests OK |
| 2 | C# provider builds and executes | PASS — retained Phase 2 evidence; re-exercised by PMO indexing (1 238/1 238 fresh, 26 546 edges) |
| 3 | TS provider executes with a real supported compiler | PASS — TypeScript 5.9.3, 29 relations / 3 endpoints, 4.064 s |
| 4 | Actual semantic output consumed by routing | PASS — `semantic_intelligence`/edge counts in manifests; TS fixture and real-repository routes |
| 5 | Dependency-only changes trigger correct invalidation | PASS — 12 new tests; measured closure 1 → 16 files; real-repo refresh bounded |
| 6 | Full/incremental equivalent across new fixtures | PASS — identical semantic edge tuples (fixtures) |
| 7 | Real-repository evidence PMO + SG | PASS — 10 routes, validate exit 0 on both |
| 8 | Payment Request graph status established by stored evidence | PASS — chain present; gap classified as selection/module gate |
| 9 | Change Phase reachability established by stored evidence | PASS — active header chain vs inactive side sheet, with the route's selection defect documented |
| 10 | Remaining selection/ranking deficiency classified for Phase 3 | PASS — RANK-06 (+ existing FLOW-02/RANK-04 context) |
| 11 | Zero hard-budget violations | PASS — 10/10 routes and benchmark |
| 12 | Zero benchmark leakage | PASS — guard tests |
| 13 | Zero Graphify dependencies | PASS — guard test |
| 14 | Clean-clone reproducibility | PASS — init/validate/route/tests from tracked+new files |
| 15 | Reference repositories unchanged by this task | PASS with caveat — HEADs unchanged, no writes by this task; concurrent external edits observed (OPS-06) |

No gate was converted into an acceptance condition. Product Owner UAT has not been performed and is not claimed.

## 10. Known limitations

- **D2 / SEM-13 (accepted):** TS relations targeting non-indexed files (`dom`, `node_modules/**/*.d.ts`, dynamic URLs) never become graph nodes; browser/library hops are invisible to flow expansion by design.
- **Partial compilation (SEM-04):** PMO carries 200 `partial-compilation` unresolved facts; PMO TS coverage is 90.7 % and SG TS 94.4 % — files without a local compiler/record route on heuristic evidence only. `semantic_complete` and `execution_path_complete` remain explicit `false`.
- **Static-only reachability:** `upi-reachability/1` is a labelled hypothesis (`runtime_proven: false`); it is not runtime proof and did not influence ranking this phase.
- **Real-repository full-vs-incremental edge equality** was not measured; equivalence evidence is fixture-level plus validate-clean refreshes.
- **Performance** numbers are single-machine wall-clock measurements; the scratch corpus is synthetic and small.
- **Benchmark** figures are regression fixtures, not generalisation or acceptance evidence; sealed Phase-3 scenarios were not re-run or tuned against.
- **Golden sets** in §5 are reconstructed regression indicators from stored Phase-3 evidence, not approved acceptance criteria.

## 11. Repository state and provenance

Two local commits (no remote, no push):

- `0704ab8` — `feat: close Phase 2.1 semantic integrity for UPI 1.3.1` (8 files, +768/−32): `upi.py`, `semantic_cs.py`, `semantic_ts.py`, `tests/test_phase2_providers.py`, `tests/test_phase21_semantic_invalidation.py` (new), `tests/README.md`, benchmark results.
- the documentation commit that adds this report (register, traceability, AGENTS/README/architecture/configuration status) — `git log` for `docs: record Phase 2.1 final closure evidence`.

LF-normalised content SHA-256 (identical to committed bytes under `.gitattributes eol=lf`):

| File | SHA-256 |
|---|---|
| `upi.py` | `666f3c5fa43a3c8001be77115d35350efd87b6181fcd13cb01e52ff36422293f` |
| `semantic_cs.py` | `23294d741312065f6ca44a6f74e15d5f18b0ecdade1b2148466594d550f27eb7` |
| `semantic_ts.py` | `46c9b631e3ee814a07a5cc23c3a71e0da6d08fde930c943e8ae515f04fa32384` |
| `tests/test_phase21_semantic_invalidation.py` | `2a8a6d5863be404a2bb8b760ab9426f59d5df0e20b120b1d795aeb89797ef44f` |
| `upi_config.json` (unchanged) | `25d71b99861bcf4ee36fc92db281e11150997d787a847675e5d0ce06c1ca73c5` |
| `AGENTS.md` | `e73ea53b8c1de1362ce03bfa20f982bbc74858db7e4bc57f0f37c0eea42f76d9` |
| `README.md` | `19e8fedc539f8650f3b458ba0a39399354da25815db640273e807c6ee6aea57f` |
| benchmark JSON | `b5070fc45508a21568275e7f43bebb25e81f608d7e509411ad2ceb73aa84e6ef` |

Evidence inputs remain in the scratch tree `.tmp/phase21/` (integration runs, provider runs, performance, reference-state capture); they are not shipped.

**Status:** `SEMANTIC ENGINE INTEGRITY — FINAL CLOSURE — PENDING PO ACCEPTANCE.`
