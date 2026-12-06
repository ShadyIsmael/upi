# UPI Knowledge Architecture — K2.1 Incremental Maintenance & Storage Closure

Status: **K2.1 — INCREMENTAL MAINTENANCE & STORAGE CLOSURE IMPLEMENTED — TECHNICALLY VERIFIED — PENDING PO UAT**
Date: 2026-12-06
Scope: K2.1 closure slice on the K1/K2 canonical dictionary. K3 is not implemented; nothing is
pushed or deployed; both application repositories were measured only through disposable read-only copies.

## 1. Objective and boundary

UPI maintains a lightweight, deterministic, evidence-based knowledge dictionary that an agent queries
before reading source. K2 added stable cross-revision identities, typed relationship intelligence,
on-demand diagrams, paginated/ID-only queries and byte-range reads. K2.1 makes dictionary updates
genuinely incremental, shrinks the stored artifacts with a shared string table and a one-record-per-line
wire form, adds a standalone search projection, and publishes atomically through a recovery journal.
K1 history and every K2 capability are preserved.

Authority order is unchanged: current source is authoritative for implementation, approved decisions
are authoritative for intended behaviour, and reports guide discovery but never override source.

## 2. Implementation foundation

Foundation stays snapshot commit `0704ab8` plus every independently verified improvement retained in
later revisions (`upi.py` 1.3.1 schema 2 graph 5, semantic providers, execution graph, reachability,
benchmark infrastructure). K2 modifies `knowledge.py` and only adds CLI options to `upi.py`; no routing
behaviour, benchmark answer or historical evidence was rewritten or deleted.

## 3. Reused components

| Existing capability | Reused as |
|---|---|
| Snapshot publish/read (`files`, `symbols`, `dependencies` jsonl) | File, symbol, module, namespace, edge records |
| `semantic_symbols.jsonl` / `semantic_graph.jsonl` | Compiler-confirmed kinds, signatures, parameters, edges |
| `parse_file` metadata (`sha256`, namespace, typed members, routes, call sites) | Source fingerprints, members, HTTP edges |
| Incremental scan and freshness detection | Source revisions for incremental dictionary maintenance |
| `validate` structural conventions and exit codes | Knowledge validation contract |
| Task-scope manifests | Archived historical task records with report links |

No duplicated indexer, parser or benchmark code was written.

## 4. Dictionary schema (`upi-knowledge/3`)

Storage is a compact wire form plus derived sidecars under `docs/architecture/knowledge/`:

| Artifact | Content |
|---|---|
| `DICTIONARY.json` | One interned record or relationship per line, in sorted order; shared `strings` and `evidence` tables; short relationship keys (`f,r,t,c,d,e,v,s`) |
| `INDEX.json` | Record and relationship byte spans, children map, intern tables, counts, dictionary size/mtime/sha256 |
| `SEARCH.jsonl` | Search projection, one `\x1f`-separated row per record (13 fields), independent of the dictionary |
| `SEARCH.json` | Sidecar binding the projection to the dictionary stat and sha256 |
| `UPDATE.json` | Publication journal: `applying` → `committed`/`failed`, base sha256, counters |

Records keep the K2 field set: `id`, `type`, `name`, `qualified_name`, `description`, `parent_id`,
`source`, `module`, `fingerprint`, `source_fingerprint`, `content_fingerprint`, `rename_fingerprint`,
`evidence[]`, `verification_status`, `lifecycle_status`, `created_revision`, `updated_revision`,
`aliases[]`, type fields, and `identity_ambiguous`. Relationships keep `id`, `from`, `type`, `to`,
`category`, `description`, `evidence[]`, `verification`, `source_revision`, `relation_raw`,
`verified_fingerprint`. Types and categories are unchanged: contains, imports, references, calls,
implements, inherits, instantiates, depends-on, reads, writes, persists, registers, documents,
modifies, verifies, resolves, supersedes across structure, reference, call, import, dependency,
inheritance, instantiation, data, http and knowledge categories. Validation rejects an unknown
category, and unmapped snapshot relations stay in `diagnostics.unresolved`, never guessed.

Records and relationships keep every K2 field. Interning removes repeated paths, qualified names and
evidence objects; unchanged bodies are copied byte-for-byte from the previous file during an
incremental save, so a stable record is byte-identical across revisions. Publication is ordered
journal → dictionary (write `.tmp`, `os.replace`) → search projection → index; any reader that finds a
mismatched stat or sha256 falls back to the dictionary file, and `validate` re-checks the stored sha256.

Small reads never parse the whole dictionary. `get`/`children`/`parents`/`location` read one record
span; `search` reads only `SEARCH.jsonl` (about 25 MB at PMO scale) and never loads the dictionary.

## 5. Stable identity

IDs use type plus a deterministic URL-quoted key, never a source-line position:
`file:<path>`, `class:<path>#<qualified>`, `method:<path>#<Type>.<name>`,
`parameter:<method-id>#<name>`, `relationship:rel:<from>|<type>|<to>`, `task:<topic>`.

- Compiler overloads share a qualified name; signature parameter types disambiguate them
  (`#save(entity:Order)`). A group whose parameter key is empty or duplicated is emitted with a
  content-token suffix and marked `identity_ambiguous`/`needs-verification` instead of being guessed.
- Renames are reconciled by `rename_fingerprint` (body with the declared name masked), so a renamed
  member keeps its record ID; relocation keeps the ID and records `relocated_from`.
- Unchanged same-name/same-path/same-content records are classified `carried`, never `renamed`.
  Ambiguity resolved later in the same reconciliation is not reported; residual ambiguity is counted
  in `diagnostics.identity_ambiguous` and must be a `needs-verification` record.

## 6. Relationship intelligence

- Every edge keeps direction (`from` → `to`), type, category, evidence and verification; queries can
  filter by direction, relation, category or raw relation.
- `traverse` performs bounded breadth-first multi-hop walks (depth and node limits) across typed
  edges; `impact` reports dependents reachable through dependency/call/import/reference edges.
- HTTP client-to-controller edges come from API-endpoint evidence and are categorized `http`;
  module dependency records aggregate cross-module edges with their most common types.
- Cross-module `depends-on` is derived from module ownership of both endpoints, not from file paths.
- Provenance stays explicit: compiler-confirmed, statically-extracted, inferred; unresolved facts are
  retained as diagnostics.

## 7. Query interface and diagrams

```text
upi.py knowledge --root . --action <action> [options]
```

| Action | Purpose | Options |
|---|---|---|
| `search` | Deterministic ID/name/description/type search | `--query`, `--type`, `--limit`, `--offset`, `--fields`, `--ids-only`, `--all` |
| `get` | One record by ID (byte-span read) | `--id` |
| `children` / `parents` | Direct children / parent chain (byte-span reads) | `--id`, `--limit` |
| `relationships` | Typed incoming/outgoing edges | `--id`, `--direction`, `--relation`, `--category`, `--raw-relation`, `--offset`, `--limit` |
| `traverse` / `impact` | Bounded multi-hop walk / change impact | `--id`, `--depth`, `--limit` |
| `context` | Concise record context with descriptions before any source excerpt | `--id`, `--depth`, `--limit` |
| `http` | HTTP client-to-controller edges | `--module`, `--limit` |
| `docs` | Related documentation and knowledge records | `--id` |
| `location` | Precise source location and freshness check | `--id` |
| `diagram` | Mermaid diagram generated on demand | `--kind class\|module\|objects\|flow\|impact`, `--module`, `--id`, `--depth`, `--limit`, `--out` |
| `record-report` / `record-decision` / `record` / `verify` | K1 engineering memory, unchanged | `--topic`, `--title`, `--path`, `--summary`, `--link`, … |
| `build` / `refresh` / `finalize` / `validate` / `stats` | Maintenance and integrity | — |

Ranking is deterministic tiers: active knowledge records first, active source records next,
superseded/archived/deleted last with `historical` flags; stale or superseded knowledge never displaces
active source evidence. `search` scores the `SEARCH.jsonl` projection directly and reproduces the
in-memory ranking exactly; it falls back to the record path only when the projection or its sidecar is
missing or stale. Diagrams are rendered on demand and never persisted automatically; use `--out`
explicitly. No LLM, network service or external database participates.

## 8. Incremental maintenance

`refresh` first computes an explicit plan against the previous dictionary and the refreshed snapshot.
Affected files are those whose snapshot `sha256` differs from the previous file record's
`source_fingerprint`, plus removed paths. When the plan is `incremental`:

- Every record of an unaffected file is seeded from the previous revision, so its ID, aliases,
  fingerprints, verification and creation revision survive untouched.
- Every non-knowledge relationship whose endpoints touch only unaffected paths is seeded by reference;
  only relationships around changed files are re-derived.
- Extraction loops (`_symbols`, `_members`, `_objects`, `_inheritance`, `_graph_relationships`,
  containment) skip unaffected paths; reconciliation still checks renames, relocations, deletions,
  persistent-knowledge carry-over and dangling endpoints across the whole record set.
- After reconciliation the exact dirty record and dirty relationship sets are computed by dict
  equality; the writer copies every other body byte-for-byte from the previous file and rewrites the
  search projection only when a record changed.
- `_key` memoises URL quoting, and the semantic-input digest keeps one digest per source file, so an
  ordinary edit invalidates only its own file's semantic inputs.

A full rebuild is used only with a recorded reason: `no-previous-dictionary`, `schema-migration`,
`interrupted-update` (journal not `committed`), `change-scope` (>500 changed files or more than a
quarter of the tree), `semantic-input-changed` (previous dictionary predates per-file digests),
`semantic-input-drift` (unaffected files' compiler evidence moved, e.g. after a build-config change),
and `explicit-snapshot` (a caller-supplied snapshot cannot be proven compatible). The plan and its
counts are published in `diagnostics.incremental`.

Reconciliation still reports `renamed_symbols`, `relocated_symbols`, `ambiguous_identity`, `remapped`,
`removed_source_records`, `invalidated_relationships` and `legacy_migrated`. Historical evidence is
never deleted; removed source records are recorded in `history`; deleted documents keep
`lifecycle_status=deleted`; linked knowledge whose source changed or vanished is marked
`needs-verification`.

## 9. Verification (K2.1)

```text
python -m unittest discover -s tests -p "test_*.py"        -> (full suite; see below)
python -m unittest discover -s tests -p "test_knowledge*.py" -> 42 tests, OK
python upi.py knowledge --root . --action finalize         -> exit per dictionary state
```

`tests/test_knowledge_k21.py` (11 tests) covers: single-file update staying incremental with stable
IDs and untouched `updated_revision` on unaffected records; a no-op refresh producing exactly zero
dirty records and relationships; byte-identical reuse of unchanged record bodies; symbol rename and
file deletion keeping identity with zero dangling relationships; incremental result equal to a clean
full rebuild (same IDs, core fields and relationship triples); journal interruption forcing a full
rebuild; semantic drift outside changed files forcing a full rebuild; semantic change inside the
changed file staying incremental; fast search parity with dictionary search; projection invalidation
after republish. The 15 K1 and 16 K2 tests still pass unchanged.

On the FOPX PM copy (1,942 files, 55k+ records, 157k+ relationships) the incremental result was
compared with a clean full rebuild after two real C# edits (a new method and a new static factory):
0 records only in one side, 0 record-field differences across nine identity/content fields, 0
relationship differences, `validate` 0 errors. Identity was preserved for every pre-existing record:
0 IDs dropped, 3 new IDs corresponding exactly to the two added symbols and one parameter.

Semantic ingestion was verified against real analyzers, not fixtures alone: the C# provider produced
63 compiler-confirmed records and 247 compiler edges on this repository; the TypeScript provider ran
with the application's real `typescript` package on a neutral fixture and produced compiler-confirmed
interface/class/component records and imports/calls edges.

## 10. Measurements

Repository (76 indexed files, 1,513 records / 3,154 relationships):

| Measure | K2.1 |
|---|---|
| No-op `build` + reconcile + write | 0.92 s |
| `knowledge --action finalize` (no-op refresh + validate) | 2.60 s |
| Search, 10 results (projection) | 15.9 ms median / 19.3 ms P95 |
| `get` by ID (span read) | 1.30 ms median / 2.16 ms P95 |
| Search payload (10 results) | 4.6 KB |
| `get` payload | 1.1 KB |
| Unchanged-refresh identity | 100% (dirty records/relationships 0) |

FOPX PM disposable copy (1,942 files, 55,477 records, 157,708 relationships after the two test edits;
K2 baseline in parentheses). Timings exclude semantic-provider execution:

| Measure | K2.1 | K2 |
|---|---|---|
| Dictionary `DICTIONARY.json` | 84.3 MB | 182.1 MB |
| Index `INDEX.json` | 32.3 MB | 18.4 MB |
| Search projection + sidecar | 25.4 MB | — |
| Knowledge artifacts total | 142.0 MB | 200.5 MB |
| Full rebuild (explicit snapshot, no previous) | 31.8 s | 81 s |
| **Single-file update (incremental)** | **20.1 s** | 90.4 s (full rebuild) |
| No-op update (incremental, 0 affected) | 26.5 s | — |
| Update phase split (single file) | snapshot 2.4 s, previous load 4.8 s, plan 0.5 s, assemble+reconcile 5.8 s, index view 0.6 s, serialize 2.2 s, remainder (journal, write, search, index, sha256) 3.8 s | — |
| Peak working set during an incremental update | 1.2 GB | 630 MB (full load) |
| Warm in-process search (projection) | 0.33–0.59 s | 1.0 s |
| One-shot CLI search | 0.86–0.97 s | 10.3 s |
| `get` by ID (span read, warm) | 1.2 ms | 0.21 ms |
| Search context (10 results) | 6.1 KB | 6.2 KB |
| `get` context | 1.4 KB | — |
| Incremental vs clean full rebuild | 0 record/relationship differences | n/a |
| Identity dropped / added | 0 / 3 (the two edited symbols + parameter) | 0 / 0 |
| Dangling relationships | 0 | 0 |
| Validate | 0 errors, warnings capped at 100 | 0 errors |

Two suggested targets are **not met** at PMO scale and are reported as such: the single-file update
takes 20.1 s against the suggested ≤5 s, and warm search takes 0.3–0.6 s in-process (0.9 s one-shot
CLI) against the suggested ≤100 ms. Both are limited by linear passes over 55k records / 157k
relationships and a linear search projection; the fixes (per-record adjacency and an inverted token
sidecar) are K3 scope. Storage reduced by 54% for the dictionary and 29% for the artifacts as a whole.
The earlier K2 comparison notes (K1 assemble vs K2 on Strategic Game, FOPX PM) remain valid for the
K1→K2 generation and are not restated here.

## 11. Living documentation governance

`AGENTS.md` Rule F and `SKILL.md` require: search for a canonical topic record first, then exactly
one of UPDATE, REPLACE, MERGE or CREATE; one topic, one active record; stable IDs and explicit
`supersedes`; no automatic deletion of audit, sealed benchmark, decision or compliance evidence; and
the word limits (progress 50, final summary 100, canonical report 300, file 30, class 25, method 20,
relationship 15). This K2 work updates this existing canonical document instead of creating a report.

Consolidation candidates stay identified and **not deleted**: the Phase 3 report series
(`UPI-PHASE3-ADAPTIVE-ROUTING-REPORT.md`, `UPI-PHASE3.2-INDEPENDENT-ACCEPTANCE-REPORT.md`,
`UPI-PHASE3.3-C-R3-FINAL-BENCHMARK-REPORT.md`) and the architecture pair
(`UPI-CORE-ARCHITECTURE.md`, `UPI-RANKING-ARCHITECTURE.md`).

## 12. Limitations and next scope

- Search stays linear over the projection: 0.33–0.59 s in-process and 0.86–0.97 s one-shot at 55k
  records, against the suggested ≤100 ms. It no longer loads the dictionary, but an inverted token
  sidecar is still required and is K3 scope.
- The single-file update still pays a full previous-dictionary load + parse (≈4.8 s), a full reconcile
  (≈5.8 s inside assemble), and a full index rebuild; 20.1 s at PMO scale against the suggested ≤5 s.
  Incremental parsing of only the affected bodies and an incremental index are K3 candidates.
- `relationships`/`traverse`/`impact` load the full relationship set; a per-record adjacency sidecar
  would remove the multi-second CLI cost at 157k edges.
- Incremental updates need memory for the previous dictionary, the new dictionary and the serialized
  buffer at once: 1.2 GB peak working set on the PMO copy.
- The index sidecar grew to 32.3 MB because it carries both span tables and the intern tables; span
  tables are reused verbatim for unchanged bodies but not yet delta-written.
- Heuristic declarations remain `inferred`; TypeScript semantics require the consuming app's local
  `typescript`; unresolved semantic facts and ambiguity are surfaced, not hidden.
- Field extraction is conservative; locals are filtered but completeness is unproven.
- `finalize` remains manual by policy; no background daemon or agent integration is claimed.

Next scope (not implemented): K3 partial extraction, inverted search index and adjacency indexes,
incremental index deltas, deeper TypeScript ingestion, and consolidation execution under PO approval.
