# UPI Phase 3.3-B Independent Acceptance Dataset Preparation Report

**Status: INDEPENDENT ACCEPTANCE DATASET READY — PENDING PO REVIEW**

This report documents Phase 3.3-B dataset preparation only. No full acceptance benchmark was executed, no routing engine was changed, no frozen engine revision was modified, and no application repository was modified.

## 1. Mandatory inputs and UPI route evidence

- Read: `AGENTS.md`, `SKILL.md`, `docs/UPI-PHASE3.3-A-INFRASTRUCTURE-REPORT.md`, `docs/UPI-PHASE3.2-INDEPENDENT-ACCEPTANCE-REPORT.md`, `docs/UPI-ENGINE-ISSUE-REGISTER.md`, `benchmarks/README.md`, `benchmarks/benchmark_scoring.py`, `benchmarks/phase33a_harness.py`.
- UPI skill-runtime fallback: `universal-project-intelligence` skill unavailable (`skill_not_found`); followed documented AGENTS fallback and loaded `SKILL.md` directly. UPI commands were executed.
- Prep-task route (infrastructure preparation only; no acceptance-task routing): `docs/architecture/task-scopes/20261203T204007-upi-phase-3-3-b-independent-acceptance-dataset-pre-3a4bb.json` / `.md`. `planning_state=focused`, `route_confidence=medium`, 11 files / 57 symbols, 3,223 / 9,600 source tokens, no deferred critical files/symbols. Index updated false.

## 2. Governance and independence

- Frozen baseline: `0704ab8cbe2140946742c25fc9f3966f4d8e5512`
- Frozen candidate: `edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b`
- Infrastructure baseline: `0dad279` (Phase 3.3-A)
- No acceptance-task `upi.py route`/`upi.ps1 route` was run during dataset preparation. No acceptance routing manifests/results were inspected before sealing.
- Reference authoring used isolated general subagents with exclusive ownership: PMO-A `ses_dc2538f49ffeglyv2XthlmlDuG` (PMO-01..08), PMO-B `ses_dc2538edfffee6B4oZPsk2NsSL` (PMO-09..15), SG-A `ses_dc2538ba3ffe1U64IS4XqJeLsy` (SG-01..08), SG-B `ses_dc2538b45ffez9q7gjQEdDS6Ox` (SG-09..15). Each was instructed: no acceptance-task routing, no task-scope inspection for acceptance tasks, read-only snapshot only, write only to assigned private working dir.
- Main agent authored the 10 generic orders-demo fixture scenarios (GEN-01..10) by direct source inspection, because the fixture is small and exposed; these are new scenarios, not the 5 exposed ones. This is an independence limitation disclosed below.
- SG-B initially produced wrong schema; same subagent rewrote it into required schema with source verification. SG-A reclassified SG-07/SG-08 to add source-verified critical files after validator warning. Both changes were subagent-authored and recorded.

## 3. Source snapshot freeze

| Repository | Source snapshot SHA-256 | Prefix | Git HEAD (staged metadata) | Dirty | Files | Config SHA-256 |
|---|---|---:|---:|---:|---:|---|
| pmo | 4919745538b4dce7c709092ed2b89d1888f3a5684408806545e0af27c3fbd9fa | 4919745538b4 | 04231dcd85684e5e70e7094e3335e8f5e9018c4f | true | 2683 | ba0e236a198ffdc96e077f431d717c20b6742d695f5ae97a0e7c6dc7046da8f2 |
| strategic-game | 8840bc6a15cf141dfbf2cfbf270b752c9c76f3cb41dfbc5344f690460fff5ba2 | 8840bc6a15cf | e500046805676a03108130ef8fb8199204aa9053 | true | 225 | e03f78ac32a160009aff35821446595804f18dc19a1ab98bf5c105455d3e1ebe |

Verified against `docs/UPI-PHASE3.3-A-EVIDENCE/canonical-run/source-snapshots/*.json` and recomputed by normalized hash from staged snapshots in `C:\p33a\cache\source-snapshots\*\repo` (exclude `docs/architecture`, `node_modules` per harness convention). Full hashes match exactly. Application repos remained read-only.

Generic fixture scenarios use `benchmarks/fixtures/orders-demo` (repository key `orders-demo-fixture`) as neutral fixture; not a PMO/Strategic-Game app snapshot.

## 4. Dataset composition

| Repository / fixture | Scenarios | IDs |
|---|---:|---|
| pmo | 15 | PMO-01..PMO-15 |
| strategic-game | 15 | SG-01..SG-15 |
| orders-demo-fixture (generic/neutral) | 10 | GEN-01..GEN-10 |
| **Total** | **40** | |

Complexity: low 9, medium 21, high 10. Readiness: positive 24, negative 16. Low-confidence/ambiguity-bearing: 7.

| Scenario | Repo | Complexity | Ready | Confidence | Intent |
|---|---|---:|---:|---:|---|
| GEN-01 | orders-demo-fixture | low | no | high | frontend-bug-fix |
| GEN-02 | orders-demo-fixture | low | yes | high | shared-infrastructure-bug-fix |
| GEN-03 | orders-demo-fixture | medium | yes | high | backend-bug-fix |
| GEN-04 | orders-demo-fixture | medium | no | medium | persistence-model-fix |
| GEN-05 | orders-demo-fixture | medium | no | medium | frontend-bug-fix |
| GEN-06 | orders-demo-fixture | low | no | low | backend-feature-gap |
| GEN-07 | orders-demo-fixture | low | no | medium | frontend-api-contract-fix |
| GEN-08 | orders-demo-fixture | low | no | low | shared-contract-fix |
| GEN-09 | orders-demo-fixture | low | no | high | persistence-bug-fix |
| GEN-10 | orders-demo-fixture | medium | no | medium | cross-layer-contract-fix |
| PMO-01 | pmo | low | yes | high | Improve frontend permission gate messaging without changing authorization semantics. |
| PMO-02 | pmo | medium | yes | high | Extend backend portfolio list endpoint and service query with status filtering. |
| PMO-03 | pmo | high | yes | high | Verify and adjust cross-layer portfolio financial rollup flow from React page to API endpoint. |
| PMO-04 | pmo | medium | yes | medium | Introduce a new persisted portfolio field across domain and EF Core persistence layers. |
| PMO-05 | pmo | medium | no | medium | Assess and align authorization/permission coverage for portfolio lifecycle actions across API and frontend. |
| PMO-06 | pmo | medium | no | medium | Align shared TypeScript portfolio contracts with actual frontend delivery usage. |
| PMO-07 | pmo | high | no | low | Add export capability for portfolio cash-flow data from the web UI. |
| PMO-08 | pmo | high | no | high | Assess feasibility of replacing portfolio persistence technology under unchanged API contracts. |
| PMO-09 | pmo | medium | yes | high | Change reminder recipient eligibility in the background meeting reminder workflow without regressing idempotent dispatch behavior. |
| PMO-10 | pmo | medium | yes | medium | Extend the permission/role authorization contract consistently across backend catalog and frontend permission map. |
| PMO-11 | pmo | low | yes | high | Add missing API type contracts to the shared-types package and make them available through its public exports. |
| PMO-12 | pmo | medium | yes | high | Trace a production-reachable UI path from route to permission guard to page component and relevant backend permission contract. |
| PMO-13 | pmo | high | yes | medium | Deliver a compound cross-layer change spanning backend DTO mapping, frontend API contract, and UI rendering for planned payments. |
| PMO-14 | pmo | medium | no | low | Assess whether a requested scheduler/SMS escalation change can be implemented safely from repository evidence alone. |
| PMO-15 | pmo | medium | yes | high | Verify and align production-reachable UI permission gating with backend authorization for Cost & Utilization export. |
| SG-01 | strategic-game | medium | yes | high | Frontend implementation change in the web auth API client around session restore single-flight behavior and explicit logout clearing. |
| SG-02 | strategic-game | high | yes | high | Backend service/auth change across API, application handler, token generation, and session revocation authority. |
| SG-03 | strategic-game | high | yes | high | Cross-layer HTTP execution change spanning web API client, ASP.NET controller, MediatR query handler, and persistence-backed read model. |
| SG-04 | strategic-game | high | yes | medium | Backend refactor touching cross-module dependencies among economy application handlers, configuration, settlement, game clock, world ownership, and repositories. |
| SG-05 | strategic-game | medium | yes | high | Persistence/EF Core modeling and configuration task for identity session revocation authority. |
| SG-06 | strategic-game | medium | yes | high | Auth/authorization review and backend hardening across API attributes, fallback policy, and server-side ownership checks. |
| SG-07 | strategic-game | medium | no | low | Ambiguous feature request spanning identity frontend/backend/contracts and player/world ownership data; source evidence is incomplete for a safe implementation decision. |
| SG-08 | strategic-game | high | no | low | Readiness-negative cross-layer feature request; current source has hubs and settlement/read models but no verified treasury-delta push contract or client subscription path. |
| SG-09 | strategic-game | medium | yes | high | Change background session-revocation maintenance cadence without altering its guarded execution semantics or identity-module registration. |
| SG-10 | strategic-game | medium | yes | high | Keep generated shared API types and OpenAPI contract workflow aligned by using the existing export/generate/check path. |
| SG-11 | strategic-game | low | yes | high | Identify the production-reachable frontend logout flow from app mount through active game shell confirmation and return to onboarding. |
| SG-12 | strategic-game | medium | no | low | Assess whether the treasury read endpoint should be relocated based on route prefix ownership. |
| SG-13 | strategic-game | medium | yes | high | Harden shared API exception middleware behavior without changing its cross-cutting pipeline role. |
| SG-14 | strategic-game | high | yes | high | Propagate structured economic-buildings error codes end-to-end from backend response through shared contract awareness to the web client. |
| SG-15 | strategic-game | high | yes | high | Identify the active UI path and data flow for domestic construction/buildings from GameLayout through API client to ConstructionScreen. |

### Coverage

| Required area | Count | Scenario IDs (sample) |
|---|---:|---|
| Frontend implementation | 23 | GEN-01, GEN-02, GEN-05, GEN-06, GEN-07, GEN-08, GEN-10, PMO-01, PMO-03, PMO-05, PMO-06, PMO-07... |
| Backend services | 27 | GEN-03, GEN-04, GEN-05, GEN-06, GEN-07, GEN-09, GEN-10, PMO-02, PMO-03, PMO-04, PMO-05, PMO-07... |
| Cross-layer HTTP execution | 12 | GEN-02, GEN-07, GEN-08, GEN-10, PMO-03, PMO-07, PMO-13, SG-01, SG-03, SG-08, SG-14, SG-15 |
| Cross-module dependencies | 1 | SG-04 |
| Shared infrastructure/contracts | 16 | GEN-02, GEN-03, GEN-07, GEN-08, GEN-10, PMO-06, PMO-08, PMO-10, PMO-11, PMO-12, PMO-13, SG-07... |
| Persistence | 17 | GEN-03, GEN-04, GEN-06, GEN-08, GEN-09, PMO-04, PMO-06, PMO-08, PMO-09, PMO-14, SG-02, SG-03... |
| Auth/authorization | 14 | PMO-01, PMO-03, PMO-05, PMO-10, PMO-12, PMO-15, SG-01, SG-02, SG-03, SG-05, SG-06, SG-11... |
| Background processing | 3 | PMO-09, PMO-14, SG-09 |
| Production reachability/active UI path | 6 | PMO-12, PMO-14, PMO-15, SG-11, SG-13, SG-15 |
| Generated contracts/API types | 2 | PMO-11, SG-10 |
| Compound tasks | 1 | PMO-13 |
| Ambiguous/incomplete evidence | 9 | GEN-06, GEN-08, PMO-01, PMO-07, PMO-13, PMO-14, SG-07, SG-08, SG-12 |

## 5. Reference preparation methodology

- Schema: `upi-phase33b-reference/1` (private) and `upi-phase33b-runner/1` (runner-safe). Private refs include scoring contract fields: `files` with labels `critical/relevant/supporting/irrelevant`, `symbols` with qualified names/line/signature/evidence, `execution_hops` with directed `from/to/relation/applicable/evidence`, `confidence_ceiling`, `implementation_ready`, plus metadata (`task_intent`, `complexity`, `architectural_layers`, `readiness_rationale`, `required_verification_actions`, `ambiguities`, `alternative_valid_implementations`, `source_evidence`).
- Runner-safe contains only `id, repository, snapshot_id, task, budget, task_intent, complexity, architectural_layers`. No paths, symbols, hops, labels, or rationale.
- Reference authoring: direct source inspection in frozen snapshots; no route outputs. Each symbol line/signature and file path verified by file existence/read. Hops marked `applicable:false` with reason when not source-evidenced.
- Generic fixture scenarios were authored by main agent as new scenarios on the exposed orders-demo fixture; the 5 exposed benchmark scenarios in `benchmarks/scenarios.json` were not reused. PMO/SG scenarios authored by isolated subagents with exclusive ownership.

## 6. Validation and scoring compatibility

- Dataset structural validation: `benchmarks/phase33b_dataset_validate.py` against frozen snapshots — **ok=true, 0 errors, 0 warnings**. Checks: scenario count/distribution, unique IDs, runner/ref alignment, forbidden runner fields absent, file path existence, symbol line range, duplicate symbols, conflicting labels, hop endpoint existence for file-like paths, confidence/readiness booleans/enums.
- Scorer dry-run compatibility: `benchmark_scoring.score_scenario` executed for all 40 references against empty route with requested budget 16000 — **0 exceptions**.
- No acceptance tasks were run through either frozen engine.
- Validation artifact: `C:\p33a\phase33b-sealed\provenance\validation.json` (private location, non-answer summary).

## 7. Sealing and isolation

Private reference answers are stored outside the repo and were not committed. Runner-safe metadata is committed.

| Artifact | SHA-256 | Location |
|---|---|---|
| Runner-safe scenarios | `5dcbc3d00d1554df9e1b13d3285ccab0491c2cd0ca2f42672c3a5e209ab54b5d` | `benchmarks/phase33b/phase33b-runner-safe-scenarios.json` (repo, non-sensitive) |
| Private reference answers | `329f3bd637223df919086b66a51a5d256d11c7eb6afed297101339a988223ffd` | `C:\p33a\phase33b-sealed\references\phase33b-private-reference.json` (PRIVATE, not in repo) |
| Validation summary | `db8e7ce99252f21052d2bb6f92e8ffaf9b7339ccdee5c816ce74326b057725b1` | `C:\p33a\phase33b-sealed\provenance\validation.json` (PRIVATE location) |
| Snapshot identities | `0b2f21be00555b075b4341675eb5d11bff0d2ba44c046cddcdf96817c7db1c94` | `C:\p33a\phase33b-sealed\provenance\snapshot-identities.json` |
| Dataset provenance | `e92d02bc4cff73d20e7864186ae886f755bcee25b05c673ed559f129f66cc7ac` | `C:\p33a\phase33b-sealed\provenance\dataset-provenance.json` |
| Seal record | `9d16f8044291b4f431e943c042e6a3612de69df6746cd5a1b276b640d3fbe483` | `C:\p33a\phase33b-sealed\provenance\SEALED.json` |
| Dataset manifest (repo) | `24dbf770d478d9c2f58a39c7aca97456ccfe94a77fad407d1b0b96cc807e4ecb` | `benchmarks/phase33b/phase33b-dataset-manifest.json` |

Seal timestamp: `2026-12-03T21:17:44Z`. Schema: `upi-phase33b-reference/1`, runner `upi-phase33b-runner/1`, manifest `upi-phase33b-manifest/1`, seal `upi-phase33b-seal/1`.

## 8. Independence verification

- No acceptance-task route executed. Prep route was infrastructure-preparation only.
- Subagents had exclusive ID ownership and explicit no-routing/no-task-scope instructions.
- Private refs kept under `C:\p33a\phase33b-sealed\` outside `C:\Projects\upi`.
- Runner-safe copied to repo contains no answer fields; validator enforces forbidden fields absent.
- Main agent orchestrated, validated, assembled, and authored GEN-01..10 only; this is disclosed as a limitation.
- SG-B schema correction and SG-A critical-file reclassification were performed by the original authoring subagents, not by route feedback.

## 9. Remaining limitations

- **Independence limitation**: main agent authored 10 generic fixture scenarios and performed assembly/validation. Subagents authored PMO/SG references but ran inside same environment; no separate machine isolation.
- **Generic fixture is exposed**: scenarios are new and not the 5 exposed ones, but the fixture source is visible in repo. They should be treated as held-out by ID/content, not by fixture secrecy.
- **No engine-run acceptance validation**: scoring compatibility was dry-run only; no baseline/candidate routes executed.
- **Source-verification depth**: validation confirms file/symbol line existence; it does not prove every semantic claim is complete. Ambiguities and `applicable:false` hops are recorded where evidence is incomplete.
- **SG-07/SG-08** are readiness-negative/ambiguous by design; critical files were added after review as inspection/implementation touchpoints.
- **Private artifact durability**: sealed refs are on local disk `C:\p33a\phase33b-sealed\`; they are outside repo and not committed. Operator should back up this directory before cleanup.
- **No Product Owner UAT**.

## 10. Readiness for Phase 3.3-C

Dataset is structurally validated, scorer-compatible, sealed, and separated into runner-safe/private artifacts. Phase 3.3-C may run the frozen baseline/candidate comparison **only after** PO review confirms independence and scenario quality acceptability. Do not treat this as acceptance evidence.

## Final status

**INDEPENDENT ACCEPTANCE DATASET READY — PENDING PO REVIEW**
