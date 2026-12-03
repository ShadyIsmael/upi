# UPI Configuration Reference (engine 1.2.0, manifest schema 2, graph version 4)

Audience: maintainers of the canonical UPI repository and any consuming repository that installs UPI.

This document describes every configuration key that `upi.py` 1.2.0 and its optional modules read, what
each key changes (source reparse, graph rebuild, routing only), how configuration hashes govern index
freshness, and the governance rules that apply to the canonical default. It is the human-readable
companion to `config/upi_config.schema.json`.

---

## 1. Purpose

`upi_config.json` is the only supported way to adapt UPI to a repository. It controls:

- which files are indexed (extensions, excluded directories, size ceiling);
- how files are assigned to modules (path rules first, then aliases, then heuristics);
- how dependencies are resolved (TypeScript import aliases);
- how tokens are counted (tiktoken encoding, or the hard-coded character estimate);
- optional compiler-assisted semantic analysis (C# / TypeScript providers);
- optional Product-Owner-approved critical flow templates used by `route`.

It never controls engine behaviour that is compiled in: parser heuristics, module inference fallbacks,
confidence tiers, the 3.5-chars-per-token estimate, secret/lockfile exclusions, or routing weights.

## 2. Locations and precedence

`upi.py:load_config()` looks in exactly two places, in this order:

1. `<root>/tools/upi/upi_config.json` — the consuming repository's override.
2. `upi_config.json` next to `upi.py` — the packaged default (this repository ships it at the repo root).

Rules that follow from the implementation:

- **Precedence is replacement, not merge.** `cfg = read_json(local) or read_json(packaged) or {}`. If a
  project override exists, the packaged file is ignored completely; any key the override omits is filled
  by the engine's own `setdefault` values, which are *not* identical to the packaged neutral values.
  A project override should therefore be a complete document (copy the neutral file, then edit).
- **Missing configuration is not an error.** With no file at either location, UPI runs with engine
  defaults: `max_file_bytes` 3 000 000, `tokenizer` `o200k_base`, empty module maps, engine-default
  exclusions (`docs` and `.agents` included, but `build`, `coverage`, `vendor`, `.next`, `.cache`,
  `TestResults`, `artifacts`, IDE folders are *not* excluded).
- **Unknown keys are ignored** by the engine. The canonical schema is closed so typos are caught before
  they silently do nothing.
- The project configuration file is never indexed: `upi.py:is_safe_file()` always skips the literal path
  `tools/upi/upi_config.json`. The packaged file next to `upi.py` is ordinary JSON and can be indexed
  unless it is excluded (the neutral default's `tooling` path rule owns `tools/**`, not the root file).
  Keeping configuration out of the index avoids self-referential ownership churn.

Where the canonical file lives: **`<repo root>/upi_config.json`, next to `upi.py`**, because that is the
packaged location `load_config()` reads. `AGENTS.md` and `SKILL.md` use the same path; the only other
recognised location is the per-project override at `<root>/tools/upi/upi_config.json`.

## 3. Key reference

Impact legend:

- **reparse** — the key is part of `config_hash()`; changing it makes every snapshot incompatible and
  forces a full re-parse of all files on the next `init`/`refresh`/`route`/`watch`.
- **graph-refresh** — does not change the hash; takes effect on the next scan/publish, which rebuilds
  dependency edges without re-reading unchanged sources.
- **routing-only** — read at `route`/`classify_critical_flow` time; never touches snapshot indexes.
- **none** — accepted for documentation/forward compatibility; engine 1.2.0 does not read it.

| Key | Type | Neutral default | Meaning | Impact |
|---|---|---|---|---|
| `schema_version` | integer (2) | `2` | Declarative config version. The engine does not read it; the manifest schema is the compiled `SCHEMA = 2`. Legacy reference configs still say `1`. | none |
| `source_extensions` | array of `.suffix` strings | `.cs .csproj .js .jsx .json .mjs .py .razor .sql .ts .tsx .vue` | Suffixes that are indexed. Engine default set is `.cs .ts .tsx .js .jsx .py .sql .json`; the neutral file adds `.csproj`, `.mjs`, `.vue`, `.razor`. Extensions without a parser are still indexed as opaque text (token counts and metadata only). | reparse |
| `excluded_directories` | array of directory *names* | 27 neutral names (see file) | Case-insensitive component match; matching directories are pruned from the walk. Includes `docs` so generated `docs/architecture/*.json` is never re-indexed into itself. Engine default omits several neutral entries. | reparse |
| `max_file_bytes` | integer | `2097152` (2 MiB) | Files larger than this are skipped. Engine default is 3000000. | reparse |
| `tokenizer` | string (tiktoken encoding name) | `"o200k_base"` | Encoding passed to `tiktoken.get_encoding()`. **A string, not an object.** Without tiktoken or with an invalid name, counts fall back to `ceil(len(text)/3.5)` labelled `estimated:chars/3.5`; the divisor is hard-coded. | reparse |
| `module_aliases` | object: module → string[] | 11 generic modules | Routing vocabulary, filename-based ownership, test-file ownership. Aliases are normalised (lowercased, camelCase split, non-word stripped, Unicode preserved). Alias substring matching inside file names requires ≥ 6 characters and is engine behaviour. | reparse |
| `module_path_rules` | object: module → glob[] | 11 ordered modules | `fnmatch` against lowercased repo-relative paths; **first match wins in document order**. Path rules beat test/alias heuristics. `**` behaves like `*` and may cross `/`. | reparse |
| `shared_path_markers` | string[] | `["shared","common","infrastructure"]` | Last-resort fallback in `discover_module()` before `unclassified`. | reparse |
| `typescript_aliases` | object: prefix → directory | `{}` | `str.startswith` prefix map used by both `upi.py` and `execution_graph.py` import resolution. Project specific, hence empty. | reparse |
| `critical_flows` | object: flow id → flow | `{}` | Routing-only flow templates with coverage gate. Must remain empty in the canonical default. See §7. | routing-only |
| `semantic.enabled` | boolean | `true` | Master switch for semantic cache reads and refreshes. | graph-refresh |
| `semantic.csharp.*` | object | see §8 | Roslyn provider settings. | graph-refresh |
| `semantic.typescript.*` | object | see §8 | TypeScript Compiler API provider settings. | graph-refresh |
| `semantic.max_semantic_edges_per_route` | integer | `20000` | Cap on semantic edges considered per route. | routing-only |
| `execution_graph.layer_rules` | array | `[]` | Reserved. `execution_graph.py` 1.2.0 has no `layer_rules` reader; layers are hard-coded heuristics. | none |

Corresponding schema entries carry the same defaults and annotate each key with `x-upi-impact`.

## 4. `config_hash()` — what changes trigger what

`upi.py:config_hash()` hashes exactly these eight keys (sorted JSON, SHA-256):

```
source_extensions, excluded_directories, max_file_bytes, tokenizer,
module_aliases, module_path_rules, shared_path_markers, typescript_aliases
```

`critical_flows`, `semantic`, `schema_version` and `execution_graph` are deliberately excluded: they are
routing/graph behaviour, not per-file index metadata.

The hash is stored as `config_sha256` in every snapshot manifest. Consequences:

| Change | Snapshot effect | Work performed on next command |
|---|---|---|
| Any of the eight index keys | incompatible manifest (`config_sha256` differs) → `fresh()` forces `scan(force=True)` | full re-parse of all indexed files, edge rebuild, new snapshot |
| `engine_version` differs from `1.3.1` | incompatible → forced rescan | full re-parse |
| `manifest.schema_version` differs from `2` | incompatible → forced rescan | full re-parse |
| `graph_version` differs from `5` | graph-refresh path | dependency edges rebuilt from existing file/symbol metadata; source files are **not** re-read (`parsed: 0`) |
| `critical_flows` edited | none | routing reads the new flows immediately; the incremental index is untouched (covered by the engine test `test_route_only_critical_flow_config_change_keeps_incremental_index`) |
| `semantic` analysis fields edited (enablement, project, app_dir, tsconfig, namespace prefixes) | none at manifest level | that provider's content fingerprint changes, its cached records are invalidated and re-analysed on the next scan; the other provider is untouched. Runtime fields (`dotnet`, `node`, cache paths, batch size, timeouts) are excluded from the fingerprint and never invalidate |
| `execution_graph` edited | none | nothing (unused) |

Practical rule: **routing/governance edits are cheap; index-affecting edits cost a full reparse.** This is
intentional so that adding a critical flow or disabling the C# provider never invalidates a large index.

## 5. Module ownership mechanics

1. `module_path_rules` — first matching glob wins, module name taken from the rule key.
2. Test ownership — if the file looks like a test and no path rule matched, the normalised test file
   stem is compared with aliases; an unmatched test goes to `tests` with `low` confidence.
3. Alias/heuristic scoring — path tokens and the file stem are normalised and scored per module
   (exact token = 10, exact stem = 9, stem prefix = 7, stem substring = 5 for aliases of six or more
   characters). Ties produce `shared` with `uncertain` confidence rather than a guess.
4. Controller/Service/Handler/Repository/Entity/... suffixes seed a filename-only guess (`low`).
5. `shared_path_markers` decide the final shared fallback; otherwise the file is `unclassified`.

Aliases are *vocabulary*, not truth: they influence routing scores and inference, and every file record
stores `module_basis` and `module_confidence` so a reviewer can see why ownership was assigned.

## 6. Neutral default rationale

The canonical repository is the product, not an application. Its default configuration therefore:

- contains **no project names, paths, module names, Arabic product vocabulary or flow templates**;
- ships a generic software-architecture module set
  (`frontend`, `backend-api`, `application`, `domain`, `persistence`, `shared-contracts`,
  `infrastructure`, `tests`, `docs`, `config`, `tooling`);
- keeps six neutral Arabic aliases (`الواجهة الأمامية`, `الواجهة الخلفية`, `التطبيق`, `النطاق`,
  `قاعدة البيانات`, `البنية التحتية`) only because the engine's normalisation and the reference configs
  already support bilingual aliases; no product term is included;
- keeps `typescript_aliases` empty and `critical_flows` empty;
- excludes `docs` so generated `docs/architecture` artifacts are never indexed into themselves;
- uses a 2 MiB file ceiling to keep bundles and generated data out of the index.

Reference-config mechanisms that were *deliberately not* carried over: NEXUS/Angular feature paths, the
`web-react`/`apps/api` layout, Arabic domain vocabulary (projects, issues, costs, meetings, ...), the two
`critical_flows` templates, the `@/`-style alias table, the `max_semantic_edges_per_route` bump to 60000,
and the long, environment-specific exclusion lists (`.verification`, `b5bf2e54cb654f7b`, ...).

## 7. Critical flows and approval policy

`critical_flows` is empty in the canonical default and **must stay empty** until the Product Owner
approves concrete flows for a consuming project (`AGENTS.md` Rule C). A flow is product vocabulary, not
engine capability; the published `benchmark_flows.json` in the reference repository contaminated
benchmark results for exactly this reason.

When a project does add a flow, it goes in that project's `tools/upi/upi_config.json` — never in this
repository — and is validated with `route` plus a documented approval reference. Flow semantics:

- Classification: `normalize(task)` must contain one `match_any` term, one `action_any` term, and must not
  contain any `exclude_any` term; higher `priority` wins ties.
- `module` (optional) restricts candidate files and forces routing to that module.
- Steps require `id` and `paths`; each step verifies its `required_*` evidence against indexed files.
  Missing evidence marks the step `missing`.
- Relations require `id`, `from`, `to`, `relation`; a missing *required* relation blocks the gate.
  `match_evidence`, `from_symbol`, `to_symbol` narrow the edge match; `uncertain_note` documents
  inferred-only coverage.
- A flow that cannot activate (module has no indexed files) is ignored rather than failing the route.
- Step paths are **not** validated for existence; a wrong path silently yields "no indexed file".

Example (illustrative only, not approved vocabulary):

```json
"critical_flows": {
  "checkout_submit": {
    "title": "Checkout submit",
    "module": "frontend",
    "priority": 10,
    "match_any": ["checkout"],
    "action_any": ["submit", "save"],
    "steps": [
      { "id": "form", "paths": ["src/features/checkout/**/*.tsx"],
        "required_calls": ["useSubmitOrder"] },
      { "id": "client", "paths": ["src/features/checkout/api/*.ts"],
        "required_api_requests": [{ "method": "POST", "path": "/api/orders" }] }
    ],
    "relations": [
      { "id": "form-to-client", "from": "form", "to": "client",
        "relation": "CALLS_IMPORTED_SYMBOL", "match_evidence": "useSubmitOrder", "required": true }
    ]
  }
}
```

## 8. Semantic provider keys

`semantic` is not part of `config_hash`. Every provider failure is reported in scan/route/validate
output with a degradation kind (`dotnet-missing`, `typescript-missing`, `build-failed`, …) and a
remediation string, and degrades to heuristic-only analysis. Each provider carries a content
fingerprint over its driver/analyser bytes, the analysis-relevant configuration subset and its
`PROVIDER_VERSION`; a change to that fingerprint invalidates only that provider's cached records.
Cache records whose source file was deleted, whose SHA no longer matches, whose provider version is
incompatible or whose schema is legacy are purged by the post-scan cache audit, and `INDEX.md` reports
`providers_available` from loaded fresh records plus reported provider status.

### C# (`semantic.csharp`)

| Key | Default | Notes |
|---|---|---|
| `enabled` | `true` | Provider switch. |
| `dotnet` | `"dotnet"` | Executable used to build/run the analyzer. |
| `project` | `"semantic/csharp"` (neutral file); engine fallback `tools/upi/semantic/csharp` | Directory containing `UpiSemantic.csproj`. |
| `configuration` | `"Release"` | `dotnet build -c` value and `bin/<configuration>` lookup. |
| `cache_dir` | `docs/architecture/semantic-cache/csharp` | One `upi-semantic/1` JSON record per source SHA-256. |
| `batch_size` | `200` | Files per analyzer invocation. |
| `timeout_seconds` | `300` | Per invocation. |
| `build_if_missing` | `true` | Build the analyzer when the assembly is absent. |
| `project_namespaces` | `[]` | Namespace prefixes passed to the analyser as `--namespace-prefixes` (empty = no constraint). |

Requires a .NET SDK that can target `net10.0` (SDK 10 or newer) and a one-time NuGet restore. Verified
in Phase 2 with SDK 11.0.100.

### TypeScript (`semantic.typescript`)

| Key | Default | Notes |
|---|---|---|
| `enabled` | `true` | Provider switch. |
| `app_dir` | `"."` (neutral); engine fallback `apps/web-react` | App root containing `src/`, tsconfig and `node_modules/typescript`. |
| `tsconfig` | `""` | Empty → analyzer tries `tsconfig.app.json`, then `tsconfig.json`. |
| `cache_dir` | `docs/architecture/semantic-cache/typescript` | Record cache. |
| `node` | `"node"` | Node executable. |
| `batch_size` | `250` | Files per analyzer batch. |
| `timeout_seconds` | `900` | Per batch. |
| `include_extensions` | optional; provider default `.ts .tsx .js .jsx` | Supported but omitted from the neutral file. |

Requires Node and the analysed app's own `typescript` package.

Known engine limitations for the neutral default (configuration cannot fix them):

- `semantic_ts.py` enumerates sources under `<app_dir>/src`; with `app_dir: "."` and this repository's
  layout no TS candidates are produced. The language subset is extension-based (no hardcoded app
  path), so a project that sets a real `app_dir` and installs the app's `typescript` package gets TS
  edges. Until then the provider reports `typescript-missing` rather than pretending to be operational.
- `max_semantic_edges_per_route` caps routing work only; it does not cap cache size.

## 9. Validation and governance

### What `validate` actually checks

`upi.py:validate()` reads the active snapshot (`CURRENT.json` → `snapshots/<name>/`) and compares it with
the filesystem; it does not rescan unless no snapshot exists.

Errors (exit code 2): duplicate indexed paths, manifest `schema_version` ≠ 2, dangling graph edge,
orphaned symbol. Warnings (exit code 3): `config_sha256` mismatch, `engine_version` ≠ 1.2.0,
`graph_version` ≠ 4, and stale files (deleted / modified / new) when freshness checking is on.
`status` runs the same checks but always exits 0.

Not checked: critical-flow path existence, flow module references, unknown or malformed optional keys,
JSON Schema conformance, max-file-size or exclusion mistakes. Use `config/upi_config.schema.json`
(any draft-07 validator) for structural validation.

### Canonical change management

1. Treat any change to `module_aliases`, `module_path_rules`, `shared_path_markers`,
   `source_extensions`, `excluded_directories`, `max_file_bytes`, `tokenizer`, `typescript_aliases`, or
   `critical_flows` as a governance change: record why, and get Product Owner approval for routing
   vocabulary, ownership and flows.
2. Run `init`/`refresh` after index-affecting changes; run `validate` and expect exit 0 (exit 3 = stale).
3. Never tune aliases, rules or flows to reproduce an expected route answer (`AGENTS.md` Rule A).
4. Never copy a consuming project's configuration into this repository.

## 10. Project override example (illustrative)

A consuming repository that wants different ownership creates `tools/upi/upi_config.json`. Because the
file replaces the packaged default, start from a copy of the canonical file:

```jsonc
// tools/upi/upi_config.json — EXAMPLE ONLY, project vocabulary belongs to the project
{
  "schema_version": 2,
  "source_extensions": [".cs", ".csproj", ".ts", ".tsx", ".js", ".jsx", ".json"],
  "excluded_directories": ["node_modules", "bin", "obj", "dist", "build", "coverage",
                           "__pycache__", ".venv", "vendor", "docs", ".git"],
  "max_file_bytes": 2097152,
  "tokenizer": "o200k_base",
  "module_aliases": {
    "orders": ["orders", "order", "checkout"],
    "frontend": ["frontend", "web", "ui"]
  },
  "module_path_rules": {
    "orders": ["src/Orders/**", "apps/web/src/features/orders/**"],
    "frontend": ["apps/web/**"],
    "backend-api": ["src/Api/**"]
  },
  "shared_path_markers": ["shared", "common", "infrastructure"],
  "typescript_aliases": {"@/": "src/"},
  "critical_flows": {},
  "semantic": {"enabled": true,
               "csharp": {"enabled": true, "project": "tools/upi/semantic/csharp"},
               "typescript": {"enabled": true, "app_dir": "apps/web"},
               "max_semantic_edges_per_route": 20000},
  "execution_graph": {"layer_rules": []}
}
```

To index documentation sources, remove `docs` from `excluded_directories` **and** keep generated
artifacts out of the walk another way (for example by moving them, or by accepting that
`docs/architecture/*.json` will be indexed). Adding `.md` to `source_extensions` makes Markdown files
appear as opaque source with no symbols.

## 11. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `validate` exits 3 with "Configuration has changed; refresh required" | one of the eight index keys changed since the snapshot | run `refresh` (expected after intentional config edits) |
| Config edit appears to have no effect | key is routing-only or unused, or the project override is missing the key (replacement, not merge) | check §3 impact column; make the override a full document |
| `validate` exits 2 "No index found; run init" | no `docs/architecture/CURRENT.json` | run `init` |
| Route ignores your module names | no path rule matched and aliases are too short (substring matching needs ≥ 6 chars) or ambiguous | add a `module_path_rules` entry |
| `docs/` files are missing from the index | neutral default excludes `docs` | remove it from exclusions deliberately (§10) |
| Index churns on every run | `docs/architecture` (or another generated JSON tree) is being indexed | keep `docs`/that tree excluded |
| Semantic edges absent | provider prerequisites missing (dotnet SDK 10, node + app `typescript`), provider disabled, or TS subset prefix limit (§8) | read `semantic` block in scan/route output; fix prerequisites/permissions rather than tuning routing |
| Token counts all say `estimated:chars/3.5` | tiktoken absent or invalid encoding name | install tiktoken if desired; the estimate is acceptable and clearly labelled |
| `python`/`python3` "does nothing" or opens the Store | Microsoft Store Python aliases are stubs | use `.\upi.ps1` (it skips `\WindowsApps\` stubs and needs Python ≥ 3.10.0) or pass an explicit Python 3.10+ path; `UPI_PYTHON` can pin the interpreter. `python upi.py ...` printed in generated docs is illustrative and fails on such hosts |

### Reproducing the hash

```powershell
# prints the hash the current config would stamp into a snapshot
.\upi.ps1 status --root .
```

The shipped neutral default hashes to
`473a3e9a23103a0dae354c86199fc9b9eaba15715c668cff48693cbd56ed024f` under engine 1.2.0. Any edit to an
index key changes it; consider noting the hash in the change record when you touch index-affecting keys.

## 12. Hard-coded safety that configuration cannot weaken

Even if a project adds permissive settings, `is_safe_file()` still skips: `.env`/`.env.*`,
`secrets.json`, `credentials.json`, `id_rsa`, `id_ed25519`, `appsettings*.json`, `launchsettings.json`,
`package-lock.json`, `npm-shrinkwrap.json`, any name containing `secret`/`credential`/`private-key`,
`/secrets/`, `/credentials/`, `/.git/` paths, and generated suffixes (`.min.js`, `.map`, `.lock`,
`.g.cs`, `.designer.cs`, `.generated.cs`, `.d.ts`). Symlinked directories and reparse-point files are
never followed. These rules are governance guarantees, not tuning knobs.

## 13. Open questions / residual risks

1. **Config precedence is replacement, not merge.** A project override at `<root>/tools/upi/upi_config.json` completely replaces the packaged default; omitted keys fall back to engine `setdefault` values, which are not identical to the neutral file. Copy the neutral document before editing.
2. **`docs/` not indexed by default.** Documentation sources are invisible to routing unless a project
   opts in, and opting in risks indexing generated `docs/architecture` JSON unless the generated tree is
   separated. A dedicated "exclude generated subtrees but keep hand-written docs" mechanism does not
   exist in the engine.
3. **Alias substring selection** (≥ 6 characters, stem-prefix and substring rules, tie → `shared`) is
   engine behaviour. A generic vocabulary can therefore still produce surprising ownership on unusual
   file names; ownership provenance is recorded per file and should be reviewed rather than patched.
4. **`execution_graph.layer_rules` is optional.** It overrides the built-in generic layer heuristics (an
   empty list means "use built-ins"); patterns are matched against repository-relative POSIX paths.
   `semantic.csharp.project_namespaces` is passed to the analyzer as `--namespace-prefixes`; an empty
   list means no namespace constraint or assembly preference.
5. **TypeScript provider scope** follows the resolved `app_dir`; the neutral default `.` auto-discovers
   the nearest tsconfig program directory (depth 2). Deeply nested or multi-program repositories should
   set `app_dir` explicitly. Language subsets are extension-based, not path-prefix-based.
6. **`schema_version` is decorative** in 1.2.0. The schema pins it to `2`; a future engine that consumes
   it must define migration behaviour before this becomes load-bearing.
