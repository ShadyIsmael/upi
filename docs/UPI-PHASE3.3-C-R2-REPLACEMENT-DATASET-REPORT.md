# UPI — Phase 3.3-C-R2 — Replacement Snapshot & Independent Dataset Report

**Date:** 2026-12-05
**Repository:** `C:\Projects\upi` (branch `main`, local only)
**Frozen engines:** baseline `0704ab8cbe2140946742c25fc9f3966f4d8e5512`,
candidate `edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b`
**Final status:** `REPLACEMENT DATASET & INDEXES READY — PENDING PO REVIEW.`

Phase 3 remains **unaccepted**. No acceptance scenario was executed during authoring, sealing or indexing.
No routing-engine behaviour was changed for this dataset, and no candidate optimization was performed.

---

## 1. Scope and route evidence

The original Phase 3.3-B PMO and Strategic Game snapshots were unrecoverable (see
`docs/UPI-PHASE3.3-C-EVIDENCE/snapshot-loss-incident.json`). Under explicit Product Owner authorization
this phase created new isolated read-only snapshots, a newly sealed replacement reference dataset of 30
real-repository scenarios, preserved the 20 valid generic-fixture evaluations and their evidence, and
built isolated, compatible indexes for both frozen engines against the new snapshots.

Route evidence for the report/commit task (AGENTS.md Rule A):

| Field | Value |
|---|---|
| Task text | "Write the Phase 3.3-C-R2 replacement dataset report and create the local commit for R2 infrastructure, tests, runner-safe metadata and non-sensitive evidence docs" |
| Budget | 16000 |
| `planning_state` | `needs-targeted-discovery` |
| `route_confidence` | `low` — "The route lacks enough evidence to establish the implementation path." |
| Manifest | `docs/architecture/task-scopes/20261205T203926-write-the-phase-3-3-c-r2-replacement-dataset-repor-2346d.md` / `.json` |
| Selected files | 13 |
| `deferred_critical_files` / `deferred_symbols` | empty / empty |
| `unconfirmed_relationships` | none reported |

The low confidence is expected for a documentation-and-commit task; the actual work files were the R2
scripts named below, which the route did not select. This is reported, not concealed.

## 2. Snapshot protection

Masters live outside every work/cache directory; a separate recovery copy exists per repository. Both
copies were created from the source repositories through the corrected harness safety gates, verified
byte-identical, marked read-only and re-verified after creation.

| Identity | `pmo` | `strategic-game` |
|---|---|---|
| Master | `C:\upi-r2-snapshots\master\pmo` | `C:\upi-r2-snapshots\master\strategic-game` |
| Recovery | `C:\upi-r2-recovery\pmo` | `C:\upi-r2-recovery\strategic-game` |
| Harness source snapshot SHA-256 | `862cda421e8190c5cbca68aa5e2f61699c8b4a4a54c47fafa12de25cee70988a` | `ad86550fc9ef50fecee282f107d17ad773fccfe2734ac5225f442f66e28fe025` |
| Canonical source-tree SHA-256 (deps excluded) | `cc1ed555ab742e43731ce8e329720f7351061a812be4c97c71707c2636c5e707` (2688 files) | `b554ebe90271fa49f0f557627d16bc076278bd9f5d2f8a9b7242f2cef30d13d2` (280 files) |
| Content-tree SHA-256 (deps included) | `66935e9fdc3454c77b6bdf6aa8a7f5f5db2e8837ca76f37951cb271f957f62f6` (2820 files) | `80a8631eefa37e26172d0a59b8f60338e59b78efcd0ea66c91bf384058d8627c` (412 files) |
| Git HEAD / dirty | `c9148a537588a8a13dffe628c2630418149e91a3` / dirty (43 filtered entries) | `e500046805676a03108130ef8fb8199204aa9053` / dirty (31 filtered entries) |
| Config SHA-256 | `ba0e236a198ffdc96e077f431d717c20b6742d695f5ae97a0e7c6dc7046da8f2` | `e03f78ac32a160009aff35821446595804f18dc19a1ab98bf5c105455d3e1ebe` |
| TypeScript declared / supplied | 5.9.3 / 5.9.3 | 7.0.2 / 5.9.3 |
| Read-only | files unwritable, write probe denied | files unwritable, write probe denied |
| Recovery | identical source and content identities, read-only | identical source and content identities, read-only |

Evidence: `C:\upi-r2-sealed\provenance\snapshot-identities-r2.json`
(sealed copy `snapshot-identities.json`, canonical SHA-256
`bacdc0b771bc3c274e5067aa5c9b9c1c4fcbc27dae31b816369b29a6f88b2c56`).

Protection measures actually used:

- disjoint canonical roots for engine, sources, masters, recovery, work, sealed output, checked pairwise
  for overlap before any copy;
- stability gate before copying: the Git identity, filtered working-tree status and `upi_config.json`
  hash must be unchanged before/after, and a second independent copy must reproduce the same snapshot
  hash; up to 6 attempts with a 45 s settle window were allowed;
- generated state (`docs/architecture`, task-scope manifests, `node_modules`, `bin`, `obj`, `dist`,
  `build`, archives) is excluded from identity comparison so concurrent index writes cannot masquerade
  as source drift; the unfiltered status hash is still recorded;
- credential-bearing files are excluded and scanned for after copying (PMO `.env` was excluded);
- Git metadata is excluded from the snapshot; the snapshot is source-only;
- masters were re-hashed before and after each index build and again verified read-only; no hash changed.

One real-host hazard was hit and fixed: on Windows the harness `materialize_snapshot` failed with
`[WinError 3]` because the work path pushed PMO's deep `uploads/documents/...` files past the 260-char
`MAX_PATH` limit. The index driver now materializes under a short root (`C:\r2w\<rev8>\<repo>`), which
keeps the deepest path under the limit; the copy and identity checks then pass.

## 3. Scoring integrity audit

Defect found in the R1 correction: execution-hop credit was still granted for arbitrary dependency
edges that the engine's index contained, not only for execution evidence the engine actually emitted as
retrieved. That inflated hop completeness to 12/15 (80%).

Correction implemented in `benchmarks/benchmark_scoring.py` and covered by tests:

- hop credit is granted only for `handoff.integration_dependencies` entries that represent retrieved
  execution evidence; merely selecting both endpoints earns nothing;
- direction and endpoint identity are preserved; a reversed hop does not match;
- relation-family normalization is generic (`calls` family incl. `calls_*`/typed-method/controller→handler
  styles; `uses_type` family incl. `references_type`/`imports`) and cross-family pairs never match;
- readiness coverage is reported as assessed **dimensions** versus scenarios; the candidate's 40
  assessed dimensions across 10 fixture scenarios are no longer presented as 40 scenarios.

Rescored from the preserved 20 raw fixture manifests (10 scenarios × 2 engines) without re-running any
route; previous evidence files were left untouched and new corrected files were added:

- `docs/UPI-PHASE3.3-C-EVIDENCE/fixture-partial-score-summary.corrected-r2.json`
- `C:\upi-r2-work\fixture-rescore-r2.json` (raw rescore, workspace-local)

| Metric | baseline-0704ab8 | candidate-edb2d62 |
|---|---|---|
| Critical-file recall | 14/14 = 1.000 | 14/14 = 1.000 |
| Critical-symbol recall | 13/18 = 0.722 | 14/18 = 0.778 |
| Labeled precision | 30/31 = 0.968 | 33/35 = 0.943 |
| Applicable hop completeness | **9/15 = 0.600** (was 12/15) | **9/15 = 0.600** (was 12/15) |
| False-confidence cases | 2/10 | 2/10 |
| False implementation-ready | 0 assessed / 0 missed | 0/10, 2 missed |
| Readiness coverage | null (0 of 0; no assessable dimensions) | 40 dimensions / 10 scenarios = 1.000 |
| Hard budget violations | 0 | 0 |

The only metric that moved is hop completeness; the deflation is reported, not hidden.

## 4. Replacement dataset (30 scenarios)

Authored by four independent agents with exclusive lane ownership (`PMO-A` 01–08, `PMO-B` 09–15,
`SG-A` 01–08, `SG-B` 09–15). Agents read only the read-only masters; they were prohibited from running
`upi.py` in any mode, from opening prior references or routes under `C:\p33a`, and from seeing each
other's output. No acceptance task was routed while authoring.

Composition: PMO 15, Strategic Game 15; readiness 22 positive / 8 negative; complexity mix across lanes.

| Coverage tag | Count | Required minimum |
|---|---|---|
| cross_module_dependency | 9 | 6 |
| compound_task | 4 | 4 |
| cross_layer_http | 9 | 8 |
| production_reachability | 4 | 4 |
| background_processing | 3 | 3 |
| readiness_negative | 8 | 8 |
| security | 4 | 4 |
| authorization | 6 | 6 |
| persistence | 7 | 7 |
| frontend | 9 | 9 |
| shared_infrastructure | 4 | 4 |
| generated_contract | 2 | 2 |

Structural validation (`benchmarks/phase33c_r2_validate.py`) checked every file path, symbol line range,
hop endpoint, label, tag, runner/reference alignment and forbidden runner field against the masters:
**30/30 scenarios, `ok: true`, zero errors, zero warnings**. The same run confirmed every declared symbol
name appears on its line (217 symbols; two TypeScript module-level identities are bracket/module names by
design). One authoring defect was found and corrected before sealing: R2-PMO-11 pinned
`PermissionCatalog.Entries` at line 1177; the declaration is at line 1369, and the lane was corrected.

Authoring substitutions the Product Owner should review explicitly:

- `R2-SG-04`: the only hosted-service in the master (`SessionRevocationRetentionService`) was avoided, so
  the periodic-processing case targets the `useEconomyProjection` client cadence; the
  `background_processing` tag is retained on a client-side timer, not a server job.
- `R2-PMO-01`: the authorization gate moved from an already-enforced risk-create page to an
  administration route enforced only server-side.
- `R2-PMO-07`: gap evidence is anchored on the in-module notification contract that status reports never
  call, because the external-channel contract does not exist.
- `R2-SG-09`: middleware-pipeline option chosen instead of API versioning.

Seal (`C:\upi-r2-sealed\provenance\SEALED.json`, schema `upi-phase33c-r2-seal/1`):

| Item | Value |
|---|---|
| Scenarios | 30 |
| Private reference (outside repository) | `C:\upi-r2-sealed\references\phase33c-r2-private-reference.json` |
| Private reference canonical SHA-256 | `836d6aadad46e912873d7b97db5326f2c634e7bd3ed6ef4aa458323706f6bc0f` |
| Private reference raw SHA-256 | `fb6a77098c8e5890e3b96f3d7f3fa67cb878c9319d112389cae5bebaa9a75632` |
| Runner-safe canonical/raw SHA-256 | `6181a32f255f869bb12c5f62087861f44554ff0a816e17331f33a83d47937fdd` |
| Validation canonical SHA-256 | `bcfee30e7ce6ddc7a39a5dfe44bf33aec04b59d1e1426507175b10f73e201494` |
| Snapshot identities canonical SHA-256 | `bacdc0b771bc3c274e5067aa5c9b9c1c4fcbc27dae31b816369b29a6f88b2c56` |
| Provenance canonical SHA-256 | `af196129ffd9bf4c23d76020be12acff84ac921064d5ebd93b1333b62edf85d1` |
| Repo manifest SHA-256 | `0095a49d53f9719e96ea0a24ff516a5e22e9d8049482c45731862254a983a060` |
| Seal canonical SHA-256 | `8c4c0e8b7175fa5c866da03d069c7b425fc8e0b2f305696bc6dc5e1446df7c02` |
| Sealed at | 2026-12-05T20:38:45Z |

Canonicalization: UTF-8, LF, `sort_keys`, compact separators; both raw and canonical hashes are recorded.
The private answers exist only outside the repository. The original Phase 3.3-B seal
(`C:\p33a\phase33b-sealed\provenance\SEALED.json`) was not opened or modified, and the 10 generic
scenarios remain under it.

Repo-side runner-safe metadata: `benchmarks/phase33c-r2/runner-safe-scenarios.json` and
`benchmarks/phase33c-r2/manifest.json`. Evaluation composition is 10 preserved generic + 30 replacement
= 40 scenarios.

## 5. Isolated index readiness

`benchmarks/phase33c_r2_indexes.py` built fresh indexes by materializing each master into a disjoint work
copy, clearing inherited read-only bits, and verifying content identity before indexing. Both engines ran
in parallel lanes. Evidence: `C:\upi-r2-sealed\provenance\index-readiness-r2.json`
(repo copy `docs/UPI-PHASE3.3-C-EVIDENCE/index-readiness-r2.json`).

| Engine | Repo | Files | Symbols | Edges | Init (s) | Readiness |
|---|---|---|---|---|---|---|
| baseline-0704ab8 | pmo | 1942 | 15403 | 78375 | 247.9 | ready |
| baseline-0704ab8 | strategic-game | 187 | 1992 | 2509 | 21.9 | ready |
| candidate-edb2d62 | pmo | 1942 | 15403 | 78375 | 247.1 | ready |
| candidate-edb2d62 | strategic-game | 187 | 1992 | 2509 | 21.9 | ready |

Every cell passed: exact engine revision, master↔work source identity, master unchanged before/after,
master read-only (files + write probe; writable-directory count recorded but not treated as mutability),
non-empty index, index source/config hash match, structural integrity, snapshot present.

Semantic coverage (reported separately from structural integrity, never inferred): PMO 96.7%
(1737/1797 eligible; C# 100% of 1235, TypeScript 89.3% of 562; 26 529 semantic edges), Strategic Game
97.7% (168/172; C# 100%, TypeScript 93.3%; 2 091 edges). Providers C# and TypeScript are installed,
operational and previously executed (provider 1.3.1) for both engines. `semantic_complete` is `false`;
unresolved facts are 198 analyzer-limitations + 2 external-dependency (PMO) and 200 analyzer-limitations
(Strategic Game). The Strategic Game repository config carries no `semantic` key while the engine default
enables the providers; the observed runtime state is recorded as-is. No acceptance scenario was routed
during index construction.

## 6. Limitations

- Semantic coverage is incomplete and execution-path completeness is explicitly `false`; static edges are
  not runtime proof.
- Authoring-lane substitutions listed in §4 need Product Owner judgment; they are honest source-grounded
  choices, not silent scope reductions.
- Lane `R2-SG-04`'s background-processing case is a client-side cadence, not a server hosted job.
- The fixture rescore reuses preserved raw manifests; it does not prove current end-to-end behaviour.
- This task's own UPI route confidence was `low` (§1).
- Full test-suite discovery was not run; 59 focused unit tests were run (`benchmark_scoring` +
  `phase33a_harness`). Everything else below is exactly what was observed.

## 7. Verification commands and results

| Command | Result |
|---|---|
| `python -m py_compile` on all six `phase33c_r2_*` scripts | ok |
| `python -m unittest tests.test_benchmark_scoring tests.test_phase33a_harness` | 59 tests, OK |
| `phase33c_r2_prepare.py ... --settle-seconds 45 --copy-attempts 6` | exit 0; identities written |
| `phase33c_r2_assemble.py ...` | ok; 30 scenarios (PMO 15 / SG 15), ordered IDs canonical |
| `phase33c_r2_validate.py ... --min-tag ...` (12 minima) | `ok: true`; 0 errors; 0 warnings |
| Scorer dry-run (`score_scenario` on empty routes, 30 refs) | 30 scored, 0 failures |
| `phase33c_r2_seal.py ...` | ok; hashes in §4 |
| Sealed vs recomputed combined reference canonical SHA-256 | equal (`836d6aad…`) |
| `phase33c_r2_indexes.py ...` | exit 0; 4/4 cells ready |
| Master re-hash before/after indexing | unchanged; read-only verified |

## 8. Executing the benchmark later

The sealed dataset is ready but **must not be executed as acceptance without Product Owner
authorization**. When authorized, run `benchmarks/phase33a_harness.py` with both frozen engine revisions,
one `--repository name=<master path>` per repository, `--scenarios benchmarks/phase33c-r2/runner-safe-scenarios.json`,
protected roots covering the engine repo, sources, masters, recovery and sealed directories, the
TypeScript 5 source used for snapshot construction, and a work root outside all protected paths. Scenario
`snapshot_id` values equal the masters' harness source hashes; the harness re-materializes masters and
must never write into them. The 10 generic scenarios are run from their own preserved runner under the
3.3-B seal. Resume is safe only when the engine revision, source snapshot hash and config hash all match.

## 9. Local commit

A local commit was created containing only the R2 scripts, the scoring/harness corrections, their focused
tests, the runner-safe dataset metadata, evidence summaries and this report. Private reference answers,
snapshots, and unrelated uncommitted work (e.g. `upi.py` Phase 3 adaptive-routing changes and earlier
Phase 3.2 documents) were deliberately left out. Commit: `2fa7f88e5b74b49e98b28eaf344c6bf62087febd`
(`phase33c-r2: replacement snapshots, sealed 30-scenario dataset, isolated indexes`, 17 files).

## 10. Product Owner UAT

Not performed and not simulated. This deliverable is **IMPLEMENTED — TECHNICALLY VERIFIED — PENDING PO
UAT**. Phase 3 acceptance remains open.

`REPLACEMENT DATASET & INDEXES READY — PENDING PO REVIEW.`
