# UPI Knowledge Architecture — K4 Knowledge-First Retrieval

Status: **K4 — KNOWLEDGE-FIRST SEARCH & RETRIEVAL VERIFIED — PENDING PO REVIEW**
Date: 2026-12-06
Scope: K4 slice on the K1/K2/K2.1/K3 canonical dictionary. No routing redesign, no application-repository
change, no database access, no external search or AI dependency. Nothing is pushed or deployed.

## 1. Objective and authority

UPI keeps one deterministic, evidence-based knowledge dictionary that agents query before reading source.
K1 established canonical records and relationships, K2 stable identities and typed relationship intelligence,
K2.1 incremental maintenance and atomic publication, K3 engineering memory and living-documentation
lifecycle. K4 makes retrieval knowledge-first and indexed: relevant engineering memory is found before
source, and both are read through indexes rather than linear scans.

Authority order is unchanged: current source is authoritative for implementation, approved decisions for
intended behaviour, and reports guide discovery. One topic has one active canonical record.

## 2. Preserved capabilities

The K1–K3 contracts remain unchanged and their tests still pass: stable IDs from type plus deterministic
key; typed directional relationships with evidence and verification; on-demand diagrams; byte-span record
reads; content-fingerprint invalidation; incremental refresh equal to a clean full rebuild; ordered journal
publication with recovery; engineering memory and lifecycle operations; semantic ingestion that degrades
to heuristics without failing.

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
external enforcement is K5 scope.

## 9. Verification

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

## 10. Measured performance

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

## 11. Remaining limitations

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
- `finalize` remains manual; K5 external enforcement is unimplemented.
