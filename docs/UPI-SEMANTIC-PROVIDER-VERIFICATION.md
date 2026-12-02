# UPI Semantic Provider Verification — Phase 2

**Scope:** C# (Roslyn) and TypeScript (compiler API) providers in engine 1.3.0.
**Verdict:** C# provider **verified by real build and execution**; TypeScript provider **verified as correctly degraded on this host**, execution not possible (no local `typescript` package).
**Machine-readable data:** `docs/UPI-PHASE2-VERIFICATION-RESULTS.json` → `providers`.

---

## 1. Host and prerequisites

| Item | Value |
|---|---|
| OS | Windows 10.0.26300 (x64) |
| Python | 3.12.14 (`C:/Users/shady/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe`; bare `python` is a Store stub) |
| .NET SDK | 11.0.100 (targets `net10.0`) |
| Node | 24.18.0 |
| NuGet | one-time restore of `Microsoft.CodeAnalysis.CSharp` 4.14.0 succeeded |
| `typescript` package in analysed tree | absent |

## 2. C# provider — executed

Evidence (canonical snapshot `20261202T220510-28c1c3a`, manifest `semantic.providers.csharp`):

- `status: operational`, `operational_reported: true`, `last_executed: 2026-12-02T22:03:26+00:00`, `provider_version: 1.3.0`.
- `records_cached 21`, `records_fresh 21`, `records_stale 0`, `records_orphaned 0`, `records_incompatible 0`, `records_legacy 0`.
- Coverage 21/21 eligible C# files (100 %).
- 69 semantic edges: 66 `compiler-confirmed`, 3 `inferred`. The merged graph's relation mix (semantic plus heuristic, 263 edges) includes `CALLS_METHOD` 66, `CALLS_TYPED_METHOD` 16, `CALLS_API_ROUTE` 13, `CALLS_API_ENDPOINT` 7, `ACTION_TO_SERVICE` 6, `IMPLEMENTS_INTERFACE` 5, `ENDPOINT_TO_ACTION` 3, `COMPONENT_TO_HOOK` 3, `CALLS_IMPORTED_SYMBOL` 3.

Independent verification (separate agent run, same host): a clean build executed the analyser and produced 69 edges, 66 compiler-confirmed, 3 records for its fixture; when the driver was pointed at an absent `dotnet`, the manifest degraded with `degradation.kind = dotnet-missing` and zero edges; on recovery the same 69 edges returned. This is the fixed SEM-01 defect: the provider is not merely configured, it runs, and its absence is diagnostic rather than silent.

## 3. TypeScript provider — correctly degraded

Manifest `semantic.providers.typescript`:

- `status: installed`, `installed: true`, `available: false`, `operational: false`, `previously_executed: false`.
- `reason: "typescript package not installed under the app dir or repo root"`.
- `degradation: {degraded: true, kind: "typescript-missing", remediation: "install the app's own typescript 5.x dependency"}`.
- Coverage 0/9 eligible TS files; zero TS edges; the provider is absent from `providers_available`.

The negative path is itself verified: the provider probes the analysed application's own package, distinguishes installed-tool from available-dependency, and does not claim semantic coverage it cannot produce. On a project that installs `typescript` and sets a real `app_dir`, the analyser (`semantic/typescript/analyze.mjs`, invoked with the local `node`) produces records normally; that positive path was not exercised in this workspace because no such target exists here.

## 4. Lifecycle contract

| Field | Meaning | Source |
|---|---|---|
| `installed` | provider driver/runtime present | `provider_status()` probe (`dotnet --version`, `node --version`), driver files |
| `available` | analysis can run for this tree (tool + target package) | probe + target checks |
| `operational` | provider reported success in the last scan | provider-reported status, not configuration |
| `previously_executed` | a successful run is recorded in the cache | record metadata |
| `providers_available` | operational providers only | loaded fresh records + reported status (`availability_basis: provider-status`) |

`providers_configured`, `providers_installed`, `providers_operational` and `providers_previously_executed` are published separately in the manifest so an operator can distinguish "disabled by policy" from "broken" from "not installed".

## 5. Fingerprints and cache invalidation

A provider's validity is a content fingerprint over: driver/analyser bytes, `PROVIDER_VERSION`, and the analysis-relevant configuration subset. Runtime paths (`dotnet`, `node`, `cache_dir`, `batch_size`, `timeout_seconds`) are excluded — changing them never invalidates records. Changing `project`, `app_dir`, `tsconfig`, `project_namespaces` or enablement invalidates only that provider.

Post-scan cache audit (`audit_semantic_cache`) classifies and purges: stale (sha mismatch), orphaned (source deleted), incompatible (provider version / schema), legacy, invalid-JSON; fresh records are kept and missing ones are backfilled. Verified by `tests/test_phase2_index_integrity.py` (10 tests) and `tests/test_phase2_providers.py` (13 tests), including that a fresh record for an unavailable provider survives and that an orphaned record for a deleted source is removed.

## 6. Unresolved facts

Unresolved output is classified by root cause before it reaches the operator:

`external-dependency`, `dynamic-reference`, `unsupported-syntax`, `analyzer-limitation`, `missing-symbol`, `stale-data`, `genuine-defect`, `unclassified` — plus `stale_records` count. Canonical repository: 18 unresolved, all `external-dependency` (`partial-compilation`: fixture `.cs` files with no containing `.csproj`). Classification never converts an unresolved fact into an edge.

## 7. Residuals

- SEM-02: TS edges require the analysed application's own `typescript` package; not present here.
- SEM-03: an unchanged file's record is not re-analysed when only its dependencies changed (content-keyed cache); invalidation covers deletion, rename, version, schema and config changes, not dependency shadowing.
- SEM-04: partial compilations reduce resolved edges; now visible as classified unresolved facts.
- tiktoken absent → token counts are `estimated:chars/3.5`.
