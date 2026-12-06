# UPI agent integration contract (K5)

Platform-independent. Nothing here depends on an AI provider, SDK or hosted service. Any agent runtime that
can run a shell command can participate.

Canonical sources: `<repo>/AGENTS.md` (rules), `<repo>/SKILL.md` (skill body), `workflow.py` (lifecycle
engine), `workflow --action contract` (machine-readable contract, mirrored by `workflow-contract.json` in
this directory). If this guide and those sources disagree, the canonical sources win.

## 1. Required sequence

Every task that changes or explains repository source runs this order. Register the task first; do not
search the tree before it.

| # | Step | Command evidence |
|---|---|---|
| 1 | Validate knowledge freshness | `workflow --action begin --task "<task>" --agent <id> [--mode ...] [--owns <glob> ...]` |
| 2 | Search engineering memory and approved decisions | `knowledge --action search`; `workflow --action step --step memory --query "<q>"` |
| 3 | Search dictionary records | `workflow --action step --step dictionary --query "<q>"` |
| 4 | Follow typed relationships | `knowledge --action relationships|traverse|impact`; `--step relationships --id <record>` |
| 5 | Retrieve only required source ranges | `--step source --file <path[:ranges]> --justification "<why>"` |
| 6 | Implement the authorized task | `--step implement --changed-file <path>` (or `--no-change "<why>"`) |
| 7 | Verify implementation | `--step verify --command "<cmd>" --exit-code <n>` |
| 8 | Update canonical engineering knowledge | `--step knowledge_update --knowledge-op <op> --id <record>` |
| 9 | Refresh affected records and relationships | performed by `close` through `knowledge finalize` |
| 10 | Validate and finalize | `workflow --action close --task-id <id> [--topic <slug> --summary "<outcome>"]` |

`begin` refreshes the index and dictionary once when stale. Do not refresh again during the task unless
sources change. `close` is the single consolidated finalize.

## 2. Modes

| Mode | Use | Differences |
|---|---|---|
| `implementation` (default) | code, migration, configuration changes | every step mandatory; changed files must be inside scope |
| `report-only` | the deliverable is documentation | `implement` names the report file; knowledge update mandatory |
| `no-change` | a question answered without edits | `implement`, `verify` and `knowledge_update` accept a justified `--no-change`; finalize is deferred |

## 3. What the engine enforces (mechanical)

- Freshness: snapshot recorded; stale index/dictionary refreshed once at `begin`; missing dictionary fails.
- Mandatory steps: `close` exits 4 listing every missing step and leaves the task open.
- Scope: changed files outside the authorized scope are refused until `expand --reason ... --file ...`.
- Paths: absolute, `..`, missing or out-of-root paths are refused; workflow writes only under
  `docs/architecture/workflow/`.
- Knowledge: `create` of an existing record is a refused duplicate; strict ops require an existing record;
  at closure the referenced record must have advanced past the task's dictionary baseline revision.
- Maintenance: `close` exits 5 when finalize did not run, reported validation errors, or a required record
  did not advance.
- Publication: ledger writes are atomic, locked per task, journaled, and recoverable with
  `workflow --action recover`.
- Fallback use: a route manifest requires `--fallback-reason`; manifests without a reason are refused.

## 4. What remains instructional (not provable)

- That the recorded searches were relevant and complete.
- That source reads were minimal.
- That verification commands were actually run as reported; the engine records exit codes and does not
  re-execute commands.
- That knowledge updates are faithful and that other agents' knowledge was genuinely reused.
- That agents who never call the workflow obey it. The workflow governs participants, not the repository.

Documentation alone does not guarantee compliance. Report these items as unverified.

## 5. Multi-agent coordination

1. One agent runs `begin` with an explicit `--owns` scope; others run `join --task-id <id> --agent <id> --owns <glob>`.
2. Overlapping exclusive claims are refused. Ownership changes are explicit, never implicit.
3. `status` returns `reuse_knowledge`: the record IDs already discovered. Search the gap instead of repeating work.
4. Steps are attributed to the agent that recorded them; the ledger merges under a per-task lock.
5. Interrupted work: run `workflow --action recover`; unreadable ledgers are restored from backup or reported,
   never fabricated.

## 6. Fallback structural routing

The adaptive router is retained only for structural discovery when the dictionary has no usable anchor:

```
upi.py route --root . --task "<task>" --budget 16000
upi.py workflow --root . --action begin --task "<task>" --agent <id> --manifest <manifest> --fallback-reason "<why>"
```

Do not redesign or tune the ranking algorithms, and never treat the router as an access-control boundary.

## 7. Installation contract for a consuming repository

1. Copy the engine files (`upi.py`, `upi.ps1`, `execution_flow.py`, `execution_graph.py`, `knowledge.py`,
   `workflow.py`, `upi_config.json`), `SKILL.md`, `AGENTS.md` and `integrations/` to the repository root.
2. Install one runtime adapter from `adapters/` or point the runtime at `SKILL.md` directly.
3. Run `init`, then `validate`, then `workflow --action begin` for the first task.
4. Keep project-specific configuration, indexes, `critical_flows`, workflow ledgers and knowledge in the
   consuming repository. The engine is configuration-neutral.
5. Upgrading the engine replaces engine files only; generated state under `docs/architecture/` is rebuilt by
   refresh/finalize.

No deployment, installation into another repository or network access is performed by this guide.
