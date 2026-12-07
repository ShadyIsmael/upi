# UPI Knowledge Architecture — Universal Project Index

Status: **release-candidate correctness closure** (not product acceptance).

The Product Owner's December 7 Universal Project Index plan supersedes mandatory K5 as the default. The last confirmed engine for historical comparison is `d54699c`; committed evidence ends at `6396fc2`. K6.2's local `docs/k62/k62-ablation-results.md` was observed outside that commit and is historical evidence, not a new comparison or proof of savings.

| Classification | Components |
|---|---|
| Core | Inventory and parsers, durable canonical IDs, typed edges, byte-span search/adjacency, atomic publication and recovery, engineering records |
| Optional compatibility | K5 workflow ledger and its JSON contract, adaptive route, complex diagrams |
| Retired as defaults | Enforced per-step commands, read justifications, artificial no-change reports and treating suggestions as scope permissions |

`index` builds the source snapshot and canonical dictionary. Existing `knowledge` reads and strict audit remain available. The lightweight lookup and relations wrappers read the existing indexes and expose missing or stale state without rebuilding. The default response has a 2 KiB UTF-8 JSON budget and up to five source anchors. Navigate directly from an ID, add repeated --related-id values, or request bounded traversal or a diagram. These tool responses are evidence, not runtime traces. The refresh command optionally upserts one outcome using its stable topic ID and preserves existing links. An explicit report-only refresh does not scan source; a source refresh marks only linked records that need re-verification. A per-repository OS lock serializes the public navigation writers and is released on process exit. Legacy compatibility commands retain their existing publication semantics. Storage remains schema-compatible; no change to historical evidence, ranking engine, external applications or authorization. Canonical identity, freshness and evidence interpretation are described in the integration guide.

---

### Scope and file coverage
The navigation index combines source/provider evidence with an explicit filesystem inventory, including hidden and untracked regular files and unknown formats. Generated UPI state, dependencies, caches, VCS internals and link targets are not traversed; exclusions enumerate the opaque subtree or entry, not its unknown descendants. File records distinguish sensitive metadata, size, format and available image dimensions. Bounded source access never follows junctions or reads metadata-only files. This is inventory coverage, not a claim of complete semantic coverage. Known credential patterns are redacted before publishing semantic evidence; metadata-only sensitive files are not opened by the excerpt path. Offline runtime secrets outside recognizable forms remain a limitation, not an assertion of universal detection. A verified relocation preserves the canonical file ID in navigation mode; a legacy dictionary remains compatible until explicitly migrated by the navigation index or refresh.

### Release-candidate publication and guidance

Generated `INDEX.md` recommends advisory lookup and relations, including direct traversal from indexed IDs. Any audit-specific requirements apply only to the opt-in strict workflow. Advisory results do not restrict ordinary discovery or supersede project permissions.

The public refresh command now carries the existing incremental plan to publication, including changed records and relationship bodies. A simultaneous outcome update includes its own changed record and linked relationship keys in the same publication. Full rebuild and interrupted-update recovery do not reuse incompatible prior state. Saved performance measurements are from the earlier baseline; the corrected candidate has not been rebenchmarked at application scale.

## Preserved K1–K5 architecture and historical claims

# UPI Knowledge Architecture — K4 Knowledge-First Retrieval and K5 Agent Governance

Status: **K5 — MANDATORY AGENT INTEGRATION & KNOWLEDGE GOVERNANCE VERIFIED — PENDING PO REVIEW**
Date: 2026-12-06
Scope: K4 slice on the K1/K2/K2.1/K3 canonical dictionary, plus the K5 lifecycle and governance layer.
No routing redesign, no application-repository change, no database access, no external search or AI
dependency. Nothing is pushed or deployed.

## 1. Objective and authority

UPI keeps one deterministic, evidence-based knowledge dictionary that agents query before reading source.
K1 established canonical records and relationships, K2 stable identities and typed relationship intelligence,
K2.1 incremental maintenance and atomic publication, K3 engineering memory and living-documentation
lifecycle. K4 makes retrieval knowledge-first and indexed: relevant engineering memory is found before
source, and both are read through indexes rather than linear scans. K5 makes that order the mandatory agent
workflow and enforces an auditable task lifecycle around it.

Authority order is unchanged: current source is authoritative for implementation, approved decisions for
intended behaviour, and reports guide discovery. One topic has one active canonical record.

## 2. Preserved capabilities

The K1–K4 contracts remain unchanged and their tests still pass: stable IDs from type plus deterministic
key; typed directional relationships with evidence and verification; on-demand diagrams; byte-span record
reads; content-fingerprint invalidation; incremental refresh equal to a clean full rebuild; ordered journal
publication with recovery; engineering memory and lifecycle operations; semantic ingestion that degrades
to heuristics without failing; knowledge-first indexed search, relationship retrieval, progressive context
and incremental index maintenance. K5 adds a separate lifecycle module and does not change the dictionary
schema, the router ranking or the engine's index format.

## 3. Artifacts and schema

The dictionary schema stays `upi-knowledge/3`. Storage under `docs/architecture/knowledge/`:

| Artifact | Purpose |
|---|---|
| `DICTIONARY.json` | interned records, relationships, evidence, history |
| `INDEX.json` | byte spans, relationship offsets, artifact metadata, children |
| `SEARCH.jsonl` | one searchable line per record (projection) |
| `SEARCH.json` | projection size/mtime guard |
| `SEARCH.idx.json` | inverted index `upi-knowledge-search-index/3` |
| `ADJACENCY.json` | incoming/outgoing byte spans, `upi-knowledge-adjacency/1` |
| `UPDATE.json` | publication journal |

Every reader validates artifact signatures against the dictionary and falls back to exhaustive code when
an artifact is missing, stale, corrupt or of an older schema. Correctness never depends on an index existing.

## 4. Knowledge-first search

### 4.1 Relevance and priority

Results are ordered by relevance (deterministic field-weighted score) and only then by knowledge tier:
current knowledge (0), current source (1), historical (2). Engineering memory therefore outranks source
evidence of equal relevance, but an unrelated report can only match if its own indexed fields match the
query; it never displaces relevant source evidence. Records whose lifecycle is not active, whose
verification is `needs-verification`, or whose status is rejected/superseded/retired/deprecated/abandoned/
reverted/wontfix/failed are marked `historical`, carry `stale`/`status`, and are excluded from
current-knowledge priority while remaining findable.

Scoring fields: exact record ID 70; name token 22 (prefix 14); qualified name 12/8; alias 10/6; signature
8/4; description 4/2; module/namespace 2/1; phrase bonuses (name 40, qualified name 36, alias 24,
description 6). Identifiers tokenise into camelCase, acronym and underscore segments, so
`ApprovalRequestDomainTests` is found by `request`; matching is exact-segment or segment-prefix and other
mid-token substrings are indexed by neither path, so indexed and exhaustive search agree by construction.

### 4.2 Inverted index

`SEARCH.idx.json` stores stable integer ordinals (`ordinals`, `next_ordinal`, `span_by_ordinal`), vocabulary
postings, exact name/qualified-name/alias maps, and type/module filters; postings hold ordinals, not IDs.
Unchanged records reuse their previous ordinal and their previous projection line bytes byte-for-byte;
only dirty, added and removed records are re-tokenised. Candidate generation uses bisect prefix ranges
(bounded to 512 expansions, otherwise falls back to exhaustive scanning).

### 4.3 Supported queries

Exact ID, exact/partial name, qualified symbol and signature terms, description words, natural-language
task keywords, repository aliases, and type/module filters; output is concise, paginated (`limit`,
`offset`), field-projected (`--fields`) or ID-only, and can be capped by `--max-bytes`/`--max-tokens`.

```text
upi.py knowledge --root . --action search --query "status update" --type class --module orders
upi.py knowledge --root . --action search --query "OrderRepository" --fields id,type --limit 20
upi.py knowledge --root . --action search --query "policy" --ids-only --max-tokens 200
```

## 5. Relationship retrieval

`ADJACENCY.json` maps each record to the byte spans of its outgoing and incoming relationships, guarded by
a relationship digest. Direct relationships, bounded multi-hop traversal, change impact, related reports/
decisions and children are served by reading only the record's own spans and the dictionary byte ranges of
the endpoints — relationship bodies are not all loaded for a small query.

`--action path` performs static execution-path discovery over call/http/instantiation/inheritance/
registration/import/reference/dependency categories and returns an explicit `uncertainty` note; a missing
static path returns `found: false` with the statement that this is not proof of no runtime path. Execution
paths are never invented from unrelated edges.

```text
upi.py knowledge --root . --action relationships --id "class:src/OrderService.cs#OrderService"
upi.py knowledge --root . --action traverse --id "file:src/OrderService.cs" --depth 2 --categories call,http
upi.py knowledge --root . --action impact --id "class:src/OrderRepository.cs" --depth 3
upi.py knowledge --root . --action path --id "file:src/Controller.cs" --to "file:src/Repository.cs"
upi.py knowledge --root . --action docs --id "file:src/OrderService.cs"
```

## 6. Progressive context retrieval

`--action context` returns the smallest useful payload and expands on request:

| Level | Content |
|---|---|
| 1 | ID, type, name, description (metadata only) |
| 2 | qualified name, signature, source location, module, verification, lifecycle, related knowledge |
| 3 | direct relationships, dependencies, related documents, children |
| 4 | explicitly requested source line ranges only (`--source-ranges "10-40,60-80"`) |

`--delta` removes lower-level content already delivered; `--max-bytes`/`--max-tokens` trim deterministically
and report `truncated`, `omitted`, `limits` and `exceeds_limit`. Source text is read only when ranges are
explicitly requested; empty or unverifiable evidence is reported, never filled automatically.

## 7. Incremental index maintenance

A refresh updates only affected search entries and adjacency spans, reuses unchanged projection lines and
ordinals, and publishes dictionary, projection, index and adjacency in a recoverable order behind the
`UPDATE.json` journal. Publisher and reader both verify a span digest: adjacency is reused only when every
relationship byte span is unchanged, so a body-only edit can never leave stale spans. Single-file and
report-only changes stay incremental; the reported fallbacks are `interrupted-update`, schema migration,
change-scope and semantic input change/drift. Incremental results are verified equal to a clean full
rebuild (records, relationships and indexes).

## 8. Engineering memory and lifecycle (K3, unchanged)

### 8.1 Memory types

`outcome`, `issue`, `solution` and `blocker` join `task`, `decision`, `business_rule`, `bug`, `workflow` and
`verification`. Knowledge records carry optional `status`, `root_cause` (100 words), `merge_history`,
`replace_history`, `superseded_by`, `superseded_reason`, `merged_into` and `stale_links`. IDs are
`type:<slug>`; provenance is the `evidence[]` list.

### 8.2 Lifecycle operations

| Operation | Action | Guarantee |
|---|---|---|
| SEARCH | `search`, `quality` | Locate existing knowledge before writing |
| UPDATE | `update`, `record-report`, `record` | Canonical record updated in place; ID unchanged |
| REPLACE | `replace` | Prior description kept in `replace_history` |
| MERGE | `merge` | Canonical ID survives; merged records become `superseded`; edges retargeted; unsafe merges refused byte-for-byte |
| CREATE | `create`, `record-*` | Refuses when the canonical ID exists |
| SUPERSEDE | `supersede` | Old record retained and ranked historical |

### 8.3 Quality and freshness

`validate`/`quality` reports confirmed conflicts, suspected semantic duplication (Jaccard threshold,
review only), outdated knowledge, broken references, orphan active knowledge, over-length descriptions,
missing evidence and unverified implementation claims. When linked source changes, only the knowledge
records referencing it receive `verification_status=needs-verification` and `stale_links`; re-verification
is explicit.

### 8.4 Documentation limits

`knowledge.documentation_limits` (progress 50, final summary 100, canonical report 300, file 30, class 25,
method 20, relationship 15 words; `duplicate_similarity` 0.72). Limits are applied on write and validated,
not disabled; justified exceptions are recorded in evidence/history.

### 8.5 Finalize

`knowledge --action finalize` refreshes source records, marks affected knowledge, records an outcome when
`--topic`/`--summary` are supplied, validates documentation, reports conflicts, suspected duplication and
task-scope archives without linked knowledge, and persists its revision. Agent participation remains
required to author reports, resolve suspected duplication, approve decisions and judge re-verification;
K5 adds lifecycle enforcement around it (sections 9–12).

## 9. Mandatory knowledge-first workflow (K5)

`workflow.py` defines the contract `upi-workflow-contract/1` (version 1.0) and a per-task ledger. The
machine-readable contract is emitted by `workflow --action contract` and shipped byte-identical as
`integrations/workflow-contract.json`; a test fails if the two drift.

| # | Step | Mechanical evidence |
|---|---|---|
| 1 | Validate knowledge freshness | `begin` records snapshot, refresh status and dictionary revision baseline |
| 2 | Search engineering memory and approved decisions | recorded query; referenced record IDs must resolve |
| 3 | Search dictionary records | recorded query |
| 4 | Follow typed relationships | at least one referenced record ID |
| 5 | Retrieve only required source ranges | existing in-root file, optional ranges, justification |
| 6 | Implement the authorized task | changed files inside authorized scope, or a justified no-change |
| 7 | Verify implementation | command plus integer exit code (recorded, not re-executed) |
| 8 | Update canonical engineering knowledge | knowledge op plus record ID with existence rule |
| 9 | Refresh affected records and relationships | `close` runs knowledge finalize |
| 10 | Validate and finalize | `close` records validation result and exit code |

Modes: `implementation` (all steps), `report-only` (document deliverable, knowledge update mandatory) and
`no-change` (justified skips, finalize deferred). State lives under `docs/architecture/workflow/`:
`tasks/<id>.json` plus an append-only `journal.jsonl`. Writes use temp-file replacement with a `.bak`
backup, a per-task lock, and `--action recover`; an unreadable ledger without a valid backup is reported,
never fabricated. Agents must `begin` or `join` before recording steps; a second agent claims only an
exclusive `--owns` scope and receives the task's shared knowledge evidence through `status`.

The legacy adaptive router is retained only as a fallback for structural discovery. `begin`/`expand`
accept a route manifest solely with `--fallback-reason`; a manifest without a reason is refused. Ranking
algorithms are untouched.

## 10. Lifecycle enforcement boundaries

`close` exits 4 when mandatory steps are missing and 5 when knowledge maintenance is incomplete: finalize
absent or failed, validation errors, a referenced record missing, a required record not advanced past the
baseline, or a duplicate `create`. It exits 0 only when the ledger, scope, knowledge advancement and
finalize all pass; warnings are recorded but do not block. Paths outside the repository, absolute paths and
`..` are refused; workflow state writes only under `docs/architecture/workflow/`.

| Enforced mechanically | Instructional (reported as unverified) |
|---|---|
| freshness check and single refresh at `begin` | that searches were relevant and complete |
| mandatory step presence and closure refusal | that source reads were minimal |
| scope, path safety, file existence | that verification commands were run as reported |
| knowledge existence, advancement, duplicate-create refusal | that knowledge updates are faithful |
| finalize and validation-error refusal | that other agents' knowledge was genuinely reused |
| atomic publication, locking, recovery | compliance by agents that never call the workflow |

Documentation alone does not guarantee compliance, and the workflow is not an access-control boundary.
Only agents that use the workflow commands are governed; those checks cannot prove intent.

## 11. Efficient maintenance

`begin` refreshes the index and dictionary once only when stale, records the baseline, and the task reuses
that state; `close` performs the single consolidated finalize and outcome record. `no-change` tasks defer
finalize unless they recorded a knowledge update. Parallel agents share one ledger, refuse overlapping
exclusive ownership and read shared knowledge evidence instead of re-searching. Publication is atomic and
recoverable, so an interrupted close leaves the task open and rerunnable.

K5 does not reopen performance optimization. The K4 measurements in section 14 stand, including the
remaining unmet target: single-file update ≤5 s excludes semantic providers and is not met at PMO scale
(49.6–75.9 s) and misses on SG under load; warm indexed search P95 on PMO remains 301–313 ms.

## 12. Governance distribution and integration contract

`AGENTS.md` and `SKILL.md` now mandate the lifecycle and demote the router to a justified fallback.
`integrations/AGENT-WORKFLOW.md` is the provider-neutral integration guide; `integrations/workflow-contract.json`
is the machine-readable contract. The adapters under `adapters/` remain thin pointers and restate only the
always-on summary. A consuming repository installs engine files, `SKILL.md`, `AGENTS.md` and `integrations/`,
keeps its own configuration and state, and upgrades by replacing engine files only. K5 does not install or
upgrade UPI in any application repository.

## 13. Verification

`tests/test_knowledge_k4.py` (16 tests, neutral disposable fixture) covers relevant report priority,
unrelated report exclusion, equal-relevance tier order, stale and superseded handling, exact ID/symbol
retrieval, compound-identifier segment search, overloaded method discovery, indexed
relationships/traversal/impact equivalence, execution-path uncertainty, context levels/delta/limits,
incremental index maintenance with ordinal reuse, corrupt or interrupted publication fallback and
recovery, adjacency integrity, adjacency span consistency after a body-only publication and
fast/exhaustive query parity.

```text
python -m unittest discover -s tests -p "test_knowledge*.py"   -> 70 tests, OK
```

K1/K2/K2.1/K3 capabilities remain covered by their existing suites (K2 16, K2.1 11, K3 12 tests).

K5 (`tests/test_workflow_k5.py`, 30 tests) runs on neutral disposable fixture repositories: full lifecycle
closure; missing-step refusal (exit 4); absent finalize and validation errors (exit 5); stale-index
handling for a no-change task; justified scope expansion; refusal of unsafe, absolute and missing paths;
fallback manifests requiring a reason; duplicate-create refusal at step time and duplicate-report
prevention at closure; referenced-record resolution; report-only no-change shortcuts being refused;
baseline advancement; parallel-agent join, exclusive-ownership conflict and shared knowledge evidence; pre-existing-change honesty flag; append-only journal; write containment under
`docs/architecture/workflow/`; interrupted-ledger recovery and unrecoverable reporting; abandoned and
repeated closure refusal; and one CLI end-to-end run with real freshness and finalize. The combined suite
is 280 tests, OK.

External-agent integration: the K5 session itself drove `begin` → `step` → `close` through the CLI on this
repository. That is one verified runtime path, not proof of compliance by other agents or runtimes. The
multi-agent tests interleave calls in one process; they do not prove cross-process coordination.

## 14. Measured performance

K3 (commit `8ec19e5`) and K4 were measured on disposable copies of the FOPX PM (55.5k records) and
Strategic Game (6k records) sources with the benchmark harness and an interleaved probe; no sealed
benchmark answers were used. In-process timings exclude interpreter startup; CLI timings include it.
Ranges cover a quiet window and a window with heavy background host load, because absolute latency on this
workstation varied by up to 2x between runs; paired rounds ran K4 and K3 back to back.

| Measure | PMO K3 | PMO K4 | SG K3 | SG K4 |
|---|---|---|---|---|
| Records / relationships | 55,476 / 157,704 | 55,478 / 157,706 | 6,000 / 10,819 | 6,000 / 10,819 |
| Warm indexed search, median | 243–260 ms | 49–54 ms | 26.8–26.9 ms | 8.1–10.4 ms |
| Warm indexed search, P95 | 262–550 ms | 301–313 ms | 32–40 ms | 24–25 ms |
| Fast vs exhaustive, identical top 10 | 10/10 | 10/10 | 10/10 | 10/10 |
| Exact-ID get, median | 0.23 ms | 0.68 ms | 1.40 ms | 0.30 ms |
| Two-hop traversal, median | 231 ms | 3.0 ms | 44.6 ms | 0.80 ms |
| CLI search end-to-end, median | 0.80–0.93 s | 0.65–1.40 s | 0.59–0.79 s | 0.64–0.79 s |
| CLI two-hop traversal, median | 7.8–11.0 s | 0.67–2.01 s | 1.01 s | 0.67 s |
| Single-file update, median | 50.5–92.4 s | 49.6–75.9 s | 8.3–28.1 s | 6.0–14.0 s |
| Report-only update, median | 21.4–28.4 s | 18.8–18.9 s | 1.45–2.44 s | 0.78–3.81 s |
| Search payload, 10 results | 4.4–6.4 KB | 5.2–7.1 KB | 5.9–7.6 KB | 6.3–8.0 KB |
| Knowledge artifacts, total | 142.0 MB | 187.6 MB | 13.9 MB | 18.4 MB |
| Peak search memory | 9.2 MB | 12.7 MB | 1.0 MB | 1.3 MB |
| Peak build memory | 939 MB | 973–1,206 MB | 80 MB | 85–103 MB |

Target status. Warm indexed search ≤100 ms: met at median on both repositories (49–54 ms PMO, 8–10 ms SG);
P95 on PMO misses at 301–313 ms for common words matching 3–5k candidates. Single-file update ≤5 s
excluding semantic provider: not met at PMO scale (49.6–75.9 s, dominated by structural rescan and
dictionary load; K3 is equal or slower) and misses on SG under load (6.0–14.0 s). Zero dangling
relationships: met (tests and `validate`). Zero unexplained identity changes: met (ordinal reuse and
stable-ID tests). Incremental/full equivalence: met (tests). No relevance regression from report
prioritisation: met (relevant report priority, unrelated-report exclusion and fast/exhaustive parity
tests); cross-engine top-10 overlap on PMO is 78/100, and the differences come from relevance-first
ordering and segment tokenisation, not from report records displacing relevant source. Token counts are
byte/3.5 estimates; no LLM token savings are claimed.

## 15. Remaining limitations

- The inverted index and adjacency are JSON sidecars validated by size, mtime, endpoint digest and
  relationship span digest; a first CLI query in a fresh process parses them, so end-to-end CLI latency
  includes index load. Warm in-process queries are the indexed target; CLI timings are reported separately.
- Generic single-word queries return exact-name parameter and method records first, by the approved
  relevance-before-tier order; compound classes are findable but rank below exact matches, and queries
  matching several thousand candidates reach 300 ms on PMO.
- Single-file update time is dominated by structural rescan and full previous-dictionary load; K2.1 limits
  on dictionary loading remain.
- Conflict detection is scoped to knowledge records grouped by type and documented topic; semantic
  duplication is token overlap.
- Merge and supersede are explicit agent operations; verification states are evidence labels, not runtime
  proof; static edges do not prove execution paths.
- The K5 lifecycle is enforced only for agents that call the workflow commands. Relevance, read
  minimality, verification honesty and genuine cross-agent reuse remain instructional; documentation does
  not guarantee compliance, and the ledger is an audit record, not a security boundary.
- Closure records verification exit codes without re-executing commands, and duplicate prevention covers
  only declared knowledge operations.
- Task locking and recovery use local filesystem state; there is no distributed lock or background daemon.
- `begin` freshness covers the source index; documentation-only edits are detected by finalize at close.
- `knowledge finalize` still runs only when invoked (`close` or an explicit command).
- Runtime token telemetry is aggregate only; governance overhead is inferred from turns, tool counts and
  wall time, never from a measured token split (K6.1/K6.2).

## K6 Acceptance Results (2026-12-07)
Baseline `d54699c` frozen (HEAD 22f0063 docs-only). Validate exit 0 (ok, no stale/warnings); semantic coverage 70% (TS provider absent). K5/K4 tests pass (30/16). Independent A/B agent comparison, provider token telemetry, sealed 40-task dataset execution, and sequential memory-benefit chains: UNVERIFIED (no runner/telemetry). Prior perf targets unmet (PMO warm-search P95, single-file update). Decision: INSUFFICIENT EVIDENCE (core comparative claims); structural/governance mechanics verified. See `docs/UPI-K6-ACCEPTANCE-REPORT.md`.

### K6.1 Real-Agent Pilot (2026-12-07)
Real independent agents were available: every run is a fresh Qoder subagent with no conversation history. Runtime exposes only aggregate telemetry (`subagent_tokens`, `tool_uses`, `duration_ms`); no input/output/cached split exists, so token savings are not computable. TypeScript semantic availability was restored without engine changes by placing the app-declared TS 5.9.3 locally (PMO, SG, neutral); PMO-B then indexed with the TS provider active.

Six pilots ran on isolated committed-HEAD snapshots with sealed references outside every tree and equivalent prompts, permissions and 12-action source budgets: two FOPX PM (pmo-p1/p2), two Strategic Game (sg-p1/p2), two neutral (neu-p1/p2, neu-p2 sequential after neu-p1 with only B's tree carrying the prior record). All six B runs closed the K5 lifecycle exit 0.

Results — same recall in every pair (1.0/1.0, 0.556/0.556, 0.778/0.778, 1.0/1.0, 1.0/1.0, 1.0/1.0); B/A overhead: tokens 2.4×–33× (total 17.7M vs 2.3M, 7.6×), tools 3.7× (230 vs 63), wall time 5.5× (1,203s vs 220s). pmo-p2's false per-line premise was rejected correctly in both arms. Sequential reuse was genuine (B cited `task:pilot-neu-p1` and compiler relationships) yet still re-read and re-verified source, so reuse did not reduce cost at fixture scale.

Not shown: any correctness advantage of UPI at this scale; token-efficiency gain; token split. Engine quirks observed: `record-report` derives the id from `--topic`, `update` refuses type=task (replace used), 100 pre-existing knowledge warnings surfaced on PMO close. Acceptance remains a Product Owner decision; raw evidence is in `docs/UPI-K6.1-PILOT-EVIDENCE.md` and `C:\k61`.

### K6.2 Overhead Root Cause and Simplification Assessment (2026-12-07)
Three families (neutral SE, Strategic Game, PMO) ran A (conventional discovery), B (dictionary/memory/relationship queries without lifecycle; diagnostic only) and C (full K5), plus an SE1→SE2 sequential pair: 11 fresh agents, isolated trees, sealed references, identical 12-source-action budgets, frozen engine.

Correctness was identical in every family (neutral 6/6, SG 4/6, PMO 4/5 read-grounded; C's 1.00 grader recall on PMO cites an unopened file). Totals — A 1.645M tokens / 34 tools / 160 s; B 2.655M / 45 / 251 s (1.61× / 1.32× / 1.57×); C 9.188M / 120 / 732 s (5.59× / 3.53× / 4.59×). PMO C is worst (6.16× tokens, 6.86× time). Sequential reuse saved 0.16× tokens yet still re-read 10 files.

Root cause: turn amplification. Each governance call adds a turn that resends accumulated context; K6.1 cost tracked turns (corr 0.996 with turns²) and tool calls, not retrieved bytes (B/A source bytes 1.14×). PMO lifecycle commands alone took 169 s and 164 s of 458 s and 340 s. Dictionary hits are class/file granularity and cannot replace ordering reads. Token split by category is not attributable from aggregate telemetry.

Classification — Essential: dictionary/index/search, stable IDs, one consolidated completion write, decisions. Optional: relationships, docs. Redundant: per-step ledger for read-only work, `--owns`/status checks, `record-report`+`replace`+`finalize` sequencing. Excessively expensive: mandatory K5 for read-only tasks, one CLI call per step, begin-time rebuild, first-report full refresh. Requiring redesign: single discovery entry point (≤2 KB, ≤5 anchors), on-demand relationship expansion, symbol-targeted source reads, one non-rebuilding knowledge write, advisory lifecycle for read-only tasks.

Evidence: `docs/k62/k62-ablation-results.md`; raw runs in `C:\k62`. Implementation is a proposal pending Product Owner decision; no engine change was made.
