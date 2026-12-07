# Universal Project Intelligence (UPI)

UPI indexes a repository and routes a natural-language task to the smallest set of files (and, when available, symbols) that execution evidence supports — inside a hard token budget. It is stdlib-first Python, writes its index into the target project's `docs/architecture/`, and never sends source code anywhere.

**This repository is the canonical UPI engine**, consolidated in Phase 1 (1.2.0) and hardened in Phase 2 (**1.3.0**), then closed in Phase 2.1 (**1.3.1**, manifest schema 2, graph version 5): one engine, one neutral default configuration, one skill definition, a reproducible test suite (280 tests) and a neutral benchmark baseline. Phase 2 adds verified semantic-provider execution and lifecycle metadata, classified unresolved facts, static production-reachability evidence, and index-freshness guarantees; Phase 2.1 closes the TypeScript provider and dependency-aware invalidation gaps. No production or release version is assigned; Phase-2.1 results await Product Owner acceptance.

## Quick start

```powershell
# Windows (the Microsoft Store python aliases do not work; the launcher finds a real interpreter)
.\upi.ps1 init --root .
.\upi.ps1 validate --root .
.\upi.ps1 route --root . --task "add pagination to the orders endpoint" --budget 16000
```

```bash
# POSIX
python3 upi.py init --root .
python3 upi.py validate --root .
python3 upi.py route --root . --task "add pagination to the orders endpoint" --budget 16000
```

Requires Python ≥ 3.10. Optional semantic providers: .NET SDK 10+ (C#) and Node + the project's `typescript` package (TypeScript). Without them, routing degrades to heuristic-only edges, and `validate` reports the degradation kind and remediation instead of claiming semantic coverage.

## Commands

| Command | Purpose |
|---|---|
| `init` | Full index + snapshot + `CURRENT.json`/`INDEX.md` |
| `refresh` | Incremental scan; reparses changed files, rebuilds graph when needed |
| `route --task "…" --budget N` | Select modules/files/ranges for a task; writes a task-scope manifest (unless `--no-write`) |
| `validate` | Verify manifest, config hash, indexes and module references |
| `status` | Active snapshot and index statistics |
| `watch --once` | Single debounced refresh pass |
| `explain --module <name>` | Module ownership explanation |

## Configuration

A neutral default ships at the repository root; a project may override it at `<project>/tools/upi/upi_config.json`. `critical_flows` is empty by default and may only be populated with Product-Owner-approved flows. See [UPI-CONFIGURATION-REFERENCE.md](docs/UPI-CONFIGURATION-REFERENCE.md) and [config/upi_config.schema.json](config/upi_config.schema.json).

## Documentation

| Document | Content |
|---|---|
| [docs/UPI-CORE-ARCHITECTURE.md](docs/UPI-CORE-ARCHITECTURE.md) | Components, data flow, routing contract, extension points |
| [docs/UPI-CONFIGURATION-REFERENCE.md](docs/UPI-CONFIGURATION-REFERENCE.md) | Every configuration key and its effect |
| [docs/UPI-CANONICAL-BASELINE-REPORT.md](docs/UPI-CANONICAL-BASELINE-REPORT.md) | Source selection, provenance hashes, exclusions, compatibility |
| [docs/UPI-ENGINE-CONSOLIDATION-REPORT.md](docs/UPI-ENGINE-CONSOLIDATION-REPORT.md) | What was consolidated, verification evidence, commit ID |
| [docs/UPI-SOURCE-TO-FEATURE-TRACEABILITY.md](docs/UPI-SOURCE-TO-FEATURE-TRACEABILITY.md) | Feature → file → provenance mapping |
| [docs/UPI-ENGINE-ISSUE-REGISTER.md](docs/UPI-ENGINE-ISSUE-REGISTER.md) | All known engine/semantic/benchmark issues |
| [docs/UPI-BENCHMARK-BASELINE.md](docs/UPI-BENCHMARK-BASELINE.md) | Reproducible neutral benchmark baseline and historical results |
| [SKILL.md](SKILL.md) | Canonical agent skill definition |
| [AGENTS.md](AGENTS.md) | Operating rules for agents in a UPI-enabled repo |

## Integrity boundaries

- No Graphify dependency in the active path.
- No benchmark-derived critical flows or answer files in the shipped configuration.
- Project configurations are never merged into the neutral default.
- Generated index artefacts belong to the target project, not this engine repository.

## Direction (recorded 2026-12-07)

The defensible position is deterministic, offline, auditable routing: every selection carries its reasons and its confidence, and no source code leaves the machine. That is what regulated buyers (banks, large .NET shops) require, and what cloud-based assistants cannot offer.

Explicitly out of scope for now:

- Token savings on small and medium repositories. At a few hundred files an agent explores cheaply and routing adds little; the benefit is a function of repository size.
- "Universal" coverage. The evidence covers C#/.NET and TypeScript. Python and JavaScript import resolution are not implemented, and `validate` must report an unsupported stack as unsupported rather than as evidence.
- Mandatory governance. The K6.1 pilot measured the full governed lifecycle at 7.6x tokens, 3.7x tool calls and 5.5x wall time for identical recall, with 0 of 6 workflow closes. The workflow layer stays available but off the default path until it is measured to pay for itself.

The open question before any further investment is the accuracy and cost of the router alone, on a repository large enough for routing to matter: router-only against a control agent on public large .NET repositories, using merged pull requests as ground truth (the changed files are the answer), reporting recall plus total task tokens and time.

Known blockers on that path, verified 2026-12-07:

- `benchmarks/fixtures` is indexed as production code and dominates routing on this repository.
- `semantic_ts.py` tests absolute paths against `_SKIP_DIRS`, so any checkout under `tmp`, `build`, `dist`, `out` or `vendor` yields zero TypeScript candidates.
- Import edges are name matches, not imports.
- The suite is 280 tests with 3 failures on Linux.

## Status

**CANONICAL ENGINE CONSOLIDATION — PENDING PO ACCEPTANCE.** Technical verification only; no gameplay/product acceptance is claimed.
