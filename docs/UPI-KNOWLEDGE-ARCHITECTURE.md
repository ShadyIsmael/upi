# UPI Knowledge Architecture — K1 Unified Knowledge Dictionary

Status: **K1 — UNIFIED KNOWLEDGE DICTIONARY IMPLEMENTED — PENDING PO REVIEW**
Date: 2026-12-06
Scope: K1 minimal vertical slice. No K2 implementation, no benchmark run, no push.

## 1. Objective and boundary

UPI moves from adaptive task routing to a lightweight, queryable, evidence-based
project knowledge engine. The Phase 3 adaptive-routing candidate remains rejected
for adoption; its evidence is preserved. K1 delivers a canonical dictionary that
records what the repository contains, how records relate, and which documentation
is current, so an agent can query before reading source.

Current source is authoritative for implementation. Approved decisions are
authoritative for intended behaviour. Reports guide discovery; they never
override verified source evidence.

## 2. Implementation foundation (no destructive rollback)

The foundation is snapshot commit `0704ab8` with every independently verified
improvement retained from later revisions (`upi.py` 1.3.1 schema 2 graph 5,
semantic providers, execution graph, reachability, benchmark infrastructure).
No history was rewritten, reverted or deleted. K1 adds a sibling module
`knowledge.py` and one CLI command; it does not modify routing behaviour.

## 3. Reused components

| Existing capability | Reused as |
|---|---|
| Snapshot publish/read (`files.jsonl`, `symbols.jsonl`, `dependencies.jsonl`) | File, symbol, module, namespace and edge records |
| `semantic_symbols.jsonl` / `semantic_graph.jsonl` | Compiler-confirmed kinds, signatures, parameters, edges |
| `parse_file` metadata (`sha256`, namespace, typed members, implements, call sites, routes) | Source fingerprints, members, implementation edges |
| Incremental scan and freshness detection | Source revisions for incremental dictionary maintenance |
| `validate` structural conventions and exit codes | Knowledge validation contract |
| Module ownership and folder paths | Module and folder records |
| Task-scope manifests (`docs/architecture/task-scopes/`) | Archived historical task records with report-to-source links |

No duplicated indexer, parser or benchmark code was written.

## 4. Dictionary schema (`upi-knowledge/1`)

Storage: `docs/architecture/knowledge/DICTIONARY.json` (generated; never hand-edit).

Record fields: `id`, `type`, `name`, `qualified_name`, `description`,
`parent_id`, `source {path,start_line,end_line}`, `module`, `fingerprint`
(record identity), `source_fingerprint` (content hash), `evidence[]`,
`verification_status`, `lifecycle_status`, `created_revision`,
`updated_revision`, `aliases[]`, plus type-specific fields (`signature`,
`kind_raw`, `provider`, `topic`, `canonical_path`, `instance_kind`,
`superseded_by`).

Record types: repository, module, folder, file, namespace, class, interface,
struct, enum, component, function, method, property, field, parameter, object,
document, task, decision, business_rule, bug, workflow, verification.

Mapping notes: C# `record` maps to `class` with `kind_raw=record`; TypeScript
`type` aliases map to `class` with `kind_raw=type-alias`; React/TSX
PascalCase declarations map to `component`. Heuristic declarations are
`inferred`; compiler-provided symbols are `compiler-confirmed`. Static `new`
expressions create `object` records with `instance_kind=static-declaration`;
they are never presented as runtime instances.

Stable IDs use type plus a deterministic key, never a line number:
`file:<path>`, `class:<path>#<qualified>`, `method:<path>#<Type>.<name>`,
`parameter:<method-id>#<name>`, `document:<path>`, `task:<topic-slug>`,
`decision:<slug>`. Overloads receive deterministic `~2`, `~3` suffixes.

Relationship fields: `id`, `from`, `type`, `to`, `description`, `evidence[]`,
`verification`, `source_revision`, optional `relation_raw` and
`verified_fingerprint`. Types: contains, imports, references, calls, implements,
inherits, instantiates, depends-on, reads, writes, persists, registers,
documents, modifies, verifies, resolves, supersedes.

Verification vocabulary: `compiler-confirmed`, `statically-extracted`,
`inferred`, `unverified`, `needs-verification`. Unresolved facts are kept in
`diagnostics.unresolved` (unmapped relations, unresolved inheritance or
instantiation), never guessed into edges. Dangling and duplicate relationships
are rejected by validation.

## 5. Query interface

```text
upi.py knowledge --root . --action <action> [options]
```

| Action | Purpose | Options |
|---|---|---|
| `search` | Name/description/type search; current knowledge first | `--query`, `--type`, `--limit`, `--all` |
| `get` | Retrieve a record by ID | `--id` |
| `children` / `parents` | Direct children / parent chain | `--id`, `--limit` |
| `relationships` | Incoming/outgoing typed edges | `--id`, `--direction`, `--relation` |
| `docs` | Related documentation | `--id` |
| `location` | Precise source location and freshness check | `--id` |
| `diagram` | Index-based Mermaid class diagram | `--module`, `--out`, `--limit` |
| `record-report` | Create/update canonical topic report | `--topic`, `--title`, `--path`, `--summary`, `--link`, `--content`, `--decision` |
| `record-decision` | Record a decision, link and supersede | `--topic`, `--title`, `--status`, `--summary`, `--link`, `--supersedes` |
| `record` | Record business rule, bug, workflow or verification | `--type`, `--topic`, `--title`, `--summary`, `--link` |
| `verify` | Re-verify a topic's links after review | `--topic` |
| `build` / `refresh` / `finalize` / `validate` / `stats` | Maintenance and integrity | — |

Ranking is deterministic: active knowledge records (document, task, decision,
business rule, bug, workflow, verification) rank before active source records;
superseded, archived and deleted records rank last and are flagged `historical`.
No LLM, network service or external database is used.

## 6. Engineering memory slice

- `record-report` enforces one active canonical record per topic (stable
  `task:<topic>` ID). Re-running with the same topic and path updates the record
  and, with `--content`, rewrites the report in place; a conflicting path or a
  second active record for the topic is refused rather than forked.
- Links from a report to files, symbols or records are `documents` edges that
  capture the target fingerprint when the report is recorded.
- `record-decision --link <topic>` attaches an approved decision to the topic;
  `--supersedes` marks the old decision `superseded` and adds a `supersedes`
  edge. Superseded decisions remain stored and searchable but rank below current
  knowledge.
- On refresh, a changed or removed target marks the originating knowledge
  `needs-verification`, records `stale_links` evidence and downgrades the edge.
  `verify` clears the state only after an explicit review.
- Historical task-scope manifests are archived records; they are never deleted,
  re-ranked as current, or overwritten.

## 7. Incremental maintenance

`refresh` rebuilds derived records from the refreshed snapshot and reconciles
against the previous dictionary:

- new files and symbols are added;
- modified records keep their IDs and update `updated_revision` only when a
  tracked field changed;
- deleted source records leave the active set and are logged in `history`;
- relationships with removed endpoints are dropped and affected knowledge is
  marked for verification, so no dangling reference remains;
- file renames are reconciled by content fingerprint (`renamed_from`, alias,
  link remapping); symbol renames are reconciled by unchanged source range and
  the original ID is preserved;
- deleted documents are retained with `lifecycle_status=deleted`.

`finalize` refreshes the UPI snapshot, rebuilds the dictionary, validates it and
returns exit 0/2/3. External agents do not run it automatically; the policy is
documented in `AGENTS.md` Rule F and `SKILL.md`.

## 8. Verification results

Commands (explicit interpreter on this host):

```text
python -m unittest discover -s tests -p "test_*.py"   -> Ran 195 tests, OK
python upi.py knowledge --root . --action finalize    -> exit 0
python upi.py knowledge --root . --action validate    -> exit 0 (0 errors, 0 warnings)
```

K1 tests: `tests/test_knowledge_k1.py` (15 tests) cover file/class/method/field/
interface/namespace/object indexing, compiler-signature parameters, stable IDs,
typed relationship integrity, search priority, lookup/children/parents/docs/
location, class diagram, in-place report updates, decision link and
supersession, stale detection, deleted-source handling, new-file discovery,
file and symbol renames, and archived-evidence ranking.

Measured on this repository (74 indexed files, 1,396 records, 2,946
relationships):

| Measure | Result |
|---|---|
| Initial build (derivation, no write) | 0.59 s |
| Full rebuild + reconcile + write (3.6 MB dictionary) | 0.61 s |
| Warm search, 10 results | 3.3 ms median / 5.0 ms P95 |
| Warm `get` by ID | 0.19 ms median |
| `children` (50) | 0.3 ms |
| Search context returned | 5.99 KB |
| IDs stable across unchanged refresh | Yes |

The historical sealed acceptance benchmark was not executed.

## 9. Living documentation governance

`AGENTS.md` Rule F and `SKILL.md` now require: search for a canonical topic
record first; then UPDATE, REPLACE, MERGE or CREATE; one topic, one active
record; stable IDs and explicit supersession; no automatic deletion of audit,
sealed benchmark, decision or compliance evidence; and the word limits
(progress 50, final summary 100, canonical report 300, file 30, class 25,
method 20, relationship 15, with justified technical exceptions).

Existing duplicate-document consolidation candidates (identified, **not
deleted**): the Phase 3 report series (`UPI-PHASE3-ADAPTIVE-ROUTING-REPORT.md`,
`UPI-PHASE3.2-INDEPENDENT-ACCEPTANCE-REPORT.md`,
`UPI-PHASE3.3-C-R3-FINAL-BENCHMARK-REPORT.md`) and the architecture pair
(`UPI-CORE-ARCHITECTURE.md`, `UPI-RANKING-ARCHITECTURE.md`). They remain sealed
history until the Product Owner approves consolidation.

## 10. Limitations and next scope

- Heuristic symbols cannot distinguish class/interface/struct beyond the
  declaration keyword; records without compiler data are `inferred`.
- TypeScript semantic symbols depend on the consuming app's local `typescript`;
  in this repository only the C# provider produced semantic records.
- Field extraction is conservative and may omit properties; locals are
  filtered, but completeness is not proven.
- IDs are stable for unchanged elements. Rename reconciliation preserves the
  record ID, but child member IDs that embed a renamed member's qualified name
  may change.
- Source-fingerprint staleness is file-level: any edit to a linked file marks
  knowledge for review, even when unrelated lines changed.
- `refresh` re-derives records in memory (0.6 s here) instead of performing a
  partial parse; this is incremental in reconciliation, not yet in extraction.
- `finalize` is manual by policy; no background daemon or agent integration is
  claimed.

Next scope (not implemented): K2 portable cross-repository identity, deeper
compiler ingestion for TypeScript, record-level source-range fingerprints,
consolidation execution under PO approval, and agent integration that invokes
`finalize` on task completion.
