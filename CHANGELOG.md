# Changelog

## Phase 3.1 — Adaptive Routing Completion (2026-12-03)

### Added
- Agent 1: Task intent and seed discovery (discover_symbols, interpret_task_intent,
  operation_aware_lexical_match, compound_task_modules, alternative_seed_discovery).
- Agent 2: Evidence-based ranking with multi-evidence scoring.
- Agent 3: Adaptive execution-path discovery with iterative refinement.
- Agent 4: Intelligent context budget completion (layer-aware allocation,
  critical-symbol prioritization, declaration preservation, continuation plan).
- Agent 5: Confidence and readiness calibration (4 dimensions).
- 11 new regression tests in tests/test_phase3_adaptive_routing.py.
- 6 Phase 3 deliverable documents.

### Changed
- `upi.py`: rank_route_files accepts reachability_payload and semantic_edges.
- `execution_flow.py`: adaptive_discover added.
- `upi_config.json`: ranking, discovery, confidence sections added.

### Verification
- 112 tests passing (101 baseline + 11 new).
- Validate exit code 0.
- 40-scenario benchmark: critical-file recall 94.6% (target 75%), execution-hop
  completeness 100% (target 80%), median latency 1.60s (target 7s), zero
  hard-budget violations.