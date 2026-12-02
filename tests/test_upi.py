"""Neutral unit suite for the canonical UPI engine.

Coverage is equivalent to the former PMO-coupled suite but runs against a
synthetic "orders" domain and the test-only config in
``tests/fixtures/upi_config.test.json``.  The packaged default configuration at
the repository root is never read or written here.
"""
import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import upi_testkit as tk

upi = tk.upi


class UpINeutralTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        tk.install_test_config(self.root)
        tk.write_files(self.root, tk.BASE_FILES)
        self.cfg = upi.load_config(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, files):
        tk.write_files(self.root, files)

    def snapshot_paths(self):
        return [item["path"] for item in upi.read_snapshot(self.root)["files"]]

    # ------------------------------------------------------------------ init
    def test_init_is_project_scoped_and_writes_docs(self):
        indexed = upi.list_source(self.root, self.cfg)
        manifest, _stats, _updated = upi.scan(self.root, self.cfg, force=True)
        self.assertEqual(manifest["files"], len(indexed))
        snapshot = upi.current_snapshot(self.root)
        self.assertIsNotNone(snapshot)
        self.assertTrue((self.root / "docs" / "architecture" / "INDEX.md").exists())
        self.assertTrue((snapshot / "diagrams" / "system.mmd").exists())
        self.assertNotIn(".env", self.snapshot_paths())
        self.assertGreater(len(self.snapshot_paths()), 0)
        self.assertTrue(upi.validate(self.root, self.cfg)["ok"])

    def test_validate_reports_consistent_index(self):
        upi.scan(self.root, self.cfg, force=True)
        result = upi.validate(self.root, self.cfg)
        self.assertTrue(result["ok"])
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["files"], len(upi.list_source(self.root, self.cfg)))

    # ---------------------------------------------------------------- routing
    def test_router_scopes_to_primary_module_and_writes_manifest(self):
        upi.scan(self.root, self.cfg, force=True)
        result = upi.route(self.root, self.cfg, "Inspect Order Status catalog", budget=16000)
        self.assertEqual(result["primary_module"], "orders")
        self.assertTrue(result["selected_files"])
        selected = result["selected_files"]
        self.assertTrue(all(item["module"] == "orders" for item in selected), selected)
        self.assertTrue(all("billing" not in item["path"] and "catalog" not in item["path"]
                            for item in selected), selected)
        status_files = [item for item in selected if "status" in item["path"].lower()]
        self.assertTrue(status_files)
        self.assertTrue(all(any("status" in reason.lower() for reason in item["reasons"])
                            for item in status_files), status_files)
        self.assertEqual(result["planning_state"], "focused")
        self.assertFalse(result["critical_path_coverage"] or False)
        self.assertTrue((self.root / result["report_path"]).exists())

    # ---------------------------------------------------------- refresh deltas
    def test_full_and_incremental_refresh_detect_add_modify_rename_delete(self):
        upi.scan(self.root, self.cfg, force=True)

        added = "frontend/src/features/orders/components/OrderRiskBadge.tsx"
        self.put({added: "export function OrderRiskBadge() { return null; }\n"})
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertTrue(updated)
        self.assertEqual(stats["new"], 1)
        self.assertEqual(stats["deleted"], 0)
        self.assertEqual(upi.validate(self.root, self.cfg)["warnings"], [])
        self.assertIn(added, self.snapshot_paths())

        modified = self.root / "backend" / "Orders" / "Persistence" / "OrderRepository.cs"
        modified.write_text(modified.read_text(encoding="utf-8") + "\n// modified\n", encoding="utf-8")
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertTrue(updated)
        self.assertEqual(stats["changed_existing"], 1)
        self.assertEqual(stats["parsed"], 1)

        before = modified
        after = before.with_name("OrderStoreRepository.cs")
        before.rename(after)
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertTrue(updated)
        self.assertEqual(stats["deleted"], 1)
        self.assertEqual(stats["new"], 1)
        self.assertEqual(upi.validate(self.root, self.cfg)["warnings"], [])

        (self.root / "backend" / "Catalog" / "ProductService.cs").unlink()
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertTrue(updated)
        self.assertEqual(stats["deleted"], 1)
        self.assertNotIn("backend/Catalog/ProductService.cs", self.snapshot_paths())
        self.assertEqual(upi.validate(self.root, self.cfg)["warnings"], [])

    def test_unchanged_refresh_does_not_reparse_or_rebuild_graph(self):
        upi.scan(self.root, self.cfg, force=True)
        original = upi.graph_edges

        def unexpected_rebuild(*_args, **_kwargs):
            raise AssertionError("unchanged refresh must not rebuild the dependency graph")

        upi.graph_edges = unexpected_rebuild
        try:
            _m, stats, updated = upi.fresh(self.root, self.cfg)
        finally:
            upi.graph_edges = original
        self.assertFalse(updated)
        self.assertEqual(stats["parsed"], 0)

    def test_graph_version_refresh_rebuilds_relationships_without_rereading(self):
        upi.scan(self.root, self.cfg, force=True)
        snapshot = upi.current_snapshot(self.root)
        manifest_file = snapshot / "manifest.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        manifest["graph_version"] = 0
        manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertTrue(updated)
        self.assertEqual(stats["mode"], "graph-refresh")
        self.assertEqual(stats["parsed"], 0)
        self.assertTrue(upi.validate(self.root, self.cfg)["ok"])

    def test_stale_validation_and_auto_refresh_on_route(self):
        upi.scan(self.root, self.cfg, force=True)
        new_file = "frontend/src/features/orders/components/OrderAuditTrail.tsx"
        self.put({new_file: "export function OrderAuditTrail() { return null; }\n"})
        validation = upi.validate(self.root, self.cfg)
        self.assertTrue(any("Stale (new)" in warning for warning in validation["warnings"]))
        result = upi.route(self.root, self.cfg, "Inspect Order Status catalog", write=False)
        self.assertTrue(result["index_updated"])
        self.assertFalse(upi.validate(self.root, self.cfg)["warnings"])

    def test_configuration_index_change_triggers_reindex(self):
        upi.scan(self.root, self.cfg, force=True)
        expected = len(upi.list_source(self.root, self.cfg))
        self.cfg["module_aliases"]["orders"].append("epicorder")
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertTrue(updated)
        self.assertEqual(stats["parsed"], expected)

    def test_routing_only_critical_flow_change_keeps_incremental_index(self):
        upi.scan(self.root, self.cfg, force=True)
        self.cfg["critical_flows"]["order_status_update"]["title"] = "Order status save"
        _m, stats, updated = upi.fresh(self.root, self.cfg)
        self.assertFalse(updated)
        self.assertEqual(stats["parsed"], 0)

    # ------------------------------------------------------ safety / labelling
    def test_sensitive_and_generated_paths_are_excluded(self):
        paths = [
            "backend/Orders/appsettings.Development.json",
            "frontend/package-lock.json",
            "frontend/node_modules/pkg/index.js",
            "backend/Orders/bin/Debug/orders.json",
            "backend/Orders/obj/project.assets.json",
            "docs/architecture/INDEX.md",
            "tools/upi/upi_config.json",
            ".env.local",
            "backend/Orders/Credentials.json",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertFalse(upi.is_safe_file(path, self.cfg))
        self.assertTrue(upi.is_safe_file("backend/Orders/Application/OrderStatusService.cs", self.cfg))

    def test_unmatched_test_files_do_not_become_fake_modules(self):
        module, basis, confidence = upi.discover_module(
            "frontend/src/test/date-formatting.test.tsx", self.cfg)
        self.assertEqual(module, "tests")
        self.assertEqual(basis, "test-file-without-module-alias")
        self.assertEqual(confidence, "low")

    def test_token_estimates_are_labeled_and_bounded(self):
        tokens, method, approximate = upi.count_tokens("x" * 100, self.cfg)
        if approximate:
            self.assertEqual(method, "estimated:chars/3.5")
            self.assertEqual(tokens, math.ceil(100 / 3.5))
        else:
            self.assertTrue(method.startswith("tiktoken:"))
            self.assertGreater(tokens, 0)

    # --------------------------------------------------------- Arabic routing
    def test_arabic_alias_routing_and_cli_json_is_ascii(self):
        files = [{"path": "backend/Orders/Api/OrderStatusController.cs",
                  "module": "orders", "kind": "api"}]
        self.assertEqual(upi.determine_module("مراجعة الطلبات", files, self.cfg)[0], "orders")
        upi.scan(self.root, self.cfg, force=True)
        output = io.StringIO()
        with redirect_stdout(output):
            code = upi.main(["route", "--root", str(self.root),
                             "--task", "مراجعة الطلبات", "--budget", "16000", "--no-write"])
        self.assertEqual(code, 0)
        self.assertTrue(output.getvalue().isascii())
        self.assertEqual(json.loads(output.getvalue())["primary_module"], "orders")

    # ----------------------------------------------------- critical flow gates
    def test_order_status_update_golden_covers_frontend_to_persistence_and_tests(self):
        self.put(tk.STATUS_FLOW_FILES)
        upi.scan(self.root, self.cfg, force=True)
        result = upi.route(self.root, self.cfg,
                           "Fix Order Status update not saving correctly",
                           budget=16000, write=False)
        flow = result["critical_path_coverage"]
        self.assertEqual(flow["flow_id"], "order_status_update")
        self.assertEqual(flow["coverage_percent"], 100, flow)
        self.assertTrue(flow["gate"]["passed"], flow)
        self.assertEqual(flow["covered_steps"], 7)
        self.assertEqual(flow["required_steps"], 7)
        paths = {item["path"] for item in result["selected_files"]}
        self.assertEqual(paths, tk.STATUS_GOLDEN_PATHS)
        self.assertEqual(result["planning_state"], "focused-with-uncertainty")
        self.assertIn("implementation-to-contract", flow["unconfirmed_relationships"])
        self.assertTrue(all(item["status"] == "covered" for item in flow["relationships"]), flow)
        self.assertTrue(all("billing" not in path and "catalog" not in path for path in paths))
        by_relation = {item["id"]: item for item in flow["relationships"]}
        self.assertEqual(by_relation["handler-to-client"]["evidence"], ["useUpdateOrderStatus"])
        self.assertEqual(by_relation["client-to-endpoint"]["evidence"],
                         ["PUT /api/orders/{var}/status -> UpdateStatus"])
        self.assertTrue(any(
            edge["relation"] == "CALLS_TYPED_METHOD"
            and edge["from"].endswith("OrderStatusController.cs")
            and edge["from_symbol"] == "UpdateStatus"
            and edge["to_symbol"] == "UpdateStatusAsync"
            for edge in upi.read_snapshot(self.root)["edges"]))

    def test_order_report_update_golden_is_distinct_and_does_not_select_status_flow(self):
        self.put(tk.REPORT_FLOW_FILES)
        upi.scan(self.root, self.cfg, force=True)
        result = upi.route(self.root, self.cfg,
                           "Fix Order Status Report update not saving correctly",
                           budget=16000, write=False)
        flow = result["critical_path_coverage"]
        self.assertEqual(flow["flow_id"], "order_report_update")
        self.assertEqual(flow["coverage_percent"], 100, flow)
        self.assertTrue(flow["gate"]["passed"], flow)
        self.assertEqual(flow["covered_steps"], 7)
        paths = {item["path"] for item in result["selected_files"]}
        self.assertEqual(paths, tk.REPORT_GOLDEN_PATHS)
        self.assertNotIn("frontend/src/features/orders/components/OrderStatusForm.tsx", paths)
        self.assertNotIn("backend/Orders/Application/OrderStatusService.cs", paths)
        by_relation = {item["id"]: item for item in flow["relationships"]}
        self.assertEqual(
            by_relation["client-to-endpoint"]["evidence"],
            ["PUT /api/orders/{var}/status-reports/{var} -> UpdateReport"])
        self.assertFalse(by_relation["handler-to-client"]["uncertain"])
        self.assertTrue(by_relation["implementation-to-contract"]["uncertain"])
        self.assertIn("implementation-to-contract", flow["unconfirmed_relationships"])
        self.assertEqual(result["planning_state"], "focused-with-uncertainty")

    def test_critical_path_gate_blocks_missing_service_implementation(self):
        self.put(tk.STATUS_FLOW_FILES)
        (self.root / "backend/Orders/Application/OrderStatusService.cs").unlink()
        upi.scan(self.root, self.cfg, force=True)
        result = upi.route(self.root, self.cfg, "Fix Order Status update not saved",
                           budget=16000, write=False)
        flow = result["critical_path_coverage"]
        self.assertEqual(flow["flow_id"], "order_status_update")
        self.assertFalse(flow["gate"]["passed"])
        self.assertTrue(flow["gate"]["blocks_completion"])
        self.assertIn("service-implementation", flow["missing_steps"])
        self.assertIn("persistence", flow["missing_steps"])
        self.assertEqual(result["planning_state"], "critical-path-incomplete")

    def test_critical_path_gate_blocks_missing_relationship(self):
        self.put(tk.REPORT_FLOW_FILES)
        target = self.root / "frontend/src/features/orders/OrderReportTabs.tsx"
        source = target.read_text(encoding="utf-8")
        target.write_text(
            source.replace('import { useUpdateOrderReport } from "./api/orderReports";',
                           "const unrelated = true;"),
            encoding="utf-8")
        upi.scan(self.root, self.cfg, force=True)
        result = upi.route(self.root, self.cfg,
                           "Fix Order Status Report update not saved",
                           budget=16000, write=False)
        flow = result["critical_path_coverage"]
        self.assertFalse(flow["gate"]["passed"])
        self.assertIn("handler-to-client", flow["missing_relationships"])
        self.assertEqual(result["planning_state"], "critical-path-incomplete")

    # --------------------------------------------------------- graph evidence
    def test_framework_edges_and_imports_are_explicitly_labeled(self):
        self.put({
            "backend/Orders/Domain/OrderRecord.cs":
                "namespace Orders.Domain;\npublic class OrderRecord {}\n",
            "backend/Orders/Persistence/OrdersDbContext.cs":
                "namespace Orders.Persistence;\npublic class OrdersDbContext { DbSet<OrderRecord> Orders; }\n",
            "backend/Orders/Api/OrdersController.cs":
                '[Route("api/orders")]\npublic class OrdersController { [HttpGet("summary")] public bool GetSummary() { return true; } }\n',
            "frontend/src/features/orders/OrderSummary.ts":
                "export const summary = () => fetch('/api/orders/summary');\n",
        })
        upi.scan(self.root, self.cfg, force=True)
        edges = upi.read_snapshot(self.root)["edges"]
        self.assertTrue(any(edge["relation"] == "IMPORTS"
                            and edge["confidence"] == "verified-static-import"
                            for edge in edges))
        self.assertTrue(any(edge["relation"] == "PERSISTS_ENTITY"
                            and edge["confidence"].startswith("inferred")
                            for edge in edges))
        self.assertTrue(any(edge["relation"] == "CALLS_API_ROUTE"
                            and edge["confidence"].startswith("inferred")
                            for edge in edges))


if __name__ == "__main__":
    unittest.main()
