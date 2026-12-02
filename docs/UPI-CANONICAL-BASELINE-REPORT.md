# UPI Canonical Baseline Report (Phase 1)

**Date:** 2026-12-02 · **Status:** baseline selected and consolidated; technical verification in `UPI-ENGINE-CONSOLIDATION-REPORT.md`
**Decision:** **UPI 1.2.0 (FOPX PM lineage) is the canonical baseline.** Strategic Game 1.1.0 contributes no engine capability that 1.2.0 lacks.

---

## 1. Purpose

Phase 1 reconciles two divergent UPI implementations into one canonical engine with one neutral configuration, one canonical skill definition and a reproducible test/benchmark baseline. This report records **source selection, provenance and compatibility**, not routing acceptance.

## 2. Reference repositories (read-only)

| Repository | Path | HEAD | Relevant lineage |
|---|---|---|---|
| FOPX PM | `C:\Projects\pmo` | `29a795a7` | `47a948a7` (permission-catalog baseline), `daa64959` (integrity remediation), `5745cec1` (Phase 3 semantic intelligence) |
| Strategic Game | `C:\Projects\strategic-game` | `b8a4f1c` (`master`) | `9c3583f` (UPI absent), `3c1b4c1` (UPI v1.1 restored), `b8a4f1c` (ARCH-06 era) |

Both working trees contain uncommitted local changes (PMO `upi_config.json` +1 line; Strategic Game `upi_config.json` +86/−50 plus local docs/logs). Only `tools/upi/**` sources were read; nothing in either repository was modified, staged or committed.

## 3. Source selection

| Capability | FOPX PM 1.2.0 | Strategic Game 1.1.0 | Selected |
|---|---|---|---|
| Engine core | `upi.py` 2,368 lines | `upi.py` 1,269 lines | **PMO** (strict superset) |
| Manifest schema | `SCHEMA 2`, `GRAPH_VERSION 4` | `SCHEMA 2`, `GRAPH_VERSION 2` | **PMO** (same manifest schema; newer graph) |
| Execution-flow helper | `execution_flow.py` (weights, BFS frontier) | inline/simple | **PMO** |
| Semantic layer | C# Roslyn + TypeScript compiler providers, execution graph, confidence tiers | absent | **PMO** |
| Exact-symbol ranking / task-focused excerpts | present | present in simpler form | **PMO** |
| Hard 60% source budget, deferred-critical reporting | present | present | **PMO** |
| Critical-flow gate | present (but shipped contaminated templates) | present (empty flows) | **PMO engine + empty flows** |
| Launcher | `upi.ps1` interpreter discovery | identical launcher | **PMO** (byte-identical to SG) |
| Tests | 18 tests, PMO-coupled | byte-identical file | **PMO** (rewritten to neutral fixtures) |
| Only SG-unique code | — | `score_file` with foreign-module penalty | **Not carried**: superseded by PMO `rank_route_files`; its behaviour is retained as an issue (FLOW-02) |

**Evidence of superset, not sameness:** SG's ARCH-05/06 route results (module alias scoring, `score_file` −35 foreign-module penalty, `upi.py:1052` module gate) are all reproducible on the PMO engine, which additionally provides semantic edges, symbol-level ranges, execution completeness and graph-version refresh. SG's only engine-level improvement recorded in its reports was a configuration change (`api` aliases `"response type"`, `"producesresponsetype"`), i.e. project vocabulary, not engine behaviour.

## 4. Provenance (SHA-256 of the copied baseline)

| File | SHA-256 |
|---|---|
| `upi.py` | `e81fd685cdd76ee52fbeea78105e1e93b2ea36065189558520a6a915049db245` |
| `execution_flow.py` | `4a5a078b4adaf4e7cb640f03f38e1ed20f5636b86819bcce5d0e4fcd4c2fa7ba` |
| `execution_graph.py` | `cd527c99002cd801156201ee2d448b4515054ef126aaf1c22474b042000a59c7` |
| `semantic_cs.py` | `b4088fdaad76645130fd4a09abae359eac4a3c6789eec245a063245ea16d5af7` |
| `semantic_ts.py` | `a77caa3fc0f6c80d9bb1d981a303e18939779444d9cbfcb0222579d382606aa1` |
| `upi.ps1` | `5cfe5d6e2b157f3f450982c3f7b80d5b9224273f63a12da1674f9390f033977d` |
| `semantic/csharp/Analyzer.cs` | `717730da5a49dbe090c172714ab34b5f39a53c8304e03b8eccdbc16e9ef66ceb` |
| `semantic/csharp/Program.cs` | `aebb91b8dba5583258038c4ad4dcd0a41be58a0e78e89cd094db6bac2e12de97` |
| `semantic/csharp/SemanticAnalyzer.cs` | `0a90786bc098582f9692f4b081aa4ea271c354979703fbe884856d740fdc5b08` |
| `semantic/csharp/UpiSemantic.csproj` | `2b77c5576f9b8f32cbac3ff5168e24f6b0190cbfcd0e98e8e675581b9bdc85ae` |
| `semantic/typescript/analyze.mjs` | `4530e6474fea358f0e4117f1c15d6eaf1594d49c2b72d6c005dc2f737173919a` |
| `tests/test_upi.py` (baseline copy) | `9ffc1067e6373df4c85784337334464a5ebf6cdf60fe6e0adab972fe51e56408` (identical in SG) |
| `upi_config.json` (PMO working tree, reference only) | `ba0e236a198ffdc96e077f431d717c20b6742d695f5ae97a0e7c6dc7046da8f2` |

The table records the files as read from the PMO working tree; the consolidated repository stores LF-normalised text (`.gitattributes`), so byte-identical files differ only by line endings there. Files byte-identical to the baseline after consolidation are listed in `UPI-SOURCE-TO-FEATURE-TRACEABILITY.md`; modified files state exactly what changed.

## 5. Deliberately excluded from the canonical source

| Excluded | Reason |
|---|---|
| `graphify_provider.py` | Graphify was removed from the active path by Product Owner decision; no engine import exists. Historical evaluation remains in docs. |
| `benchmark.py`, `benchmark_flows.json` | Project-keyed cases and benchmark-derived flow templates = evaluation contamination (BENCH-01/02). |
| `acceptance_phase3/` sealed scenarios and scores | Sealed acceptance material; regression-only, not part of the engine, and must not be re-used as fresh acceptance evidence. |
| `tools/upi/upi_config.json` (PMO and SG) | App-specific vocabulary, paths, namespaces and critical flows. Replaced by the neutral default. |
| PMO/SG skill copies and rule files | Contain project examples; canonical generic SKILL.md written instead; adapters added. |
| `semantic/csharp/bin`, `obj`; caches; snapshots | Build output and generated state; reproducible. `.gitignore` covers them. |

## 6. Schema and version compatibility

- **Manifest `SCHEMA 2` unchanged** in both lineages — existing snapshots need no structural migration; a version/config-hash mismatch triggers a normal republish.
- **`GRAPH_VERSION` 2 → 4** — the canonical engine rebuilds graph edges on refresh (`graph-refresh` semantics); no snapshot rewrite is attempted in place.
- **Semantic record schema `upi-semantic/1`** — only the PMO lineage has semantic records; SG installs simply start without a semantic cache and populate on demand.
- **`ENGINE_VERSION` remains `1.2.0`** — Phase 1 is consolidation, not a release; no production version was assigned.
- Neutral configuration adds optional keys only (`semantic.csharp.project_namespaces`, `execution_graph.layer_rules`); defaults preserve the 1.2.0 behaviour when empty.

## 7. Project-specific code neutralised (summary)

| Location | Before (PMO) | After (canonical) |
|---|---|---|
| `upi.py` handoff file owner | hardcoded `apps/web-react/`, `apps/api/`, `/nexus.persistence/` | derived from `module_path_rules`, else top-level directory |
| `upi.py` handoff rules | React-data and EF-specific checks | stack-neutral checks |
| `semantic_ts.py`, `analyze.mjs` | default `app_dir = apps/web-react`; `to_file = apps/web-react/src/api/client.ts` | config-driven (default `.`); record the analysed source file |
| `Program.cs` | `+1000` for assemblies named `NEXUS.Api` | optional `--namespace-prefixes`; generic deterministic ranking |
| `SemanticAnalyzer.cs` | namespace must start with `NEXUS` | optional namespace-prefix set; empty = no constraint |
| `execution_graph.py` | `apps/web-react/`, `nexus.worker`, worker/auth layers; TS subset under `apps/web-react/` | generic extension/layer heuristics + `execution_graph.layer_rules` |

Details and residual issues: `UPI-ENGINE-ISSUE-REGISTER.md` (SEM-08, SEM-09, FLOW-*, RANK-02).

## 8. Constraints honoured

No application business-logic change, no database access, no application test change, no installed-skill modification, no project migration/deployment, no external upload, no destructive Git operation, no permission bypass, no remote push. Both reference repositories are unmodified. No comprehensive Phase 4 routing optimisation was attempted.

## 9. Baseline verdict

The canonical tree is a verifiable descendant of UPI 1.2.0 with neutralised project coupling, a neutral default configuration (empty critical flows), no Graphify dependency and no benchmark contamination. Route behaviour is intended to be unchanged for any project that supplies its own configuration; this is measured in the consolidation report.
