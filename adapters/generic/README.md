# UPI runtime adapters

These adapters install Universal Project Intelligence (UPI) into an agent runtime without duplicating
the canonical skill text. Every adapter here is thin: it carries runtime frontmatter plus either a
pointer or the short navigation summary, and it defers the workflow to `<repo>/SKILL.md` (canonical
body), `<repo>/AGENTS.md` (canonical rules) and `<repo>/integrations/AGENT-WORKFLOW.md` (platform-independent
integration contract with the machine-readable `workflow-contract.json`). This is a deliberate anti-drift choice: project
vocabulary, command details and policy live in one place, so fixing the canonical file fixes every
runtime.

The skill adapters (`adapters/opencode`, `adapters/agents`) are pure pointers: no workflow text, no
duplicated rules. The rule adapters (`adapters/cursor`, `adapters/kilocode`) restate only the small set
of always-on rules a rules directory requires, and still point at the canonical files.

## What to install

| Runtime | Adapter to copy | Runtime location (relative to the target repository) |
|---|---|---|
| Generic / unknown | `adapters/generic` (this guide) | Runtime-specific; see below |
| Cursor | `adapters/cursor/upi-architecture.mdc` | `.cursor/rules/upi-architecture.mdc` |
| Kilo Code | `adapters/kilocode/upi-architecture.md` | `.kilocode/rules/upi-architecture.md` |
| OpenCode | `adapters/opencode/skills/universal-project-intelligence/` | `.opencode/skills/universal-project-intelligence/` |
| Codex / `.agents` convention | `adapters/agents/skills/universal-project-intelligence/` | `.agents/skills/universal-project-intelligence/` |

Any other framework that discovers skills by directory name can take the `adapters/agents` directory as
is; the skill directory must keep the name `universal-project-intelligence` so the frontmatter `name`
field matches.

## Self-contained install (fallback)

Use this only when a runtime cannot read files outside its skill directory and therefore cannot follow a
pointer:

1. Copy `<repo>/SKILL.md` verbatim to `<runtime skills dir>/universal-project-intelligence/SKILL.md`. The
   frontmatter `name` already matches that directory name, and the body is complete on its own.
2. Keep `<repo>/AGENTS.md` at the repository root as well; the copied skill refers to it for repository
   rules.
3. Record the source revision or date of the copy and re-copy after any canonical change. A verbatim copy
   will drift, which is why pointer adapters are the default.

## Install steps

1. Copy `<repo>/SKILL.md` and `<repo>/AGENTS.md` to the root of the repository where UPI will run, and copy
   `<repo>/integrations/` unchanged. The adapters resolve them as `<repo>/SKILL.md`, `<repo>/AGENTS.md` and
   `<repo>/integrations/`; do not move them elsewhere.
2. Copy one adapter directory or file to the runtime location in the table, creating parent directories
   as needed. Copying a single directory is sufficient; no build, package or code generation step exists.
3. Ensure the UPI engine and configuration are present in that repository (`upi.py`, `upi.ps1`,
   `knowledge.py`, `workflow.py`, `upi_config.json`). If the index does not exist yet, the agent will run
   `index` on first use; strict audit is optional unless project policy requires it.
4. Start a new agent session. Runtime skill and rule discovery can lag installation until a session
   restarts.
5. Verify the runtime lists `universal-project-intelligence`, then confirm the agent can resolve the
   canonical path. If the skill appears but the pointer cannot be read, the copy step was incomplete.

## Rules adapters

The Cursor and Kilo Code rule files carry the always-on summary (register the task, search knowledge
before source, respect the budget, honour the critical-flow gate, close through the lifecycle). Install at
most one rule adapter per runtime; they express the same policy and are not cumulative.

## Boundaries

- These adapters contain no project-specific paths, aliases, flows or examples, and no absolute
  filesystem paths. Anything project-specific belongs in the consuming repository's configuration.
- Installing an adapter does not deploy, publish or modify any installed tool, and does not run the
  engine.
- If an adapter and the canonical `SKILL.md` disagree, the canonical file wins; update or remove the
  stale adapter rather than editing project behaviour around it.
