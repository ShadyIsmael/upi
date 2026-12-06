# UPI Knowledge Architecture — K3 Engineering Memory & Living Documentation

Status: **K3 — ENGINEERING MEMORY & LIVING DOCUMENTATION VERIFIED — PENDING PO REVIEW**
Date: 2026-12-06
Scope: K3 slice on the K1/K2/K2.1 canonical dictionary. No routing redesign, no application-repository change,
no database access, no performance re-optimisation. Nothing is pushed or deployed.

## 1. Objective and authority

UPI keeps one deterministic, evidence-based knowledge dictionary that agents query before reading source.
K1 established canonical records and relationships, K2 added stable identities and typed relationship
intelligence, K2.1 made maintenance incremental and publication atomic. K3 adds engineering memory and the
lifecycle that keeps documentation living rather than accumulating.

Authority order: current source is authoritative for implementation, approved decisions for intended
behaviour, and reports only guide discovery. One topic has one active canonical record.

## 2. Preserved capabilities

The K1, K2 and K2.1 contracts remain unchanged and their tests still pass: stable IDs derived from type and
deterministic key; typed directional relationships with evidence and verification; on-demand diagrams;
paginated/ID-only search over a standalone projection; byte-span reads; content-fingerprint cache
invalidation; incremental equal to a clean full rebuild; ordered journal publication with recovery; and
semantic ingestion that degrades to heuristics without failing.

## 3. Dictionary schema (`upi-knowledge/3`)

K3 is additive. `outcome`, `issue`, `solution` and `blocker` join `task`, `decision`, `business_rule`, `bug`,
`workflow` and `verification` as knowledge record types. Knowledge records gain optional `status`,
`root_cause`, `merge_history`, `replace_history`, `superseded_by`, `superseded_reason`, `merged_into` and
`stale_links`. Provenance remains the `evidence[]` list (kind, detail, confidence); relationships remain
typed and directional. Storage is unchanged: interned `DICTIONARY.json`, span `INDEX.json`, `SEARCH.jsonl`
projection and the `UPDATE.json` journal; only `knowledge.py`, CLI options, configuration and tests changed.

## 4. Engineering memory

| Memory | Type | Default/status set | Typical relationships |
|---|---|---|---|
| Task outcome | `outcome` | in-progress, completed, partial, blocked, abandoned | documents topic report and files |
| Approved decision | `decision` | proposed, approved, rejected, superseded | documents topic; supersedes prior |
| Business rule | `business_rule` | active, retired | documents task and source |
| Known issue and root cause | `issue`/`bug` | open, mitigated/resolved/fixed/wontfix/accepted | documents or resolves source |
| Implemented solution | `solution` | proposed, implemented, verified, reverted | documents changed source |
| Execution workflow | `workflow` | active, deprecated | documents task and tests |
| Verification result | `verification` | passed, failed, partial | verifies source or claim |
| Outstanding blocker | `blocker` | open, resolved, accepted | documents blocked task |

IDs are `type:<slug>` (`outcome:k3-memory`), never line numbers. `root_cause` is capped at 100 words.

## 5. Lifecycle operations

```text
upi.py knowledge --root . --action <action> [--id --type --topic --title --summary --link --status --reason --verification --supersedes]
```

| Operation | Action | Guarantee |
|---|---|---|
| SEARCH | `search`, `quality` | Locate existing knowledge before writing |
| UPDATE | `update`, `record-report`, `record` | Updates the canonical record in place; ID unchanged |
| REPLACE | `replace` | Replaces obsolete content inside the same record; prior description kept in `replace_history` |
| MERGE | `merge` | Canonical ID survives; merged records become `superseded` with `merged_into`; incoming edges retargeted; prior descriptions kept in `merge_history` |
| CREATE | `create`, `record-*` | `create` refuses when the canonical ID exists |
| SUPERSEDE | `supersede` | Old record retained, `superseded_by` set, ranked historical |

Merge is deliberately conservative: mixed types, archived, deleted or already-superseded members are
refused before any write, so a failed merge leaves the dictionary byte-identical. Merged records are never
deleted; a merged record carrying `needs-verification` transfers that flag to the canonical record.

## 6. Quality validation

`validate` (and `--action quality`) reports: confirmed conflicts (two active same-type records on one topic
with differing statuses, or duplicate active canonical records), suspected semantic duplication (token
Jaccard at or above the configured threshold, `review_required`), outdated knowledge, broken references
(dangling endpoints, missing report/source/supersession targets), orphan active knowledge, over-length
descriptions, missing evidence and unverified implementation claims. Confirmed conflicts and definite
defects raise warnings and exit code 3; suspected duplication is advisory only. Nothing is remerged or
deleted automatically, and unresolved conflicts are distinguished from suspected overlap.

## 7. Freshness

Each relationship stores `verified_fingerprint`. When linked source changes or disappears, only the
knowledge records that reference it receive `verification_status=needs-verification` and `stale_links`;
unaffected records keep their revision and verification. Re-verification is explicit through `record`,
`replace` or `record-report` with `--verification`. Superseded, archived and stale records never outrank
active source knowledge in search; active knowledge outranks active source.

## 8. Documentation limits

Defaults live in `knowledge.documentation_limits` in `upi_config.json` (not part of `config_hash`, so no
reparse): progress update 50, final task summary 100, canonical topic report 300, file 30, class 25, method
20, relationship 15 words. Records, relationships and validation use the configured values; justified
technical or regulatory exceptions are recorded in `replace_history`/evidence rather than by disabling the
limits. `duplicate_similarity` defaults to 0.72.

## 9. Task finalization

`knowledge --action finalize` refreshes source records and relationships, marks affected knowledge, records
a concise outcome when `--topic`/`--summary` are supplied, validates documentation integrity, reports
conflicts, suspected duplication and task-scope archives created since the previous finalize that have no
linked knowledge, and persists its revision so later refreshes retain it. Automated: refresh, marking,
outcome recording, validation, conflict/orphan/claim reporting and gap listing. Agent participation remains
required to author or replace report content, resolve suspected duplication, approve decisions and judge
re-verification. External agent enforcement is K5 scope.

## 10. Verification (K3)

`tests/test_knowledge_k3.py` (12 tests, neutral disposable fixture) covers: stable engineering-memory types
and in-place repeats; REPLACE preserving ID and relationships; MERGE preserving history, retargeting edges,
committing its journal and refusing unsafe merges byte-for-byte; SUPERSEDE demoting ranking; confirmed
decision conflicts without deletion; suspected duplication requiring review and not merged; stale/orphan/
broken-reference detection; freshness limited to affected knowledge; configurable caps and over-length
flags; missing evidence and unverified claims; finalize outcome recording, pending post-task detection and
repeat finalize.

```text
python -m unittest discover -s tests -p "test_knowledge*.py"   -> 54 tests, OK
python -m unittest discover -s tests -p "test_*.py"            -> result recorded in the task report
python upi.py knowledge --root . --action finalize             -> exit per dictionary state
```

## 11. Preserved measurement evidence (K2.1)

These measurements remain the historical K2.1 benchmark evidence; K3 did not re-run them.

| Measure | K2.1 |
|---|---|
| Repository no-op build + reconcile + write | 0.92 s |
| `finalize` (no-op refresh + validate) | 2.60 s |
| Search, 10 results | 15.9 ms median / 19.3 ms P95 |
| `get` by ID | 1.30 ms median / 2.16 ms P95 |
| Unchanged-refresh identity | 100% (0 dirty records) |
| FOPX PM dictionary / index / projection | 84.3 MB / 32.3 MB / 25.4 MB |
| FOPX PM full rebuild / single-file update / no-op | 31.8 s / 20.1 s / 26.5 s |
| FOPX PM incremental vs clean rebuild | 0 record or relationship differences |
| Identity dropped / added after two real edits | 0 / 3 |
| Dangling relationships / validate | 0 / 0 errors |

Storage fell 54% for the dictionary and 29% for all knowledge artifacts versus K2. Earlier K1→K2 comparison
notes and the Phase 3 report series stay valid and are not restated. Decision and audit history is unchanged;
existing duplicate documents remain identified, not deleted.

## 12. Remaining limitations

- K2.1 performance limits are recorded, not reopened here: single-file update 20.1 s at PMO scale against
  the suggested ≤5 s; warm search 0.33–0.59 s in-process (0.86–0.97 s one-shot) against ≤100 ms; full
  previous-dictionary load, full reconcile and full index rebuild; 1.2 GB peak; `relationships`/`traverse`/
  `impact` load all edges. Inverted search, adjacency and incremental index deltas stay future work.
- Conflict detection is scoped to knowledge records grouped by type and documented task topic; semantic
  duplication is token overlap, so unrelated wording can escape review.
- Merge and supersede are explicit agent operations and never automatic; PO approval governs consolidation.
- Verification states are evidence labels, not runtime proof; static edges do not prove execution paths.
- `finalize` remains manual; K5 external enforcement is unimplemented.
