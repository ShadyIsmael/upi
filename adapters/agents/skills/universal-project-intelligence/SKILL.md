---
name: universal-project-intelligence
description: Adapter skill (Codex / .agents convention). Use FIRST for repository coding, architecture, bug-fix, migration or refactor tasks to route the task through the persistent UPI module/file/symbol/dependency index with a hard source-reading budget and critical-flow governance. This file is a pointer only; the canonical instructions live in SKILL.md at the repository root.
---

# Universal Project Intelligence (.agents adapter)

This adapter intentionally contains no workflow text of its own. It exists so the runtime can discover a
skill named `universal-project-intelligence` while the authoritative instructions remain in one place and
cannot drift between runtimes.

## Read this first

1. Locate the repository root that carries UPI: the directory containing `upi.py` (and `upi.ps1` on
   Windows), `upi_config.json`, `SKILL.md` and `AGENTS.md`. Referred to below as `<repo>`.
2. Read `<repo>/SKILL.md` in full. Its workflow, routing protocol, budget rules, critical-flow policy,
   semantic-layer guidance and anti-patterns are binding.
3. Read `<repo>/AGENTS.md` and any project-level agent instructions. Project and Product Owner rules take
   precedence over both files.
4. Then run the task. Do not route, index or edit anything before step 2 completes.

## Installation

Copy this directory to `.agents/skills/universal-project-intelligence/` in the repository where UPI runs.
The frontmatter `name` must match the directory name. Restart the session if the runtime does not list the
skill immediately. No other file in this adapter needs editing.

If `<repo>/SKILL.md` cannot be found or read, stop and report the broken installation instead of inventing
a workflow; the generic installation guide is `<repo>/adapters/generic/README.md`.
