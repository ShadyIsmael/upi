# UPI tests

Offline unit and regression suite for the canonical UPI engine. No network, no
database, no external provider binaries. The suite writes only inside
`tempfile.TemporaryDirectory()` roots and never creates index artifacts in this
repository.

## Run

```bash
<path-to-python-3.10+> -m unittest discover -s tests -p "test_*.py" -v
```

On hosts where bare `python` is a Microsoft Store stub, pass the real
interpreter path (or use `.\upi.ps1` for the CLI). The suite is fast: 101 tests,
typically 17–40 seconds on Windows here.

## Files

| Path | Purpose |
|---|---|
| `test_upi.py` (18) | Neutral unit suite over a synthetic `orders` domain (init, refresh deltas, graph refresh, routing, sensitive exclusion, Arabic aliases, token labelling, critical-flow gates, two golden flows). |
| `test_regression.py` (9) | Consolidation regressions: no benchmark vocabulary in runtime sources, neutral empty-flow default config, project-override replacement, semantic degradation, deterministic routing, validate exit codes. |
| `test_phase2_providers.py` (13) | Provider integrity: build/execution of the C# analyser, installed/available/operational/previously-executed distinction, degradation diagnostics and recovery, fingerprint stability, TypeScript reporting. |
| `test_phase2_execution_graph.py` (12) | HTTP/cross-layer graph: endpoint extraction, template and empty-placeholder normalisation, method matching, route normalisation, `API_CLIENT_TO_ENDPOINT` direction, intermediate-layer synthesis. |
| `test_phase2_reachability.py` (15) | Static production reachability: entry points, route registrations, rendered vs exported-but-unrendered vs test-only imports, lazy, retired/duplicate, shared dependencies, determinism, no writes. |
| `test_phase2_index_integrity.py` (10) | Freshness: provider fingerprints ignore runtime paths, config changes invalidate only that provider, cache purge/backfill, incompatible versions, unresolved classification, structural-vs-semantic reporting, route reachability surface. |
| `test_phase2_verification.py` (12) | Independent Phase-2 regressions: `providers_available` from real records, INDEX wording, deletion purge, full-vs-incremental equivalence, router consumption, source-budget respect, Graphify/benchmark neutrality, reachability evidence contract. |
| `test_phase21_semantic_invalidation.py` (12) | Phase 2.1 dependency-aware invalidation (SEM-03): changed/removed declarations reanalyse unchanged dependents transitively, build-config changes force a reported conservative reanalysis, partial records stay scoped, full-vs-incremental edge equality, coverage capped at 100%, TypeScript whole-program invalidation. Analyzer entry points are stubbed; no provider binary runs. |
| `upi_testkit.py` | Shared helpers: engine loader, fixture source maps, config installer. |
| `fixtures/upi_config.test.json` | **Complete test-only config document.** Copied to `<temp>/tools/upi/upi_config.json`; replacement semantics, not merge. |

## The test-only config

`tests/fixtures/upi_config.test.json` is never installed into a real project and
is not the shipped default. It defines neutral modules for the fixture layout
(`orders`, `billing`, `catalog`, `shared-contracts`, `tooling`), exactly two
test-only critical flows (`order_status_update`, `order_report_update`) whose
steps reference fixture files, and disables semantic providers so the suite is
offline and fast. The shipped `upi_config.json` stays untouched with
`critical_flows: {}` and is asserted to be neutral by
`test_packaged_default_config_is_neutral_and_empty_flow`.

## Coverage map (former PMO-coupled test → neutral test)

| Concern | Test |
|---|---|
| Init is project-scoped, writes docs, excludes secrets | `test_init_is_project_scoped_and_writes_docs` |
| Validate reports a consistent index | `test_validate_reports_consistent_index` |
| Router scopes to primary module, writes manifest | `test_router_scopes_to_primary_module_and_writes_manifest` |
| Add / modify / rename / delete detection | `test_full_and_incremental_refresh_detect_add_modify_rename_delete` |
| Unchanged refresh reparses nothing | `test_unchanged_refresh_does_not_reparse_or_rebuild_graph` |
| Graph-version refresh rebuilds edges only | `test_graph_version_refresh_rebuilds_relationships_without_rereading` |
| Config index keys reindex; critical flows do not | `test_configuration_index_change_triggers_reindex`, `test_routing_only_critical_flow_change_keeps_incremental_index` |
| Stale validation + auto-refresh on route | `test_stale_validation_and_auto_refresh_on_route` |
| Sensitive/generated path exclusion | `test_sensitive_and_generated_paths_are_excluded` |
| Arabic alias routing + ASCII CLI JSON | `test_arabic_alias_routing_and_cli_json_is_ascii` |
| Token estimates labelled | `test_token_estimates_are_labeled_and_bounded` |
| Golden critical flow 1 | `test_order_status_update_golden_covers_frontend_to_persistence_and_tests` |
| Golden critical flow 2 (distinct) | `test_order_report_update_golden_is_distinct_and_does_not_select_status_flow` |
| Gate blocks missing step / relationship | `test_critical_path_gate_blocks_missing_service_implementation`, `test_critical_path_gate_blocks_missing_relationship` |
| Graph evidence labels | `test_framework_edges_and_imports_are_explicitly_labeled` |
| No contamination in engine/analyzers/config | `test_runtime_sources_contain_no_benchmark_contamination` |
| Neutral default config | `test_packaged_default_config_is_neutral_and_empty_flow` |
| Override precedence (replacement) | `test_project_override_replaces_packaged_default` |
| Semantic degradation | `test_semantic_disabled_still_inits_routes_validates`, `test_semantic_enabled_with_providers_off_degrades_gracefully` |
| Deterministic routing | `test_route_is_deterministic_for_identical_inputs` |
| Validate exit codes 0 / non-zero / 3 | `test_validate_exit_code_zero_when_consistent`, `test_validate_exit_code_nonzero_on_tampered_index`, `test_validate_exit_code_three_on_stale_index` |

Phase-2 modules are offline by construction: no provider binary is executed
(the C# driver is pointed at an absent `dotnet` and synthetic `upi-semantic/1`
cache records stand in for analyzer output, keyed by the on-disk byte hash).
Real provider execution is exercised outside the suite and recorded in
`docs/UPI-SEMANTIC-PROVIDER-VERIFICATION.md`.

A missing or failing engine behaviour is reported as a blocker; tests are only
adjusted on the test side (fixtures, expectations, isolation).
