# UPI Task Context Manifest

Task: **Phase 3.3-C controlled acceptance benchmark execution: verify sealed Phase 3.3-B dataset integrity, run 80 frozen-engine route evaluations across baseline 0704ab8 and candidate edb2d62 on PMO, Strategic Game, and orders-demo fixture scenarios using phase33a_harness and benchmark_scoring, score results, perform relevance adjudication, run regression checks, and produce benchmark execution report and results JSON**
Primary module: **tooling** (indexed-identifier-and-module-evidence)
Architecture snapshot: `20261203T212926-c8dffeb`
Routing confidence is **medium**. Selected files have operation-specific terms or source relationships.

## Selected source reading

| File | Role | Range(s) | Tokens | Why |
|---|---|---|---:|---|
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrderReportsController.cs` | supporting | 1-13, 16-19 | 144 | filename-match:order, filename-match:report, symbol-match:OrderReportsController, symbol-match:OrderReportsController, module-phrase-match, semantic-relations:8, module-ownership:tooling, dependency:CALLS_API_ENDPOINT via benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts (PUT /api/orders/{var}/status-reports/{var} -> UpdateReport) · UpdateReport, OrderReportsController, OrderReportsController |
| `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts` | supporting | 1-5 | 58 | filename-match:order, filename-match:report, symbol-match:useUpdateOrderReport, module-phrase-match, semantic-relations:3, module-ownership:tooling, dependency:CALLS_API_ENDPOINT via benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrderReportsController.cs (PUT /api/orders/{var}/status-reports/{var} -> UpdateReport) · useUpdateOrderReport |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs` | supporting | 1-6 | 40 | filename-match:order, filename-match:report, symbol-match:IOrderReportService, symbol-match:UpdateReportAsync, module-phrase-match, semantic-relations:14, module-ownership:tooling, dependency:CALLS_TYPED_METHOD via benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrderReportsController.cs (_orderReportService:IOrderReportService.UpdateReportAsync at line 18) · IOrderReportService, UpdateReportAsync |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs` | supporting | 1-14 | 111 | filename-match:order, filename-match:report, symbol-match:OrderReportService, symbol-match:UpdateReportAsync, module-phrase-match, semantic-relations:7, module-ownership:tooling, dependency:IMPLEMENTS_INTERFACE via benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs (OrderReportService declares IOrderReportService) · OrderReportService, UpdateReportAsync |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs` | supporting | 1-14 | 60 | filename-match:order, symbol-match:OrderRepository, module-phrase-match, semantic-relations:27, module-ownership:tooling, dependency:CALLS_TYPED_METHOD via benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs (_repository:OrderRepository.Find at line 11) · OrderRepository, Find, Save |
| `benchmarks/benchmark_scoring.py` | primary | 1-12, 30-33, 152-153, 406-448, 557-609 | 1361 | filename-match:benchmark, filename-match:scoring, symbol-match:score_scenario, symbol-match:budget_result, module-phrase-match, semantic-relations:2, module-ownership:tooling · BenchmarkInputError, _route_symbols, budget_result, score_scenario, aggregate_scores |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs` | supporting | 1-16 | 142 | filename-match:order, symbol-match:OrderPlacementService, symbol-match:OrderPlacementService, module-phrase-match, semantic-relations:5, module-ownership:tooling, dependency:SERVICE_TO_REPOSITORY via benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs (service references persistence type OrderRepository declared here (type-level dependency; invocation not resolved)) · OrderPlacementService, OrderPlacementService |
| `benchmarks/fixtures/orders-demo/frontend/src/features/orders/OrderReportPanel.tsx` | supporting | 1-10 | 92 | filename-match:order, filename-match:report, symbol-match:OrderReportPanel, module-phrase-match, module-ownership:tooling, dependency:COMPONENT_TO_HOOK via benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts (CALLS_IMPORTED_SYMBOL useUpdateOrderReport -> useUpdateOrderReport (statically-extracted)) · OrderReportPanel, save |
| `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orders.ts` | supporting | 1-9 | 66 | filename-match:order, symbol-match:usePlaceOrder, symbol-match:useUpdateOrderStatus, module-phrase-match, semantic-relations:3, module-ownership:tooling, dependency:CALLS_API_ENDPOINT via benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs (POST /api/orders -> Place) · usePlaceOrder, useUpdateOrderStatus |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs` | supporting | 1-12, 19-22, 25-28 | 200 | filename-match:order, symbol-match:OrdersController, module-phrase-match, semantic-relations:11, module-ownership:tooling, dependency:ACTION_TO_SERVICE via benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs (controller action dispatches to service/contract: CALLS_TYPED_METHOD — _orderPlacementService:IOrderPlacementService.PlaceAsync at line 21) · OrdersController, Place, UpdateStatus |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs` | supporting | 1-8 | 44 | filename-match:order, symbol-match:IOrderPlacementService, module-phrase-match, semantic-relations:10, module-ownership:tooling, dependency:CALLS_TYPED_METHOD via benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs (_orderPlacementService:IOrderPlacementService.PlaceAsync at line 21) · IOrderPlacementService, PlaceAsync |
| `benchmarks/phase33a_harness.py` | primary | 1-12, 270-343, 907-922, 1014-1022, 1038-1049 | 1465 | filename-match:harness, filename-match:phase33a, symbol-match:scenario_result_path, symbol-match:run_route, module-phrase-match, module-ownership:tooling · extract_engine, scenario_result_path, run_route, _load_scoring, collect_results |
| `benchmarks/fixtures/orders-demo/frontend/src/features/orders/components/OrderPlacementForm.tsx` | supporting | 1-11 | 103 | filename-match:order, symbol-match:OrderPlacementForm, module-phrase-match, module-ownership:tooling, dependency:COMPONENT_TO_HOOK via benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orders.ts (CALLS_IMPORTED_SYMBOL usePlaceOrder -> usePlaceOrder (statically-extracted)) · OrderPlacementForm, submit |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderStatusService.cs` | supporting | 1-6 | 40 | execution-flow-layer:service, execution-flow-evidence:{'from': 'benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs', 'relation': 'ACTION_TO_SERVICE', 'evidence': 'controller action dispatches to service/contract: CALLS_TYPED_METHOD — _orderStatusService:IOrderStatusService.UpdateStatusAsync at line 27', 'confidence': 'statically-extracted', 'symbol': 'UpdateStatusAsync'} · IOrderStatusService, UpdateStatusAsync |
| `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs` | supporting | 1-20 | 136 | execution-flow-layer:service, execution-flow-evidence:{'from': 'benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderStatusService.cs', 'relation': 'IMPLEMENTS_INTERFACE', 'evidence': 'OrderStatusService declares IOrderStatusService', 'confidence': 'source-class-declaration', 'symbol': 'OrderStatusService'} · OrderStatusService, UpdateStatusAsync, SaveChangesAsync |

## Agent handoff

- Carry forward the active request restrictions and applicable AGENTS.md instructions.
- Confirm feature rules in selected source and applicable architecture decisions before editing.
- Verify C#/.NET, TypeScript, Python, TypeScript UI behavior against its authoritative source, contract or configuration in the repository.

### Security

- For features and user actions, verify canonical permissions and matching backend and frontend checks.
- Verify effective resource scope and access boundaries against the authorization source the repository applies.

### Database

- For persistence changes, follow the repository's database and migration guidance: identify the data context or schema owner, the migration location, the runtime configuration and the target database.
- Follow repository and active request requirements for any database operation.
- Indexed evidence in `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs`

### Exclusive ownership and integration

- **frontend** owns none. Read-only handoff includes `benchmarks/fixtures/orders-demo/frontend/src/features/orders/OrderReportPanel.tsx`, `benchmarks/fixtures/orders-demo/frontend/src/features/orders/components/OrderPlacementForm.tsx`, `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts`, `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orders.ts`.
- **backend** owns none. Read-only handoff includes `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrderReportsController.cs`, `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts`, `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orders.ts`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderStatusService.cs`.
- **persistence** owns none. Read-only handoff includes `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs`.
- **module-tooling** owns `benchmarks/benchmark_scoring.py`, `benchmarks/phase33a_harness.py`. Read-only handoff includes `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderStatusService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs`, `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs`.

1. Coordinator confirms applicable rules, verifies route evidence and grants exclusive write ownership.
2. Agents trace assigned ranges in parallel and agree on shared contract changes before dependent edits.
3. Owners implement contract changes before integrating consumers. Coordinator reconciles the edits.
4. Run the authorized focused verification against the integrated change.

- `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrderReportsController.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderStatusService.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderPlacementService.cs` via IMPLEMENTS_INTERFACE
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderReportService.cs` via IMPLEMENTS_INTERFACE
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/IOrderStatusService.cs` via IMPLEMENTS_INTERFACE
- `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Persistence/Repositories/OrderRepository.cs` via CALLS_TYPED_METHOD
- `benchmarks/fixtures/orders-demo/frontend/src/features/orders/OrderReportPanel.tsx` → `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts` via CALLS_IMPORTED_SYMBOL
- `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orderReports.ts` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrderReportsController.cs` via CALLS_API_ENDPOINT
- `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orders.ts` → `benchmarks/fixtures/orders-demo/backend/src/Orders.Api/Controllers/OrdersController.cs` via CALLS_API_ENDPOINT
- `benchmarks/fixtures/orders-demo/frontend/src/features/orders/components/OrderPlacementForm.tsx` → `benchmarks/fixtures/orders-demo/frontend/src/features/orders/api/orders.ts` via CALLS_IMPORTED_SYMBOL

### Targeted discovery and scope expansion

Discovery is **optional**. Verify the missing step or trace the exact call, symbol or HTTP method and route from the selected ranges. Confirm the target in current source.

Reroute using the verified identifier or HTTP method and route, then have the coordinator add its justified ranges to the assignment and revise ownership.

Record the source path and symbol, missing relationship or requirement, candidate target and evidence, proposed owner.

### Verification and acceptance

- Trace the task's execution path through the relevant consumers, contracts and implementations.
- Confirm the outcome requested by the task with focused checks allowed by the active request.
- Report unverified requirements, evidence for any scope expansion and focused check results.

## Dependency awareness (not automatically read)

- `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs` — CALLS_TYPED_METHOD (source-call-and-member-type; _pricingService:ProductPricingService.QuoteTotal at line 21)
- `tests/upi_testkit.py` — CALLS_API_ENDPOINT (source-method-and-route-match; PUT /api/orders/{var}/status -> UpdateStatus)
- `tests/upi_testkit.py` — CALLS_TYPED_METHOD (source-call-and-member-type; service:OrderStatusService.UpdateStatusAsync at line 219)
- `tests/upi_testkit.py` — IMPLEMENTS_INTERFACE (source-class-declaration; OrderStatusService declares IOrderStatusService)

## Critical path coverage

- Not applicable to this task.

## Production reachability (static evidence)

- Static hypothesis only; runtime execution is not proven. Repository counts: entry_points=12, route_registrations=1, active_components=0, inactive_candidates=28, lazy_loaded=0, test_only=0, retired_or_duplicate=0, shared_dependencies=0.
- Inactive: `benchmarks/benchmark_scoring.py` — inferred-reference-only
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Catalog.Application/Services/ProductPricingService.cs` — imported-only-by-unreachable-files
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderPlacementService.cs` — inferred-reference-only
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderReportService.cs` — inferred-reference-only
- Inactive: `benchmarks/fixtures/orders-demo/backend/src/Orders.Application/Services/OrderStatusService.cs` — inferred-reference-only

## Budget

- Initial selected source: **4062** tokens (method varies per file)
- Requested planning budget: **16000** tokens
- Other-context allowance: **6400** tokens

The source-reading cap is enforced: selected files never exceed it. Critical-path files that do not fit are range-truncated (`budget_truncated`) or deferred (`deferred_critical_files`). The predicted number is NOT total actual task token consumption; expand scope with documented reasons only.
