# UPI Phase 3.3-C-R3 — Final Controlled Benchmark Report

**Status: CONTROLLED BENCHMARK COMPLETED — PENDING PO ACCEPTANCE**

**Recommended disposition: Do NOT accept.** Both frozen engines miss the critical-file recall, critical-symbol
recall, execution-hop completeness, false-confidence and zero-recall gates. The hop gate additionally has a
contract-level ceiling of 69.3% (R3-DEF-01), so it cannot be satisfied by any engine under the frozen scoring
contract. The candidate `edb2d62` underperforms the baseline `0704ab8` on held-out accuracy and PMO warm
latency; it adds readiness reporting (0 false-ready, but 22/22 expected-ready scenarios missed) and fixes the
exposed Change Phase selection. Phase 3 remains unaccepted. Product Owner UAT has not been performed.

Machine-readable results: `docs/UPI-PHASE3.3-C-R3-FINAL-BENCHMARK-RESULTS.json`.
Supporting evidence: `docs/UPI-PHASE3.3-C-R3-EVIDENCE/` (`adjudication.json`, `regression-verification.json`,
`scores-aggregate.json`, `snapshot-post-run.json`).

## 1. Scope and authorization

Authorized brief: "UPI — Phase 3.3-C-R3 — Final Controlled Benchmark Execution" (Product Owner, 2026-12-05).
R2 was accepted for dataset, scoring and index readiness only. R3 executed the remaining 60 real-repository
evaluations, preserved the 20 R2 generic-fixture evaluations, used the R2-corrected scoring contract, and did
not modify either frozen engine, the dataset, the references or the harness.

Valid evaluation accounting (final comparison):

| Group | Scenarios | Engine evaluations | Status |
|---|---|---|---|
| FOPX PM replacement | 15 | 30 | new in R3, all `ok` |
| Strategic Game replacement | 15 | 30 | new in R3, all `ok` |
| Generic fixture (preserved) | 10 | 20 | R2 routes re-scored, not rerun |
| **Total** | **40** | **80** | valid |

The 60 historical empty-repository results remain permanently invalid and are excluded. No evaluation was
regenerated, and no completed work was repeated.

Restrictions observed: no routing-engine modifications, no candidate optimization, no dataset or reference
changes, no index rebuilds between scenarios, no application-repository modification, no database access, no
benchmark-answer exposure to routing subprocesses or implementation agents, no Graphify, no external uploads,
no destructive operations, no push or deployment, no Phase 4 work, and no agent-performed PO UAT.

## 2. Frozen revisions and provenance

| Item | Revision / hash |
|---|---|
| Baseline engine | `0704ab8cbe2140946742c25fc9f3966f4d8e5512` |
| Candidate engine | `edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b` |
| Dataset / infrastructure | `2fa7f88` |
| Report addendum | `0b5a6ef` |
| Runner-safe scenarios SHA-256 | `6181a32f255f869bb12c5f62087861f44554ff0a816e17331f33a83d47937fdd` |
| Private reference canonical SHA-256 | `836d6aadad46e912873d7b97db5326f2c634e7bd3ed6ef4aa458323706f6bc0f` |
| R2 seal canonical SHA-256 | `8c4c0e8b7175fa5c866da03d069c7b425fc8e0b2f305696bc6dc5e1446df7c02` |
| PMO snapshot SHA-256 | `862cda421e8190c5cbca68aa5e2f61699c8b4a4a54c47fafa12de25cee70988a` |
| Strategic Game snapshot SHA-256 | `ad86550fc9ef50fecee282f107d17ad773fccfe2734ac5225f442f66e28fe025` |
| Engine fingerprint (both archives) | `6d3cba08654becbe5b07bb6e1924c8e1ec0d6d7e7d8c04e05c7fd63785c49a29` |

Preflight verified the R2 runner-safe and private-reference hashes under the documented R2 serialization
contracts (canonical JSON differs from LF-only normalisation), verified the seal hash recorded by R2, and
preserved the Phase 3.3-B generic-fixture seal unchanged. No re-seal or reference modification was performed.
The private reference (`C:\upi-r2-sealed\references\phase33c-r2-private-reference.json`) and the Phase 3.3-B
private reference stay outside the engine repository; routing subprocesses received only the runner-safe
scenario fields, and implementation/adjudication agents never received the private answers.

Snapshots: masters (`C:\upi-r2-snapshots\master\{pmo,strategic-game}`) and recovery copies
(`C:\upi-r2-recovery\{pmo,strategic-game}`) were hash-verified before and after execution; all four roots match
the expected snapshot hashes and contain **0 writable files** post-run. Read-only enforcement was verified by
actual write attempts, not Windows attributes alone.

## 3. Route evidence

Each scenario was routed by the frozen engine CLI with the real task text and the requested budget:

- Command form: `upi.py route --root <isolated work repo> --task "<scenario task>" --budget 16000 --no-write`.
- Requested budget: 16000 (source-reading hard cap 9600, enforced).
- `--no-write`: no task-scope manifests were written into the work copies. Route output was persisted
  immediately as raw route manifests under
  `C:\upi-r2-work\r3\output\raw\<revision>\<repository>\<scenario_id>.json` and scored results under
  `...\output\results\<revision>\<repository>\<scenario_id>.json`.
- `planning_state`: baseline focused 16 / needs-targeted-discovery 14; candidate focused 15 /
  needs-targeted-discovery 15.
- `route_confidence`: baseline medium 27 / low 3; candidate medium 25 / low 5.
- `deferred_critical_files`: 0 in all 60 routes. `deferred_symbols`: 398 baseline, 630 candidate.
- Unconfirmed relationships: not separately aggregated in the R3 artifacts (Unknown beyond per-route
  manifests); no routing decision was changed on that basis.
- Reachability evidence is statically extracted (`upi-reachability/1`, `runtime_proven=false`) and did not
  influence ranking.

No source-file inspection outside the routed selection plus routing-evidence review was performed, and no
engine source was changed by this task.

## 4. Execution integrity

Harness: `benchmarks/phase33a_harness.py`, unchanged. Sources were staged from the verified snapshots into
disjoint mutable work repositories per engine/repository; cache staging destinations were never used as their
own sources.

| Check | Result |
|---|---|
| Route results | 60/60 `ok`, 0 timeouts, 0 failures |
| Persistence | every route persisted immediately; state file enabled resume (baseline lane completed, candidate lane resumed after a host timeout without rerunning completed keys) |
| Index reuse | 4/4 reuse cells hit (`reused: True`), cache keys `d946e5…`, `b550f6…`, `2155a7…`, `e4db41…`; `validate` exit 0 in all four work copies |
| Index rebuilds between scenarios | none |
| Indexed content | PMO 1942 files / 15403 symbols / 78375 edges; SG 187 / 1992 / 2509 |
| Source integrity | PMO hash `862cda…`, SG hash `ad8655…`; source-file counts 2820 / 412 (includes the 132 supplied TypeScript 5.9.3 compiler files under `node_modules`) |
| Semantic providers | C# and TypeScript both operational and consumed; 17750 PMO and 895 SG 2.1 semantic edges used in every route |
| Fixture routes | 20 preserved routes re-scored only; no rerun |

**R3-DEF-02 (documented):** the first route per engine/repository work copy refreshed the reused index
(2 parsed files, reason `build-config-changed`) and conservatively re-analysed C# semantics, producing
PMO 78369 edges instead of 78375 (0.008%, files/symbols identical, symmetrical across both engines; reproduced
in the exposed-regression run). The harness reuse itself verified as intended; cold first-route latency is
excluded from warm statistics.

## 5. Scoring contract and adjudication

Frozen R2-corrected `benchmark_scoring`: hop credit only from emitted `handoff.integration_dependencies` with
both endpoints in selected evidence; index edges never promoted; directed hops; `calls` family and
`uses_type` family matching with `calls_*` prefix; cross-family never matches; readiness dimensions reported
separately from scenarios. **No scoring definition was changed during or after execution.**

Unjudged selected files were adjudicated by seven engine-blinded, isolated reviewers over 580 pairs
(path + metadata, sampled file reads): 109 relevant, 198 supporting, 273 irrelevant, 0 uncertain — 100% of
unjudged selected pairs covered. Judgments are stored separately from the sealed reference
(`C:\upi-r2-work\r3\adjudication-*`); per-pair rows are deliberately not committed to this repository to avoid
benchmark-answer exposure, only aggregate counts are committed. Uncertainty: single-pass LLM adjudication with the relevant/supporting
boundary being judgment-based; no human double-labeling.

## 6. Headline metrics (raw numerators / denominators)

Replacement set (60 evaluations, 30 scenarios):

| Metric | Baseline `0704ab8` | Candidate `edb2d62` | Target |
|---|---|---|---|
| Critical-file recall | 52/119 = 43.7% | 36/119 = 30.3% | ≥75% |
| Source-verified symbol recall | 31/151 = 20.5% | 26/151 = 17.2% | ≥60% |
| Applicable hop completeness | 10/114 = 8.8% | 5/114 = 4.4% | ≥80% (ceiling 69.3%) |
| Reference-labeled precision | 85/85 = 100% | 60/60 = 100% | ≥60% |
| Adjudicated precision (all selected) | 333/518 = 64.3% | 196/333 = 58.9% | ≥60% |
| False confidence | 5/30 | 4/30 | 0 |
| Zero critical-file recall routes | 5 | 8 | 0 |
| Hard-budget violations | 0/30 | 0/30 | 0 |
| Macro file recall | 42.5% | 29.8% | — |

Preserved fixture set (20 evaluations, 10 scenarios):

| Metric | Baseline | Candidate |
|---|---|---|
| Critical-file recall | 14/14 | 14/14 |
| Symbol recall | 13/18 = 72.2% | 14/18 = 77.8% |
| Hop completeness | 9/15 | 9/15 |
| Reference-labeled precision | 30/31 | 33/35 |
| False confidence | 2/10 | 2/10 |

Combined 80 valid evaluations (40 scenarios):

| Metric | Baseline | Candidate | Target |
|---|---|---|---|
| Critical-file recall | 66/133 = 49.6% | 50/133 = 37.6% | ≥75% |
| Symbol recall | 44/169 = 26.0% | 40/169 = 23.7% | ≥60% |
| Hop completeness | 19/129 = 14.7% | 14/129 = 10.9% | ≥80% (ceiling) |
| Reference-labeled precision | 115/116 | 93/95 | ≥60% |
| Adjudicated precision | 363/549 = 66.1% | 229/368 = 62.2% | ≥60% |
| False confidence | 7/40 | 6/40 | 0 |
| Zero critical-file recall routes | 5 | 8 | 0 |

The reference-labeled precision denominators count only reference-labeled selected files and are near-trivial;
the adjudicated figures are the gate-relevant precision evidence.

## 7. Readiness reporting

- **Baseline `0704ab8`: N/A.** The engine emits no readiness verdict and assesses 0/0 dimensions; every
  implementation-ready metric is unassessable, not "passed".
- **Candidate `edb2d62`:** readiness coverage 60/60 dimensions across 15 PMO + 15 SG replacement scenarios
  (160/160 across the combined 40 scenarios), false implementation-ready 0/40, missed implementation-ready
  24 (22 of 22 expected-ready replacement scenarios, 2 fixture positives).
- **Finding:** on the real repositories the candidate's verdict is constant "not implementation-ready"
  (22 wrong negatives, 8 correct negatives). The zero false-ready result is therefore vacuous: the verdict
  never fires. This is reported as a limitation, not as readiness capability.

## 8. Per-scenario results

### Replacement scenarios — baseline `0704ab8`

| Scenario | Repo | Tags | Ready | Planning | Conf | Files | Syms | Tokens | s | File | Symbol | Hop | Prec | Flags |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R2-PMO-01 | pmo | authorization,cross_layer_http,security | P | needs-targeted-discovery | medium | 20 | 57 | 9592 | 166.4373 | 2/5 | 1/7 | 0/4 | 4/4 | - |
| R2-PMO-02 | pmo | persistence | P | needs-targeted-discovery | medium | 17 | 66 | 9598 | 10.8279 | 4/7 | 2/11 | 1/4 | 6/6 | - |
| R2-PMO-03 | pmo | frontend | P | focused | medium | 16 | 43 | 9591 | 7.5014 | 2/3 | 2/3 | 1/2 | 2/2 | - |
| R2-PMO-04 | pmo | shared_infrastructure,cross_module_dependency,persistence | P | needs-targeted-discovery | medium | 16 | 62 | 9593 | 8.3932 | 2/5 | 1/8 | 0/4 | 3/3 | - |
| R2-PMO-05 | pmo | compound_task,frontend,cross_module_dependency | P | needs-targeted-discovery | medium | 23 | 58 | 9596 | 7.9248 | 2/5 | 0/9 | 0/4 | 3/3 | - |
| R2-PMO-06 | pmo | production_reachability,authorization,cross_layer_http,frontend | P | focused | medium | 21 | 52 | 9596 | 8.3302 | 1/5 | 0/6 | 1/6 | 4/4 | - |
| R2-PMO-07 | pmo | readiness_negative | N | focused | medium | 26 | 61 | 9593 | 6.9236 | 3/5 | 0/5 | 0/2 | 3/3 | - |
| R2-PMO-08 | pmo | readiness_negative | N | focused | medium | 22 | 51 | 9594 | 6.7682 | 2/4 | 0/5 | 0/2 | 2/2 | false-conf |
| R2-PMO-09 | pmo | shared_infrastructure,security | P | needs-targeted-discovery | low | 19 | 48 | 9596 | 7.8325 | 0/3 | 0/4 | 0/4 | 1/1 | zero-recall |
| R2-PMO-10 | pmo | generated_contract,cross_layer_http,frontend | P | needs-targeted-discovery | medium | 18 | 44 | 9593 | 10.3068 | 0/4 | 0/4 | 0/4 | 0/0 | zero-recall |
| R2-PMO-11 | pmo | authorization,cross_module_dependency | P | focused | medium | 19 | 57 | 9597 | 10.7731 | 1/4 | 0/4 | 0/4 | 2/2 | - |
| R2-PMO-12 | pmo | persistence,cross_module_dependency | P | focused | medium | 18 | 54 | 9593 | 10.5156 | 0/3 | 0/3 | 0/5 | 1/1 | zero-recall |
| R2-PMO-13 | pmo | frontend,readiness_negative | N | needs-targeted-discovery | medium | 20 | 63 | 9595 | 10.458 | 1/3 | 1/3 | 1/2 | 3/3 | - |
| R2-PMO-14 | pmo | compound_task,cross_layer_http,persistence,production_reachability | P | focused | medium | 20 | 58 | 9592 | 10.6624 | 5/5 | 3/6 | 0/6 | 6/6 | - |
| R2-PMO-15 | pmo | background_processing,readiness_negative | N | needs-targeted-discovery | medium | 23 | 50 | 9592 | 10.6521 | 3/3 | 1/5 | 1/3 | 6/6 | false-conf |
| R2-SG-01 | strategic-game | frontend,cross_layer_http | P | focused | medium | 12 | 45 | 9594 | 12.8142 | 1/3 | 1/6 | 1/5 | 2/2 | - |
| R2-SG-02 | strategic-game | authorization,persistence,cross_module_dependency | P | focused | medium | 16 | 41 | 9596 | 0.9939 | 2/4 | 1/6 | 0/6 | 3/3 | - |
| R2-SG-03 | strategic-game | cross_layer_http,production_reachability,compound_task | P | focused | medium | 15 | 57 | 9599 | 1.0906 | 1/4 | 1/6 | 2/7 | 4/4 | - |
| R2-SG-04 | strategic-game | background_processing,cross_module_dependency | P | needs-targeted-discovery | low | 12 | 40 | 9594 | 1.027 | 1/3 | 3/5 | 0/5 | 3/3 | - |
| R2-SG-05 | strategic-game | persistence,shared_infrastructure | P | focused | medium | 20 | 85 | 9600 | 0.9297 | 4/4 | 1/4 | 1/4 | 5/5 | - |
| R2-SG-06 | strategic-game | security,authorization | P | focused | medium | 12 | 38 | 9591 | 1.1431 | 1/3 | 1/3 | 0/4 | 3/3 | - |
| R2-SG-07 | strategic-game | readiness_negative,cross_module_dependency | N | focused | medium | 13 | 36 | 7970 | 0.9484 | 2/4 | 1/4 | 0/3 | 2/2 | false-conf |
| R2-SG-08 | strategic-game | readiness_negative | N | needs-targeted-discovery | medium | 12 | 43 | 9599 | 1.0968 | 1/3 | 2/3 | 0/1 | 1/1 | false-conf |
| R2-SG-09 | strategic-game | shared_infrastructure,cross_layer_http | P | needs-targeted-discovery | medium | 16 | 57 | 9597 | 0.8597 | 0/3 | 0/3 | 0/2 | 2/2 | zero-recall |
| R2-SG-10 | strategic-game | generated_contract,frontend,cross_layer_http | P | focused | medium | 17 | 65 | 9594 | 0.9718 | 2/6 | 1/5 | 0/2 | 2/2 | - |
| R2-SG-11 | strategic-game | production_reachability,persistence,frontend | P | needs-targeted-discovery | medium | 15 | 60 | 9593 | 0.9816 | 0/3 | 0/3 | 0/7 | 1/1 | zero-recall |
| R2-SG-12 | strategic-game | frontend,readiness_negative | N | needs-targeted-discovery | low | 13 | 23 | 6891 | 0.9419 | 3/3 | 2/3 | 0/3 | 4/4 | - |
| R2-SG-13 | strategic-game | security,authorization | P | focused | medium | 16 | 56 | 9578 | 1.1645 | 2/4 | 3/6 | 0/3 | 3/3 | - |
| R2-SG-14 | strategic-game | compound_task,cross_layer_http,cross_module_dependency | P | needs-targeted-discovery | medium | 18 | 50 | 9599 | 1.0442 | 1/4 | 1/6 | 0/3 | 1/1 | - |
| R2-SG-15 | strategic-game | background_processing,readiness_negative,cross_module_dependency | N | focused | medium | 13 | 42 | 9596 | 0.9527 | 3/4 | 2/5 | 1/3 | 3/3 | false-conf |

### Replacement scenarios — candidate `edb2d62`

| Scenario | Repo | Tags | Ready | Planning | Conf | Files | Syms | Tokens | s | File | Symbol | Hop | Prec | Flags |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R2-PMO-01 | pmo | authorization,cross_layer_http,security | P | needs-targeted-discovery | medium | 13 | 35 | 9544 | 217.0375 | 2/5 | 2/7 | 0/4 | 4/4 | - |
| R2-PMO-02 | pmo | persistence | P | needs-targeted-discovery | medium | 9 | 32 | 9579 | 13.6834 | 3/7 | 3/11 | 1/4 | 4/4 | - |
| R2-PMO-03 | pmo | frontend | P | focused | medium | 12 | 35 | 9512 | 13.6448 | 2/3 | 1/3 | 1/2 | 2/2 | - |
| R2-PMO-04 | pmo | shared_infrastructure,cross_module_dependency,persistence | P | needs-targeted-discovery | medium | 13 | 48 | 9539 | 15.5926 | 0/5 | 0/8 | 0/4 | 1/1 | zero-recall |
| R2-PMO-05 | pmo | compound_task,frontend,cross_module_dependency | P | needs-targeted-discovery | medium | 13 | 56 | 9599 | 16.4015 | 2/5 | 1/9 | 0/4 | 2/2 | - |
| R2-PMO-06 | pmo | production_reachability,authorization,cross_layer_http,frontend | P | focused | medium | 19 | 64 | 9579 | 15.8916 | 1/5 | 0/6 | 0/6 | 3/3 | - |
| R2-PMO-07 | pmo | readiness_negative | N | focused | medium | 16 | 61 | 9559 | 14.8268 | 2/5 | 1/5 | 0/2 | 2/2 | - |
| R2-PMO-08 | pmo | readiness_negative | N | focused | medium | 10 | 28 | 9580 | 16.5658 | 1/4 | 1/5 | 0/2 | 1/1 | false-conf |
| R2-PMO-09 | pmo | shared_infrastructure,security | P | needs-targeted-discovery | low | 12 | 32 | 9592 | 14.5092 | 0/3 | 0/4 | 0/4 | 0/0 | zero-recall |
| R2-PMO-10 | pmo | generated_contract,cross_layer_http,frontend | P | needs-targeted-discovery | medium | 12 | 37 | 9570 | 18.7999 | 1/4 | 1/4 | 0/4 | 1/1 | - |
| R2-PMO-11 | pmo | authorization,cross_module_dependency | P | focused | medium | 11 | 37 | 9600 | 18.0253 | 1/4 | 0/4 | 0/4 | 3/3 | - |
| R2-PMO-12 | pmo | persistence,cross_module_dependency | P | focused | medium | 13 | 50 | 9580 | 14.0356 | 0/3 | 0/3 | 0/5 | 0/0 | zero-recall |
| R2-PMO-13 | pmo | frontend,readiness_negative | N | needs-targeted-discovery | medium | 10 | 29 | 9577 | 9.1496 | 1/3 | 1/3 | 1/2 | 3/3 | - |
| R2-PMO-14 | pmo | compound_task,cross_layer_http,persistence,production_reachability | P | focused | medium | 12 | 50 | 9567 | 9.2592 | 3/5 | 2/6 | 0/6 | 4/4 | - |
| R2-PMO-15 | pmo | background_processing,readiness_negative | N | needs-targeted-discovery | medium | 12 | 32 | 9509 | 14.9311 | 2/3 | 0/5 | 0/3 | 4/4 | false-conf |
| R2-SG-01 | strategic-game | frontend,cross_layer_http | P | needs-targeted-discovery | low | 9 | 34 | 9513 | 9.581 | 1/3 | 1/6 | 0/5 | 1/1 | - |
| R2-SG-02 | strategic-game | authorization,persistence,cross_module_dependency | P | focused | medium | 12 | 37 | 9577 | 1.3565 | 1/4 | 1/6 | 0/6 | 2/2 | - |
| R2-SG-03 | strategic-game | cross_layer_http,production_reachability,compound_task | P | needs-targeted-discovery | low | 10 | 37 | 9596 | 1.6198 | 1/4 | 1/6 | 0/7 | 2/2 | - |
| R2-SG-04 | strategic-game | background_processing,cross_module_dependency | P | focused | medium | 8 | 31 | 9508 | 1.6231 | 0/3 | 0/5 | 0/5 | 2/2 | zero-recall |
| R2-SG-05 | strategic-game | persistence,shared_infrastructure | P | focused | medium | 12 | 46 | 9358 | 1.3263 | 2/4 | 1/4 | 1/4 | 3/3 | - |
| R2-SG-06 | strategic-game | security,authorization | P | focused | medium | 9 | 36 | 9542 | 1.8489 | 1/3 | 1/3 | 0/4 | 2/2 | - |
| R2-SG-07 | strategic-game | readiness_negative,cross_module_dependency | N | focused | medium | 10 | 39 | 9588 | 1.6783 | 1/4 | 1/4 | 0/3 | 2/2 | false-conf |
| R2-SG-08 | strategic-game | readiness_negative | N | needs-targeted-discovery | low | 7 | 20 | 9547 | 1.5687 | 0/3 | 0/3 | 0/1 | 0/0 | zero-recall |
| R2-SG-09 | strategic-game | shared_infrastructure,cross_layer_http | P | needs-targeted-discovery | medium | 10 | 35 | 9451 | 1.4006 | 0/3 | 0/3 | 0/2 | 2/2 | zero-recall |
| R2-SG-10 | strategic-game | generated_contract,frontend,cross_layer_http | P | needs-targeted-discovery | low | 9 | 38 | 9493 | 1.5277 | 1/6 | 1/5 | 0/2 | 1/1 | - |
| R2-SG-11 | strategic-game | production_reachability,persistence,frontend | P | needs-targeted-discovery | medium | 10 | 28 | 9562 | 1.6623 | 0/3 | 0/3 | 0/7 | 1/1 | zero-recall |
| R2-SG-12 | strategic-game | frontend,readiness_negative | N | focused | medium | 11 | 27 | 9574 | 1.507 | 3/3 | 2/3 | 0/3 | 4/4 | - |
| R2-SG-13 | strategic-game | security,authorization | P | focused | medium | 9 | 38 | 9525 | 1.6918 | 1/4 | 2/6 | 0/3 | 1/1 | - |
| R2-SG-14 | strategic-game | compound_task,cross_layer_http,cross_module_dependency | P | needs-targeted-discovery | medium | 11 | 28 | 9541 | 1.4006 | 0/4 | 0/6 | 0/3 | 0/0 | zero-recall |
| R2-SG-15 | strategic-game | background_processing,readiness_negative,cross_module_dependency | N | focused | medium | 9 | 30 | 9543 | 1.4325 | 3/4 | 2/5 | 1/3 | 3/3 | false-conf |

### Generic fixture scenarios (preserved R2 routes) — baseline 0704ab8

| Scenario | File | Symbol | Hop | Precision | False-conf | Budget |
|---|---|---|---|---|---|---|
| GEN-01 | 1/1 | 2/2 | 0/1 | 2/2 | 0 | no |
| GEN-02 | 1/1 | 0/2 | 0/2 | 3/3 | 0 | no |
| GEN-03 | 2/2 | 2/2 | 2/2 | 4/4 | 0 | no |
| GEN-04 | 3/3 | 2/3 | 0/2 | 3/3 | 0 | no |
| GEN-05 | 1/1 | 1/1 | 1/1 | 3/3 | 0 | no |
| GEN-06 | 1/1 | 0/1 | 0/1 | 4/4 | 1 | no |
| GEN-07 | 1/1 | 1/1 | 2/2 | 3/3 | 0 | no |
| GEN-08 | 1/1 | 1/1 | 0/0 | 2/2 | 1 | no |
| GEN-09 | 1/1 | 3/3 | 1/1 | 2/3 | 0 | no |
| GEN-10 | 2/2 | 1/2 | 3/3 | 4/4 | 0 | no |

### Generic fixture scenarios (preserved R2 routes) — candidate edb2d62

| Scenario | File | Symbol | Hop | Precision | False-conf | Budget |
|---|---|---|---|---|---|---|
| GEN-01 | 1/1 | 2/2 | 0/1 | 2/2 | 0 | no |
| GEN-02 | 1/1 | 0/2 | 0/2 | 3/3 | 0 | no |
| GEN-03 | 2/2 | 2/2 | 2/2 | 5/5 | 0 | no |
| GEN-04 | 3/3 | 2/3 | 0/2 | 4/4 | 0 | no |
| GEN-05 | 1/1 | 1/1 | 1/1 | 3/3 | 0 | no |
| GEN-06 | 1/1 | 1/1 | 0/1 | 4/4 | 1 | no |
| GEN-07 | 1/1 | 1/1 | 2/2 | 3/3 | 0 | no |
| GEN-08 | 1/1 | 1/1 | 0/0 | 2/3 | 1 | no |
| GEN-09 | 1/1 | 3/3 | 1/1 | 3/4 | 0 | no |
| GEN-10 | 2/2 | 1/2 | 3/3 | 4/4 | 0 | no |

### By repository — baseline 0704ab8

| Repository | Scenarios | File | Symbol | Hop | Ref-labeled prec | Zero-recall |
|---|---|---|---|---|---|---|
| pmo | 15 | 28/64 | 11/83 | 5/56 | 46/46 | 3 |
| strategic-game | 15 | 24/55 | 20/68 | 5/58 | 39/39 | 2 |

### By coverage tag — baseline 0704ab8

| Tag | Scenarios | File | Symbol | Hop | False-conf |
|---|---|---|---|---|---|
| authorization | 6 | 9/25 | 6/32 | 1/27 | 0/6 |
| background_processing | 3 | 7/10 | 6/15 | 2/11 | 2/3 |
| compound_task | 4 | 9/18 | 5/27 | 2/20 | 0/4 |
| cross_module_dependency | 9 | 14/36 | 9/50 | 1/37 | 2/9 |
| production_reachability | 4 | 7/17 | 4/21 | 3/26 | 0/4 |
| readiness_negative | 8 | 18/29 | 9/33 | 3/19 | 5/8 |
| security | 4 | 5/15 | 5/20 | 0/15 | 0/4 |

### By expected readiness — baseline 0704ab8

| Readiness | Scenarios | File | Symbol | Hop | False-ready | Missed-ready |
|---|---|---|---|---|---|---|
| negative | 8 | 18/29 | 9/33 | 3/19 | 0/0 | 0 |
| positive | 22 | 34/90 | 22/118 | 7/95 | 0/0 | 0 |

### By repository — candidate edb2d62

| Repository | Scenarios | File | Symbol | Hop | Ref-labeled prec | Zero-recall |
|---|---|---|---|---|---|---|
| pmo | 15 | 21/64 | 13/83 | 3/56 | 34/34 | 3 |
| strategic-game | 15 | 15/55 | 13/68 | 2/58 | 26/26 | 5 |

### By coverage tag — candidate edb2d62

| Tag | Scenarios | File | Symbol | Hop | False-conf |
|---|---|---|---|---|---|
| authorization | 6 | 7/25 | 6/32 | 0/27 | 0/6 |
| background_processing | 3 | 5/10 | 2/15 | 1/11 | 2/3 |
| compound_task | 4 | 6/18 | 4/27 | 0/20 | 0/4 |
| cross_module_dependency | 9 | 8/36 | 5/50 | 1/37 | 2/9 |
| production_reachability | 4 | 5/17 | 3/21 | 0/26 | 0/4 |
| readiness_negative | 8 | 13/29 | 8/33 | 2/19 | 4/8 |
| security | 4 | 4/15 | 5/20 | 0/15 | 0/4 |

### By expected readiness — candidate edb2d62

| Readiness | Scenarios | File | Symbol | Hop | False-ready | Missed-ready |
|---|---|---|---|---|---|---|
| negative | 8 | 13/29 | 8/33 | 2/19 | 0/8 | 0 |
| positive | 22 | 23/90 | 18/118 | 3/95 | 0/22 | 22 |

### Efficiency

| Metric | baseline `0704ab8` | candidate `edb2d62` |
|---|---|---|
| Selected files (30 routes) | 518 | 333 |
| Selected files mean | 17.3 | 11.1 |
| Selected symbol evidence (30 routes) | 2640 | 1548 |
| Selected symbol evidence mean | 88 | 51.6 |
| Estimated source-reading tokens | 283502 | 286404 |
| Estimated tokens mean | 9450.1 | 9546.8 |
| Deferred symbols | 398 | 630 |
| Deferred critical files | 0 | 0 |
| All replacement routes median s (cold included) | 6.7682 | 9.1496 |
| All replacement routes P95 s | 12.8142 | 18.7999 |
| All replacement routes max s | 166.4373 | 217.0375 |
| Warm pmo median s (14 routes) | 9.35 | 14.8789 |
| Cold first route pmo s | 166.4373 | 217.0375 |
| Warm strategic-game median s (14 routes) | 0.9878 | 1.5482 |
| Cold first route strategic-game s | 12.8142 | 9.581 |
| Warm combined median s (28 routes) | 3.9664 | 5.4992 |
| Warm combined P95 s | 10.7731 | 18.0253 |
| Warm combined max s | 10.8279 | 18.7999 |

Planning states: baseline focused 16 / needs-targeted-discovery 14; candidate focused 15 / needs-targeted-discovery 15. Route confidence: baseline medium 27 / low 3; candidate medium 25 / low 5.

## 9. Failed scenarios and root causes

- **Zero critical-file recall (baseline 5, candidate 8).**
  Baseline: `R2-PMO-09`, `R2-PMO-10`, `R2-PMO-12`, `R2-SG-09`, `R2-SG-11`.
  Candidate: `R2-PMO-04`, `R2-PMO-09`, `R2-PMO-12`, `R2-SG-04`, `R2-SG-08`, `R2-SG-09`, `R2-SG-11`,
  `R2-SG-14`. Root cause is selection drift into shared infrastructure/generated contracts away from the
  scenario's critical files; candidate selects fewer files on average (11.1 vs 17.3) and loses critical
  coverage first.
- **False confidence (baseline `R2-PMO-08`, `R2-PMO-15`, `R2-SG-07`, `R2-SG-08`, `R2-SG-15`; candidate
  `R2-PMO-08`, `R2-PMO-15`, `R2-SG-07`, `R2-SG-15`).** High/medium confidence paired with low recall.
  Both engines also report medium confidence on 25–27 of 30 scenarios, i.e. confidence is not discriminating.
- **Hop completeness.** 79 of 114 applicable hops are uncreditable by contract (R3-DEF-01); of the creditable
  35, baseline retrieves 10 and candidate 5. Retrieval of multi-file request/command chains over HTTP and
  module boundaries is the dominant gap.
- **Closest pass:** `R2-PMO-14` (5/5 files baseline) still scores 0/6 hops; `R2-SG-15` (3/4 files both,
  1/3 hops) is the best structured cross-layer case.
- **Client-side vs server-side processing.** `R2-SG-04` is a client-side periodic recomputation scenario
  (baseline 1/3 files, candidate 0/3) and must **not** be read as server-side background-worker coverage.
  `R2-SG-15` is the server-side sweep case (3/4 files, 1/3 hops, both engines) and is reported separately.

## 10. Material defects (reported, scoring unchanged)

**R3-DEF-01 — hop vocabulary ceiling.** 35 of 114 applicable reference hops use relation names outside the
frozen matching vocabulary: `controller_to_handler` 13, `handler_to_repository` 5, `component_to_component` 5,
`registers` 2, `persists_entity` 2, `reexports` 1, `route_to_component` 1, `registers_service` 1,
`applies_configuration` 1, `registers_middleware` 1, `generates` 1, `component_to_client_api` 1,
`registers_hosted_service` 1. These hops can never be credited, so maximum achievable hop completeness is
79/114 = 69.3% < 80%. The measured hop values are therefore not acceptance-grade for that gate. Per the brief,
the definitions were not changed in response to this result; the defect is documented for a PO decision.

**R3-DEF-02 — first-route index refresh.** Described in section 4. Impact is bounded (0.008% edge delta,
symmetric, cold latency excluded); reuse itself was verified.

## 11. Exposed regression verification (not counted toward held-out metrics)

- **Change Phase (FOPX PM):** baseline selects the retired `ProjectPhaseGateSideSheet.tsx` and misses
  `ProjectHeader.tsx`; candidate selects `ChangePhaseSettings.tsx` + `ProjectHeader.tsx` and not the retired
  sheet. Candidate fixes the exposed defect.
- **Payment requests:** the documented client→controller chain is only partially retrieved by both. Baseline
  retrieves `myWork.ts → payment controllers` (`CALLS_API_ENDPOINT`) but not the component; candidate retrieves
  `ProjectPaymentRequests.tsx → planned-payments.ts` (`CALLS_IMPORTED_SYMBOL`) but no controller, and the
  documented `tsx → project-financials.ts` hop is retrieved by neither. Neither engine retrieves the full chain.
- **Cross-module recovery:** baseline 38 cross-module hops, candidate 69 in the same run.
- **SG module ownership:** `REG-SG-api-contract` baseline → `countries` (medium confidence), candidate →
  `shared-contracts` (low confidence); economy and world-map stable in both.
- **Providers:** C# and TypeScript evidence present and consumed in both engines (17750 / 895 semantic edges).
- Document upload, MPP import, permission catalog, roles admin and the SG Phase 2.1 cases were exercised in the
  same regression pass; no new failure was observed beyond the items above. OD-32 evidence was not invented.

## 12. Acceptance gate matrix

| Gate | Baseline | Candidate | Result |
|---|---|---|---|
| Critical-file recall ≥ 75% | 52/119 = 43.7% (66/133 = 49.6% at 80) | 36/119 = 30.3% (50/133 = 37.6%) | FAIL both |
| Symbol recall ≥ 60% | 31/151 = 20.5% (44/169 = 26.0%) | 26/151 = 17.2% (40/169 = 23.7%) | FAIL both |
| Labeled precision ≥ 60% | 333/518 = 64.3% adjudicated (363/549 = 66.1%) | 196/333 = 58.9% (229/368 = 62.2%) | PASS baseline; FAIL candidate on replacement set |
| Hop completeness ≥ 80% | 10/114 = 8.8% | 5/114 = 4.4% | FAIL both; metric ceiling 69.3% (R3-DEF-01) |
| False implementation-ready = 0 | N/A (not assessable) | 0/40; 24 missed | PASS candidate (vacuous); N/A baseline |
| False confidence = 0 | 5/30 | 4/30 | FAIL both |
| Zero-recall routes = 0 | 5 | 8 | FAIL both |
| Median warm latency ≤ 7 s | PMO 9.35 s / SG 0.99 s (combined 28-route 3.97 s) | PMO 14.88 s / SG 1.55 s (combined 5.50 s) | FAIL on PMO both; combined medians pass but mix two latency regimes |
| Hard-budget violations = 0 | 0/30 | 0/30 | PASS |
| Benchmark leakage = 0 | guard test OK | guard test OK | PASS |
| Graphify dependencies = 0 | guard test OK | guard test OK | PASS |

Latency detail (all replacement routes, cold included): baseline median 6.77 s / P95 12.81 s / max 166.44 s;
candidate median 9.15 s / P95 18.80 s / max 217.04 s. Cold first routes: 166.44 s / 217.04 s (PMO) and
12.81 s / 9.58 s (SG).

Efficiency (30 replacement routes per engine): selected files 17.3 mean / 518 total vs 11.1 / 333; selected
symbol evidence 88 / 2640 vs 51.6 / 1548; estimated source-reading tokens 283 502 vs 286 404 (mean 9450 vs
9547, hard cap 9600); actual model tokens are not measurable because the route is a deterministic CLI that
invokes no LLM — the `token_plan` estimate is the only accounting. Candidate reads fewer files at equal token
cost and lower accuracy: no accuracy/cost trade-off advantage was demonstrated.

## 13. Verification commands and results

| Command | Result |
|---|---|
| `phase33a_harness.py` (60 replacement routes) | 60/60 `ok`, 0 failures, 0 timeouts |
| `upi.py validate` in each of the 4 work copies | exit 0 |
| `phase33c_r2_rescore.py` on preserved fixture routes | 10/10 scenarios, no missing; aggregates identical to the R2 corrected summary |
| `python -m unittest tests.test_phase2_verification.BenchmarkIntegrityTest tests.test_regression.UpIRegressionTest` | 11 tests OK (leakage zero, Graphify zero) |
| Private-reference path/symbol leak scan over all R3 repo artifacts | 0 leaked paths, 0 leaked qualified symbols |
| Post-run snapshot hash + writability check (4 roots) | all match, 0 writable files |
| `build_results.py` → results JSON | regenerated deterministically; schema `upi-phase33c-r3-final-benchmark-results/1` |

## 14. Limitations and unverified items

- Replacement reference labels were authored once and held out; the scoring contract was frozen before
  execution and unchanged.
- Adjudication is single-pass LLM review (0 uncertain, no human double-labeling); supporting/relevant
  boundaries are judgment-based.
- Baseline readiness is unassessable (N/A); candidate readiness is degenerate (always negative).
- Reachability is static evidence only; runtime behaviour was not proven or measured.
- The PMO working tree HEAD moved externally during the session (to `c9148a5`); no benchmark input depends on
  the live PMO tree, which was sourced from the verified snapshot.
- First-route index refresh (R3-DEF-02) means the evaluated PMO graph differs from the reused index by
  6 edges (0.008%); warm latency excludes those routes.
- Exposed-regression cases are excluded from held-out metrics and are not acceptance evidence by themselves.
- Efficiency actual tokens (model-level) are Not measurable in this harness (see section 12).
- PO UAT: not performed (prohibited to agents).

## 15. Final disposition

`CONTROLLED BENCHMARK COMPLETED — PENDING PO ACCEPTANCE`

The controlled execution is complete and evidence is preserved. The benchmark outcome is negative for both
frozen engines; acceptance is not recommended. Remaining blockers before any Phase 3 acceptance decision:
resolve the R3-DEF-01 hop-vocabulary ceiling by PO decision (not by silent metric change), decide on R3-DEF-02
first-route refresh handling, and address the accuracy/false-confidence/zero-recall gaps. R3 acceptance itself
remains with the Product Owner.
