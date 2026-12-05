# UPI Phase 3.3-C-R1 — Snapshot Recovery & Benchmark Safety Closure Report

**Status: RECOVERY INCOMPLETE — BENCHMARK RESUMPTION BLOCKED — PENDING PO REVIEW**  
**Completion: PARTIAL (harness safety corrections + focused regression tests + fixture scoring audit/rescore completed; original PMO/SG snapshots NOT recovered; no acceptance scenarios resumed)**

This report covers Phase 3.3-C-R1 only. No routing engine was modified, no frozen engine was optimized/replaced, no sealed reference was modified, no application repository was modified, no application database was accessed, no Graphify dependency was added, no benchmark answers were leaked, and no acceptance scenarios were executed.

## 1. Mandatory inputs and UPI route evidence

UPI used before source discovery (Rule A): `.\upi.ps1 refresh --root .` (updated false, snapshot `20261203T212926-c8dffeb`, git_head `c147b27a30c09c41951a9ffd2eb801dd9ad27409`) and `.\upi.ps1 validate --root .` (ok true, 0 errors, 0 warnings). Route executed with real task text and budget 16000:

| Field | Value |
|---|---|
| Task text | `Phase 3.3-C-R1 snapshot recovery and benchmark safety closure: investigate read-only recovery of original PMO and Strategic Game source snapshots matching sealed hashes, preserve existing Phase 3.3-C evidence, add fail-closed harness path/source-integrity safeguards and focused regression tests, audit fixture scoring for zero execution-hop completeness and false-confidence/readiness metrics, rescore preserved fixture manifests if needed, and resume only missing real-repo benchmark evaluations if exact snapshots recovered` |
| Budget | 16000 |
| `planning_state` | `focused` |
| `route_confidence` | `medium` |
| Manifest | `docs/architecture/task-scopes/20261205T184127-phase-3-3-c-r1-snapshot-recovery-and-benchmark-saf-865df.json` |
| Rendered report | `docs/architecture/task-scopes/20261205T184127-phase-3-3-c-r1-snapshot-recovery-and-benchmark-saf-865df.md` |
| Selected files / source tokens | 8 / 5955 of 9600 available |
| `deferred_critical_files` | `[]` |
| `deferred_symbols` | `[]` |
| `unconfirmed_relationships` | none reported |
| `index_updated` | false |

UPI skill runtime note: `universal-project-intelligence` skill loader returned `skill_not_found`; SKILL.md was loaded directly and UPI commands were executed (documented fallback not required because UPI commands succeeded).

Targeted inputs read (as required): `AGENTS.md`, `SKILL.md`, `docs/UPI-PHASE3.3-C-BENCHMARK-EXECUTION-REPORT.md`, `docs/UPI-PHASE3.3-C-BENCHMARK-RESULTS.json`, `docs/UPI-PHASE3.3-C-EVIDENCE/snapshot-loss-incident.json`, `docs/UPI-PHASE3.3-A-INFRASTRUCTURE-REPORT.md`, `docs/UPI-PHASE3.3-B-DATASET-PREPARATION-REPORT.md`, `benchmarks/phase33a_harness.py`, `benchmarks/benchmark_scoring.py`, plus preserved evidence/manifests needed for audit.

## 2. Protect existing evidence (completed before recovery operations)

Read-only protection applied (content not modified/moved/deleted):
- Repo evidence (read-only attrib): `docs/UPI-PHASE3.3-C-BENCHMARK-EXECUTION-REPORT.md`, `docs/UPI-PHASE3.3-C-BENCHMARK-RESULTS.json`, `docs/UPI-PHASE3.3-C-EVIDENCE/preflight-evidence.json`, `seal-canonicalization.json`, `provider-equivalence.json`, `snapshot-loss-incident.json`, `fixture-partial-score-summary.json`.
- Outside-repo sealed/reference/provenance copies: `C:\p33a\phase33b-sealed\` (14 files set read-only), `C:\p33a\phase33b-canonical-lf\` (7 files set read-only).
- Invalid/partial run artifacts preserved: `C:\p33a\phase33c-run\` (state/results/raw/index/provider metadata files set read-only; 191 files) including `fixture-scores-full.json` (read-only).
- Cached indexes preserved: `C:\p33a\cache\indexes\` (7,856 files set read-only).

Recorded locations (existing):
- Cache/index/work: `C:\p33a\cache\` (indexes present for both frozen engines/PMO+SG+fixture; work repos for PMO/SG contain only `docs/` with 13 files each; staged source-snapshot repos are empty).
- Phase 3.3-C run artifacts: `C:\p33a\phase33c-run\` (raw/results/logs/providers/indexes/source-snapshot metadata; no PMO/SG source trees).
- Smoke run: `C:\p33a\phase33c-smoke\`.
- Sealed canonical LF copies: `C:\p33a\phase33b-canonical-lf\`.
- Sealed private references/provenance: `C:\p33a\phase33b-sealed\`.
- Protected 20 valid fixture evaluations: `C:\p33a\phase33c-run\raw\0704ab8cbe2140946742c25fc9f3966f4d8e5512\orders-demo-fixture\GEN-01..10.json` and `...\edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b\orders-demo-fixture\GEN-01..10.json` (and corresponding results/logs).
- Invalid PMO/SG run records preserved separately in same run folder (empty-repo PMO/SG manifests/results; not acceptance evidence).

No existing evidence was deleted, moved, or content-modified.

## 3. Original snapshot recovery investigation (read-only)

Required original snapshot identities (frozen):
- FOPX PM: `4919745538b4dce7c709092ed2b89d1888f3a5684408806545e0af27c3fbd9fa`
- Strategic Game: `8840bc6a15cf141dfbf2cfbf270b752c9c76f3cb41dfbc5344f690460fff5ba2`

Bounded read-only investigation inspected:
- `C:\p33a\cache\source-snapshots\pmo\repo` and `strategic-game\repo` — **empty directories** (0 files).
- `C:\p33a\cache\work\*\pmo\repo` and `*\strategic-game\repo` (both engines) — **not recoverable source trees** (13 files each, only `docs/architecture` index artifacts; no application source).
- `C:\p33a\phase33c-run\source-snapshots/*.json` — metadata confirms empty staged snapshots (`file_count: 0`, `source_snapshot_sha256` = empty-content hash `e3b0c442...`).
- `C:\p33a\phase33c-run\repositories/*` — metadata only (no source copies).
- `C:\p33a\phase33c-smoke\`, `C:\p33a\resume-cache\`, `C:\p33a\selftest-cache\`, `C:\p33a\resume-demo*` — no PMO/SG source trees (only fixture/selftest artifacts).
- Archive search under `C:\p33a` (`*.zip/*.7z/*.tar/*.tgz/*.gz`) — none found.
- `repo` directories under `C:\p33a` — only orders-demo-fixture and selftest repos contain content.
- Canonical Phase 3.3-A source manifests in repo: `docs/UPI-PHASE3.3-A-EVIDENCE/canonical-run/source-snapshots/pmo.json`, `strategic-game.json` (metadata only; no source trees).

Live-repo verification (read-only, using the harness normalization contract; no files modified):
- `C:\Projects\pmo` (HEAD now `c9148a537588...` per incident; file_count observed 2689, config `ba0e236a...` unchanged): computed snapshot hash `e2426c750f283e4e8e245b02ed0dbec4e9fb3f9cc1835e9d05b12d4e551b0ede` — **does not match** required `49197455...`.
- `C:\Projects\strategic-game` (HEAD `e5000468...` same commit as snapshot metadata but dirty state differs; file_count observed 280): computed snapshot hash `ba9c5988ae31c7ea1bd1b8f458620d97ced66406c52675714c8db047bffb7fa3` — **does not match** required `8840bc6a...`.

Git/history note (evidence): original PMO snapshot was dirty at capture (`working_tree_dirty:true`, HEAD `04231dcd...`, status hash `b9093574...`) and PMO head has since changed; original SG snapshot was also dirty (`working_tree_dirty:true`, HEAD `e5000468...`, status hash `9cf26f25...`). Exact dirty-tree reconstruction from Git objects alone is not possible.

### Recovery result

| Snapshot | Required SHA-256 | Recovered? | Exact hash match | Notes |
|---|---|---:|---:|---|
| FOPX PM | `4919745538b4dce7c709092ed2b89d1888f3a5684408806545e0af27c3fbd9fa` | **No** | **No** | No surviving complete materialized source tree found; live repo hash differs; original staged snapshot empty. |
| Strategic Game | `8840bc6a15cf141dfbf2cfbf270b752c9c76f3cb41dfbc5344f690460fff5ba2` | **No** | **No** | No surviving complete materialized source tree found; live repo hash differs; original staged snapshot empty. |

**No snapshot was restored. No incomplete/approximate source tree was treated as a valid snapshot.**

## 4. Harness safety corrections (implemented)

File changed: `benchmarks/phase33a_harness.py` (benchmark infrastructure only; no routing engine files changed).

Implemented fail-closed safeguards:
- Canonical absolute-path resolution (`_norm_abs`) and Windows case-insensitive normalized path keys (`_path_key`).
- Source/destination identity and parent/child overlap detection (`_is_same_or_inside`, `_paths_overlap`); rejects overlapping source/destination before any filesystem mutation.
- Protected-root guard: refuses publishing/cleaning into protected roots (`--protected-root`, enforced by `_assert_safe_copy_paths` / `_atomic_publish_directory`).
- Dedicated unique staging directories for snapshot copy/materialization (`.tmp-<name>-<uuid>`), then atomic publish (`os.replace`) after verification.
- Explicit ownership verification before cleanup/replacement: ownership marker `.upi-harness-owned.json` written for harness-owned dirs; unowned non-empty destinations are refused; only empty unowned leftovers may be replaced.
- Copy-and-verify before publication: source snapshot hash computed, empty snapshot (`e3b0...` empty-content hash) is refused, metadata is written, then atomically published.
- No deletion of source repositories/protected snapshots: copy/materialize never `rmtree` source; overlap/protected-root checks fail closed.
- Source-integrity gates before index/route (`validate_source_integrity`): requires existing non-empty source repo, required config presence, expected source hash match (when provided or inferred from scenario `snapshot_id`), expected file-count match (optional), rejects empty-content hash.
- Index-integrity gates (`validate_index_integrity`): requires index status ok, non-zero indexed files, index/source hash compatibility, config hash compatibility.
- Route-result integrity classification (`classify_route_result`): a route with exit code 0 against empty/incompatible repo/index is classified `INVALID` (`invalid-result`, score unavailable), never successful acceptance evidence.
- CLI controls added: `--expected-snapshot name=sha256`, `--expected-file-count name=count`, `--protected-root path` (repeatable). Scenario `snapshot_id` values are enforced as expected hashes when present.

## 5. Focused regression tests (disposable synthetic dirs only)

File changed: `tests/test_phase33a_harness.py`.

Added `SafetyRegressionTests` covering the exact incident and adjacent cases:
- `test_copy_refuses_source_destination_identity` (exact incident; source remains intact)
- `test_copy_refuses_destination_inside_source`
- `test_copy_refuses_source_inside_destination`
- `test_materialize_refuses_overlap`
- `test_copy_refuses_case_insensitive_identity_on_windows` (skips only when filesystem is not case-insensitive)
- `test_protected_root_blocks_destination`
- `test_publish_refuses_unowned_nonempty_destination`
- `test_copy_replaces_only_empty_unowned_leftover`
- `test_source_integrity_rejects_empty_repo`
- `test_classify_marks_empty_repo_route_invalid`

Execution (disposable temp dirs; no application repos, no DB, no benchmark acceptance run):
- `python -m unittest tests.test_phase33a_harness tests.test_benchmark_scoring -v` → **Ran 48 tests, OK** (includes 22 existing harness tests + 26 existing scoring tests).

## 6. Fixture scoring audit (reused preserved manifests; no reroute)

Audited the 20 valid fixture route manifests/results (10 per engine) in `C:\p33a\phase33c-run\raw` and `...\results`.

### Findings

1. **Execution-hop completeness 0/15 (both engines) — confirmed scoring-pipeline defect, not missing route evidence.**
   - Raw manifests contain no `observed_execution_hops` (runner-safe scenarios have no labels; harness only enriches when scoring in-harness).
   - Separate out-of-harness scoring scored raw manifests directly, so observed hops were always empty (`found_hops=0`, `rejected_hop_evidence=0`, `missing_hops=15` per engine).
   - After applying existing `enrich_route` to preserved raw manifests against preserved fixture indexes, observed hops are present (e.g. GEN-01 baseline: 32 observed hops including `CALLS_API_ENDPOINT`/`CALLS_API_ROUTE`).
   - Second defect: relation normalization mismatch. Reference hops use generic relations (`calls` x12, `uses_type` x3) while index emits specific relations (`CALLS_API_ENDPOINT`, `CALLS_TYPED_METHOD`, `REFERENCES_TYPE`, etc.). Scorer required exact relation equality.

2. **False-confidence 2/10 (both engines) — not a scorer defect.** Both engines reported `medium` confidence for GEN-06 and GEN-08 where reference ceiling is `low`; 0 false-confidence for the other 8 scenarios.

3. **Baseline implementation-readiness denominator 0; candidate 0/10 with 2 missed — schema/output difference, not scorer defect.** Baseline route results did not expose assessable boolean readiness (`implementation_ready`/readiness booleans) in the same way, so scorer correctly treated readiness as unassessable (denominator 0). Candidate exposed assessable readiness (denominator 10), with 2 missed readiness-positive cases (GEN-02, GEN-03 expected ready=true, observed ready=false) and 0 false-ready.

4. **Critical-symbol matching / labeled precision / judged-file coverage** — no scoring defect found. Original values reproduced by structure: baseline critical-symbol 13/18 (72.22%), candidate 14/18 (77.78%); precision 30/31 vs 33/35; judged selected files equal selected labeled counts from manifests.

5. **Estimated reading-token increase 7,476 → 13,370** — engine behavior difference (candidate selected more files/symbol evidence), not a scorer defect. Preserved manifests show candidate higher selected-file/symbol-evidence counts.

### Corrected scoring infrastructure (generic)

`benchmarks/benchmark_scoring.py` corrected for relation-family normalization only (generic, no reference edits): exact relation match preserved; generic `calls` matches call-family relations (`calls_*` / known call relations); `uses_type` matches type/reference family (`references_type`, `uses_namespace`, `imports`, `implements_interface`, `uses_type`). Existing scoring tests remain passing.

### Corrected rescore (preserved manifests only; no routes rerun)

Source: preserved raw manifests in `C:\p33a\phase33c-run\raw/...` enriched against preserved fixture indexes in `C:\p33a\cache\work\...`. Original scores preserved in `C:\p33a\phase33c-run\fixture-scores-full.json` and `docs/UPI-PHASE3.3-C-EVIDENCE\fixture-partial-score-summary.json` (unchanged).

| Metric | Baseline 0704ab8 original | Baseline 0704ab8 corrected | Candidate edb2d62 original | Candidate edb2d62 corrected |
|---|---:|---:|---:|---:|
| Critical-file recall | 14/14 (100.00%) | 14/14 (100.00%) | 14/14 (100.00%) | 14/14 (100.00%) |
| Critical-symbol recall | 13/18 (72.22%) | 13/18 (72.22%) | 14/18 (77.78%) | 14/18 (77.78%) |
| Labeled precision | 30/31 (96.77%) | 30/31 (96.77%) | 33/35 (94.29%) | 33/35 (94.29%) |
| Applicable execution-hop completeness | 0/15 (0.00%) | 12/15 (80.00%) | 0/15 (0.00%) | 12/15 (80.00%) |
| False-confidence cases | 2/10 | 2/10 | 2/10 | 2/10 |
| False implementation-ready | 0/0 (missed 0) | 0/0 (missed 0) | 0/10 (missed 2) | 0/10 (missed 2) |
| Readiness coverage | 0/0 (null) | 0/0 (null) | 40/40 (100.00%) | 40/40 (100.00%) |
| Hard-budget violations | 0/10 | 0/10 | 0/10 | 0/10 |
| Zero critical-file recall routes | 0/10 | 0/10 | 0/10 | 0/10 |

Corrected aggregate (non-sensitive) written to `docs/UPI-PHASE3.3-C-EVIDENCE/fixture-partial-score-summary.corrected.json`. No private reference content copied into repo.

## 7. Benchmark resumption decision

**STOPPED — no acceptance scenarios executed.**

Reason: neither original PMO nor original Strategic Game source snapshot could be recovered with exact sealed SHA-256. Per instruction, no further acceptance scenarios were executed, no re-snapshot/re-seal was performed, and old references were not reused against changed source code.

Required for any future Phase 3.3-C resumption (PO decision required): provide/restore the original PMO/SG source trees matching the exact sealed hashes above; or explicitly authorize a separately sealed replacement dataset for affected repositories (new snapshot capture + new independent scenario/reference set + seal/provenance + index rebuild), documented as a different evaluation basis. Do not reuse the old PMO/SG references against changed source.

## 8. Evidence integrity verification

- Existing Phase 3.3-C evidence preserved (read-only, not content-modified).
- 20 valid fixture evaluation records preserved.
- 60 invalid PMO/SG evaluations preserved separately and remain invalid/non-acceptance evidence.
- Sealed reference artifacts and canonical LF copies preserved outside repo.
- No routing engine changes; no sealed reference modifications; no application repo modifications; no DB access; no Graphify.

## 9. Remaining blockers

- Original PMO source snapshot unrecovered (exact hash mismatch/unavailable).
- Original Strategic Game source snapshot unrecovered (exact hash mismatch/unavailable).
- Phase 3.3-C remains partial and unaccepted; 60 real-repository evaluations remain outstanding and blocked.
- Corrected fixture metrics are still fixture-only/non-acceptance (exposed fixture, 10 main-agent-authored scenarios) and do not satisfy the 40-scenario benchmark.

## 10. Files changed in this closure pass

- `benchmarks/phase33a_harness.py` — fail-closed path/source/index integrity safeguards.
- `benchmarks/benchmark_scoring.py` — generic relation-family normalization fix for execution-hop matching.
- `tests/test_phase33a_harness.py` — focused regression tests (disposable synthetic dirs).
- `docs/UPI-PHASE3.3-C-EVIDENCE/fixture-partial-score-summary.corrected.json` — corrected aggregate summary (no private refs).
- `docs/UPI-PHASE3.3-C-R1-RECOVERY-REPORT.md` — this report.

## 11. Final status

**RECOVERY INCOMPLETE — BENCHMARK RESUMPTION BLOCKED — PENDING PO REVIEW**

Safety verification: 48/48 focused tests passed. Original snapshot recovery: PMO/SG not recovered (exact hash mismatch). Fixture scoring audit: 0/15 hop completeness traced to missing enrichment + relation-normalization mismatch; corrected rescoring from preserved manifests yields 12/15 (80%) for both engines with no route reruns. Benchmark acceptance scenarios resumed: 0. Local commit ID: recorded in the final handoff (commit created after this report).