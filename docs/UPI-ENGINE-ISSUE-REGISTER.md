# UPI Engine Issue Register

**Date:** 2026-12-03 · **Baseline:** UPI 1.2.0 Phase-1 consolidation; current engine **1.3.0** (SCHEMA 2, GRAPH_VERSION 5) after Phase 2
**Status of entries:** all findings below were reported in the source repositories or measured during Phase 1/Phase 2 verification. Line numbers refer to the pre-consolidation 1.2.0 baseline (`pmo/tools/upi`) unless marked otherwise; they are evidence pointers, not guarantees against the current tree.

**Severity:** S1 = wrong or misleading routing outcome · S2 = reduced recall/precision or confidence error · S3 = operability/portability/reporting defect.

**Status vocabulary:** `OPEN` — still present, no approved fix · `MITIGATED-CONFIG` — neutralisable per project via configuration · `FIXED-PHASE1` — neutralised in this consolidation without semantic change · `FIXED-PHASE2` — resolved and regression-tested in engine 1.3.0 · `PARTIAL-PHASE2` — improved and regression-tested, but a documented residual remains · `ACCEPTED-LIMITATION` — documented, by design or out of scope · `POLICY` — requires Product Owner decision.

Phase 2 evidence lives in `docs/UPI-PHASE2-SEMANTIC-INTEGRITY-REPORT.md`, `docs/UPI-SEMANTIC-PROVIDER-VERIFICATION.md`, `docs/UPI-EXECUTION-GRAPH-VERIFICATION.md`, `docs/UPI-INDEX-INTEGRITY-REPORT.md` and the machine-readable `docs/UPI-PHASE2-VERIFICATION-RESULTS.json`.

---

## A. Semantic providers and execution graph

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| SEM-01 | S3 | C# semantic provider requires .NET SDK 10 and a NuGet restore to build `semantic/csharp` (Microsoft.CodeAnalysis.CSharp 4.14.0) on first use. | `UpiSemantic.csproj` (net10.0, PackageReference), `semantic_cs.py` `build_if_missing` flow. | No dotnet/SDK or offline host silently degrades to heuristic-only edges. | FIXED-PHASE2 — provider genuinely builds and executes (verified: .NET SDK 11.0.100, 21/21 eligible files, 69 edges / 66 compiler-confirmed); absence now degrades with an explicit `dotnet-missing` diagnostic and recovers to the full edge set when dotnet returns |
| SEM-02 | S3 | TypeScript provider requires Node 24 and the analysed app's installed `typescript` package; whole-program analysis is slow (~13 s per batch) and batch-cached by content hash. | `semantic/typescript/analyze.mjs`, `semantic_ts.py`. | Frontend symbols absent when the app has no local TypeScript install. | PARTIAL-PHASE2 — status is now accurate (`installed` yes, `available` no, `degradation.kind=typescript-missing`, remediation text); the provider still cannot produce edges without the app's own `typescript` package |
| SEM-03 | S2 | Semantic cache keyed by content sha can lag semantic changes in *dependencies* of an unchanged file until that file is re-analysed. | `docs/architecture/semantic-cache/<provider>/<sha256>.json`, `semantic_*.py` FRESH_STATUSES. | Stale cross-file relations until touched file changes. | PARTIAL-PHASE2 — deleted/renamed sources, sha mismatches, provider-version incompatibilities and config-fingerprint changes are now detected and purged/backfilled; dependency-only staleness of an unchanged file remains by content-key design |
| SEM-04 | S2 | Files whose compilation has diagnostics degrade to `partial` records, reducing resolved edges without failing the run. | `semantic_csharp` status handling. | Recall silently lower for broken/unbuildable projects. | ACCEPTED-LIMITATION — now surfaced as classified `analyzer-limitation`/`partial-compilation` unresolved facts in validate and route, not silent |
| SEM-05 | S1 | Dynamic dispatch, reflection, unresolved aliases and cross-assembly calls without source are recorded as unresolved, never as edges. | `semantic_unresolved.jsonl`, analyzer `unresolved[]`. | Some real execution paths are invisible; no guessing is done (by design). | PARTIAL-PHASE2 — unresolved facts are classified (external-dependency, dynamic-reference, unsupported-syntax, analyzer-limitation, missing-symbol, stale-data, genuine-defect) and reported; they are still never promoted to edges |
| SEM-06 | S1 | Runtime DI resolution is not proven: `DI_REGISTERS`, ctor `INJECTS_INTO` and interface implementations are static facts, not runtime wiring. | Phase 3 report §3 "Runtime DI resolution is not proven". | `SERVICE_TO_REPOSITORY`-class paths may differ from deployed behaviour. | OPEN |
| SEM-07 | S2 | Per-route semantic edges are relevance-ranked and capped (`semantic.max_semantic_edges_per_route`, default 20,000). | `upi.py` route semantic merge; Phase 3 report intermediate runs. | Low-relevance graph neighbourhoods are dropped before routing. | OPEN |
| SEM-08 | S2 | Cross-layer synthesis previously hardcoded project paths (`apps/web-react/`, `nexus.worker`, worker/auth layers) and a `NEXUS` namespace/assembly preference, biasing analysis toward one product. | `execution_graph.flow_layer`, `_language_subset`; `Program.cs` (+1000 NEXUS.Api), `SemanticAnalyzer.cs` `ns.StartsWith("NEXUS")`. | Non-NEXUS projects receive skewed layer assignment/assembly choice. | FIXED-PHASE1 (config-driven `layer_rules`, `project_namespaces`; empty = neutral) |
| SEM-09 | S2 | TypeScript `FETCHES_ENDPOINT` records previously attributed `api.*` client calls to a hardcoded `.../src/api/client.ts`, not the analysing file. | `analyze.mjs` `to_file` emission. | Endpoint evidence could point at the wrong file. | FIXED-PHASE1 (emit analysed source path) |
| SEM-10 | S2 | Frontend→controller bridge (`API_CLIENT_TO_ENDPOINT`) only matches literal method+path; `${...}` templates and empty `{}` placeholders needed explicit normalisation. | Phase 3 report §2 (386 synthesized edges after fix). | Unresolved template URLs never bridge to controller actions. | PARTIAL-PHASE2 — endpoint matching is segment-aware with literal-segment preference, template/placeholder normalisation and HTTP-method matching (`execution_graph._endpoint_matches`), covered by `tests/test_phase2_execution_graph.py`; the sealed Phase-3 386-edge count was not re-benchmarked (harness not re-run on the reference repos) |
| SEM-11 | S1 | The router had no production-reachability evidence: a rendered component chain and an exported-but-unrendered file were indistinguishable to the caller. | FOPX regression: `ProjectHeader → ChangePhaseSettings` vs previously selected inactive `ProjectPhaseGateSideSheet.tsx`. | Inactive UI files could be selected as relevant context. | FIXED-PHASE2 — `reachability.py` classifies entry points, route registrations, active/lazy/test-only/retired components and shared dependencies; `route` manifests carry a labelled `upi-reachability/1` block with `runtime_proven: false` |
| SEM-12 | S2 | `REFERENCES_TYPE` token evidence can connect same-layer or unrelated files, adding graph noise that reachability and flow expansion must then filter. | `execution_graph` heuristic edges; observed in the merged relation mix. | Extra context hops that carry no layer information. | OPEN — explicitly prevented from fabricating cross-layer hops across unrelated types (`test_type_reference_does_not_bridge_unrelated_type`), but the edge itself is still emitted |

## B. Execution flow and reachability

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| FLOW-01 | S1 | Module selection is decided by the longest normalised alias that is a substring of the normalised task; ties break alphabetically. A one-character alias margin flips the primary module and therefore the entire selected set. | `upi.py` `determine_module`/`score_file`; Strategic Game ARCH-06 §3.1 (R1: "api contract" 11 vs "controller" 10). | One vocabulary gap misroutes a whole task class. | MITIGATED-CONFIG (add aliases) |
| FLOW-02 | S1 | The hard primary-module gate discards files owned by other modules even when the task names them, and foreign-module files carry a −35 score penalty. | `upi.py` route module filter; ARCH-06 §7.1 (controller recall 0/3 for a task naming three controllers). | Cross-module tasks never get their named symbols. | OPEN (engine change required) |
| FLOW-03 | S2 | Dependency awareness (`dependency_awareness_only`) never adds files to the selection; the awareness list is capped (30 entries). | `upi.py` route awareness block; ARCH-06 §7.1. | Reachable context beyond the cap is invisible in the manifest. | OPEN |
| FLOW-04 | S2 | `docs/` is excluded from indexing by default, so governance/architecture tasks route by alias into code modules. | `excluded_directories`; ARCH-05 §9.6 / ARCH-06 §7.3. | Documentation-heavy tasks select code. | MITIGATED-CONFIG (project can index docs) |
| FLOW-05 | S2 | Execution-flow discovery is a bounded BFS over the heuristic graph with relation weights; it returns a frontier, not a proof of reachability. | `execution_flow.discover`, `ROUTE_RELATION_WEIGHT`. | "Reachable" in a manifest means inferred, not verified. | ACCEPTED-LIMITATION |

## C. Ranking and context selection

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| RANK-01 | S1 | Generated artefacts can outrank hand-written source inside a module (e.g. a 14,568-token `openapi.json` scored 96 vs 77/73 for source files). | ARCH-06 §3.1 step 3. | Huge generated files win the ranking; combined with RANK-02 they either overflow (1.1.0) or leave the task without source (1.2.0). | MITIGATED-CONFIG (path rules/aliases; no ranking weights exist in schema) |
| RANK-02 | S1 | Oversized candidates: in the 1.1.0 lineage the first candidate was always admitted even beyond the source cap; in the 1.2.0 lineage a non-critical candidate over the remaining cap is skipped whole (`continue`), with only critical files truncated by `fit_ranges_to_budget`. | 1.1.0: Strategic Game ARCH-06 §3.1 step 4 (~line 1092). 1.2.0: route selection loop (`upi.py` ~2122–2129) records `source-budget-exceeded` for semantic symbols and continues. | Either way a single oversized, high-ranked file cannot be consumed as a useful excerpt: 1.1.0 overflows the budget; 1.2.0 yields zero source for that task. | OPEN (partially improved in 1.2.0; excerpting oversized non-critical files remains unimplemented) |
| RANK-03 | S2 | No ranking/weight configuration is exposed; file scores and budget admission are engine constants. | No `ranking` key in config schema; ARCH-06 §4. | Projects cannot tune ranking without engine edits. | OPEN |
| RANK-04 | S2 | Exact-symbol and task-focused excerpt selection exist (`explicit_symbol_mentions`, `task_focused_ranges`, IDF-weighted `rank_route_files`, `fit_ranges_to_budget`), but they operate only on files that pass the module gate. | `upi.py` ranking functions. | Good precision cannot recover files removed upstream. | ACCEPTED-LIMITATION |
| RANK-05 | S2 | Four of 34 sealed routes still reported `focused` with critical-file recall <50% (Phase 3 v4; down from 10 at baseline). | Phase 3 report §2. | Confidence label can overstate recall. | OPEN |

## D. Confidence and reporting

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| CONF-01 | S2 | `needs-targeted-discovery` is emitted for any whole-module fallback (all files low-confidence), so a legitimate fallback set is labelled as if discovery had failed. | `upi.py` planning_state derivation; ARCH-06 §3.2/§7.4. | Planning label is technically honest but easily misread. | ACCEPTED-LIMITATION |
| CONF-02 | S2 | Most C# edges are `inferred-*`; only imports/TS static imports are `verified-static-import`. | `graph_edges`, evidence kinds. | Handoff evidence strength varies and is labelled per edge. | ACCEPTED-LIMITATION |
| CONF-03 | S3 | Token counts are `estimated:chars/3.5` when `tiktoken` is unavailable. | tokenizer config/manifest. | Budget numbers are approximations. | ACCEPTED-LIMITATION |
| CONF-04 | S3 | Snapshots are stamped in UTC and can carry the previous local date. | Snapshot naming. | Cosmetic mismatch with local date. | ACCEPTED-LIMITATION |
| CONF-05 | S3 | Generated `INDEX.md` prints `python tools/upi/upi.py …`, which is wrong on hosts with broken Store aliases; editing generated files is futile (overwritten next init). | Generated artifact; Strategic Game report §11.3. | Operators must use `.\upi.ps1`; documentation must say so. | FIXED-PHASE1 (AGENTS.md/SKILL.md document the launcher; generated content untouched) |

## E. Index integrity

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| IDX-01 | S3 | Manifest gates on ENGINE_VERSION/SCHEMA/GRAPH_VERSION/config_sha256; any mismatch forces republish (reparse or graph rebuild). | `publish`, `scan`, `config_hash`. | Correct but can surprise operators after engine upgrades; documented modes required. | ACCEPTED-LIMITATION |
| IDX-02 | S3 | `config_hash` covers index-affecting keys only; routing-only config changes do not reparse. | `config_hash` key list. | Correct behaviour, needs documentation. | FIXED-PHASE1 (configuration reference documents it) |
| IDX-03 | S3 | Snapshot publication switches `CURRENT.json` only after validation; intermediate snapshots are retained. | `publish`. | Safe, but grows disk usage over time. | ACCEPTED-LIMITATION |
| IDX-04 | S3 | Symlinks/reparse points and secrets/appsettings/lock/generated suffixes are excluded by `is_safe_file`/`list_source`. | Engine source. | Prevents secret leakage and loops; occasionally hides intentional fixtures. | ACCEPTED-LIMITATION |
| IDX-05 | S3 | Only `tools/upi/upi_config.json` is excluded from indexing; engine source is indexed when present in the project. | `is_safe_file`. | Historical behaviour; in this canonical repo the engine sits at root and is not a routing target. | ACCEPTED-LIMITATION |
| IDX-06 | S1 | `providers_available` was derived from configuration intent, so a disabled or never-executed provider could be advertised, and a genuinely executed one could be reported as unavailable while its edges existed. | Phase-2 discovery; `semantic.providers_available` in generated `INDEX.md`. | Operator cannot tell whether semantic evidence is real. | FIXED-PHASE2 — availability derives from loaded fresh records and reported provider status (`availability_basis: provider-status`); regression: `tests/test_phase2_verification.py::test_providers_available_reflects_loaded_csharp_records` |
| IDX-07 | S1 | Deleting a source left its cached semantic record and its edges in the snapshot until a full rescan. | Phase-2 discovery: incremental refresh kept orphaned cache files. | Stale relationship survives incremental refresh. | FIXED-PHASE2 — cache audit purges orphaned/stale/incompatible records after every scan; regression: `test_deleted_source_leaves_no_semantic_edge_and_purges_record` |
| IDX-08 | S2 | Full scan and incremental refresh could disagree on the semantic edge set for the same final tree. | Phase-2 discovery (backfill ordering vs incremental invalidation). | "Equivalent index" claim was unproven. | FIXED-PHASE2 — regression: `test_full_and_incremental_index_agree_on_semantic_edges` (identical edge tuples) |
| IDX-09 | S3 | A structurally valid index was presented without separating it from semantic coverage or execution-path completeness. | Phase-2 discovery: `validate` reported only structural consistency. | A green index could be misread as complete semantic knowledge. | FIXED-PHASE2 — `validate` emits `structural_integrity` and `semantic_coverage` blocks; `semantic_complete`/`execution_path_complete` are always explicit booleans, never inferred |
| IDX-10 | S3 | Scratch directories named `.tmp/` were not excluded by the shipped configuration (only `tmp`/`temp`), so agent scratch trees could be indexed. | Phase-2 integration finding. | Transient artefacts enter the index and skew routing. | FIXED-PHASE2 — `.tmp` added to `excluded_directories` in the shipped config |

## F. Benchmark and evaluation integrity

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| BENCH-01 | S1 | The PMO 1.1/1.2 configuration shipped `critical_flows` templates keyed to benchmark task phrases (11 flows enumerating ordered file paths, aligned with 11 benchmark cases). Reported 98.1% recall / 100% precision is **contaminated and unverified**. | Phase 2 report §"UPI Phase 2 preflight"; config inspection. | Cannot establish blind generalisation; must not be cited as acceptance evidence. | FIXED-PHASE1 (default config ships `critical_flows: {}`; contaminated templates excluded) |
| BENCH-02 | S1 | `benchmark.py` CASES are project-keyed and `benchmark_flows.json` encodes the same flows; both are evaluation-only artefacts, not engine behaviour. | `benchmark.py` (~334 lines), `benchmark_flows.json`. | Shipping them would re-import contamination. | FIXED-PHASE1 (excluded from canonical source; historical reports preserved) |
| BENCH-03 | — | Independent blinded Phase 2 result: UPI 75.5% recall / 48.8% precision overall; on 10 unseen tasks 53.4% / 30.1% (Graphify-broad 63.8% / 5.5%; untruncated 67.2% recall at ~2% precision). | `UPI-PHASE2-GRAPHIFY-EVALUATION-REPORT-2026-11-30.md`. | Honest baseline for unseen-task performance. | REFERENCE |
| BENCH-04 | — | Phase 3 semantic v4, same sealed 34 scenarios: 61.7% file recall / 49.3% symbol recall / 33.3% precision; targets 75/60/60 **not met**; hop completeness 59.4%; budget violations 0; zero-recall routes 0. | `UPI-PHASE3-DEEP-CODE-INTELLIGENCE-REPORT.md`. | Semantic infrastructure improves recall but does not reach acceptance targets. | OPEN |
| BENCH-05 | S2 | Sealed acceptance scenarios exist for regression only (`acceptance_phase3/`, SEALED.json hash lock); exposed scenarios must not be reused as fresh acceptance evidence. | Phase 3 report §1/§2. | Prevents re-tuning against the same set. | POLICY |
| BENCH-06 | S3 | A Phase 2 environment run showed a uniform ~3× latency slowdown across all routes (machine-level), so 14.5 s median was not an engine regression; engine warm median remains ~3.1 s. | Phase 3 report §2. | Benchmark numbers need environment qualification. | ACCEPTED-LIMITATION |
| BENCH-07 | S2 | The neutral harness's `retrieval_sha256` hashes a payload that includes `engine_sha256`, so any engine edit changes the hash even when every routing decision is identical. | `benchmarks/run_benchmark.py` `retrieval_payload`/`runtime`. | Hash equality is the wrong check for "routing unchanged"; compare per-scenario rows. | ACCEPTED-LIMITATION — Phase 2 compared scenario rows (identical: 26/26 recall, 48 selected, 2609 tokens); see `UPI-PHASE2-SEMANTIC-INTEGRITY-REPORT.md` |

## G. Configuration and governance

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| CFG-01 | S1 | Both reference repositories carry project-specific configs (NEXUS paths/namespaces, Arabic aliases, two flow templates; Strategic Game modules/paths) — these must never become universal defaults. | `pmo/tools/upi/upi_config.json`, `strategic-game/tools/upi/upi_config.json`. | Cross-project misrouting and contamination. | FIXED-PHASE1 (neutral default config, project configs isolated) |
| CFG-02 | S1 | `critical_flows` may only be populated with Product-Owner-approved flows; unapproved flows make `critical_path_coverage` meaningful but invent requirements. | Strategic Game report §11.1; Phase 2/3 findings. | Governance risk. | POLICY (default stays `{}`) |
| CFG-03 | S3 | Working-tree configs differed from committed HEAD in both reference repos (PMO +1 line, SG +86/−50), making "the committed config" ambiguous. | `git diff` during Phase 1 source verification. | Baseline provenance must be stated explicitly. | DOCUMENTED (see baseline report) |
| CFG-04 | S3 | Config schema was implicit: keys only discoverable from `load_config` setdefaults and engine reads; no schema file existed. | Engine source. | Misconfiguration is silent. | FIXED-PHASE1 (`config/upi_config.schema.json` + reference doc) |
| CFG-05 | S2 | Tests are coupled to the PMO project: they copy the PMO config and assert on `projects` aliases and two PMO critical-flow templates. | `tests/test_upi.py`. | Cannot run against a neutral canonical engine unchanged. | FIXED-PHASE1 (test-local neutral config with test-only flows; see tests/README) |
| CFG-06 | S3 | The Phase 2 brief cites a "UPI 1.2.0 FOPX PM Integration Findings" document that does not exist under that title in either reference repository. | Repository search 2026-12-02. | Evidence reference is unresolvable; results derived from the nearest Phase-3 report must be labelled as such. | DOCUMENTED — nearest evidence used: `pmo/docs/architecture/UPI-PHASE3-DEEP-CODE-INTELLIGENCE-REPORT.md`; no content was invented |

## H. Portability and operability

| ID | Sev | Finding | Evidence | Impact | Status |
|---|---|---|---|---|---|
| OPS-01 | S3 | On the reference Windows host, `python`/`python3` resolve to Microsoft Store stubs and `py.exe` is absent; `upi.ps1` discovers a usable 3.12 interpreter by probing and skipping `\WindowsApps\`. | `upi.ps1`; Task 14.01A §2. | Bare `python tools/upi/upi.py` fails; launcher is mandatory. | ACCEPTED-LIMITATION (documented) |
| OPS-02 | S3 | Runtime skill discovery may lag installation until a new session starts. | Task 14.01A §4; Phase 2 report. | New installs appear unavailable briefly. | ACCEPTED-LIMITATION |
| OPS-03 | S3 | Adapters for different runtimes (Codex/.agents, OpenCode, Cursor, Kilo) can drift from the canonical SKILL.md. | Duplicated SKILL copies in both reference repos (byte-identical only by maintenance). | Divergent instructions over time. | MITIGATED-PHASE1 (thin adapters pointing at canonical SKILL.md) |
| OPS-04 | S3 | No packaging/installer exists; deployment is manual copying, which Phase 1 explicitly did not perform. | Phase 0 bootstrap report. | Each target runtime needs a copy step. | OPEN (future phase) |
| OPS-05 | S3 | Graphify integration was evaluated (Phase 2 hybrid) but removed from the active path by Product Owner decision; only its provider file and benchmark harness references remained. | Phase 3 report §1; Phase 2 report. | Latent dependency/import risk. | FIXED-PHASE1 (provider and harness references excluded; historical evaluation docs retained) |
| OPS-06 | S3 | During the Phase 2 session, architecture artifacts under `pmo/docs/architecture/` (task-scopes, snapshots, `CURRENT.json`) changed mtime. None contains this session's task text and one predates the session; both reference repositories kept their HEADs. | `grep` over the changed artifacts; `git rev-parse HEAD` in both repos. | Unexplained write activity in a repo declared read-only. | DOCUMENTED — attributed to concurrent user sessions; no artifact was deleted or modified by this session; operator confirmation requested |
| OPS-07 | S3 | Subagent reports can be lost after a provider "fetch failed" even though their file edits landed, so agent-authored evidence must be re-verified from the tree and tests. | Phase 2 (Agents 1 and 2). | Report completeness risk. | DOCUMENTED — integration re-ran compilation/tests and captured independent evidence in this register |

---

## Change log

| Date | Change |
|---|---|
| 2026-12-02 | Register created during Phase 1 consolidation. All Phase 2/3, ARCH-05/06 and Task 14.01A findings carried forward. |
| 2026-12-03 | Phase 2 update (engine 1.3.0, graph 5): SEM-01 resolved with real provider execution; SEM-02/03/05/10 moved to PARTIAL-PHASE2 with residuals; SEM-11 (reachability evidence), IDX-06..IDX-10, BENCH-07, CFG-06, OPS-06 and OPS-07 added. No entry was closed on the strength of a claimed-but-unobserved result. |
