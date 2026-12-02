# UPI Phase 0 — Bootstrap Inventory

Date: 2026-12-02

## Outcome

The requested independent workspace is now initialized at C:\Projects\upi as a local Git repository on branch main. Git 2.55.0 is available, and the existing global author/committer identity resolves. The repository has no commits or remote yet. The preexisting C:\Projects repository is a separate local workspace with no UPI source tracked and no remote.

No dedicated UPI repository or global UPI skill installation was found before initialization. The current UPI implementations live inside the two read-only reference repositories below. No engine code was copied, no tests were run, and neither application repository was modified.

## Source inventory

| Source | Current version and Git evidence | Contents |
| --- | --- | --- |
| C:\Projects\pmo\tools\upi | Engine 1.2.0, graph schema 4. Current repository HEAD: 29a795a7. Latest commit touching upi.py: 47a948a7 (2026-12-02), adding exact-symbol primary ranking and task-focused excerpts. The Phase 3 implementation commit 5745cec1 is present. | Python engine and PowerShell launcher; execution flow and graph modules; C# and TypeScript semantic providers; analyzers; unit tests; benchmark runner/fixtures and Phase 3 acceptance material. |
| C:\Projects\strategic-game\tools\upi | Engine 1.1.0, graph schema 2. Current repository HEAD: b8a4f1c. Latest engine commit: 3c1b4c1 (2026-11-28), the v1.1 recovery. | Python engine and launcher; shared UPI unit-test file; project configuration. No separate semantic analyzer modules are present in this tree. |

The PMO engine, launcher, tests, execution graph and semantic-provider files match their current Git HEAD blobs. The Strategic Game engine, launcher and tests also match HEAD. Both current upi_config.json files differ from their tracked HEAD versions; they are project-specific working-tree changes and must remain with their projects. Worktree-wide git status fails in both references with “this operation must be run in a work tree”; targeted blob comparisons were used to distinguish the source files from the changed configs.

### Skills and adapters

- FOPX PM has a repository-local Agents skill, Cursor rule and Kilo rule. Its skill includes v1.2 semantic-provider guidance.
- Strategic Game has repository-local Agents and OpenCode skills plus Cursor and Kilo rules. Its Agents and OpenCode skill files are byte-identical v1.1 copies and describe heuristic-only analysis.
- The two projects’ skill instructions differ. No global UPI installation was found in the user’s Codex skills directory.
- No UPI-specific Git release tags or central installer/version manager were found. The PowerShell launcher is repository-local.

### Documentation and verification evidence

- FOPX PM reports include UPI-ROUTING-BENCHMARK-2026-11-30.md, UPI-PHASE3-DEEP-CODE-INTELLIGENCE-REPORT.md, and Phase 2 Graphify evaluation reports.
- Strategic Game reports include TASK-14.01A-UPI-RECOVERY-REPORT.md, ARCH-05-GOVERNANCE-EXECUTION-REPORT.md, ARCH-06-UPI-REGRESSION-REPORT.md, and UPI-MODULE-OWNERSHIP-AND-CRITICAL-FLOWS.md.
- The v1.2 Phase 3 report marks acceptance as partial and pending a Product Owner decision. Its 386 API_CLIENT_TO_ENDPOINT edges are reported evidence; edge correctness has not been independently checked here.
- The reported Phase 2 result of 98.1% recall / 100% precision is not a valid release target: the later blinded evaluation identifies benchmark contamination from project-specific critical-flow templates. That evaluation reports 75.5% recall / 48.8% precision overall and 53.4% / 30.1% on its ten unseen cases. Strategic Game’s ARCH-06 correction was configuration-only and should not be counted as a core-engine improvement.

## Separation conflict: Graphify

The PMO tree contains graphify_provider.py and Graphify-specific benchmark/evaluation reports; those reports recommend a hybrid UPI-plus-Graphify route for low-confidence tasks. The provider exposes a Graphify configuration input, but no Graphify key was found in the current project config. A static source search found no direct Graphify import in the main UPI engine modules, so this appears to be a supplementary adapter rather than a core runtime requirement. The independent product must still exclude the adapter, Graphify-specific defaults, and any Graphify runtime or benchmark dependency to satisfy the explicit independence requirement.

## Dependencies and prerequisites

- Core launcher requires Python 3.10 or newer. The environment has Python 3.12.14 through the Codex runtime fallback; the Windows Store Python aliases are excluded by the launcher. Core routing otherwise uses the Python standard library; tiktoken is optional for token estimation.
- The TypeScript semantic analyzer requires Node and the repository’s TypeScript package. The environment has Node 24.18.0.
- The C# semantic analyzer targets .NET 10 and references Microsoft.CodeAnalysis.CSharp 4.14.0. The environment has .NET SDK 10.0.404. Package restore and analyzer execution were not tested.
- Graphify is explicitly excluded from the independent product.

## Proposed canonical structure

Keep one canonical root skill and engine, with generated or thin agent adapters:

    README.md, CHANGELOG.md, SKILL.md, pyproject.toml
    src/upi/core/
    src/upi/analyzers/
    src/upi/config/ and schemas/
    adapters/{codex,claude-code,opencode,cursor,kilocode,generic}/
    installer/
    tests/{unit,fixtures}/
    benchmarks/{tuning,held-out,real-repository}/
    docs/

Project configuration, indexes, critical-flow definitions and architecture policies stay in their consuming repositories. Analyzer capabilities should be optional and degrade cleanly when their language runtimes are absent.

## Readiness and blockers

Workspace readiness: READY for source reconciliation. This repository is initialized and isolated from both application checkouts.

Consolidation readiness: NOT READY for baseline selection or release acceptance. Resolve the v1.2/v1.1 skill and graph-schema differences; review the current project-local config deltas without importing them; decide which PMO v1.2 changes are generic; revalidate the contaminated benchmark claims; and exclude Graphify completely. No UPI-specific release history exists to choose a next semantic version from.

The independent workspace currently has no engine, skill, adapters, tests, installer, remote or initial commit. Phase 0 stops here before engine consolidation.
