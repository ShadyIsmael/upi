---
name: universal-project-intelligence
description: Use FIRST for any repository coding, architecture, bug-fix, migration, or refactor task to consult the persistent module/file/symbol/dependency index, select a minimal justified source-reading scope, and estimate reading cost before opening application source. Provides a stack-neutral task router with a hard source-reading budget, planning-state handoff, Product-Owner-governed critical flows, and optional semantic providers that degrade gracefully to heuristics.
---

# Universal Project Intelligence (UPI)

UPI indexes a repository into snapshot-backed modules, files, symbols and dependency edges, then routes a
natural-language task to a minimal, budgeted reading scope. It is read-only with respect to application
source and never contacts a network service or a database.

## When to use

Use this skill for implementation, repair, refactor, migration and architecture tasks in any repository
that carries the UPI engine (`upi.py`, plus `upi.ps1` on Windows). Route before any broad file search.

Generic examples of routed tasks:

- "add pagination to an orders endpoint" — expect the endpoint/controller, request handler, service/use-case, persistence query and focused tests to be ranked together.
- "fix the theme toggle in the settings page" — expect the settings view, preference store, theme hook and its tests.

Do not use UPI when the work is entirely outside repository source (for example, editing this skill text)
or when the engine is genuinely unavailable; in that case follow the fallback in `AGENTS.md` and report it.

## Preconditions

- Python 3.10+ is available, or invoke the Windows launcher `.\upi.ps1`, which probes interpreters and skips broken Microsoft Store aliases.
- Engine files sit at the repository root in the canonical layout; the commands below assume it. If a consuming repository vendors the engine in another documented location, adjust the paths rather than copying files. Required: `upi.py`, `upi.ps1` (Windows), `execution_flow.py`, `execution_graph.py`; optional: `knowledge.py` (K1 knowledge dictionary), `semantic_cs.py`, `semantic_ts.py`.
- Project configuration lives at `upi_config.json` (packaged default next to the engine; a project overrides at `tools/upi/upi_config.json`) with schema `config/upi_config.schema.json`. With no config the engine runs on neutral defaults and module routing is poor; add module aliases and path rules before trusting a route.
- Optional capabilities: `tiktoken` (exact token counts), Node with the analysed app's local `typescript` (TypeScript semantics), .NET SDK with NuGet restore (C# semantics). Any of them may be missing; routing then degrades, it does not fail.
- Indexing reads source only and writes only under `docs/architecture/`. No application data, database, or repository content leaves the machine.

## First run

```powershell
.\upi.ps1 init --root .        # Windows launcher
python upi.py init --root .    # portable equivalent on other hosts
.\upi.ps1 validate --root .
.\upi.ps1 route --root . --task "<actual task>" --budget 16000
```

`init` performs the full source scan and publishes the snapshot, per-module JSON, Mermaid diagrams,
`docs/architecture/CURRENT.json` and `docs/architecture/INDEX.md`. Until an index exists, `validate`
exits 2 with `No index found; run init` and `status` prints the same finding; `route` will auto-build an
index, but run `init` explicitly on a fresh clone so the scan result is reviewed. Use the real model
context size for `--budget`; 16000 is a starting point, not a target.

## Refresh rules

- After any application-source edit, run `refresh` then `validate`. Refresh is stat-based and detects new, modified, renamed and deleted files; it also rebuilds the dependency graph from saved metadata.
- A configuration change that affects parsing (source extensions, excluded directories, module aliases/path rules, shared markers, TypeScript aliases, tokenizer, max file size) changes `config_sha256`, forces a full reparse, and must be followed by `validate`.
- Routing-only configuration (`critical_flows`, semantic provider settings) does not change `config_sha256` and does not reparse; refresh anyway so manifests and the published snapshot reflect the new policy.
- A graph-version mismatch with no source changes triggers a `graph-refresh` mode that rebuilds edges from stored metadata without reparsing files.
- An engine or schema version change invalidates the snapshot and republishes it; never hand-edit generated files under `docs/architecture/` because the next publish overwrites them.
- `watch --once` (or `watch --interval N`) is a convenience while it runs; it cannot guarantee instant sync when stopped. Pre-task refresh remains the safety net.
- `docs/architecture/CURRENT.json` selects the active snapshot. Never mix files from different snapshots.

## Routing protocol

1. Read `docs/architecture/INDEX.md` (or rely on the router's freshness check) and confirm the active snapshot through `CURRENT.json`.
2. Route before reading source, with the actual task text, not a keyword guess:
   `.\upi.ps1 route --root . --task "<actual task>" --budget <N>`
   For a request written in another language, route a concise English equivalent that keeps its feature and action terms so English paths and symbols rank.
3. Open the emitted task manifest under `docs/architecture/task-scopes/`. Read only the selected files and the listed line ranges first.
4. Give the highest attention to `read_mode` and `line_ranges`: symbol-level selections, task-focused excerpts (`semantic-symbol-task-excerpts`, produced by the engine's `task_focused_ranges`) and critical-path ranges exist so you do not read whole files by default.
5. Treat `dependency_awareness_only` and `nonprimary_modules_not_read_by_router` as awareness, not permission. Open a listed file only for a named symbol, a specific relationship, or an explicit task requirement, and record why.
6. Check `planning_state` before planning the work:
   - `focused` — evidence is sufficient to start.
   - `focused-with-uncertainty` — path is usable but `unconfirmed_relationships` remain; verify each one in source before relying on it.
   - `needs-targeted-discovery` — the route is provisional; find one exact entry-point symbol, endpoint or path and re-route with that anchor.
   - `critical-path-incomplete` — an approved critical flow is missing required steps or relationships; completion claims are blocked until the evidence exists.
   - `critical-path-budget-limited` — required critical files or symbols did not fit; raise `--budget` or narrow the task, never silently ignore the gap. (`budget-overflow` was a 1.1 value and is no longer emitted; if an older report shows it, treat it as the same hard-cap signal.)
7. Respect the hard source-reading cap of 60% of `--budget`: the engine range-truncates or defers selected files to stay within it. If a manifest still reports selected reading above `available_source_budget` (engine issue RANK-02), treat it as a hard-cap violation and re-route with a larger budget or a narrower task instead of accepting the scope.
8. `deferred_critical_files`, `deferred_symbols` and `semantic_intelligence.unresolved_dependencies` are missing evidence, not optional context. Resolve them by a larger budget, a narrower task, or a verified source read that is reported.
9. Source code is authoritative. If the index is wrong, stale or ambiguous, inspect the targeted source, then fix the project `upi_config.json` module rules and refresh.

## Critical-flow policy

- `critical_flows` is empty by default. Only Product-Owner-approved flows may be configured; an agent must never invent, template, or infer a flow to make a route look complete.
- An approved flow declares required steps, ordered relationships, required calls, endpoints, interfaces or persistence evidence. When `critical_path_coverage.active` is true, a failed gate or missing required step/relationship blocks any completion claim; report the missing evidence explicitly.
- Required critical-path files take precedence in selection and may consume the source cap; they are truncated or deferred before any optional file is admitted. Never drop a required step to make an estimate fit.
- `unconfirmed_relationships` are stated limits. Static imports, route matches and interface implementations do not prove runtime dispatch or dependency-injection resolution. Report them as unconfirmed rather than resolved.
- When the gate is incomplete, start with the missing implementation or focused test evidence and expand to another module only for a concrete missing relationship.
- Changing `critical_flows` is a governance change, not a tuning action: record the approval that authorised it.

## Semantic layer

- Providers are optional and configured under `semantic` in `upi_config.json`. The C# provider needs .NET SDK 10 plus a one-time package restore; the TypeScript provider needs Node and the analysed app's installed `typescript`. Disabled or unavailable providers degrade the route to heuristic-only evidence and are reported as such.
- Edge confidence is exactly one of `compiler-confirmed`, `statically-extracted`, or `inferred`. Treat lower tiers as weaker evidence when deciding what to open.
- Unresolved edges and dynamic dispatch (reflection, templates, cross-assembly calls without source) are recorded as unresolved, never guessed. They appear in `semantic_unresolved.jsonl` and in the manifest's `unresolved_dependencies`.
- Per-file semantic results are cached by content hash under `docs/architecture/semantic-cache/<provider>/<sha256>.json` and reused; dependency changes in an unchanged file can lag until that file is re-analysed, so refresh after related edits.
- Per-route semantic edges are relevance-ranked and capped (`semantic.max_semantic_edges_per_route`). Absence of an edge is not proof of absence of a relationship.
- Never present semantic evidence as runtime proof, and never present heuristic evidence as compiler proof.

## Multi-agent coordination

- Route once at the start of a coordinated task and share the same manifest with every subagent. Do not let each agent produce a private, differently scoped route.
- Use `handoff.assignments` for exclusive `owned_files` versus read-only dependencies, and `handoff.verification` for acceptance criteria. No agent edits a file owned by another without an explicit ownership change recorded first.
- Agree on shared contracts (types, API shapes, function signatures) before dependent edits begin.
- Keep integration order from `handoff.execution_order`; report `integration_dependencies` that cross ownership boundaries.
- If parallel agents discover new scope, re-route for the new anchor and update the ownership map before editing.

## Scope expansion

Re-route whenever the task grows: a newly discovered symbol, endpoint, file, or failing test is an anchor.
`route --task "<original task> <new anchor>" --budget <N>` produces a defensible new manifest. Record the
reason for expansion, the previous and new planning state, and any new deferred evidence. Expanding scope
without a re-route turns the budget into a formality and hides unread dependencies.

## Verification

- Run `validate` after refresh and before reporting; exit 0 means consistent, exit 2 means errors or a broken index, exit 3 means stale or warning conditions that must be resolved or explained.
- Confirm every file you relied on exists in the reported snapshot; a generated `INDEX.md` may show a portable `python ...` command — use the launcher the host actually supports.
- Deterministic outputs: repeated routes on an unchanged tree should produce the same selection. An unexplained difference indicates an unrefreshed index, a changed config or a semantic cache change; investigate before trusting the route.
- No benchmark-derived shortcuts: never populate `critical_flows`, module aliases or thresholds to reproduce a known evaluation answer, and never cite an internal benchmark score as acceptance evidence. Use held-out tasks for real confidence.
- Report token estimates as estimates. Projected source-reading tokens exclude instructions, tool output, model reasoning and follow-up turns.
- A successful technical verification is not acceptance. Feature status is reported as `IMPLEMENTED — TECHNICALLY VERIFIED — PENDING PO UAT` until the Product Owner accepts it.

## Knowledge dictionary (K1–K3)

Documentation is governed by the knowledge dictionary, specified by the canonical architecture document
`docs/UPI-KNOWLEDGE-ARCHITECTURE.md`. The dictionary lives at
`docs/architecture/knowledge/DICTIONARY.json`; it is generated, never hand-edited.

Engineering memory covers task outcomes, decisions, business rules, issues and root causes, solutions,
workflows, verification results and blockers. Before creating any report, search the dictionary for an
existing canonical topic record and apply exactly one operation: **SEARCH**, then **UPDATE** existing
knowledge; **REPLACE** obsolete content inside the canonical record; **MERGE** overlapping records after
preserving useful information; **SUPERSEDE** to retain history without presenting it as current; **CREATE**
only when no suitable canonical record exists. Default rule: one topic, one active canonical record.
Quality detection reports confirmed conflicts separately from suspected semantic duplication, which needs
agent review; nothing is merged or deleted automatically.

- Never automatically delete historical audit evidence, sealed benchmark evidence, approved decision history
  or mandatory compliance records. For existing duplicates, identify consolidation candidates only.
- Use stable record IDs and explicit `supersedes` relationships instead of deleting or forking records.
- Current source remains authoritative for implementation and approved decisions for intended behaviour;
  reports guide discovery but never override verified source evidence.
- When linked source changes, affected knowledge is marked `needs-verification`; superseded or historical
  records are never ranked as current knowledge.

| Artifact | Max words |
|---|---|
| Progress update | 50 |
| Final task summary | 100 |
| Canonical topic report | 300 |
| File description | 30 |
| Class description | 25 |
| Method description | 20 |
| Relationship description | 15 |

Justified exceptions are allowed where technical or regulatory evidence requires more detail; never repeat
information already available through dictionary relationships. Limits are configurable under
`knowledge.documentation_limits` in `upi_config.json`. Run `upi.py knowledge --root . --action finalize`
before reporting completion; it records an outcome when `--topic`/`--summary` are supplied and lists
task-scope archives with no linked knowledge. No external agent runs it automatically. Commands: `search`,
`get`, `children`, `parents`, `relationships`, `docs`, `location`, `diagram`, `record-report`,
`record-decision`, `record`, `create`, `update`, `replace`, `merge`, `supersede`, `quality`, `refresh`,
`finalize`, `validate`; options `--query`, `--id`, `--type`, `--topic`, `--path`, `--title`, `--summary`,
`--link`, `--status`, `--reason`, `--root-cause`, `--verification`, `--supersedes`, `--all`.

## Anti-patterns

- Searching the tree before routing, then back-filling a route to justify files already read.
- Reading whole files when the manifest gave line ranges or symbol excerpts.
- Treating `dependency_awareness_only` or a module edge as permission to edit another module.
- Adding `critical_flows` entries to silence `critical-path-incomplete`.
- Ignoring `deferred_critical_files`, `deferred_symbols` or `unconfirmed_relationships` in the final report.
- Claiming completion while `planning_state` is `critical-path-incomplete` or `critical-path-budget-limited`.
- Editing files under `docs/architecture/` (generated) or hand-combining snapshots.
- Presenting inferred or statically extracted edges as runtime behaviour.
- Treating the router as a security boundary; it advises scope and does not enforce file access.

## Modes

| Command | Effect |
|---|---|
| `init` | Full source scan, then snapshot-backed architecture index. |
| `refresh` | Incremental stat-based refresh; graph rebuild from saved metadata. |
| `route --task --budget` | Freshness check, module selection, ranked files/symbol ranges, token plan, task manifest. |
| `validate` | Integrity and stale-source checks; nonzero exit on stale or broken. |
| `status` | Validation snapshot without failing the shell. |
| `watch --once` / `watch --interval N` | Optional polling while running only. |
| `explain --module <name>` | Module overview and diagram location. |
