"""Phase-3 adaptive routing regression tests.

These cover the Agent 1 symbol-discovery, Agent 2 evidence-based ranking,
Agent 3 adaptive execution-path discovery and confidence-calibration helpers
as pure functions over synthetic fixtures. No benchmark vocabulary is used.
"""
import unittest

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


if __name__ == "__main__":
    unittest.main()
