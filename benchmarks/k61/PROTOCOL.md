# K6.1 Real-Agent Pilot Protocol

Purpose: measure a real agent with and without UPI on identical, isolated snapshots.

- Engine frozen at `d54699c`; sources snapshotted from committed HEAD only
  (PMO `c9148a53`, Strategic Game `e500046`); uncommitted work is excluded.
- Condition A: HEAD source, no UPI engine or generated knowledge.
  Condition B: same tree plus the frozen engine and a prebuilt index; the agent must run the
  K5 lifecycle (begin, memory, dictionary, relationships, source, implement/verify, knowledge_update, close).
- Budget: at most 12 source-inspection actions per run. B's UPI CLI calls are governance
  overhead, recorded separately. Same model, permissions and timeout per pair.
- Output contract: one fenced JSON block (answer_summary, chain, key_files, uncertainties,
  confidence, tool_log). Prompt requires honest premise rejection over invention.
- Telemetry: runtime-reported `subagent_tokens`, `tool_uses`, `duration_ms` per run; no
  input/output/cached split is exposed. Unavailable fields are reported as unavailable.
- References live outside all snapshots (`C:\k61\sealed\references`) and are withheld from
  executing agents; only the independent grader sees them.
- Sequential reuse: `neu-p1` then `neu-p2` on the same B tree. Every pilot run is a fresh agent
  with no conversation history, in both arms; only B's tree carries the neu-p1 knowledge record,
  so reuse there comes from the knowledge system, not from conversation memory.
- Independent review (2026-12-07) found trap-list false positives, an overstated notification and
  durability claim, and the neu-p2 reuse priming; all were corrected before the neu-p2 runs. The
  review also flagged that by the time it ran, the SG-B tree already contained the sg-p1/sg-p2 B
  outputs those runs had just produced; that is temporal, not contamination of the completed runs,
  but it means the SG-B tree must not be reused for further SG pilots without a rebuild.
- Knowledge maintenance on the frozen engine (observed in B runs): `knowledge --action record-report`
  derives the record id from `--topic` (it does not accept the record id directly), and `--action update`
  requires a `--type` from KNOWLEDGE_EXPLICIT_TYPES (business_rule, bug, workflow, verification, issue,
  solution, blocker, outcome), so a task record cannot be updated that way; the working sequence is
  record-report then `--action replace --id <derived-id>` recorded as `--knowledge-op replace`.
  Also `workflow step --step implement` requires `--changed-file` unless the task mode is no-change.
- Limits: containment is prompt-level (agents are told not to read outside the snapshot);
  tool logs are self-reported and audited, not enforced. Estimates are never reported as telemetry.
