# UPI Confidence Calibration Report — Phase 3

## Four Readiness Dimensions

| Dimension | What it measures | Score range |
|---|---|---|
| Retrieval confidence | How confident we are that the right files were found | 0-1 |
| Execution-path completeness | How complete the execution path is | 0-1 |
| Implementation readiness | Whether the route has enough evidence to implement | 0-1 |
| Verification readiness | Whether the route has enough evidence to verify | 0-1 |

## Scoring Details

### Retrieval Confidence
- Operational semantic providers: +0.35
- Configured (not operational): +0.10
- Semantic edges used: +0.05 each (cap 0.25)
- High coverage (≥80%): +0.15
- Partial coverage: +0.05
- No unresolved dependencies: +0.10
- Exact symbol anchors: +0.10 each

### Execution-Path Completeness
- Verified-static-flow status: +0.35
- Provisional status: +0.15
- Layer coverage: +0.25 × (observed/required)
- Confirmed dependency hops: +0.15 (≥3) or +0.08 (>0)
- Active reachability components: +0.10
- Deferred critical files: -0.15 × min(1, count/3)
- Deferred symbols: -0.05 × min(1, count/10)

### Implementation Readiness
- Zero if critical-path gate failed OR execution path incomplete.
- Otherwise: retrieval × execution_path (product).

### Verification Readiness
- Verification/test files selected: +0.40
- Verified-static-flow status: +0.30
- Medium/high route confidence: +0.20
- Substantial execution path (≥0.6): +0.10

## False-Confidence Detection

- **False positive**: implementation-ready ≥0.75 but retrieval <0.5 or execution <0.5.
- **False negative**: implementation-ready <0.75 but retrieval ≥0.8 and execution ≥0.8
  with no gate failure or incompleteness.

## Measured Results (40 orders-demo scenarios)

- False implementation-ready classifications: 0
- False-confidence cases: 0
- Readiness coverage: 1.0 (all four dimensions assessable)

## Explainability

Each readiness dimension exposes:
- `score`: 0-1 numeric.
- `reasons`: list of contributing factors.
- `missing`: list of missing evidence items.

This ensures every readiness decision is auditable and actionable.