# Repository agent instructions

These rules govern AI-assisted work in this repository and in any repository where this file and
`SKILL.md` are installed. Repository-specific instructions, approved specifications and Product Owner
decisions take precedence over this file; when they conflict, stop and report the conflict instead of
choosing silently.

## Rule A — UPI First

For every implementation, repair, refactor, migration or architecture task:

1. Read this `AGENTS.md`, then the applicable repository instructions for that project.
2. Load the `universal-project-intelligence` skill. Its canonical body is `<repo>/SKILL.md`; the runtime
   adapters under `<repo>/adapters/` only point at it.
3. Verify the active index at `docs/architecture/INDEX.md`. On a fresh clone run
   `.\upi.ps1 init --root .` (Windows) or `python upi.py init --root .`. Afterwards run
   `refresh` and `validate` after source or index-affecting configuration changes.
4. Route before general source search, with the real task text and a realistic budget:
   `.\upi.ps1 route --root . --task "<actual task>" --budget 16000`
   Read the emitted manifest under `docs/architecture/task-scopes/` first.
5. Inspect only the selected files and line ranges, plus dependencies justified by a named symbol,
   relationship or explicit requirement. Record the justification.
6. Verify existing behaviour before modifying it; implement the smallest correct change.
7. Report the route evidence, changed files, verification commands and their outputs.

Never populate `critical_flows`, module aliases or thresholds to make a route reproduce an expected
answer, and never treat the router as an access-control boundary.

### Fallback when UPI is unavailable

Use this only when a UPI command actually fails or the skill cannot be loaded:

- Report the blocker (command, exit code, message) and do not silently bypass Rule A.
- Continue with direct file inspection and the project's own build/test/lint verification.
- Mark results as unverified by UPI in the final report.
- Never claim UPI was used successfully unless it was actually loaded and executed.

## Rule B — Product Owner UAT gate

The Product Owner is exclusively responsible for acceptance and manual user acceptance testing.

Agents must not simulate acceptance, declare a feature accepted, or mark UAT as passed. Agents should
run automated tests, builds, type checks, static analysis and UPI `validate`, and report technical
verification separately from acceptance.

A technically complete feature awaiting Product Owner testing is reported as:

`IMPLEMENTED — TECHNICALLY VERIFIED — PENDING PO UAT`

Manual UI, exploratory and acceptance runs are performed only with explicit authorization.

## Rule C — Specification authority

Approved requirements and specifications are the functional source of truth.

- Do not invent features, flows, formulas, business rules or acceptance criteria.
- Do not modify an approved specification without Product Owner approval.
- `critical_flows` stays empty until the Product Owner approves concrete flows; unapproved flows invent
  requirements and are prohibited.
- Preserve the approved scope; report gaps and ambiguities instead of filling them by assumption.
- Treat configuration that changes routing governance (flows, module ownership, exclusions) as a change
  that needs recorded approval.

## Rule D — Repository protection

- Preserve uncommitted work; never overwrite or discard changes you did not make.
- No destructive Git operations (hard reset, clean, forced checkout, history rewrite, force push) without
  explicit authorization for the exact command.
- No database resets, schema destructive changes or production access without explicit authorization.
- No remote push, release or deployment without explicit authorization.
- Do not modify unrelated repositories, installed skills, or tool installations.
- Avoid unnecessary dependencies; do not add a package for something the standard library covers.
- Generate images or large binary assets only when explicitly requested.
- Indexing writes only under `docs/architecture/`; it must never edit application source or touch a
  database.

## Rule E — Evidence-based reporting

Every task report must contain:

- Scope and the route evidence: task text, budget, `planning_state`, `route_confidence`, manifest path,
  and any `deferred_critical_files`, `deferred_symbols` or `unconfirmed_relationships`.
- Files changed and behaviour implemented.
- Verification commands with their actual output or a truthful summary, including exit codes.
- Known limitations and anything not verified.
- Product Owner UAT status.

Use `Not run`, `No` or `Unknown` when evidence is missing. Never assert a result you did not observe,
never cite a benchmark score as acceptance evidence, and never describe inferred or statically extracted
relationships as runtime behaviour.

## Rule F — Living documentation governance (K1–K3)

Documentation is a maintained knowledge system, not an append-only archive. Engineering memory covers task
outcomes, approved decisions, business rules, known issues and root causes, implemented solutions, execution
workflows, verification results and outstanding blockers. Before creating any report, **SEARCH** the UPI
knowledge dictionary for an existing canonical topic record and apply exactly one operation:

- **UPDATE** the existing knowledge record with new verified facts.
- **REPLACE** obsolete content inside the canonical record, preserving its record ID and relationships.
- **MERGE** overlapping records after preserving every useful fact and link; unsafe merges are refused.
- **SUPERSEDE** to retain historical knowledge without presenting it as current.
- **CREATE** a new record only when no suitable canonical record exists.

Quality validation distinguishes confirmed conflicts from suspected semantic duplication that requires agent
review; nothing is merged or deleted automatically when consolidation safety cannot be established.

Default rule: one topic, one active canonical record. Never automatically delete historical audit evidence,
sealed benchmark evidence, approved decision history or mandatory compliance records. For existing duplicate
documents, identify consolidation candidates and report them; do not delete them during K1–K3. Use stable record
IDs and explicit `supersedes` relationships instead of deleting or forking records.

Authority order is fixed: current source remains authoritative for implementation, approved decisions remain
authoritative for intended behaviour, and reports guide discovery but never override verified source evidence.

When linked source changes, affected knowledge is marked `needs-verification`; superseded or historical
records are never ranked as current knowledge.

Documentation limits (maximum words; justified exceptions allowed where technical or regulatory evidence
requires more detail; do not repeat information already available through dictionary relationships):

| Artifact | Max words |
|---|---|
| Progress update | 50 |
| Final task summary | 100 |
| Canonical topic report | 300 |
| File description | 30 |
| Class description | 25 |
| Method description | 20 |
| Relationship description | 15 |

Before reporting task completion, run the knowledge validation and refresh operation:

`.\upi.ps1 knowledge --root . --action finalize`

Do not claim that external agents run it automatically. Query and maintain the dictionary through the
existing CLI: `upi.py knowledge --root . --action` one of `search`, `get`, `children`, `parents`,
`relationships`, `docs`, `location`, `diagram`, `record-report`, `record-decision`, `record`, `create`,
`update`, `replace`, `merge`, `supersede`, `quality`, `refresh`, `finalize`, `validate`, with the options
`--query`, `--id`, `--type`, `--topic`, `--path`, `--title`, `--summary`, `--link`, `--status`, `--reason`,
`--root-cause`, `--verification`, `--supersedes` and `--all`. Word limits are configurable under
`knowledge.documentation_limits` in `upi_config.json`.

## Quick command reference

| Purpose | Command |
|---|---|
| First index | `.\upi.ps1 init --root .` |
| Incremental refresh | `.\upi.ps1 refresh --root .` |
| Route a task | `.\upi.ps1 route --root . --task "<task>" --budget 16000` |
| Integrity check | `.\upi.ps1 validate --root .` |
| Status (non-failing) | `.\upi.ps1 status --root .` |
| One watcher pass | `.\upi.ps1 watch --root . --once` |
| Module overview | `.\upi.ps1 explain --root . --module <name>` |
| Knowledge query/validation | `.\upi.ps1 knowledge --root . --action search --query "<term>"` |

On non-Windows hosts or with a working interpreter, replace `.\upi.ps1` with `python upi.py`. `validate`
exits 0 when consistent, 2 on errors, 3 on stale or warning conditions. `route` also accepts
`--max-files <N>` and `--no-write`.

## Canonical layout

```
<repo>/
  upi.py                      engine and CLI (route/init/refresh/validate/status/watch/explain)
  upi.ps1                     Windows launcher; discovers a usable Python 3.10+ interpreter
  execution_flow.py           bounded execution-flow expansion over the dependency graph
  execution_graph.py          semantic merge, confidence tiers, snapshot indexes
  knowledge.py                K1 knowledge dictionary: records, relationships, queries, validation
  semantic_cs.py              optional C# semantic provider bridge
  semantic_ts.py              optional TypeScript semantic provider bridge
  upi_config.json             neutral default configuration (packaged next to upi.py; a project overrides at tools/upi/upi_config.json)
  config/upi_config.schema.json
  semantic/csharp/            optional C# analyzer project
  semantic/typescript/        optional TypeScript analyzer
  tests/
  docs/                       project documentation
  adapters/                   thin runtime adapters (agents, opencode, cursor, kilocode, generic)
  SKILL.md                    canonical skill body
  AGENTS.md                   this file
```

Generated per-repository knowledge lives under `<repo>/docs/architecture/`:
`CURRENT.json` (active snapshot pointer), `INDEX.md` (summary), `snapshots/` (manifests, modules,
diagrams), `task-scopes/` (task manifests) and `semantic-cache/`. These files are generated: edit the
engine or configuration, then refresh, instead of editing them.

## Known host caveats

- On Windows hosts configured with the Microsoft Store Python alias, `python` and `python3` are
  non-functional stubs and `py.exe` may be absent. Use `.\upi.ps1`, which probes interpreters and skips
  `\WindowsApps\` stubs, or pass an explicit Python 3.10+ path.
- Generated `INDEX.md` and documentation may print a portable `python upi.py ...` form; that form is
  illustrative and fails on the hosts described above.
- Runtime skill discovery can lag a new skill installation until a new agent session starts.
- `tiktoken` is optional; without it token counts are character-based estimates. Projected source-reading
  tokens never equal total task cost.
- The C# semantic provider needs .NET SDK 10 and a one-time NuGet restore; the TypeScript provider needs
  Node and the analysed application's local `typescript` package. Missing prerequisites degrade routing to
  heuristics and are reported, not fatal.
- `watch` is a foreground convenience while running; no background daemon is installed. Pre-task refresh
  is the safety net.

## Status (Phase 1 consolidation, Phase 2 semantic integrity, Phase 2.1 closure)

Phase 1 consolidated the engine from the two reference application repositories and deliberately
stripped their project vocabulary, configuration templates and benchmark-derived critical flows.

Phase 2 (engine **1.3.0**, manifest schema 2, graph version 5) adds: verified build/execution and
lifecycle metadata for the semantic providers (installed / available / operational /
previously-executed, fingerprints, degradation and remediation), classified unresolved facts,
content-fingerprint cache invalidation with orphaned/stale-record purging, full-vs-incremental
equivalence guarantees, separate structural-integrity and semantic-coverage reporting in `validate`,
and static production-reachability evidence (`upi-reachability/1`, never runtime-proven) in route
manifests. Evidence: `docs/UPI-PHASE2-SEMANTIC-INTEGRITY-REPORT.md` and `docs/UPI-PHASE2-VERIFICATION-RESULTS.json`.

Phase 2.1 (engine **1.3.1**, provider **1.3.1**, same schema and graph version) closes SEM-02 (the
TypeScript provider executes against the analysed app's real TypeScript compiler and its edges are
consumed by `route`) and SEM-03 (dependency-aware invalidation: changed/removed seeds expand to the
transitive reverse-dependency closure, build-config changes force a reported conservative reanalysis).
Evidence: `docs/UPI-PHASE2.1-FINAL-CLOSURE-REPORT.md`.

No production or release version is assigned; Phase-2.1 results are pending Product Owner acceptance.
Semantic acceptance targets are not met and are tracked in `docs/UPI-ENGINE-ISSUE-REGISTER.md`; internal
benchmark scores are not release evidence. The adapters under `adapters/` are thin pointers installed by
copying one directory into a runtime's skill or rules path; no deployment is performed by this
repository. Repository-specific configuration, indexes, critical-flow definitions and architecture
policy stay in the consuming repository.
