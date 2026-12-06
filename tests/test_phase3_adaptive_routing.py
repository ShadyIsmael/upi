"""Phase-3 adaptive routing regression tests.

These cover the Agent 1 symbol-discovery, Agent 2 evidence-based ranking,
Agent 3 adaptive execution-path discovery and confidence-calibration helpers
as pure functions over synthetic fixtures. No benchmark vocabulary is used.
"""
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

import upi

FILES = [
    {"path": "backend/Orders/Application/OrderStatusService.cs",
     "module": "orders", "kind": "service"},
    {"path": "backend/Orders/Persistence/OrderRepository.cs",
     "module": "orders", "kind": "persistence"},
    {"path": "backend/Orders/Api/OrderStatusController.cs",
     "module": "orders", "kind": "controller"},
    {"path": "backend/Orders/Api/OrderStatusController.g.cs",
     "module": "orders", "kind": "source"},
    {"path": "backend/Billing/PaymentService.cs",
     "module": "billing", "kind": "service"},
    {"path": "frontend/src/features/orders/components/OrderStatusPanel.tsx",
     "module": "orders", "kind": "ui"},
]

SYMBOLS = {
    "backend/Orders/Application/OrderStatusService.cs": [
        {"name": "OrderStatusService", "kind": "class", "start_line": 1, "end_line": 12},
        {"name": "UpdateStatusAsync", "kind": "function", "start_line": 5, "end_line": 9},
        {"name": "SaveChangesAsync", "kind": "function", "start_line": 10, "end_line": 12},
    ],
    "backend/Orders/Persistence/OrderRepository.cs": [
        {"name": "OrderRepository", "kind": "class", "start_line": 1, "end_line": 8},
        {"name": "SaveStatusAsync", "kind": "function", "start_line": 3, "end_line": 6},
    ],
    "backend/Orders/Api/OrderStatusController.cs": [
        {"name": "OrderStatusController", "kind": "class", "start_line": 1, "end_line": 14},
        {"name": "UpdateStatus", "kind": "function", "start_line": 8, "end_line": 11},
    ],
    "backend/Orders/Api/OrderStatusController.g.cs": [
        {"name": "OrderStatusController", "kind": "class", "start_line": 1, "end_line": 14},
    ],
    "backend/Billing/PaymentService.cs": [
        {"name": "PaymentService", "kind": "class", "start_line": 1, "end_line": 6},
        {"name": "SettlePayment", "kind": "function", "start_line": 3, "end_line": 5},
    ],
    "frontend/src/features/orders/components/OrderStatusPanel.tsx": [
        {"name": "OrderStatusPanel", "kind": "function", "start_line": 1, "end_line": 5},
    ],
}

CFG = {
    "module_aliases": {
        "orders": ["order", "orders-module"],
        "billing": ["bill", "billing-module"],
    },
    "shared_path_markers": ["shared", "infrastructure"],
    "discovery": {
        "enabled": True,
        "max_iterations": 3,
        "max_expansion_files": 12,
        "max_cross_module_hops": 4,
        "initial_seed_symbol_limit": 8,
    },
    "ranking": {
        "enabled": True,
        "reachability_active_bonus": 20.0,
        "compiler_confirmed_weight": 18.0,
        "statically_extracted_weight": 14.0,
        "inferred_weight": 9.0,
        "semantic_relation_weight": 24.0,
        "module_ownership_bonus": 12.0,
        "generated_artefact_penalty": 14.0,
        "test_file_penalty": 8.0,
        "shared_infrastructure_bonus": 7.0,
    },
}

EMPTY_REACH = {
    "schema": "upi-reachability/1",
    "active_components": [],
    "inactive_candidates": [],
    "shared_dependencies": [],
    "lazy_loaded": [],
}


class Phase3Agent1DiscoveryTest(unittest.TestCase):
    def test_discover_symbols_exact_entity_dominates(self):
        result = upi.discover_symbols("Update order status", FILES, SYMBOLS, CFG)
        # OrderStatusService carries the exact entity "order"/"status" and the
        # exact operation "update"/"status"; it should rank highest.
        top_path = next(iter(result))
        self.assertEqual(top_path, "backend/Orders/Application/OrderStatusService.cs")
        hits = result[top_path]
        names = {h[0] for h in hits}
        self.assertIn("OrderStatusService", names)
        self.assertIn("UpdateStatusAsync", names)
        # Every entry carries (name, score, reasons, source_class).
        for name, score, reasons, cls in hits:
            self.assertGreater(score, 0)
            self.assertIsInstance(reasons, list)
            self.assertIn(cls, {"implementation", "test", "documentation",
                                "generated", "shared-dependency"})

    def test_discover_symbols_generated_not_above_implementation(self):
        result = upi.discover_symbols("OrderStatusController", FILES, SYMBOLS, CFG)
        gen_path = "backend/Orders/Api/OrderStatusController.g.cs"
        impl_path = "backend/Orders/Api/OrderStatusController.cs"
        self.assertIn(gen_path, result)
        self.assertIn(impl_path, result)
        gen_best = max(h[1] for h in result[gen_path])
        impl_best = max(h[1] for h in result[impl_path])
        # The generated artefact carries the same name match but is classified
        # generated; implementation should not rank strictly below it on name.
        self.assertGreaterEqual(impl_best, gen_best)

    def test_discover_symbols_empty_when_no_match(self):
        result = upi.discover_symbols("unrelated frobnicate nothing", FILES, SYMBOLS, CFG)
        self.assertEqual(result, {})

    def test_interpret_task_intent_shape(self):
        info = upi.interpret_task_intent("Approve an order endpoint",
                                         FILES, SYMBOLS, CFG)
        self.assertIn("approve", info["action_terms"])
        self.assertIn("order", info["entity_terms"])
        self.assertIn("endpoint", info["operation_terms"])
        self.assertIsInstance(info["symbol_discovery"], dict)
        self.assertGreaterEqual(info["discovered_file_count"], 0)

    def test_operation_aware_lexical_match_operation_terms(self):
        scored = upi.operation_aware_lexical_match("Add a sync endpoint for orders",
                                                   FILES, CFG)
        self.assertIsInstance(scored, list)
        # A file whose name/stem carries "order" should appear.
        paths = [p for _, p, _, _ in scored]
        self.assertTrue(any("OrderStatus" in p for p in paths))
        for score, path, reasons, kind in scored:
            self.assertGreater(score, 0)
            self.assertIsInstance(reasons, list)

    def test_compound_task_modules_single_and_multi(self):
        cfg_multi = dict(CFG)
        cfg_multi["module_aliases"] = {
            "orders": ["order"],
            "billing": ["bill", "payment"],
        }
        modules, reasons = upi.compound_task_modules(
            "Update order status and settle payment", FILES, cfg_multi)
        self.assertEqual(modules, ["billing", "orders"])
        self.assertTrue(any("compound-module" in r for r in reasons))

        modules2, reasons2 = upi.compound_task_modules(
            "Update order status", FILES, CFG)
        self.assertEqual(modules2, ["orders"])
        self.assertTrue(any("single-module" in r for r in reasons2))

    def test_alternative_seed_discovery_returns_adjacent(self):
        primary = ["backend/Orders/Application/OrderStatusService.cs"]
        edges = [
            {"from": "backend/Orders/Application/OrderStatusService.cs",
             "to": "backend/Orders/Persistence/OrderRepository.cs",
             "relation": "CALLS_IMPORTED_SYMBOL"},
            {"from": "backend/Billing/PaymentService.cs",
             "to": "backend/Orders/Application/OrderStatusService.cs",
             "relation": "CALLS_API_ENDPOINT"},
        ]
        lookup = {f["path"]: f for f in FILES}
        cands = upi.alternative_seed_discovery(
            "Save order status", FILES, SYMBOLS, edges, lookup, CFG, primary)
        self.assertIsInstance(cands, list)
        # OrderRepository is adjacent to the primary service.
        paths = [c[1]["path"] for c in cands]
        self.assertIn("backend/Orders/Persistence/OrderRepository.cs", paths)


class Phase3Agent2RankingTest(unittest.TestCase):
    def test_rank_route_files_reachability_active_bonus(self):
        reach = dict(EMPTY_REACH)
        reach["active_components"] = [
            {"path": "backend/Orders/Application/OrderStatusService.cs",
             "implementation_status": "rendered", "reason": "rendered-by-active",
             "conditional": False},
        ]
        ranked, anchors, module, reason = upi.rank_route_files(
            "Update order status", FILES, SYMBOLS, CFG,
            reachability_payload=reach, semantic_edges=[])
        self.assertTrue(ranked)
        top = ranked[0]
        reasons = top[2]
        self.assertIn("reachability:active-rendered", reasons)
        self.assertEqual(module, "orders")

    def test_rank_route_files_generated_penalty(self):
        reach = dict(EMPTY_REACH)
        reach["active_components"] = [
            {"path": "backend/Orders/Api/OrderStatusController.g.cs",
             "implementation_status": "rendered", "reason": "rendered-by-active"},
            {"path": "backend/Orders/Api/OrderStatusController.cs",
             "implementation_status": "rendered", "reason": "rendered-by-active"},
        ]
        ranked, _a, _m, _r = upi.rank_route_files(
            "OrderStatusController", FILES, SYMBOLS, CFG,
            reachability_payload=reach, semantic_edges=[])
        gen = next((r for r in ranked if r[1]["path"].endswith(".g.cs")), None)
        impl = next((r for r in ranked if r[1]["path"].endswith(".cs")
                     and not r[1]["path"].endswith(".g.cs")), None)
        self.assertIsNotNone(gen)
        self.assertIsNotNone(impl)
        # Same name match; generated should be discounted relative to impl.
        self.assertGreaterEqual(impl[0], gen[0])


class Phase3Agent3AdaptiveDiscoveryTest(unittest.TestCase):
    def test_adaptive_discover_returns_calibrated_shape(self):
        ranked = [(100.0, FILES[0], ["seed"])]
        edges = [
            {"from": FILES[0]["path"], "to": FILES[1]["path"],
             "relation": "CALLS_IMPORTED_SYMBOL", "confidence": "compiler-confirmed"},
        ]
        result = upi.adaptive_discover(
            "Update order status", ranked, {}, FILES, SYMBOLS, edges,
            reachability_payload=EMPTY_REACH, cfg=CFG,
            max_files=10, max_depth=3)
        self.assertIn("files", result)
        self.assertIn("layers", result)
        self.assertIn("confidence", result)
        self.assertIn(result["confidence"], {"low", "medium", "high"})
        self.assertIn("iterations", result)
        self.assertIn("converged", result)
        self.assertGreaterEqual(result["iterations"], 1)
        if result["files"]:
            self.assertIn("reachability_tags", result["files"][0])

    def test_adaptive_discover_disabled_falls_back(self):
        cfg_off = dict(CFG)
        cfg_off["discovery"] = dict(CFG["discovery"], enabled=False)
        ranked = [(100.0, FILES[0], ["seed"])]
        result = upi.adaptive_discover(
            "Update order status", ranked, {}, FILES, SYMBOLS, [],
            reachability_payload=EMPTY_REACH, cfg=cfg_off,
            max_files=10, max_depth=3)
        self.assertEqual(result["iterations"], 1)
        self.assertTrue(result["converged"])


class Phase31BudgetAndReadinessTest(unittest.TestCase):
    def test_layer_budget_plan_is_deterministic_and_respects_tiny_caps(self):
        layers = ["frontend_entry", "api_client", "http_endpoint",
                  "service_operation", "persistence", "contract", "support"]
        for cap in (0, 50, 400, 2400, 9600):
            first = upi._layer_budget_plan(layers, cap)
            second = upi._layer_budget_plan(layers, cap)
            self.assertEqual(first, second)
            self.assertEqual(set(first), set(layers))
            self.assertLessEqual(sum(first.values()), cap)
            self.assertTrue(all(value >= 0 for value in first.values()))

    def test_fit_ranges_to_budget_is_repeatable_and_hard_capped(self):
        def deterministic_cost(_root, _file, ranges, _cfg):
            line_count = sum(end - start + 1 for start, end in ranges)
            return line_count * 10, "unit-test", False

        file = {"path": "large-source.cs", "lines": 60}
        ranges = [[1, 15], [30, 45]]
        with patch.object(upi, "token_cost_for_ranges", side_effect=deterministic_cost):
            first = upi.fit_ranges_to_budget(Path("."), file, ranges, 100, {})
            second = upi.fit_ranges_to_budget(Path("."), file, ranges, 100, {})

        self.assertIsNotNone(first)
        self.assertEqual(first, second)
        self.assertTrue(first[4])
        self.assertLessEqual(first[1], 100)
        self.assertTrue(all(1 <= start <= end <= file["lines"]
                            for start, end in first[0]))

    def test_declaration_ranges_merge_overlaps_and_keep_contract_prefix(self):
        ranges = upi._declaration_preserve_ranges(
            {"lines": 48}, [[8, 18], [16, 23], [31, 34], [33, 36]])
        self.assertEqual(ranges, [[1, 23], [31, 36]])

    def test_task_focused_ranges_deduplicate_overlapping_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = "large_service.py"
            lines = [f"line {number}: ordinary implementation detail"
                     for number in range(1, 61)]
            lines[29] = "line 30: payment approval validates the requested status"
            lines[31] = "line 32: payment approval persists the status update"
            (root / path).write_text("\n".join(lines) + "\n", encoding="utf-8")
            file = {"path": path, "lines": len(lines), "tokens": 999,
                    "token_method": "test", "approximate": False}

            result = upi.task_focused_ranges(
                root, file, [[1, 60]], ["payment", "approval"], 1000, {})

        self.assertIsNotNone(result)
        ranges, cost, _method, _approximate, truncated = result
        self.assertLessEqual(cost, 1000)
        self.assertTrue(truncated)
        self.assertEqual(ranges, sorted(ranges))
        self.assertTrue(all(left[1] + 1 < right[0]
                            for left, right in zip(ranges, ranges[1:])))

    def test_continuation_exposes_deferred_evidence_and_recovery(self):
        deferred_files = ["backend/Orders/Api/OrderController.cs"]
        deferred_symbols = [{"path": "frontend/api/orders.ts",
                             "symbols": ["saveOrder", "fetchOrder"],
                             "reason": "critical-range-budget-truncated"}]

        continuation = upi._continuation_plan(
            deferred_files, deferred_symbols, source_cap=100, source_est=100)

        self.assertTrue(continuation["budget_exhausted"])
        self.assertEqual(continuation["deferred_critical_files"], deferred_files)
        self.assertEqual(continuation["deferred_symbols"], deferred_symbols)
        self.assertGreater(continuation["estimated_remaining_tokens"], 0)
        self.assertTrue(continuation["recovery"])

    def test_incomplete_execution_path_cannot_be_implementation_ready(self):
        result = upi._calibrate_readiness(
            "Update order status", None,
            {"status": "provisional", "required_layers": ["frontend_entry",
             "api_client", "http_endpoint", "service_operation", "persistence"],
             "observed_layers": ["frontend_entry"],
             "missing_layers": ["api_client", "http_endpoint", "service_operation",
                                "persistence"], "confirmed_dependency_count": 1},
            {"selected_evidence": {"active_components": [],
                                    "inactive_candidates": [{"path": "retired/Panel.tsx"}]}},
            {"providers_configured": ["csharp"], "providers_operational": [],
             "semantic_edges_used": 0, "coverage": {"coverage_percent": 0},
             "unresolved_classification": {"total": 1}},
            ["backend/Orders/Api/OrderController.cs"], [], [],
            {"level": "high"})

        self.assertFalse(result["implementation_ready"])
        self.assertEqual(result["implementation"]["score"], 0.0)
        self.assertIn("execution_path", result)
        self.assertIn("execution-path-incomplete", result["implementation"]["reasons"])
        self.assertIsInstance(result["false_positive_readiness"], bool)
        self.assertIsInstance(result["false_negative_readiness"], bool)
        self.assertGreaterEqual(result["readiness_coverage"], 0.0)
        self.assertLessEqual(result["readiness_coverage"], 1.0)

    def test_complete_high_evidence_route_can_be_implementation_ready(self):
        result = upi._calibrate_readiness(
            "Update order status", None,
            {"status": "verified-static-flow", "required_layers": ["api_client",
             "http_endpoint", "service_operation", "persistence"],
             "observed_layers": ["api_client", "http_endpoint", "service_operation",
                                 "persistence"], "missing_layers": [],
             "confirmed_dependency_count": 4},
            {"selected_evidence": {"active_components": [{"path": "OrderPanel.tsx"}],
                                    "inactive_candidates": []}},
            {"providers_configured": ["csharp"], "providers_operational": ["csharp"],
             "semantic_edges_used": 5, "coverage": {"coverage_percent": 80},
             "unresolved_classification": {"total": 0}},
            [], [], [{"role": "verification",
                      "reasons": ["explicit-symbol-match:UpdateStatus"]}],
            {"level": "high"})

        for dimension in ("retrieval", "execution_path", "implementation", "verification"):
            self.assertIn(dimension, result)
            self.assertGreaterEqual(result[dimension]["score"], 0.0)
            self.assertLessEqual(result[dimension]["score"], 1.0)
        self.assertGreaterEqual(result["retrieval"]["score"], 0.8)
        self.assertGreaterEqual(result["execution_path"]["score"], 0.8)
        self.assertTrue(result["implementation_ready"])
        self.assertFalse(result["false_positive_readiness"])
        self.assertFalse(result["false_negative_readiness"])

    def test_missing_execution_layer_blocks_readiness_even_when_status_says_verified(self):
        result = upi._calibrate_readiness(
            "Update order status", None,
            {"status": "verified-static-flow", "required_layers": ["api_client",
             "http_endpoint", "service_operation", "persistence"],
             "observed_layers": ["api_client", "http_endpoint", "service_operation"],
             "missing_layers": ["persistence"], "confirmed_dependency_count": 3},
            {"selected_evidence": {"active_components": [{"path": "OrderPanel.tsx"}],
                                    "inactive_candidates": []}},
            {"providers_operational": ["csharp"], "semantic_edges_used": 5,
             "coverage": {"coverage_percent": 80}, "unresolved_dependencies": []},
            [], [], [{"path": "OrderPanel.tsx", "role": "primary"}],
            {"level": "high"})

        self.assertFalse(result["implementation_ready"])
        self.assertIn("execution-path-incomplete", result["implementation"]["reasons"])
        self.assertIn("persistence", result["execution_path"]["missing"])

    def test_readiness_coverage_is_zero_without_assessable_evidence(self):
        result = upi._calibrate_readiness(
            "Review an unknown change", None, {"status": "unassessed"},
            {"selected_evidence": {}}, {}, [], [], [], None)

        self.assertEqual(result["readiness_coverage"], 0.0)
        self.assertEqual(result["readiness_coverage_dimensions"], {
            "retrieval": False, "execution_path": False,
            "implementation": False, "verification": False,
        })
        self.assertFalse(result["implementation_ready"])


if __name__ == "__main__":
    unittest.main()
