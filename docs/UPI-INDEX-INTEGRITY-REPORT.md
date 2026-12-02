# UPI Index Integrity Report — Phase 2

**Scope:** snapshot freshness, semantic-record lifecycle, and the split between structural integrity and semantic coverage in engine 1.3.0.
**Verdict:** freshness and cleanup are **verified by regression tests**; structural integrity and semantic coverage are **reported separately** and semantic completeness is never inferred.
**Tests:** `tests/test_phase2_index_integrity.py` (10), `tests/test_phase2_verification.py` (12), plus the Phase-1 refresh suite in `tests/test_upi.py`.

---

## 1. Index lifecycle

| Trigger | Behaviour | Evidence |
|---|---|---|
| No change | nothing reparsed, no graph rebuild; `updated: false` | `test_unchanged_refresh_does_not_reparse_or_rebuild_graph` |
| Source add / modify / rename / delete | incremental `fresh()`; rename = delete + add; counters reported | `test_full_and_incremental_refresh_detect_add_modify_rename_delete` |
| `engine_version` / `schema_version` / `config_sha256` mismatch | forced reparse and republish | manifest gate; Phase-2 version bump exercised it (53 files reparsed) |
| `graph_version` mismatch | edges rebuilt from existing metadata, sources not re-read (`parsed: 0`) | `test_graph_version_refresh_rebuilds_relationships_without_rereading` |
| Semantic-only change | graph refresh path, no source re-read | Phase-2 `scan()` backfill path |
| Routing-only config change (`critical_flows`, aliases-for-routing) | no reparse | `test_routing_only_critical_flow_change_keeps_incremental_index` |

## 2. Semantic record lifecycle

Each provider maintains `docs/architecture/semantic-cache/<provider>/<sha256>.json` (`upi-semantic/1`). The post-scan audit classifies every record:

| Class | Meaning | Action |
|---|---|---|
| fresh | sha matches on-disk bytes, provider version compatible, schema current | kept, edges used |
| stale | file exists but sha differs | re-analysed (purged, then backfilled) |
| orphaned | source file no longer exists | purged; edges removed |
| incompatible | provider version / schema mismatch | purged, re-analysed |
| legacy | pre-`upi-semantic/1` record | purged |
| invalid_json | unreadable | purged, reported |

Counters (`records_cached/fresh/stale/orphaned/incompatible/legacy/removed`) are published per provider in the manifest and consumed by `INDEX.md`, `validate` and `route`.

Provider invalidation is scoped: a change to one provider's fingerprint (driver/analyser bytes, `PROVIDER_VERSION`, analysis-relevant config) invalidates only that provider. Runtime-path config changes (`dotnet`, `node`, cache dirs, batch size, timeouts) do **not** invalidate — verified by `test_runtime_binary_paths_do_not_invalidate` and `test_analysis_config_changes_invalidate_only_that_provider`.

## 3. Verified cleanup scenarios

| Scenario | Test | Observed result |
|---|---|---|
| Delete a C# source with a cached record | `test_deleted_source_leaves_no_semantic_edge_and_purges_record` | `deleted: 1`; no semantic edge touches the file; record file gone; `validate().warnings == []` |
| Provider unavailable (absent dotnet) | `test_fresh_records_survive_unavailable_provider` | fresh records retained, provider reported non-operational |
| Version-incompatible record | `test_incompatible_provider_version_is_not_fresh` | purged/re-analysed, never counted fresh |
| One provider's config changed | `test_analysis_config_changes_invalidate_only_that_provider`, `test_invalidation_is_provider_scoped` | other provider's records untouched |
| Fingerprint determinism | `test_fingerprint_is_deterministic` | identical inputs → identical fingerprints |
| Full scan vs incremental on the same final tree | `test_full_and_incremental_index_agree_on_semantic_edges` | identical sorted `(from, to, relation, confidence)` tuples |

The full/incremental test builds two temporary roots: one indexed fully with an extra file, one indexed incrementally after the extra file appears. Both must produce the same semantic edge set — the defect that made "equivalent index" an unproven claim.

## 4. Structural integrity vs semantic coverage

`upi.py validate` now returns two blocks:

```
"structural_integrity": {"ok": true, ...}
"semantic_coverage": {
  "status": "operational",
  "coverage_percent": 70.0,
  "coverage_limits": [...],
  "unresolved_classification": {...},
  "semantic_complete": false,
  "execution_path_complete": false,
  "basis": "Semantic coverage is reported separately from structural integrity; it is never inferred to be complete from a valid index."
}
```

`completeness_note` states explicitly that `ok = true` means structural coherence only. Exit codes are unchanged (0 consistent, 2 errors, 3 stale/warnings).

## 5. Index wording

`INDEX.md` is engine-owned. The Phase-1 defect where it could print "heuristic-only" while compiler-confirmed edges existed is fixed in two directions: `providers_available` is derived from loaded fresh records and reported provider status, and the integrity line reports provider status, edge counts by confidence, coverage and unresolved classification. `test_index_does_not_claim_heuristic_only_with_compiler_edges` asserts both the absence of the false claim and the presence of "operational".

## 6. Determinism

Snapshots use UTC names; manifest carries `engine_version`, `schema_version`, `graph_version`, `config_sha256`, `git_head`, `analyzer` and the full `semantic` block; `CURRENT.json` is switched only after validation. Edges are emitted in stable sorted order (`test_full_cross_layer_chain` asserts it). Two consecutive full runs over the encoded tree reproduce the benchmark retrieval rows (BENCH-07 explains why the raw hash includes the engine digest).

## 7. Unresolved classification

Every unresolved fact carries one class: `external-dependency`, `dynamic-reference`, `unsupported-syntax`, `analyzer-limitation`, `missing-symbol`, `stale-data`, `genuine-defect`, `unclassified`. Canonical repository: 18/18 `external-dependency`. Classification is reporting only; unresolved facts never become edges.

## 8. Residuals

- Dependency-only staleness of an unchanged file is not invalidated (content-keyed cache) — SEM-03 residual.
- A rename is handled as delete+add; there is no dedicated rename-aware record migration, so the renamed file is re-analysed (correct, slightly more work).
- Snapshots are retained indefinitely (IDX-03 disk-growth limitation unchanged).
- Generated knowledge stays out of version control; a clean clone must run `init` before routing (AGENTS Rule A).
