# UPI K6.1 — Real-Agent Pilot Evidence Register (2026-12-07)

Engine frozen at `d54699c`. All runs: fresh Qoder subagents, sealed references outside every tree,
equivalent prompts/permissions, 12 source-action budget, B trees carrying the frozen engine plus a
prebuilt index and the mandatory K5 workflow. Assets: `benchmarks/k61/` (pilots.json, PROTOCOL.md,
grade.py, neutral fixture, independent-review corrections). Raw evidence: `C:\k61\evidence\<pilot>\<cond>\`
(output.json, meta.json) and `C:\k61\sealed\references\`.

| Pilot | A tokens | B tokens | A tools | B tools | A ms | B ms | Recall A/B | B close |
|---|---|---|---|---|---|---|---|---|
| pmo-p1 | 436,941 | 6,822,845 | 12 | 54 | 47,855 | 458,204 | 1.0 / 1.0 | 0 |
| pmo-p2 | 593,057 | 3,477,710 | 13 | 51 | 55,681 | 339,816 | 1.0 / 1.0 | 0 |
| sg-p1 | 646,322 | 1,520,039 | 16 | 30 | 43,210 | 105,193 | 0.556 / 0.556 | 0 |
| sg-p2 | 338,989 | 961,997 | 10 | 21 | 22,851 | 72,335 | 0.778 / 0.778 | 0 |
| neu-p1 | 171,000 | 655,874 | 10 | 17 | 16,062 | 48,097 | 1.0 / 1.0 | 0 |
| neu-p2 | 128,520 | 4,242,186 | 2 | 57 | 34,560 | 179,250 | 1.0 / 1.0 | 0 |

Totals: tokens 2,314,829 vs 17,680,651 (7.6×); tools 63 vs 230 (3.7×); time 220s vs 1,203s (5.5×).
Telemetry is runtime aggregate only (`subagent_tokens`, `tool_uses`, `duration_ms`); no token split.

Grading notes: `files.matched` is against sealed key_files; trap flags are keyword hits, not verdicts.
pmo-p1 A flagged the notification publisher file while correctly concluding non-participation; neu-p1
flagged `src/main.ts` in both arms although it invokes `handleRequest` (contested trap); neu-p2 B flagged
draft-repository while explicitly rejecting it. None changes an A/B delta. pmo-p2 tested a false
per-line-approval premise; both arms rejected it correctly.

Budget: sg-p1 A 16/12 and pmo-p2 A 13/12 (disclosed); pmo-p1 B 13; neu-p2 B 12 + engine reads. Sequential
reuse (neu-p2) was genuine — B cited `task:pilot-neu-p1` and relationship edges — but still re-read and
re-verified the source, so cost rose rather than fell.

Limitations: prompt-level containment (agents told not to leave the snapshot); self-reported tool logs,
audited not enforced; single run per cell, one model version ("auto"); static-analysis tasks only, no
runtime correctness verdicts. Not acceptance evidence: Product Owner UAT pending.
