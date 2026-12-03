# UPI Task Context Manifest

Task: **UPI Phase 3.3-A benchmark infrastructure recovery: implement a reproducible resumable generic harness comparing frozen baseline 0704ab8 and candidate edb2d62 engine revisions on identical real-repository snapshots; scoring for critical file recall, unique qualified symbol recall capped at 100 percent, labeled precision, directed execution-hop completeness, false confidence, false implementation-ready and readiness coverage with raw numerators and denominators; median p95 max latency, hard budget, cold index vs warm route, per-scenario persistence, resume, timeouts; isolated Python dotnet Roslyn TypeScript 5.x provider environment; real pmo and strategic-game smoke routes; scoring regression tests.**
Primary module: **config** (indexed-identifier-and-module-evidence;single-module:config)
Architecture snapshot: `20261203T140024-a774ac5`
Routing confidence is **medium**. Selected files have operation-specific terms or source relationships.

## Selected source reading

| File | Role | Range(s) | Tokens | Why |
|---|---|---|---:|---|
| `benchmarks/benchmark_scoring.py` | primary | 1-12, 139-153, 266-285, 369-405 | 1004 | filename-match:benchmark, filename-match:scoring, symbol-match:_implementation_ready, symbol-match:_readiness_coverage, module-phrase-match, semantic-relations:2, module-ownership:tooling · _qualified_identity, _route_symbols, _hop_node, _implementation_ready, _readiness_coverage |
| `semantic/csharp/Analyzer.cs` | supporting | 1-12, 41-52, 57-88, 94-105, 142-152, 156-156, 159-164, 174-181, 188-195 | 1158 | symbol-match:ContainingTypeNames, symbol-match:LookupTypeFile, semantic-relations:16, semantic-symbol-match:ContainingTypeNames, dependency:CALLS_METHOD via semantic/csharp/Program.cs (CompilationFactory.Build) · IndexTree, ContainingTypeNames, LookupTypeFile, LookupTypeFile, CompilationBundle, CompilationFactory |
| `benchmarks/fixtures/orders-demo/backend/src/Billing.Persistence/Repositories/InvoiceRepository.cs` | primary | 1-15 | 65 | filename-match:repository, symbol-match:InvoiceRepository, module-phrase-match, semantic-relations:5, module-ownership:tooling · InvoiceRepository, Find, Save |
| `benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs` | primary | 1-11 | 49 | filename-match:repository, symbol-match:ProductRepository, module-phrase-match, semantic-relations:7, module-ownership:tooling · ProductRepository, Find |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs` | primary | 1-14 | 60 | filename-match:repository, symbol-match:OrderRepository, module-phrase-match, semantic-relations:27, module-ownership:tooling · OrderRepository, Find, Save |
| `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs` | supporting | 1-12, 15-19 | 126 | dependency:SERVICE_TO_REPOSITORY via benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs (service references persistence type ProductRepository declared here (type-level dependency; invocation not resolved)) · ProductPricingService, ProductPricingService, QuoteTotal |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs` | supporting | 1-12, 18-25 | 201 | dependency:SERVICE_TO_REPOSITORY via benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs (service references persistence type OrderRepository declared here (type-level dependency; invocation not resolved)) · OrderPlacementService, OrderPlacementService, PlaceAsync |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs` | supporting | 1-14 | 111 | dependency:SERVICE_TO_REPOSITORY via benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs (service references persistence type OrderRepository declared here (type-level dependency; invocation not resolved)) · OrderReportService, UpdateReportAsync |

## Agent handoff

- Carry forward the active request restrictions and applicable AGENTS.md instructions.
- Confirm feature rules in selected source and applicable architecture decisions before editing.
- Verify Python, C#/.NET behavior against its authoritative source, contract or configuration in the repository.

### Security

- For features and user actions, verify canonical permissions and matching backend and frontend checks.
- Verify effective resource scope and access boundaries against the authorization source the repository applies.

### Database

- For persistence changes, follow the repository's database and migration guidance: identify the data context or schema owner, the migration location, the runtime configuration and the target database.
- Follow repository and active request requirements for any database operation.
- Indexed evidence in `benchmarks/fixtures/orders-demo/backend/src/Billing.Persistence/Repositories/InvoiceRepository.cs`, `benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs`

### Exclusive ownership and integration

- **persistence** owns `benchmarks/fixtures/orders-demo/backend/src/Billing.Persistence/Repositories/InvoiceRepository.cs`, `benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs`. Read-only handoff includes none.
- **module-semantic** owns none. Read-only handoff includes `semantic/csharp/Analyzer.cs`.
- **module-tooling** owns `benchmarks/benchmark_scoring.py`. Read-only handoff includes `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs`.

1. Coordinator confirms applicable rules, verifies route evidence and grants exclusive write ownership.
2. Agents trace assigned ranges in parallel and agree on shared contract changes before dependent edits.
3. Owners implement contract changes before integrating consumers. Coordinator reconciles the edits.
4. Run the authorized focused verification against the integrated change.

- `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs` via CALLS_TYPED_METHOD

### Targeted discovery and scope expansion

Discovery is **optional**. Verify the missing step or trace the exact call, symbol or HTTP method and route from the selected ranges. Confirm the target in current source.

Reroute using the verified identifier or HTTP method and route, then have the coordinator add its justified ranges to the assignment and revise ownership.

Record the source path and symbol, missing relationship or requirement, candidate target and evidence, proposed owner.

### Verification and acceptance

- Trace the task's execution path through the relevant consumers, contracts and implementations.
- Confirm the outcome requested by the task with focused checks allowed by the active request.
- Report unverified requirements, evidence for any scope expansion and focused check results.

## Dependency awareness (not automatically read)

- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs` — IMPLEMENTS_INTERFACE (source-class-declaration; OrderPlacementService declares IOrderPlacementService)
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs` — IMPLEMENTS_INTERFACE (source-class-declaration; OrderReportService declares IOrderReportService)
- `semantic/csharp/Program.cs` — CALLS_METHOD (compiler-confirmed; CompilationFactory.Build)
- `benchmarks/fixtures/orders-demo/backend/src/Billing.Application/Services/InvoiceService.cs` — CALLS_TYPED_METHOD (source-call-and-member-type; _repository:InvoiceRepository.Save at line 18)
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs` — CALLS_TYPED_METHOD (source-call-and-member-type; _repository:OrderRepository.Save at line 12)
- `semantic/csharp/SemanticAnalyzer.cs` — CALLS_TYPED_METHOD (source-call-and-member-type; _index:SourceIndex.LookupTypeFile at line 121)
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs` — SERVICE_TO_REPOSITORY (inferred; service references persistence type OrderRepository declared here (type-level dependency; invocation not resolved))
- `semantic/csharp/SemanticAnalyzer.cs` — CALLS_METHOD (compiler-confirmed; SourceIndex.LookupTypeFile)
- `semantic/csharp/SemanticAnalyzer.cs` — INJECTS_INTO (inferred; ctor param bundle: CompilationBundle)

## Critical path coverage

- Not applicable to this task.

## Production reachability (static evidence)

- Static hypothesis only; runtime execution is not proven. Repository counts: entry_points=12, route_registrations=1, active_components=0, inactive_candidates=28, lazy_loaded=0, test_only=0, retired_or_duplicate=0, shared_dependencies=0.
- Inactive: `benchmarks/benchmark_scoring.py` — inferred-reference-only
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Billing.Application/Services/InvoiceService.cs` — inferred-reference-only
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Billing.Persistence/Repositories/InvoiceRepository.cs` — imported-only-by-unreachable-files
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs` — imported-only-by-unreachable-files
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Catalog.Persistence/Repositories/ProductRepository.cs` — imported-only-by-unreachable-files

## Budget

- Initial selected source: **2774** tokens (method varies per file)
- Requested planning budget: **16000** tokens
- Other-context allowance: **6400** tokens

The source-reading cap is enforced: selected files never exceed it. Critical-path files that do not fit are range-truncated (`budget_truncated`) or deferred (`deferred_critical_files`). The predicted number is NOT total actual task token consumption; expand scope with documented reasons only.
