# UPI Adaptive Discovery Design — Phase 3

## Overview

Agent 3 replaces single-pass BFS expansion with iterative, evidence-driven
discovery that refines seeds across up to 3 rounds.

## Iteration Loop

1. **Seed selection**: `_adaptive_seeds` picks top-ranked files, preferring
   production-reachable active components (inactive candidates are retained
   but de-prioritized, never silently dropped).
2. **Expansion**: `discover` runs bounded BFS from current seeds.
3. **Reachability gate**: `_reachability_order` reorders results so active
   components come first, inactive candidates last.
4. **Deduplication**: Already-seen paths are skipped; new files are added.
5. **Refinement**: `_refine_seeds` builds next-round seeds from:
   - This round's frontier (high-scoring files).
   - Alternative symbol-overlap seeds on frontier-adjacent files.
   - Cross-module hops (up to `max_cross_module_hops`).
6. **Stopping conditions**: max_iterations, no new symbols, converged ranking,
   budget exhausted, or critical path complete.

## Configuration

Controlled by `upi_config.json` `discovery` section:
- `enabled`, `adaptive_enabled`: feature toggles.
- `max_iterations`: 3 (default).
- `max_expansion_files`: 12.
- `max_cross_module_hops`: 4.
- `initial_seed_symbol_limit`: 8.
- `symbol_evidence_min_overlap`: 2.
- `stopping_conditions`: list of termination criteria.

## Confidence Calibration

`_calibrate_confidence` scores discovery quality from:
- Layer breadth (≥3 layers = +2.0).
- Iteration depth (≥2 iterations = +1.0).
- Semantic evidence availability (+1.0).
- Reachability active count (≥2 active = +1.0).
- Empty result → "low".

Returns "low", "medium", or "high".