# Repository agent instructions

These rules govern AI-assisted work in this repository and in any repository where this file and
`SKILL.md` are installed. Repository-specific instructions, approved specifications and Product Owner
decisions take precedence over this file; when they conflict, stop and report the conflict instead of
choosing silently.

## Rule A — UPI knowledge-first workflow (mandatory)

Except for work entirely outside repository source, every implementation, repair, refactor, migration,
report or architecture task runs through the UPI task lifecycle. Knowledge-first discovery is the primary
workflow; the adaptive router is a fallback for structural discovery only (K5).

1. Read this `AGENTS.md`, then the applicable repository instructions, then load the
   `universal-project-intelligence` skill. Its canonical body is `<repo>/SKILL.md`; the runtime adapters
   under `<repo>/adapters/` only point at it.
2. Register the task and validate freshness:
   `.\upi.ps1 workflow --root . --action begin --task "<actual task>" --agent <id> [--mode implementation|report-only|no-change] [--owns <glob> ...]`
   `begin` refreshes the index and dictionary once when stale and records the snapshot and the dictionary
   revision baseline. On a fresh clone, `init` first.
3. Search engineering memory and approved decisions before source:
   `knowledge --action search`/`docs`; record the queries with `--action step --step memory`.
4. Search dictionary records: `--action step --step dictionary`.
5. Follow typed relationships: `knowledge --action relationships|traverse|impact`; record with
   `--action step --step relationships --id <record>`.
6. Retrieve only the required source ranges, each justified:
   `--action step --step source --file <path[:ranges]> --justification "<why>"`.
7. Implement only the authorized scope; a file outside it requires
   `--action expand --reason "<why>" --file <path>` first. Record
   `--action step --step implement --changed-file <path>`.
8. Verify, then record `--action step --step verify --command "<cmd>" --exit-code <n>`. The engine records
   exit codes; it does not re-execute commands.
9. Update canonical engineering knowledge (SEARCH, then exactly one operation) and record
   `--action step --step knowledge_update --knowledge-op <op> --id <record>`.
10. Close: `.\upi.ps1 workflow --root . --action close --task-id <id> [--topic <slug> --summary "<outcome>"]`.
    Close runs knowledge finalize once, validates, and refuses closure when a checkable requirement is
    missing: exit 4 for missing steps, exit 5 for incomplete maintenance.

The engine enforces the checkable lifecycle. It cannot prove that searches were relevant, that reads were
minimal, that verification was honest or that other agents' knowledge was genuinely reused. Documentation
alone does not guarantee agent compliance; only agents that use the workflow commands are governed.

### Fallback structural routing

The K3 adaptive router remains available as an explicitly identified compatibility fallback, never as the
primary discovery mechanism. Use it only when dictionary search yields no usable structural anchor (for
example new files with no knowledge):

`.\upi.ps1 route --root . --task "<task>" --budget 16000`

Then pass the manifest to the task with `--manifest <path> --fallback-reason "<why>"`; a manifest without
a reason is refused. Never treat the router as an access-control boundary.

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
- Indexing and workflow state write only under `docs/architecture/`; they must never edit application
  source or touch a database.

## Rule E — Evidence-based reporting

Every task report must contain:

- Lifecycle evidence: workflow task ID, mode, completed and missing steps, knowledge record IDs used or
  updated, and the closure result with its exit code. When the structural fallback was used, also report
  the manifest, `fallback_reason`, `planning_state`, `route_confidence`, `deferred_critical_files`,
  `deferred_symbols` and `unconfirmed_relationships`.
- Files changed and behaviour implemented.
- Verification commands with their actual output or a truthful summary, including exit codes.
- Known limitations and anything not verified.
- Product Owner UAT status.

Use `Not run`, `No` or `Unknown` when evidence is missing. Never assert a result you did not observe,
never cite a benchmark score as acceptance evidence, and never describe inferred or statically extracted
relationships as runtime behaviour.

## Rule F — Living documentation governance (K1–K5)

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

Before reporting task completion, close the workflow task. `workflow --action close` performs the single
consolidated knowledge refresh, validation and finalize for the task and records the outcome. For work
outside the lifecycle, run `.\upi.ps1 knowledge --root . --action finalize` explicitly.

Do not claim that external agents run maintenance automatically. Query and maintain the dictionary through the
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
| Start a governed task | `.\upi.ps1 workflow --root . --action begin --task "<task>" --agent <id>` |
| Record a lifecycle step | `.\upi.ps1 workflow --root . --action step --task-id <id> --step <step> --agent <id> ...` |
| Close and finalize | `.\upi.ps1 workflow --root . --action close --task-id <id>` |
| Task lifecycle status | `.\upi.ps1 workflow --root . --action status --task-id <id>` |
| Workflow contract | `.\upi.ps1 workflow --root . --action contract` |
| Fallback structural route | `.\upi.ps1 route --root . --task "<task>" --budget 16000` |
| Integrity check | `.\upi.ps1 validate --root .` |
| Status (non-failing) | `.\upi.ps1 status --root .` |
| One watcher pass | `.\upi.ps1 watch --root . --once` |
| Module overview | `.\upi.ps1 explain --root . --module <name>` |
| Knowledge query/validation | `.\upi.ps1 knowledge --root . --action search --query "<term>"` |

On non-Windows hosts or with a working interpreter, replace `.\upi.ps1` with `python upi.py`. `validate`
exits 0 when consistent, 2 on errors, 3 on stale or warning conditions. Workflow closure exits 0 closed,
2 invalid request, 4 missing mandatory steps, 5 incomplete knowledge maintenance. `route` also accepts
`--max-files <N>` and `--no-write`.

## Canonical layout

```
<repo>/
  upi.py                      engine and CLI (route/init/refresh/validate/status/watch/explain)
  upi.ps1                     Windows launcher; discovers a usable Python 3.10+ interpreter
  execution_flow.py           bounded execution-flow expansion over the dependency graph
  execution_graph.py          semantic merge, confidence tiers, snapshot indexes
  knowledge.py                K1 knowledge dictionary: records, relationships, queries, validation
  workflow.py                 K5 task lifecycle: contract, evidence ledger, closure enforcement, recovery
  semantic_cs.py              optional C# semantic provider bridge
  semantic_ts.py              optional TypeScript semantic provider bridge
  upi_config.json             neutral default configuration (packaged next to upi.py; a project overrides at tools/upi/upi_config.json)
  config/upi_config.schema.json
  semantic/csharp/            optional C# analyzer project
  semantic/typescript/        optional TypeScript analyzer
  tests/
  docs/                       project documentation
  integrations/               platform-independent agent integration guide and workflow contract JSON
  adapters/                   thin runtime adapters (agents, opencode, cursor, kilocode, generic)
  SKILL.md                    canonical skill body
  AGENTS.md                   this file
```

Generated per-repository knowledge lives under `<repo>/docs/architecture/`:
`CURRENT.json` (active snapshot pointer), `INDEX.md` (summary), `snapshots/` (manifests, modules,
diagrams), `task-scopes/` (task manifests), `knowledge/` (dictionary) and `workflow/` (task lifecycle
ledger and journal). These files are generated: edit the engine or configuration, then refresh, instead
of editing them.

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

## Direction and next plan (recorded 2026-12-07)

The product position is deterministic, offline, auditable routing. Read the Direction section of README.md before proposing work; it states what is out of scope and why.

The next work, in order. Do not skip Phase 0, and do not start Phase 2 before Phase 1 has numbers.

Phase 0, fix the engine before measuring it:

1. `semantic_ts.py`: compare paths relative to the root, not absolute paths, against `_SKIP_DIRS`.
2. Exclude `benchmarks`, `fixtures`, `samples` and `testdata` from the index by default, with a regression test.
3. Make the suite green on Linux, and keep one authoritative test count in the docs.
4. Resolve real imports for Python and JavaScript, or remove `REFERENCES_TYPE` from scoring.

Phase 1, the measurement that decides the project:

5. Build a public benchmark from large .NET repositories (OrchardCore, ABP) plus one TypeScript repository. Task text comes from the linked issue of a merged pull request; ground truth is the set of files that pull request changed.
6. Measure two things: selection recall within a token budget, and total task cost, comparing an agent given the route manifest against a control agent on the same tasks.

Phase 2, only if Phase 1 passes:

7. Put the governance layer behind a flag.
8. Ship one command with a compact manifest, and package it for pip.
9. Publish the benchmark with the results.

Acceptance, fixed before the results are seen: equal or better recall, and at least 30% fewer total task tokens, on a repository larger than 10,000 files. If the numbers do not clear that, the project stops and the result is recorded here.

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

K5 adds the mandatory knowledge-first agent workflow without changing engine schema or graph version:
`workflow.py` records a platform-independent lifecycle ledger, enforces freshness, scope, mandatory steps,
knowledge advancement and finalize at closure, coordinates parallel agents and recovers interrupted tasks.
The adaptive router is retained only as a justified fallback. Enforcement covers checkable evidence;
relevance, read minimality, verification honesty and genuine cross-agent reuse remain instructional and are
reported as unverified. Evidence: `docs/UPI-KNOWLEDGE-ARCHITECTURE.md` (K5 sections) and
`tests/test_workflow_k5.py`.

No production or release version is assigned; Phase-2.1 and K5 results are pending Product Owner acceptance.
Semantic acceptance targets are not met and are tracked in `docs/UPI-ENGINE-ISSUE-REGISTER.md`; internal
benchmark scores are not release evidence. The adapters under `adapters/` are thin pointers installed by
copying one directory into a runtime's skill or rules path; no deployment is performed by this
repository. Repository-specific configuration, indexes, critical-flow definitions and architecture
policy stay in the consuming repository.
