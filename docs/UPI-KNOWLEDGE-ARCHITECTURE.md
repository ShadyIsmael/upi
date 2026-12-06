# UPI Knowledge Architecture — K2 Knowledge Relationships & Query Efficiency

Status: **K2 — KNOWLEDGE RELATIONSHIPS & QUERY EFFICIENCY IMPLEMENTED — PENDING PO REVIEW**
Date: 2026-12-06
Scope: K2 slice on the K1 canonical dictionary. K3 is not implemented; nothing is pushed or deployed;
both application repositories were measured only through disposable read-only copies.

## 1. Objective and boundary

UPI maintains a lightweight, deterministic, evidence-based knowledge dictionary that an agent queries
before reading source. K2 adds stable cross-revision identities, typed relationship intelligence,
on-demand diagrams, paginated/ID-only queries and byte-range reads, while preserving K1 history.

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

## 4. Dictionary schema (`upi-knowledge/2`)

Storage: `docs/architecture/knowledge/DICTIONARY.json` (one record/relationship per line, byte spans
recorded in the sidecar) and `docs/architecture/knowledge/INDEX.json` (record offsets, children map,
section spans, sha256, size, dictionary mtime, counts). Both are generated; never hand-edited.

Record fields: `id`, `type`, `name`, `qualified_name`, `description`, `parent_id`,
`source {path,start_line,end_line}`, `module`, `fingerprint`, `source_fingerprint`,
`content_fingerprint`, `rename_fingerprint` (name-masked body hash), `evidence[]`,
`verification_status`, `lifecycle_status`, `created_revision`, `updated_revision`, `aliases[]`, plus
type fields (`signature`, `kind_raw`, `provider`, `fqname`, `overload_key`, `identity_ambiguous`,
`topic`, `canonical_path`, `instance_kind`, `type_name`, `superseded_by`).

Relationship fields: `id`, `from`, `type`, `to`, `category`, `description`, `evidence[]`,
`verification`, `source_revision`, optional `relation_raw`, `verified_fingerprint`. Types: contains,
imports, references, calls, implements, inherits, instantiates, depends-on, reads, writes, persists,
registers, documents, modifies, verifies, resolves, supersedes. Categories: structure, reference,
call, import, dependency, inheritance, instantiation, data, http, knowledge. Validation rejects an
unknown category, and unmapped snapshot relations stay in `diagnostics.unresolved`, never guessed.

Verification vocabulary: `compiler-confirmed`, `statically-extracted`, `inferred`,
`needs-verification`, `unverified`. Provider confidence `compiler-resolved` maps to
`compiler-confirmed`; `CALLS_FUNCTION`/`IMPORTS_SYMBOL` map to `calls`/`imports`.

Small reads never parse the whole dictionary. `get`/`children`/`parents`/`location` read one record
span from the dictionary file (about 10 KB peak); the sidecar is trusted only when the dictionary
size and mtime match, and `validate` independently re-checks the stored sha256.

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
active source evidence. Diagrams are rendered on demand and never persisted automatically; use `--out`
explicitly. No LLM, network service or external database participates.

## 8. Incremental maintenance

`refresh` rebuilds derived records from the refreshed snapshot and reconciles against the previous
revision using record-level fingerprints: unchanged elements keep identity and revision, changed
elements update only changed fields, renames/relocations keep IDs, removed endpoints drop edges and
mark dependent knowledge `needs-verification`. Reconciliation reports `renamed_symbols`,
`relocated_symbols`, `ambiguous_identity`, `remapped`, `removed_source_records`,
`invalidated_relationships` and `legacy_migrated`. Historical evidence is never deleted; deleted
documents keep `lifecycle_status=deleted`.

## 9. Verification (K2)

```text
python -m unittest discover -s tests -p "test_*.py"   -> Ran 211 tests, OK
python upi.py knowledge --root . --action finalize    -> exit 0 (1,464 records, 3,085 relationships,
                                                         0 errors, 0 warnings, 0 dangling)
```

`tests/test_knowledge_k2.py` (16 tests) covers overload IDs, content-based rename, ambiguous rename
marking, direction/category/verification filters, traverse depth, impact, HTTP edges, module
dependency aggregation, pagination/ID-only/field projection, fast-path equivalence, CLI dispatch,
all five diagram kinds, single-file incremental update, sidecar tamper detection and legacy
`upi-knowledge/1` migration. The 15 K1 tests still pass.

Semantic ingestion was verified against real analyzers, not fixtures alone: the C# provider produced
63 compiler-confirmed records and 247 compiler edges on this repository; the TypeScript provider ran
with the application's real `typescript` package on a neutral fixture and produced compiler-confirmed
interface/class/component records and imports/calls edges.

## 10. Measurements

Repository (75 indexed files; K1 comparison in parentheses):

| Measure | K2 | K1 |
|---|---|---|
| Records / relationships | 1,464 / 3,085 | 1,396 / 2,946 |
| Dictionary + index | 3,201,296 B + 237,990 B | 3.6 MB (dictionary) |
| Build + reconcile + write | ~0.6 s | 0.61 s |
| Search, 10 results | 13.4 ms median / 16.8 ms P95 | 3.3 ms |
| `get` by ID | 0.51 ms / 9.8 KB peak | 0.19 ms |
| `children` / `parents` / `location` | 2.2 / 2.2 / 2.2 ms | 0.3 ms (`children`) |
| `traverse` depth 3 / `impact` | 1.6 / 3.7 ms | n/a |
| Search context | 4.9 KB | 5.99 KB |
| Unchanged-refresh identity | 100% | 100% |

Scale copies (both application repositories were copied; originals untouched):

| Measure | FOPX PM (1,942 files) | Strategic Game (187 files) |
|---|---|---|
| Records / relationships | 55,474 / 157,704 | 5,996 / 10,817 |
| Dictionary / index | 182.1 MB / 18.4 MB | 16.3 MB / 2.1 MB |
| Build (cold) | 81 s | 8.6 s |
| Full load / query load | 6.5 s / 6.3 s (630 MB peak) | 454 ms / 841 ms |
| `get` / `children` | 0.21 / 0.59 ms | 0.6 / 0.65 ms |
| `relationships` / `traverse` / `impact` (in-process) | 262 / 568 / 1,125 ms | 22 / 38 / 78 ms |
| Search (in-process) | 1.0 s | 87 ms |
| CLI search / `get` / `traverse` (warm) | 10.3 s / 1.16 s / 14.2 s | 1.5 s / 0.81 s / 1.8 s |
| Context size | 6.2 KB | 5.8 KB |
| Single-file touch → refresh | 90.4 s (full rebuild) | 7.9 s (full rebuild) |
| Identity retained / renamed / dangling | 100% / 0 / 0 | 100% / 0 / 0 |
| Validate | 0 errors, warnings capped at 100 | 0 errors, 34 warnings |

K1 baseline comparison on the same snapshots: Strategic Game K1 assembled 5,926 records / 9,626
relationships / 14.07 MB in 7.69 s, versus K2 5,996 / 10,817 / 16.32 MB in 4.67 s. The K1 baseline
did not complete one assemble on the FOPX PM snapshot inside a ten-minute observation window
(quadratic parent resolution); K2 completes it in 81 s. K2 stores more per record on purpose
(name-free fingerprints, content fingerprints, categories); its build is faster because parent
resolution, per-path candidate lists and line/text caches are now indexed.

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

- Search scans records linearly: 13 ms on this repository, 1 s at 55k records. An inverted token
  sidecar is the K3 candidate; no adaptive ranking is planned.
- `relationships`/`traverse`/`impact` load the full relationship set (not the whole dictionary); a
  per-record adjacency sidecar would remove the multi-second CLI cost at 157k edges.
- `refresh` re-derives every record before reconciling (`90 s` at PMO scale). Identity and
  relationships are incremental; extraction is not yet partial.
- The dictionary repeats long paths in IDs, qualified names and sources; safe de-duplication would
  reduce the 182 MB PMO dictionary.
- Heuristic declarations remain `inferred`; TypeScript semantics require the consuming app's local
  `typescript`; unresolved semantic facts and ambiguity are surfaced, not hidden.
- Field extraction is conservative; locals are filtered but completeness is unproven.
- `finalize` remains manual by policy; no background daemon or agent integration is claimed.

Next scope (not implemented): K3 partial extraction and adjacency search indexes, dictionary
path de-duplication, deeper TypeScript ingestion, and consolidation execution under PO approval.
