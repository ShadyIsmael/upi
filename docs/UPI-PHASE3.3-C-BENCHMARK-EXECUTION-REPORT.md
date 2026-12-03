# UPI Phase 3.3-C Controlled Benchmark Execution Report

**Status: CONTROLLED BENCHMARK EXECUTION — PENDING PO REVIEW**  
**Completion: PARTIAL COMPLETION (preflight blocker; 0/80 acceptance evaluations executed)**

This report documents Phase 3.3-C preflight and execution disposition. No routing engine was modified, no frozen engine was optimized or replaced, no sealed reference answers were modified, no application repository was modified, and no acceptance scenarios were executed because a preflight material integrity failure was detected and reported as a blocker.

## 1. Mandatory inputs and UPI route evidence

Read (targeted sections as required): `AGENTS.md`, `SKILL.md`, `docs/UPI-PHASE3.3-A-INFRASTRUCTURE-REPORT.md`, `docs/UPI-PHASE3.3-B-DATASET-PREPARATION-REPORT.md`, `benchmarks/README.md`, `benchmarks/phase33a_harness.py`, `benchmarks/benchmark_scoring.py`.

UPI route executed before source discovery (Rule A / task requirement):

| Field | Value |
|---|---|
| Task text | `Phase 3.3-C controlled acceptance benchmark execution: verify sealed Phase 3.3-B dataset integrity, run 80 frozen-engine route evaluations across baseline 0704ab8 and candidate edb2d62 on PMO, Strategic Game, and orders-demo fixture scenarios using phase33a_harness and benchmark_scoring, score results, perform relevance adjudication, run regression checks, and produce benchmark execution report and results JSON` |
| Budget | 16000 |
| Manifest | `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.json` |
| Rendered report | `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.md` |
| `planning_state` | `focused` |
| `route_confidence` | `medium` |
| Selected files / symbols | 15 selected files / 4062 source-reading tokens of 9600 available |
| `deferred_critical_files` | `[]` |
| `deferred_symbols` | `[]` |
| `unconfirmed_relationships` | `[]` (none reported in manifest tail) |
| `index_updated` | `false` |
| Snapshot | `20261203T212926-c8dffeb` |

UPI validation before task work: `.\upi.ps1 refresh --root .` and `.\upi.ps1 validate --root .` completed with `ok: true`, exit 0, snapshot `20261203T212926-c8dffeb` (64 files, 775 symbols, 178 edges). Semantic coverage is separately reported as incomplete by the index; structural integrity was OK.

## 2. Frozen revisions and scope constraints

| Item | Value |
|---|---|
| Baseline engine | `0704ab8cbe2140946742c25fc9f3966f4d8e5512` (verified by `git rev-parse`) |
| Candidate engine | `edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b` (verified by `git rev-parse`) |
| Benchmark infrastructure | `0dad2795c983578be44f2ee95f103e41f65a0ce6` (verified by `git rev-parse`) |
| Dataset preparation commit | `c147b27a30c09c41951a9ffd2eb801dd9ad27409` |
| Working-tree engine used for benchmark | **No** (no benchmark executed) |
| Routing engine changes | **None** |
| Sealed reference modifications | **None** |

## 3. Preflight and dataset integrity

### 3.1 Artifact hash verification (BLOCKER)

The task provided expected SHA-256 hashes for sealed artifacts. Raw on-disk byte hashes **did not match** the expected values. LF-normalized hashes (`CRLF -> LF`, computed in memory; private reference content was not inspected or printed) **matched all expected values exactly**. The workspace has `core.autocrlf=true`, which explains CRLF conversion for git-tracked files; the sealed private files in `C:\p33a\phase33b-sealed` also have CRLF bytes on disk. This is a line-ending normalization discrepancy, but the task states: "If a material integrity failure is discovered, stop before executing acceptance scenarios and report the blocker." Execution was stopped before any acceptance scenario.

| Artifact | Expected SHA-256 | Raw on-disk SHA-256 | Raw match | LF-normalized SHA-256 | LF match |
|---|---|---|---:|---|---:|
| Runner-safe scenarios (`benchmarks/phase33b/phase33b-runner-safe-scenarios.json`) | `5dcbc3d00d1554df9e1b13d3285ccab0491c2cd0ca2f42672c3a5e209ab54b5d` | `47f7c718d7782a41340098f49481a697f6d5f7d5ef6542f6f125030466e744f0` | No | `5dcbc3d00d1554df9e1b13d3285ccab0491c2cd0ca2f42672c3a5e209ab54b5d` | Yes |
| Private reference (`C:\p33a\phase33b-sealed\references\phase33b-private-reference.json`) | `329f3bd637223df919086b66a51a5d256d11c7eb6afed297101339a988223ffd` | `066330a91e2ef801e786bd3f7a065daf0ff6517e33a85a1d34b0c708e13c7bf4` | No | `329f3bd637223df919086b66a51a5d256d11c7eb6afed297101339a988223ffd` | Yes |
| Seal record (`C:\p33a\phase33b-sealed\provenance\SEALED.json`) | `9d16f8044291b4f431e943c042e6a3612de69df6746cd5a1b276b640d3fbe483` | `54903d5c0cf62b527d383d07ebab0c4bab86296076d3f5ce72dc5f2b5115b0ce` | No | `9d16f8044291b4f431e943c042e6a3612de69df6746cd5a1b276b640d3fbe483` | Yes |
| Validation summary (`C:\p33a\phase33b-sealed\provenance\validation.json`) | `db8e7ce99252f21052d2bb6f92e8ffaf9b7339ccdee5c816ce74326b057725b1` | `956931c8305c91d689b606e7bb07b2f27757f160e28d14e7b2f8e742a04f0aaf` | No | `db8e7ce99252f21052d2bb6f92e8ffaf9b7339ccdee5c816ce74326b057725b1` | Yes |
| Snapshot identities (`C:\p33a\phase33b-sealed\provenance\snapshot-identities.json`) | `0b2f21be00555b075b4341675eb5d11bff0d2ba44c046cddcdf96817c7db1c94` | `dd816ba3f08c43464dafa530f533cd6e0d091896468df8f902e49fbeaf7d1745` | No | `0b2f21be00555b075b4341675eb5d11bff0d2ba44c046cddcdf96817c7db1c94` | Yes |
| Dataset provenance (`C:\p33a\phase33b-sealed\provenance\dataset-provenance.json`) | `e92d02bc4cff73d20e7864186ae886f755bcee25b05c673ed559f129f66cc7ac` | `07d498c5bbb0f76fd9a2c32d711f67dc499b4f9f4afda9054ab8010bb969e4d5` | No | `e92d02bc4cff73d20e7864186ae886f755bcee25b05c673ed559f129f66cc7ac` | Yes |
| Dataset manifest (`benchmarks/phase33b/phase33b-dataset-manifest.json`) | `24dbf770d478d9c2f58a39c7aca97456ccfe94a77fad407d1b0b96cc807e4ecb` | `1892ca02e3ecc52604080d0b71ffb8e7e530f3162ab3c7f3c9ed38c66b318e91` | No | `24dbf770d478d9c2f58a39c7aca97456ccfe94a77fad407d1b0b96cc807e4ecb` | Yes |

Additional evidence: `git config --get core.autocrlf` returned `true`. Git blob hashes for committed runner-safe and manifest files match the expected seal hashes (`git show c147b27:...` hashed as LF content). Private reference file content was not read, printed, or copied into the repository; only an in-memory LF-normalized SHA-256 was computed.

### 3.2 Preflight checks completed

| Check | Result | Evidence |
|---|---|---|
| Runner-safe scenario count/distribution | PASS | 40 scenarios: PMO 15, Strategic Game 15, orders-demo-fixture 10 (`upi-phase33b-runner/1`) |
| Dataset preparation commit identity | PASS | `c147b27a30c09c41951a9ffd2eb801dd9ad27409 phase33b: prepare sealed independent acceptance dataset` |
| Scoring contract compatibility (static) | PASS (static inspection) | `benchmark_scoring.py` is pure; harness consumes scenario `id/task/budget/repository`; runner-safe provides required fields; no acceptance scoring executed |
| Private-reference isolation | PASS | `git ls-files '*private-reference*'` empty; `benchmarks/phase33b/phase33b-private-reference.json` absent; private ref remains outside repo at `C:\p33a\phase33b-sealed\references\phase33b-private-reference.json` |
| Exact engine revisions | PASS | `git rev-parse` confirmed baseline/candidate/infrastructure revisions |
| Full source snapshot identities (PMO/SG) | PASS | Match expected hashes: PMO `4919745538b4dce7c709092ed2b89d1888f3a5684408806545e0af27c3fbd9fa`, SG `8840bc6a15cf141dfbf2cfbf270b752c9c76f3cb41dfbc5344f690460fff5ba2` |
| Generic fixture snapshot identity/content equivalence | PASS (identity recorded) | `benchmarks/fixtures/orders-demo` tree SHA-256 (harness-normalized, excluding docs/architecture,node_modules) = `aeb1e15448fe093c6199ac440240d6ffdcb1e4615dc23fbba9a01ea43f5d13fc`; no equivalence baseline from Phase 3.3-B seal beyond fixture identity — recorded as evidence |
| Identical project configuration for cached PMO/SG indexes | PASS | PMO config `ba0e236a198ffdc96e077f431d717c20b6742d695f5ae97a0e7c6dc7046da8f2`, SG config `e03f78ac32a160009aff35821446595804f18dc19a1ab98bf5c105455d3e1ebe` for both engines |
| Provider conditions identical across engines | NOT VERIFIED | Cached index metas do not persist full provider condition objects; provider-condition SHA differs by engine fingerprint as expected. Requires runtime verification during controlled execution. |
| Complete artifact raw-byte hash verification | **FAIL (BLOCKER)** | All 7 sealed artifacts have raw-byte mismatches; all LF-normalized hashes match. |

### 3.3 Cached index compatibility (PMO/SG)

Existing verified cached indexes matching required source snapshots/config were found:

| Engine | Repo | Cache key | Snapshot | Files | Symbols | Edges | Status |
|---|---|---|---:|---:|---:|---:|---|
| `0704ab8` | `pmo` | `30625ca62fed2cdbf15c6768af4832a24881225155ad3d628b0829beecc03ccf` | `20261203T131800-6bacb5d` | 1938 | 15396 | 78350 | ok |
| `0704ab8` | `strategic-game` | `0eb591a6908332ef6784946a53f5e39877cc1f42db3fdfdddf4c43c069810803` | `20261203T132049-c178cd7` | 178 | 1875 | 2454 | ok |
| `edb2d62` | `pmo` | `31dbd27b776d783893fdcf651b84f16ff24b5876db8e08a8aba778c4fdf35c56` | `20261203T133207-173ff4c` | 1938 | 15396 | 78350 | ok |
| `edb2d62` | `strategic-game` | `a4a6f7c2ae5a908becf8b2aa3812711e601f68125e66491536a40937020e1bf2` | `20261203T133524-482c935` | 178 | 1875 | 2454 | ok |

Reuse was not executed; compatibility is based on cached meta fields only. Generic fixture indexes were not initialized.

## 4. Controlled benchmark execution

**Not executed.** Preflight integrity blocker stopped execution before any acceptance scenario.

| Repository | Baseline | Candidate | Status |
|---|---:|---:|---|
| FOPX PM | 0/15 | 0/15 | NOT EXECUTED (blocker) |
| Strategic Game | 0/15 | 0/15 | NOT EXECUTED (blocker) |
| Generic fixture | 0/10 | 0/10 | NOT EXECUTED (blocker) |
| **Total** | **0/40** | **0/40** | **0/80 evaluations** |

No raw route manifests, scoring results, relevance adjudications, or regression runs were produced.

## 5. Scoring and relevance adjudication

Not executed. No scoring performed; no reference answers inspected. The scoring contract remains the validated `benchmark_scoring.py` (bounded scoring, independent labels, no router influence). Relevance adjudication was not started.

## 6. Performance measurement

Not executed. No warm routing latency, P95, max, timeout, source-reading token, or adaptive discovery metrics collected. Phase 3.3-A cold-index measurements remain available for reuse per task instructions but were not revalidated in this run.

## 7. Real-repository regression verification

Not executed. Required regression cases (FOPX PM 7 flows, Strategic Game 3 Phase 2.1 scenarios + module ownership/alias checks) were not run due to preflight blocker.

## 8. Acceptance targets

All acceptance targets are **UNVERIFIED** (no evaluations executed).

| Metric | Target | Result | Status |
|---|---:|---:|---|
| Critical-file recall | ≥75% | N/A | UNVERIFIED |
| Critical-symbol recall | ≥60% | N/A | UNVERIFIED |
| Labeled precision | ≥60% | N/A | UNVERIFIED |
| Applicable execution-hop completeness | ≥80% | N/A | UNVERIFIED |
| False implementation-ready classifications | 0 | N/A | UNVERIFIED |
| False-confidence cases | 0 | N/A | UNVERIFIED |
| Zero critical-file recall routes | 0 | N/A | UNVERIFIED |
| Median warm routing latency | ≤7 seconds | N/A | UNVERIFIED |
| Hard-budget violations | 0 | N/A | UNVERIFIED |
| Benchmark leakage | 0 | Preflight: private ref not in repo, not inspected; no scenarios executed | UNVERIFIED (preflight controls only) |
| Graphify dependencies | 0 | No engine changes/execution | UNVERIFIED |

## 9. Required evidence

Preserved in this run:

- `docs/UPI-PHASE3.3-C-BENCHMARK-EXECUTION-REPORT.md` (this report)
- `docs/UPI-PHASE3.3-C-BENCHMARK-RESULTS.json`
- `docs/UPI-PHASE3.3-C-EVIDENCE/preflight-evidence.json`
- UPI route manifest: `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.json`
- UPI route report: `docs/architecture/task-scopes/20261203T212943-phase-3-3-c-controlled-acceptance-benchmark-execut-9c4d1.md`

Not produced due blocker: 80 acceptance evaluation records, raw manifests/logs, regression results, raw scoring counts, relevance adjudications, resume-state records, provider-consumption evidence, per-scenario failures/timeouts.

No private answers or private scoring evidence were copied into the canonical engine repository. No application source archives or sensitive application source excerpts were committed.

## 10. Dataset integrity and independence limitations

- Raw-byte SHA-256 mismatch for all sealed Phase 3.3-B artifacts on this Windows host; LF-normalized hashes match. Requires PO disposition on whether normalized-hash verification is acceptable or whether artifacts must be re-sealed with an explicit line-ending/canonicalization policy.
- Private reference hash was verified only by in-memory LF normalization; content was not inspected.
- Provider-condition runtime equivalence was not verified (cached meta lacks full condition objects).
- Phase 3.3-B independence limitations remain as reported: main agent authored 10 generic fixture scenarios; generic fixture is exposed; no separate machine isolation; source-verification depth limits.
- No acceptance execution occurred; dataset quality/independence cannot be confirmed by benchmark outcomes.

## 11. Recommended disposition for Phase 3.3-D

**Do not proceed to Phase 3.3-D.** Resolve the preflight integrity blocker first:

1. PO to decide whether LF-normalized hash equivalence is acceptable given `core.autocrlf=true`, or require re-sealing/canonical hashing policy (e.g., hash canonicalized LF bytes or record both raw and normalized hashes in seal metadata).
2. If accepted, rerun Phase 3.3-C preflight with the accepted canonicalization rule and proceed to controlled execution only after preflight passes.
3. If not accepted, re-seal artifacts with an explicit canonical byte form and update expected hashes/provenance before any acceptance run.
4. Preserve all existing sealed private artifacts; do not modify reference answers.

## Final status

**CONTROLLED BENCHMARK EXECUTION — PENDING PO REVIEW**

PARTIAL COMPLETION: mandatory preflight detected a material integrity blocker (raw-byte seal hash mismatch; LF-normalized content verified). 0/80 acceptance evaluations executed, 0 regression runs executed. No routing engine changes, no reference modifications, no application repository modifications, no database access, no deployment.
