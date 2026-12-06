---
name: universal-project-intelligence
description: Use FIRST for any repository coding, architecture, bug-fix, migration, report or refactor task. Run the mandatory knowledge-first workflow: validate freshness, search engineering memory and dictionary records, follow typed relationships, read only justified source ranges, implement, verify, update canonical knowledge and close through an enforced lifecycle. The adaptive router remains a justified fallback for structural discovery only, with a hard source-reading budget, planning-state handoff and Product-Owner-governed critical flows.
---

# Universal Project Intelligence (UPI)

UPI keeps a persistent knowledge dictionary and a snapshot-backed module/file/symbol/dependency index.
Agents work through a mandatory knowledge-first lifecycle: find relevant engineering memory and records
before source, read only justified ranges, then close through enforced maintenance. The engine is read-only
with respect to application source and never contacts a network service or a database.

## When to use

Use this skill for implementation, repair, refactor, migration, report and architecture tasks in any
repository that carries the UPI engine (`upi.py`, plus `upi.ps1` on Windows). Register the task with
`workflow --action begin` before any source discovery.

Generic examples:

- "add pagination to an orders endpoint" — search memory and records, follow relationships to the endpoint, service and persistence records, then read the justified ranges; fall back to routing only if the dictionary has no anchor.
- "fix the theme toggle in the settings page" — same lifecycle, with the settings view, preference store and theme hook discovered through records and typed relationships.

Do not use UPI when the work is entirely outside repository source (for example, editing this skill text)
or when the engine is genuinely unavailable; in that case follow the fallback in `AGENTS.md` and report it.

## Preconditions

- Python 3.10+ is available, or invoke the Windows launcher `.\upi.ps1`, which probes interpreters and skips broken Microsoft Store aliases.
- Engine files sit at the repository root in the canonical layout; the commands below assume it. If a consuming repository vendors the engine in another documented location, adjust the paths rather than copying files. Required: `upi.py`, `upi.ps1` (Windows), `execution_flow.py`, `execution_graph.py`; optional: `knowledge.py` (K1 knowledge dictionary), `workflow.py` (K5 lifecycle), `semantic_cs.py`, `semantic_ts.py`.
- Project configuration lives at `upi_config.json` (packaged default next to the engine; a project overrides at `tools/upi/upi_config.json`) with schema `config/upi_config.schema.json`. With no config the engine runs on neutral defaults and module routing is poor; add module aliases and path rules before trusting a route.
- Optional capabilities: `tiktoken` (exact token counts), Node with the analysed app's local `typescript` (TypeScript semantics), .NET SDK with NuGet restore (C# semantics). Any of them may be missing; routing then degrades, it does not fail.
- Indexing reads source only and writes only under `docs/architecture/`. No application data, database, or repository content leaves the machine.

## First run

```powershell
.\upi.ps1 init --root .        # Windows launcher
python upi.py init --root .    # portable equivalent on other hosts
.\upi.ps1 validate --root .
.\upi.ps1 workflow --root . --action begin --task "<actual task>" --agent <id>
```

`init` performs the full source scan and publishes the snapshot, per-module JSON, Mermaid diagrams,
`docs/architecture/CURRENT.json` and `docs/architecture/INDEX.md`. Until an index exists, `validate`
exits 2 with `No index found; run init` and `status` prints the same finding; `route` will auto-build an
index, but run `init` explicitly on a fresh clone so the scan result is reviewed. Use the real model
context size for `--budget`; 16000 is a starting point, not a target.

## Mandatory knowledge-first workflow (K5)

Every task runs this order. `begin` refreshes the index and dictionary once when stale and records the
dictionary revision baseline; `close` performs the single consolidated finalize and refuses success when
a checkable requirement is missing.

1. Validate freshness — `workflow --action begin --task "<task>" --agent <id> [--mode implementation|report-only|no-change] [--owns <glob> ...]`.
2. Search engineering memory and approved decisions — `knowledge --action search`/`docs`; record `--action step --step memory --query "..."`.
3. Search dictionary records — `--action step --step dictionary --query "..."`.
4. Follow typed relationships — `knowledge --action relationships|traverse|impact`; record `--action step --step relationships --id <record>`.
5. Retrieve only required source ranges — `--action step --step source --file <path[:ranges]> --justification "<why>"`.
6. Implement the authorized task — out-of-scope files need `--action expand --reason "<why>" --file <path>` first; record `--action step --step implement --changed-file <path>`.
7. Verify implementation — record `--action step --step verify --command "<cmd>" --exit-code <n>`.
8. Update canonical engineering knowledge — SEARCH, then exactly one of UPDATE/REPLACE/MERGE/SUPERSEDE/CREATE; record `--action step --step knowledge_update --knowledge-op <op> --id <record>`.
9. Refresh affected records and relationships — performed by `close` through `knowledge finalize`.
10. Validate and finalize — `workflow --action close --task-id <id> [--topic <slug> --summary "<outcome>"]`.

Closure exits 0 closed, 2 invalid request, 4 missing mandatory steps, 5 incomplete knowledge maintenance.
Mechanical controls cover freshness, step presence, path safety, scope, record existence/advancement,
duplicate-create refusal, finalize and validation. Relevance, minimality, verification honesty and
genuine reuse across agents cannot be proven and must be reported as unverified.

Use `--mode no-change` for questions answered without edits (justify each skipped step) and
`--mode report-only` when the deliverable is a document. Parallel agents use `--action join --task-id <id>
--agent <id> --owns <glob>`; overlapping exclusive claims are refused, and `status` exposes the shared
knowledge evidence for reuse.

The machine-readable contract is `integrations/workflow-contract.json` (identical to
`workflow --action contract`). The integration guide is `integrations/AGENT-WORKFLOW.md`.

## Refresh rules

- After any application-source edit, run `refresh` then `validate`. Refresh is stat-based and detects new, modified, renamed and deleted files; it also rebuilds the dependency graph from saved metadata.
- A configuration change that affects parsing (source extensions, excluded directories, module aliases/path rules, shared markers, TypeScript aliases, tokenizer, max file size) changes `config_sha256`, forces a full reparse, and must be followed by `validate`.
- Routing-only configuration (`critical_flows`, semantic provider settings) does not change `config_sha256` and does not reparse; refresh anyway so manifests and the published snapshot reflect the new policy.
- A graph-version mismatch with no source changes triggers a `graph-refresh` mode that rebuilds edges from stored metadata without reparsing files.
- An engine or schema version change invalidates the snapshot and republishes it; never hand-edit generated files under `docs/architecture/` because the next publish overwrites them.
- `watch --once` (or `watch --interval N`) is a convenience while it runs; it cannot guarantee instant sync when stopped. Pre-task refresh remains the safety net.
- `docs/architecture/CURRENT.json` selects the active snapshot. Never mix files from different snapshots.
- Do not refresh redundantly inside one task: `workflow begin` refreshes once when stale, the index is
  reused for the task, and `workflow close` runs the single consolidated knowledge finalize.

## Fallback structural routing (compatibility)

Use this only when dictionary search yields no usable structural anchor (for example new files or a
repository without knowledge). It is not the primary discovery mechanism. Pass the manifest to the task
with `--manifest <path> --fallback-reason "<why>"`; a manifest without a reason is refused. The ranking
algorithms are frozen; do not tune them to reproduce an expected answer.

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

- Register one workflow task with `begin`, then have each participant `join` with an exclusive `--owns`
  scope. Overlapping exclusive claims are refused; record an ownership change rather than editing
  another agent's files.
- Reuse the task's shared knowledge evidence: `status` returns the record IDs already discovered, so a
  joined agent searches the gap rather than repeating work. Genuine reuse is reported, not proven.
- When the structural fallback is unavoidable, route once and share the same manifest and
  `fallback_reason`; do not let each agent produce a private, differently scoped route.
- Use `handoff.assignments` for exclusive `owned_files` versus read-only dependencies, and
  `handoff.verification` for acceptance criteria.
- Agree on shared contracts (types, API shapes, function signatures) before dependent edits begin.
- Keep integration order from `handoff.execution_order`; report `integration_dependencies` that cross
  ownership boundaries.
- If parallel agents discover new scope, record `workflow expand` with a reason before editing.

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
`knowledge.documentation_limits` in `upi_config.json`. `workflow close` runs the task's single finalize and
records the outcome; outside the lifecycle run `upi.py knowledge --root . --action finalize` before
reporting completion. No external agent runs it automatically. Commands: `search`,
`get`, `children`, `parents`, `relationships`, `docs`, `location`, `diagram`, `record-report`,
`record-decision`, `record`, `create`, `update`, `replace`, `merge`, `supersede`, `quality`, `refresh`,
`finalize`, `validate`; options `--query`, `--id`, `--type`, `--topic`, `--path`, `--title`, `--summary`,
`--link`, `--status`, `--reason`, `--root-cause`, `--verification`, `--supersedes`, `--all`.

## Anti-patterns

- Searching the tree before registering the task and searching knowledge, then back-filling evidence.
- Skipping lifecycle steps, closing with `--mode no-change` to avoid real work, or treating exit code 4/5
  as a warning instead of a blocked closure.
- Reading source files without a recorded range and justification, or editing outside the authorized scope.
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
| `workflow --action begin/join/step/expand/status/close/recover/abandon/contract` | Mandatory K5 lifecycle: freshness, evidence, closure gating and recovery. |
| `init` | Full source scan, then snapshot-backed architecture index. |
| `refresh` | Incremental stat-based refresh; graph rebuild from saved metadata. |
| `route --task --budget` | Fallback structural routing: ranked files/symbol ranges, token plan, task manifest. |
| `validate` | Integrity and stale-source checks; nonzero exit on stale or broken. |
| `status` | Validation snapshot without failing the shell. |
| `watch --once` / `watch --interval N` | Optional polling while running only. |
| `explain --module <name>` | Module overview and diagram location. |
