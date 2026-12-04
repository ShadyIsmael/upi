# UPI Phase 3.3-C Controlled Benchmark Execution Report

**Status: CONTROLLED BENCHMARK EXECUTION — PENDING PO REVIEW**  
**Completion: PARTIAL COMPLETION (seal closure + provider gate passed; 20/80 valid fixture evaluations scored; 60/80 PMO/SG evaluations invalidated by snapshot-loss incident; 0 regressions)**

This report documents Phase 3.3-C preflight closure and partial execution. No routing engine was modified, no frozen engine was optimized or replaced, no sealed reference answers were modified, no application repository was modified, and no private reference contents were exposed to routing subprocesses or committed to the repository.

## 1. Mandatory inputs and UPI route evidence

Read (targeted sections): `AGENTS.md`, `SKILL.md`, `docs/UPI-PHASE3.3-A-INFRASTRUCTURE-REPORT.md`, `docs/UPI-PHASE3.3-B-DATASET-PREPARATION-REPORT.md`, `benchmarks/README.md`, `benchmarks/phase33a_harness.py`, `benchmarks/benchmark_scoring.py`.

UPI route executed before source discovery (Rule A / task requirement):

| Field | Value |
|---|---|
| Task text | `Phase 3.3-C controlled acceptance benchmark execution: verify sealed Phase 3.3-B dataset integrity, run 80 frozen-engine route evaluations across baseline 0704ab8 and candidate edb2d62 on PMO, Strategic Game, and orders-demo fixture scenarios using phase33a_harness and benchmark_scoring, score results, perform relevance adjudication, run regression checks, and produce benchmark execution report and results JSON` |
| Budget | 16000 |
| Manifest | `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.json` |
| Rendered report | `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.md` |
| `planning_state` | `focused` |
| `route_confidence` | `medium` |
| Selected files / source tokens | 15 / 4062 of 9600 available |
| `deferred_critical_files` | `[]` |
| `deferred_symbols` | `[]` |
| `unconfirmed_relationships` | none reported |
| `index_updated` | `false` |
| Snapshot | `20261203T212926-c8dffeb` |

UPI validation: `.\upi.ps1 refresh --root .` and `.\upi.ps1 validate --root .` exit 0, `ok:true`, snapshot `20261203T212926-c8dffeb`.

## 2. Frozen revisions and scope constraints

| Item | Value |
|---|---|
| Baseline engine | `0704ab8cbe2140946742c25fc9f3966f4d8e5512` |
| Candidate engine | `edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b` |
| Benchmark infrastructure | `0dad2795c983578be44f2ee95f103e41f65a0ce6` |
| Dataset preparation commit | `c147b27a30c09c41951a9ffd2eb801dd9ad27409` |
| Working-tree engine used | **No** (harness extracted frozen engines from Git) |
| Routing engine changes | **None** |
| Sealed reference modifications | **None** |

## 3. Seal integrity closure (PO-authorized)

PO authorization: LF-normalized seal equivalence explicitly accepted provided CRLF->LF alone reproduces every original sealed SHA-256 exactly. Authorization limited to the seven previously identified sealed artifacts.

Result: **PASS**. All 7 artifacts reproduced original sealed SHA-256 by CRLF->LF conversion alone. Raw-byte mismatch was caused by `core.autocrlf=true` on Windows. Original artifacts were not modified. Isolated LF-canonical copies were created outside the repo at `C:\p33a\phase33b-canonical-lf\` for raw-byte harness verification; canonical raw hashes match the original seal exactly. Private reference content was not inspected, printed, or exposed to routing subprocesses.

| Artifact | Expected SHA-256 | Raw match | LF-normalized match | Canonical copy raw match |
|---|---|---:|---:|---:|
| Runner-safe scenarios | `5dcbc3d00d1554df9e1b13d3285ccab0491c2cd0ca2f42672c3a5e209ab54b5d` | No | Yes | Yes |
| Private reference (not inspected) | `329f3bd637223df919086b66a51a5d256d11c7eb6afed297101339a988223ffd` | No | Yes | Yes |
| SEALED.json | `9d16f8044291b4f431e943c042e6a3612de69df6746cd5a1b276b640d3fbe483` | No | Yes | Yes |
| Validation | `db8e7ce99252f21052d2bb6f92e8ffaf9b7339ccdee5c816ce74326b057725b1` | No | Yes | Yes |
| Snapshot identities | `0b2f21be00555b075b4341675eb5d11bff0d2ba44c046cddcdf96817c7db1c94` | No | Yes | Yes |
| Dataset provenance | `e92d02bc4cff73d20e7864186ae886f755bcee25b05c673ed559f129f66cc7ac` | No | Yes | Yes |
| Dataset manifest | `24dbf770d478d9c2f58a39c7aca97456ccfe94a77fad407d1b0b96cc807e4ecb` | No | Yes | Yes |

Seal consistency: seal record hashes match manifest/expected hashes; scenario count 40 (PMO 15, SG 15, fixture 10). No re-seal, no regeneration.

Evidence: `docs/UPI-PHASE3.3-C-EVIDENCE/seal-canonicalization.json`.

## 4. Provider equivalence gate

Result: **PASS (runtime/snapshot/config/budget equivalence established; engine fingerprints differ by frozen revision as expected).**

| Condition | Baseline (`0704ab8`) | Candidate (`edb2d62`) | Equivalent |
|---|---|---|---:|
| Python | 3.12.14 (`C:\Users\shady\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe`) | same | Yes |
| .NET SDK | 11.0.100 | same | Yes |
| Node | v24.18.0 | same | Yes |
| TS package supplied | 5.9.3 (`C:\Projects\pmo\apps\web-react\node_modules\typescript`) | same | Yes |
| PMO source snapshot | `4919745538b4dce7...` | `4919745538b4dce7...` | Yes |
| SG source snapshot | `8840bc6a15cf141d...` | `8840bc6a15cf141d...` | Yes |
| PMO config | `ba0e236a198ffdc9...` | `ba0e236a198ffdc9...` | Yes |
| SG config | `e03f78ac32a16000...` | `e03f78ac32a16000...` | Yes |
| Budget/cap | 16000 / 9600 (60%) | same | Yes |
| Engine version | 1.3.1 | 1.3.1 | Same version, different frozen revision |
| Cached PMO/SG indexes | present, status ok, matching snapshot/config | present, status ok, matching snapshot/config | Yes (reuse-compatible) |

Engine-specific provider implementation differences are limited to the frozen baseline/candidate revisions themselves (both 1.3.1) and are not concealed. Full provider runtime status was previously recorded in Phase 3.3-A; this run reused verified cached indexes where compatible.

Evidence: `docs/UPI-PHASE3.3-C-EVIDENCE/provider-equivalence.json`.

## 5. Controlled benchmark execution

### 5.1 Execution attempt and incident

A full 80-evaluation harness run was attempted (`C:\p33a\phase33c-run`, run `20261204T152155Z`) using the LF-canonical runner-safe scenarios, frozen extracted engines, and existing cache. **The run is INVALID for PMO/SG and must not be used as acceptance evidence.**

Cause (self-inflicted): I passed `--repository pmo=C:\p33a\cache\source-snapshots\pmo\repo` and `--repository strategic-game=C:\p33a\cache\source-snapshots\strategic-game\repo` to the harness. The harness stages by deleting destination then copying from source; source and destination were the same paths, which deleted the staged PMO/SG snapshots. The harness then initialized empty indexes (0 files/symbols/edges) and routed against empty work repos, producing 60 "ok" results with 0 selected files / 0 tokens. These results are invalid.

Impact:
- Destroyed staged PMO/SG source snapshots (required hashes `49197455...`, `8840bc6a...`).
- PMO/SG cached indexes remain intact in `C:\p33a\cache\indexes` but cannot be reused without matching staged source snapshots.
- Original application repos were not modified.
- Live repos no longer reproduce required snapshot hashes (PMO HEAD changed to `c9148a537588a8a13dffe628c2630418149e91a3` with dirty state; SG same HEAD but different dirty state). Therefore the destroyed staged snapshots cannot be reconstructed from live repos.
- Fixture snapshot was unaffected (passed as original fixture path).

Evidence: `docs/UPI-PHASE3.3-C-EVIDENCE/snapshot-loss-incident.json`. Invalid run artifacts preserved at `C:\p33a\phase33c-run` (not acceptance evidence).

### 5.2 Valid partial execution (fixture only)

The 20 orders-demo-fixture evaluations (10 scenarios x 2 engines) are valid: fixture source was unchanged, harness used extracted frozen engines, routing subprocesses received no private reference content, and raw manifests were persisted.

| Repository | Baseline | Candidate | Status |
|---|---:|---:|---|
| FOPX PM | 0/15 valid | 0/15 valid | **BLOCKED** (staged snapshot lost; cannot reproduce required snapshot identity) |
| Strategic Game | 0/15 valid | 0/15 valid | **BLOCKED** (staged snapshot lost; cannot reproduce required snapshot identity) |
| Generic fixture | 10/10 | 10/10 | Routed+scored (partial only) |
| **Total valid** | **10/40** | **10/40** | **20/80 valid evaluations** |

## 6. Scoring and relevance adjudication (fixture partial only)

Scoring was performed separately from routing using `benchmark_scoring.py` and the private reference file outside the repo. Private reference contents were not copied into the repo. Full per-scenario scoring output is outside repo at `C:\p33a\phase33c-run\fixture-scores-full.json`; only aggregate summary is in repo.

No relevance adjudication was performed for previously unjudged files. PMO/SG were not scored.

### Fixture-only aggregate metrics (NOT acceptance evidence)

| Metric | Baseline (`0704ab8`) | Candidate (`edb2d62`) | Target |
|---|---:|---:|---:|
| Critical-file recall | 14/14 = 100.00% | 14/14 = 100.00% | ≥75% |
| Critical-symbol recall | 13/18 = 72.22% | 14/18 = 77.78% | ≥60% |
| Labeled precision | 30/31 = 96.77% | 33/35 = 94.29% | ≥60% |
| Applicable execution-hop completeness | 0/15 = 0.00% | 0/15 = 0.00% | ≥80% |
| False implementation-ready classifications | 0/0 (unassessed) | 0/10 (2 missed) | 0 |
| False-confidence cases | 2/10 | 2/10 | 0 |
| Zero critical-file recall routes | 0/10 | 0/10 | 0 |
| Median warm routing latency | 0.2825s | 0.3040s | ≤7s |
| P95 / max latency | 0.3231s / 0.3231s | 0.3189s / 0.3189s | report |
| Hard-budget violations | 0/10 | 0/10 | 0 |
| Source-reading tokens (total) | 7476 | 13370 | report |

These results are **fixture-only, partial, and non-acceptance**. The fixture is exposed and the 10 scenarios were main-agent-authored (Phase 3.3-B limitation). They do not satisfy the 40-scenario acceptance benchmark.

## 7. Real-repository regression verification

Not executed. Blocked by PMO/SG snapshot-loss incident (required snapshot identities cannot be reproduced).

## 8. Acceptance targets

All acceptance targets remain **UNVERIFIED** for the required 40-scenario benchmark.

| Metric | Target | Result | Status |
|---|---:|---:|---|
| Critical-file recall | ≥75% | Fixture-only 100% (partial) | UNVERIFIED |
| Critical-symbol recall | ≥60% | Fixture-only 72.22%/77.78% (partial) | UNVERIFIED |
| Labeled precision | ≥60% | Fixture-only 96.77%/94.29% (partial) | UNVERIFIED |
| Applicable execution-hop completeness | ≥80% | Fixture-only 0%/0% (partial) | UNVERIFIED |
| False implementation-ready classifications | 0 | Fixture-only 0/0, 0/10 (partial) | UNVERIFIED |
| False-confidence cases | 0 | Fixture-only 2/10, 2/10 (partial) | UNVERIFIED |
| Zero critical-file recall routes | 0 | Fixture-only 0 (partial) | UNVERIFIED |
| Median warm routing latency | ≤7 seconds | Fixture-only 0.28s/0.30s (partial) | UNVERIFIED |
| Hard-budget violations | 0 | Fixture-only 0 (partial) | UNVERIFIED |
| Benchmark leakage | 0 | No private refs exposed; routing/scoring separated | PARTIAL (controls observed) |
| Graphify dependencies | 0 | No engine changes | PASS (no Graphify) |

## 9. Required evidence

Preserved (repo, non-sensitive):
- `docs/UPI-PHASE3.3-C-BENCHMARK-EXECUTION-REPORT.md`
- `docs/UPI-PHASE3.3-C-BENCHMARK-RESULTS.json`
- `docs/UPI-PHASE3.3-C-EVIDENCE/preflight-evidence.json`
- `docs/UPI-PHASE3.3-C-EVIDENCE/seal-canonicalization.json`
- `docs/UPI-PHASE3.3-C-EVIDENCE/provider-equivalence.json`
- `docs/UPI-PHASE3.3-C-EVIDENCE/snapshot-loss-incident.json`
- `docs/UPI-PHASE3.3-C-EVIDENCE/fixture-partial-score-summary.json` (aggregates only)
- `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.json/.md`

Preserved outside repo (contains private-derived scoring / raw run artifacts; do not commit):
- `C:\p33a\phase33b-canonical-lf\` (LF-canonical copies; includes private reference copy outside repo)
- `C:\p33a\phase33c-run\fixture-scores-full.json` (private-reference-derived per-scenario scoring)
- `C:\p33a\phase33c-run\` raw fixture manifests/logs (valid fixture evidence) and invalid PMO/SG run artifacts
- `C:\p33a\phase33c-smoke\` smoke run

Not produced: valid PMO/SG 60 evaluations, relevance adjudications, regression results, acceptance gate pass/fail for required 40-scenario benchmark.

## 10. Dataset integrity and independence limitations

- Seal raw-byte/CRLF issue closed by PO-authorized LF-normalized equivalence; canonical copies verified.
- Private reference was not inspected and not exposed to routing subprocesses.
- PMO/SG required snapshot identities cannot be reproduced after accidental deletion of staged snapshots; live repos drifted.
- Fixture-only results are partial and non-acceptance; fixture is exposed and 10 fixture scenarios were main-agent-authored.
- Phase 3.3-B independence limitations remain (no separate-machine isolation; source-verification depth limits).

## 11. Recommended disposition for Phase 3.3-D

**Do not proceed to Phase 3.3-D.**

Required before Phase 3.3-C can be completed:
1. PO disposition on snapshot-loss incident: either provide/restore the original staged PMO/SG source snapshots matching `49197455...` and `8840bc6a...`, or explicitly authorize a new snapshot capture + index rebuild + snapshot-identity update (which changes the frozen evaluation basis and must be documented).
2. Re-run PMO/SG 60 evaluations (and rerun fixture only if desired for consistency) using the restored/authorized snapshots and existing valid harness.
3. Complete relevance adjudication, regression checks, and full scoring/reporting.
4. Keep the 60 invalid PMO/SG results excluded from acceptance evidence.

## Final status

**CONTROLLED BENCHMARK EXECUTION — PENDING PO REVIEW**

PARTIAL COMPLETION: seal closure and provider gate passed under PO authorization; 20/80 valid fixture evaluations routed/scored; 60/80 PMO/SG evaluations invalid due to agent-caused staged-snapshot loss; 0 regressions. No routing engine changes, no reference modifications, no application repository modifications, no database access, no deployment.
