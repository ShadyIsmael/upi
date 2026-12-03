# Attempt 02 — source-snapshot drift (superseded)

Status: **superseded, not acceptance evidence.**

An earlier harness invocation materialized a separate application copy per engine
and took them at different times. PMO was being edited while the run progressed,
so the two engine copies were not byte-identical.

Observed before the fix:

| Item | Value |
|---|---|
| Baseline PMO source snapshot | `9e63241769c3fcb7e769b865320e3f9bcab55d535f07fe51925eeb9a72f87f6e` |
| Candidate PMO source snapshot | `f43e8876028f95c97725d4cb28db5e8468f1e1897fb0793e83f25d7691fb9f37` |
| Differing files | `ProjectGovernanceTabs.tsx`, `apps/web-react/src/i18n/messages/ar.json`, `apps/web-react/src/i18n/messages/en.json` |

The per-engine copies otherwise matched; the five remaining differences were
generated `docs/architecture` state and are excluded from the source hash.

Remediation now enforced by `benchmarks/phase33a_harness.py`:

1. Each repository is copied and filtered **once per run** into
   `<cache>/source-snapshots/<repository>/repo`.
2. Each engine receives a verbatim copy of that staged snapshot.
3. The materialized tree hash is recomputed and must equal the staged hash, or
   the run aborts.
4. Resume keys include the source snapshot hash.

The corrected run replaces this attempt in `../canonical-run/`.
