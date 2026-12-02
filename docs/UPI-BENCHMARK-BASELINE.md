# UPI benchmark baseline and historical evidence

This document records why the historical routing scores cannot be used as
acceptance evidence, what the independent Phase 2 and Phase 3 measurements
actually found, and the reproducible neutral baseline shipped in this
repository. It is evidence documentation, not an acceptance decision.

Engine under test: canonical UPI **1.2.0** (`upi.py`), manifest schema 2, graph
version 4, neutral default config with `critical_flows: {}`.

## (a) Why the historical 98.1% / 100% claim is invalid

The reference application repository (`pmo`) shipped **eleven critical-flow
templates inside `tools/upi/upi_config.json`** whose ids, task phrases
(`match_any` / `action_any`) and ordered `steps[].paths` matched the eleven
benchmark cases — including held-out cases. A second file,
`tools/upi/benchmark_flows.json`, archived the same templates. When a task
phrase matched a flow, `route` classified the task to that flow and selected the
**configured file paths** as the critical path, before ordinary lexical
retrieval mattered.

Consequently the reported **98.1% critical-file recall and 100% precision** on
those cases measured the committed answer key, not retrieval quality. It is
benchmark-derived configuration contamination: the router could not fail the
cases it had been configured to answer. Phase 2 confirmed this statically and by
scoring, and the canonical consolidation removed every such flow and the
archived overlay. This repository's default config keeps `critical_flows: {}`;
the only flows in the tree are the two neutral, fixture-scoped test flows in
`tests/fixtures/upi_config.test.json`, which are never installed into a project.
The contamination class is now guarded by
`tests/test_regression.py::test_runtime_sources_contain_no_benchmark_contamination`
and `::test_packaged_default_config_is_neutral_and_empty_flow`.

## (b) Independent blinded results

### Phase 2 — independent blinded benchmark (2026-11-30)

Twenty-one scenarios, references source-verified and hash-locked outside both
tool roots before routing; identical source trees; both tools budget-bounded.
Headline:

| Scope | UPI recall | UPI precision | Graphify-broad recall | Graphify-broad precision |
|---|---:|---:|---:|---:|
| All 21 scenarios | **75.5%** | **48.8%** | — | — |
| 10 unseen tasks | **53.4%** | **30.1%** | **63.8%** | **5.5%** |

The original eleven tasks scored 100% / 100% only because of the committed
critical flows described above. Graphify-broad reached 67.2% recall at roughly
2% precision when untruncated. The Phase 2 recommendation was a hybrid router,
not a claim that UPI met acceptance targets.

### Phase 3 — sealed 34-scenario acceptance (v4, semantic engine)

Thirty-four sealed prompts (`tools/upi/acceptance_phase3/`, reference hash lock
`5bc11e03…`), every critical file/symbol/path source-verified, budget 16000.
Same dataset, same sealed references:

| Metric | Baseline `daa64959` | Phase 3 v1.2 (v4 run) | Target | Met? |
|---|---:|---:|---:|---|
| Critical-file recall (mean) | 54.1% | **61.7%** | ≥ 75% | No |
| Critical-symbol recall (mean) | 43.0% | **49.3%** | ≥ 60% | No |
| Labeled precision (mean) | 35.2% | **33.3%** | ≥ 60% | No |
| Execution-path hop completeness | 49.9% | **59.4%** | — | improved |
| Zero-recall routes | 0 | **0** | 0 | Yes |
| Budget violations | 0 | **0** | 0 | Yes |
| False-confidence (`focused` & recall < 50%) | 10 | **4** | — | improved |

The three aggressive semantic targets (75% file / 60% symbol / 60% precision)
are **not met**. The residual gap is dominated by seed-stage lexical ranking and
the hard context budget, not by missing graph edges. Internal scores are
regression signals, **not release or acceptance evidence**.

## (c) Phase 3 latency caveat

The v3 warm median route latency was **3.09 s** across the 34 sealed scenarios
(baseline 2.17 s; the semantic loading cost is roughly +0.9 s for parsing and
merging a ~25 MB semantic graph). The v4 benchmark run reported a **14.5 s**
median, but an isolated four-scenario re-check showed a **uniform ~3× slowdown
across every route**, including trivial ones — a machine-level environmental
anomaly, not an engine regression. The 3.09 s v3 figure is the engine latency
figure; the v4 14.5 s value must not be compared to the 7 s target without that
caveat. No latency claim is made here for the neutral fixture below, whose
routes are sub-second because the fixture is tiny.

## (d) New neutral-fixture regression baseline

Reproducible fixture: `benchmarks/fixtures/orders-demo/` (27 indexed files:
C# controllers/services/repositories/domain + TypeScript components/API client).
It is copied to a temporary directory for every run; `init` then
`route --budget 16000 --no-write` run as subprocesses. The fixture config is
heuristic-only (`semantic.enabled: false`), has `critical_flows: {}`, and no
scenario expectation is configured into the router.

Engine `upi.py` SHA-256: `ad7216e30f887d8e6b49e426b0f08fda5fbfd6bdac26742c7982d3c03149182a`
Fixture tree SHA-256: `e252444f59bb2822024245231c174bbb916dd15382e00e53b22197e8eb0e2d14`
Budget: 16000 (hard source cap 9600).

| Scenario | Primary module | Planning state | Selected | Expected | Found | Recall | Precision | Source tokens |
|---|---|---|---:|---:|---:|---:|---:|---:|
| order-placement | orders | needs-targeted-discovery | 13 | 7 | 7 | 100% | 53.9% | 682 |
| order-status | orders | needs-targeted-discovery | 14 | 5 | 5 | 100% | 35.7% | 869 |
| order-report | orders | needs-targeted-discovery | 13 | 6 | 6 | 100% | 46.2% | 791 |
| invoice-issue | billing | focused | 3 | 3 | 3 | 100% | 100% | 81 |
| product-pricing | catalog | focused | 5 | 5 | 5 | 100% | 100% | 186 |

Aggregate: **weighted recall 100.0% (26/26), weighted precision 54.2%
(26/48), macro precision 67.1%, primary-module accuracy 5/5, 0 budget
violations, 0 zero-recall routes, 2609 selected source-reading tokens**.
Per-route wall time was 0.18–0.28 s. The same per-scenario numbers were obtained
on two consecutive runs; the deterministic `retrieval` payload was
**byte-identical (SHA-256 `fc431d2df91065d383a761e53fceabef67efe49670078eadb7039c6ec685126f`)**
and only the separate `runtime` block (timestamps, interpreter path, route
seconds) differed.

Interpretation limits, stated deliberately:

- The fixture and its expected file sets are **exposed**, so this is a
  regression/stability baseline, not a blinded generalization result. High recall
  is expected on a 27-file synthetic repo with strong lexical naming and one
  owning module per task; it does not contradict the Phase 2/3 numbers.
- Precision is the useful signal here: the orders tasks select the whole owning
  module via dependency expansion, which is why order-status precision is 35.7%.
- Expectations are visible on purpose and must never be copied into
  `upi_config.json`; doing so would recreate the contamination described in (a).

## (e) Reproduction and clean-checkout note

```bash
# Unit + regression suite (offline, 27 tests, typically 6-21 s)
<path-to-python-3.10+> -m unittest discover -s tests -p "test_*.py" -v

# Neutral benchmark (subprocess route, heuristic-only fixture)
<path-to-python-3.10+> benchmarks/run_benchmark.py --python <path-to-python-3.10+>
# Windows launcher alternative:
<path-to-python-3.10+> benchmarks/run_benchmark.py --use-ps1
```

`retrieval` in `benchmarks/results/upi-benchmark-orders-demo.json` excludes all
timing and absolute paths; engine/fixture hashes are computed over LF-normalised
bytes, so rerunning the harness reproduces the same `retrieval_sha256` regardless
of checkout line endings (`.gitattributes` pins `eol=lf`).

Clean-checkout requirements:

- Runtime files: `upi.py`, `execution_flow.py`, `execution_graph.py`,
  `semantic_cs.py`, `semantic_ts.py`, `upi.ps1`, `upi_config.json`,
  `semantic/csharp/**`, `semantic/typescript/analyze.mjs`.
- Verification/config/docs: `config/upi_config.schema.json`, `SKILL.md`,
  `AGENTS.md`, `adapters/**`, `tests/**`, `benchmarks/**`,
  `docs/UPI-BENCHMARK-BASELINE.md`.
- None of these sources is ignored: `.gitignore` covers only generated state
  (`__pycache__/`, `*.py[cod]`, `.tmp/`, `bin/`, `obj/`, `node_modules/`,
  `docs/architecture/snapshots/`, `docs/architecture/semantic-cache/`,
  `.upi-venv/`). `git check-ignore -v` reports no match for engine, analyzer,
  config, test or benchmark sources; only build/output paths
  (`bin/`, `obj/`, `node_modules/`, snapshots, semantic caches) are ignored.
- The fixture is indexed only in a temp copy. `docs/architecture/` is never
  generated inside this repository by the suite or the harness, so a clean
  checkout needs no pre-built index: `init` creates it in the consuming project.
