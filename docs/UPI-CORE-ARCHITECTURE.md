# UPI Core Architecture

**Engine:** UPI 1.2.0 · manifest `SCHEMA 2` · `GRAPH_VERSION 4` · semantic record `upi-semantic/1`
**Canonical layout:** flat repository root (the launcher and engine sit at the repository root so `load_config`, relative semantic paths and `upi.ps1` resolve without installation).

---

## 1. Repository layout

```
upi/
├── upi.py                     # engine: scan, parse, graph, publish, route, validate, CLI
├── execution_flow.py          # bounded execution-flow discovery over the route graph
├── execution_graph.py         # semantic record loading, merging, cross-layer synthesis
├── semantic_cs.py             # C# (Roslyn) provider driver + cache
├── semantic_ts.py             # TypeScript (compiler API) provider driver + cache
├── upi.ps1                    # Windows launcher with interpreter discovery
├── upi_config.json            # neutral default configuration (packaged fallback)
├── semantic/
│   ├── csharp/                # .NET 10 analyser (Analyzer.cs, Program.cs, SemanticAnalyzer.cs, .csproj)
│   └── typescript/analyze.mjs # whole-program TypeScript analyser
├── config/
│   └── upi_config.schema.json # JSON Schema for the configuration
├── adapters/                  # thin runtime adapters (generic, cursor, kilocode, opencode, agents)
├── tests/                     # unit/regression tests + neutral fixtures + test-local config
├── benchmarks/                # neutral, reproducible benchmark baseline (no shipped answers)
├── docs/                      # architecture, reports, issue register
├── SKILL.md                   # canonical skill definition
├── AGENTS.md                  # canonical operating rules
└── README.md
```

No Graphify provider, benchmark harness or benchmark-derived flow file exists in the canonical tree.

## 2. Components

### 2.1 `upi.py` — engine

- **Discovery:** walks the project root using `source_extensions`, `excluded_directories`, `max_file_bytes`; skips secrets, lock files, generated suffixes, symlinks/reparse points. The engine's own configuration file is the only self-exclusion.
- **Parsing:** per file extracts namespace/module, imports/usings, symbols, routes, API calls/requests, endpoints, DbSets, permission policies, call sites, typed members and implemented interfaces.
- **Graph:** derives heuristic edges — `IMPORTS`, `USES_NAMESPACE`, `CALLS_API_ROUTE`, `CALLS_API_ENDPOINT` (method+normalised path), `CALLS_IMPORTED_SYMBOL`, `CALLS_TYPED_METHOD`, `PERSISTS_CHANGES`, `IMPLEMENTS_INTERFACE`, `PERSISTS_ENTITY`, `REFERENCES_TYPE` — each with an evidence kind.
- **Publish:** writes a snapshot under `<project>/docs/architecture/snapshots/<utc-ts>/` with manifest, indexes (`files/symbols/edges/tokens/...`), modules, diagrams and `task-scopes/`; switches `CURRENT.json`/`INDEX.md` only after validation.
- **Route:** selects a primary module by configured alias/path rules, scores and ranks files (exact symbol mentions, IDF-weighted tokens, path/module evidence), expands execution-flow context, merges semantic edges, applies the hard source budget, and writes a task-scope manifest.
- **Validate:** checks manifest/config-hash consistency, file existence, index references and module validity.
- **CLI:** `init`, `refresh`, `route --task --budget`, `validate`, `status`, `watch --once`, `explain --module`.

### 2.2 `execution_flow.py`

Generic relation-weight table and a bounded BFS from selected files across the graph, excluding tests, producing an ordered frontier with `planning_state` and completeness accounting. Layer names are path heuristics; no product paths.

### 2.3 `execution_graph.py`

Loads provider records (sha-verified against cached file content), converts them to semantic edges, merges with heuristic edges, applies confidence tiers (`compiler-confirmed` > `statically-extracted` > `inferred`), synthesises cross-layer relations (`COMPONENT_TO_HOOK`, `HOOK_TO_API_CLIENT`, `API_CLIENT_TO_ENDPOINT`, `ENDPOINT_TO_ACTION`, `ACTION_TO_SERVICE`, `SERVICE_TO_REPOSITORY`, `REPOSITORY_TO_DBSET`, `WORKER_TO_PROCESSOR`, `AUTH_TO_CLAIMS`, `CLAIMS_TO_AUTHORIZATION`, `ENTITY_TO_CONFIG`, `CONFIG_TO_MIGRATION`, `CONFIG_TO_SNAPSHOT`), and writes `semantic_graph.jsonl`, `semantic_symbols.jsonl`, `semantic_unresolved.jsonl`. Layer classification uses generic path heuristics, overridable by `execution_graph.layer_rules`.

### 2.4 Semantic providers

| Provider | Driver | Requirement | Output |
|---|---|---|---|
| C# | `semantic_cs.py` → `semantic/csharp` | .NET SDK 10, `Microsoft.CodeAnalysis.CSharp` 4.14.0 (restored once) | fq-name symbols, compiler-resolved calls/implementations/inheritance/injection/DI/endpoints/authorization/entity reads-writes/configures/handler invocation |
| TypeScript | `semantic_ts.py` → `semantic/typescript/analyze.mjs` | Node 24 + target app's `typescript` package | resolved imports/re-exports, components/hooks, hook calls/render edges/event handlers, fetch/endpoint calls with method+path, query invalidation, navigation, permission guards, state usage |

Both are optional. If unavailable or `semantic.enabled=false`, routing runs on heuristic edges only; unresolved facts are recorded, never guessed. Project-specific behaviour (app directory, namespace prefixes, layer rules) is configured, not hardcoded.

## 3. Configuration resolution

1. `<project>/tools/upi/upi_config.json` (project override, highest precedence)
2. packaged default next to `upi.py` (this repository's `upi_config.json`)

`config_sha256` covers only index-affecting keys. Routing-only keys (e.g. alias additions) do not force a reparse; `GRAPH_VERSION` or graph-affecting config changes trigger a graph rebuild without reparse. Full key reference: `UPI-CONFIGURATION-REFERENCE.md`; machine schema: `config/upi_config.schema.json`.

## 4. Routing contract

- **Budget:** `--budget` is total reading tokens; the hard source cap is 60% of it. `fit_ranges_to_budget` trims excerpts; `deferred_critical_files` and `deferred_symbols` report what did not fit. Silent truncation is not allowed.
- **Planning states:** `focused`, `focused-with-uncertainty`, `critical-path-incomplete`, `critical-path-budget-limited`, `needs-targeted-discovery`, `budget-overflow`.
- **Critical flows:** `critical_flows` is empty in the shipped default. Coverage/gate fields are `null` / `UNVERIFIED` until a Product-Owner-approved flow exists; the gate never invents steps.
- **Confidence:** semantic edges carry their tier; heuristic edges carry `inferred-*`/`verified-static-import` evidence. Runtime DI resolution is not proven.
- **Outputs:** JSON and Markdown task-scope manifests under `<project>/docs/architecture/task-scopes/` (unless `--no-write`).

## 5. Versioning and snapshots

Manifest fields `engine_version`, `schema_version`, `graph_version`, `config_sha256`, `git_head`, `analyzer`, `semantic_intelligence`. A mismatch triggers republish; `CURRENT.json` is switched atomically. Snapshot names use UTC. Generated `INDEX.md` content is engine-owned and overwritten on refresh.

## 6. Platform notes

- Windows: use `.\upi.ps1 <command>`; it probes `UPI_PYTHON`, `python.exe`, `python3.exe`, `py -3` (skipping `WindowsApps` stubs) and falls back to a local runtime, requiring Python ≥ 3.10.
- POSIX: `python3 upi.py <command>`.
- No network access beyond optional provider tooling (NuGet/Node local resolution); no database access; no telemetry.

## 7. Extension points (configuration only)

Module aliases/path rules, shared markers, TypeScript aliases, critical flows (approval-gated), semantic provider enablement/paths/batches, per-route semantic edge cap, layer rules. There are no ranking-weight or budget-admission knobs — those are engine constants (issue RANK-03).
