---
name: universal-project-intelligence
description: Adapter skill (Codex / .agents convention). Use FIRST for repository coding, architecture, bug-fix, migration, report or refactor tasks to run the mandatory UPI knowledge-first workflow (freshness, engineering memory, dictionary records, typed relationships, justified source ranges, verification, knowledge update, enforced closure); the adaptive router is a fallback for structural discovery only. This file is a pointer only; the canonical instructions live in SKILL.md at the repository root.
---

# Universal Project Intelligence (.agents adapter)

This adapter intentionally contains no workflow text of its own. It exists so the runtime can discover a
skill named `universal-project-intelligence` while the authoritative instructions remain in one place and
cannot drift between runtimes.

## Read this first

1. Locate the repository root that carries UPI: the directory containing `upi.py` (and `upi.ps1` on
   Windows), `upi_config.json`, `SKILL.md` and `AGENTS.md`. Referred to below as `<repo>`.
2. Read `<repo>/SKILL.md` in full, then `<repo>/integrations/AGENT-WORKFLOW.md`. Their lifecycle,
   fallback routing, budget, critical-flow, semantic-layer and anti-pattern rules are binding.
3. Read `<repo>/AGENTS.md` and any project-level agent instructions. Project and Product Owner rules take
   precedence over both files.
4. Then run the task. Register it with `workflow --action begin` before any discovery or edit;
   do not search the tree first.

## Installation

Copy this directory to `.agents/skills/universal-project-intelligence/` in the repository where UPI runs.
The frontmatter `name` must match the directory name. Restart the session if the runtime does not list the
skill immediately. No other file in this adapter needs editing.

If `<repo>/SKILL.md` cannot be found or read, stop and report the broken installation instead of inventing
a workflow; the generic installation guide is `<repo>/adapters/generic/README.md`.
