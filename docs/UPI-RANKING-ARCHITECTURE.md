# UPI Ranking Architecture — Phase 3

## Overview

Phase 3 replaces filename-only lexical ranking with multi-evidence scoring
that combines lexical, semantic, reachability, and structural signals.

## Evidence Sources

| Evidence | Weight (configurable) | Source |
|---|---:|---|
| Exact symbol match | 40.0 | Agent 1 `discover_symbols` |
| Semantic relation | 24.0 | Semantic edges (compiler/static/inferred) |
| Compiler-confirmed relation | 18.0 | C#/TS provider |
| Statically extracted relation | 14.0 | Source analysis |
| Inferred relation | 9.0 | Heuristic extraction |
| Reachability active bonus | 20.0 | `reachability.py` |
| Reachability inactive penalty | 16.0 | `reachability.py` |
| Module ownership bonus | 12.0 | Configured path rules |
| Shared infrastructure bonus | 7.0 | Shared path markers |
| Generated artefact penalty | -14.0 | Generated file detection |
| Test file penalty | -8.0 | Test file detection |

## Scoring Formula

For each file:

1. **Lexical base**: filename + symbol term frequency (IDF-weighted).
2. **Action/subject alignment**: +28 if subject terms match and action terms present.
3. **Module phrase match**: +min(12, alias_score/2).
4. **Agent 2 evidence layer**:
   - Reachability: +active_bonus or +0.5*active_bonus (dependency-only).
   - Semantic relations: +min(tier_sum, semantic_relation_weight) where tier_sum
     sums per-edge weights by confidence tier.
   - Module ownership: +module_ownership_bonus.
   - Generated artefact: -generated_artefact_penalty.
   - Test file: -test_file_penalty.
   - Shared infrastructure: +shared_infrastructure_bonus.
5. **Cross-module gate relaxation (FLOW-02)**: compound tasks widen eligible
   modules instead of discarding foreign-module files.

## Configuration

All weights are configurable in `upi_config.json` under the `ranking` section.
Defaults are provided; projects may override via `tools/upi/upi_config.json`.

## Determinism

Ranking is deterministic given the same inputs: tie-breaking by path string,
sorted module lists, and stable sort keys. No randomness or time-dependent
values affect ordering.