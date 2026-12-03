# Attempt 01 — preserved, not acceptance evidence

This directory preserves the first Phase 3.3-A smoke attempt exactly as it was
left by the earlier run. It is kept for audit and was not used to produce the
canonical result.

Observed failure: the harness used a long sandbox temporary prefix, and copying
the PMO snapshot failed with Windows `FileNotFoundError: [WinError 206] The
filename or extension is too long`. The application repository was not modified.

Remediation in the canonical harness:

- use the short cache root `C:\p33a\cache`;
- set `TEMP`/`TMP` under that root for subprocesses;
- skip reserved Windows device names such as PMO's `nul` file;
- fail fast on a snapshot copy error and record it.

`legacy-infrastructure-results.json` is the earlier harness's full result
document, moved here so the canonical evidence directory contains only the
corrected run. The canonical run lives in `../canonical-run/`.
