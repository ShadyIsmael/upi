"""Focused K2.1 tests: incremental maintenance and storage closure.

The suite runs on the disposable neutral fixture only. It never reads or writes
this repository's dictionary and never executes a historical benchmark.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import upi_testkit as tk

upi = tk.upi
REPO_ROOT = tk.REPO_ROOT


def load_knowledge():
    spec = importlib.util.spec_from_file_location(
        "upi_knowledge_under_test_k21", REPO_ROOT / "knowledge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


knowledge = load_knowledge()

SERVICE_PATH = "backend/Orders/Application/OrderStatusService.cs"
SERVICE_CLASS = f"class:{SERVICE_PATH}#OrderStatusService"
UNCHANGED_PATH = "backend/Billing/PaymentService.cs"
UNCHANGED_CLASS = f"class:{UNCHANGED_PATH}#PaymentService"


class KnowledgeK21Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        tk.install_test_config(self.root)
        tk.write_files(self.root, tk.BASE_FILES)
        self.cfg = upi.load_config(self.root)
        upi.scan(self.root, self.cfg, force=True)
        self.dictionary = knowledge.build(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def records(self):
        return {record["id"]: record for record in self.dictionary["records"]}

    def write(self, files):
        tk.write_files(self.root, files)

    def rebuild(self):
        upi.scan(self.root, self.cfg)
        self.dictionary = knowledge.refresh(self.root)
        return self.records()

    def add_method(self):
        path = self.root / SERVICE_PATH
        path.write_text(path.read_text(encoding="utf-8").replace(
            "    private Task SaveChangesAsync()",
            "    public void Ping() { }\n\n    private Task SaveChangesAsync()"),
            encoding="utf-8")

    # ------------------------------------------------------- single change
    def test_single_file_change_updates_only_affected_records(self):
        before = self.records()
        revision_before = self.dictionary["revision"]
        self.add_method()
        after = self.rebuild()
        incremental = self.dictionary["diagnostics"]["incremental"]
        self.assertEqual(incremental["mode"], "incremental")
        self.assertEqual(incremental["reason"], "source-changes")
        self.assertEqual(incremental["affected_files"], 1)
        self.assertGreater(incremental["seeded_records"], 0)
        ping = f"method:{SERVICE_PATH}#OrderStatusService.Ping"
        self.assertIn(ping, set(after) - set(before))
        self.assertEqual(after[SERVICE_CLASS]["id"], SERVICE_CLASS)
        self.assertEqual(after[UNCHANGED_CLASS]["updated_revision"],
                         before[UNCHANGED_CLASS]["updated_revision"])
        self.assertLessEqual(after[UNCHANGED_CLASS]["updated_revision"],
                             revision_before)
        self.assertEqual(after[SERVICE_CLASS]["created_revision"],
                         before[SERVICE_CLASS]["created_revision"])
        self.assertTrue(knowledge.validate(self.root, self.dictionary)["ok"])

    def test_noop_refresh_has_no_dirty_records_or_relationships(self):
        previous = knowledge.load(self.root)
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        plan = knowledge._plan_refresh(self.root, snapshot, previous)
        self.assertEqual(plan["mode"], "incremental")
        dictionary = knowledge._assemble(
            self.root, snapshot, int(previous["revision"]) + 1, previous, plan)
        self.assertEqual(plan["dirty_records"], set())
        self.assertEqual(plan["dirty_relationships"], set())
        self.assertEqual(len(dictionary["records"]), len(previous["records"]))

    def test_unchanged_record_and_relationship_bodies_are_reused(self):
        knowledge.refresh(self.root)
        path = knowledge.dictionary_path(self.root)
        before_bytes = path.read_bytes()
        before_index = knowledge._read_index(self.root)[0]
        knowledge.refresh(self.root)
        after_bytes = path.read_bytes()
        after_index = knowledge._read_index(self.root)[0]
        for record_id, span in list(before_index["record_offsets"].items())[:25]:
            start, size = span
            self.assertEqual(before_bytes[start:start + size],
                             after_bytes[after_index["record_offsets"][record_id][0]:
                                         after_index["record_offsets"][record_id][0] + size])
        self.assertEqual(len(before_index["relationship_offsets"]),
                         len(after_index["relationship_offsets"]))

    # ------------------------------------------- identity across revisions
    def test_symbol_rename_within_file_preserves_id_incrementally(self):
        path = self.root / "backend/Orders/Persistence/OrderRepository.cs"
        path.write_text(path.read_text(encoding="utf-8").replace(
            "SaveStatusAsync", "PersistStatusAsync"), encoding="utf-8")
        records = self.rebuild()
        old_id = ("method:backend/Orders/Persistence/OrderRepository.cs"
                  "#OrderRepository.SaveStatusAsync")
        self.assertEqual(self.dictionary["diagnostics"]["incremental"]["mode"],
                         "incremental")
        self.assertIn(old_id, records)
        self.assertEqual(records[old_id]["name"], "PersistStatusAsync")
        self.assertIn("SaveStatusAsync", records[old_id]["aliases"])

    def test_deleted_file_leaves_no_dangling_relationships(self):
        (self.root / "backend/Orders/Application/OrderReportService.cs").unlink()
        records = self.rebuild()
        self.assertNotIn("file:backend/Orders/Application/OrderReportService.cs",
                         records)
        self.assertTrue(any(entry["reason"] == "source-removed"
                            for entry in self.dictionary["history"]))
        self.assertTrue(knowledge.validate(self.root, self.dictionary)["ok"])

    # ------------------------------------------------ incremental vs full
    def test_incremental_result_equals_clean_full_rebuild(self):
        self.add_method()
        incremental = self.rebuild()
        incremental_rels = {(rel["from"], rel["type"], rel["to"])
                            for rel in self.dictionary["relationships"]}
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        knowledge_dir = self.root / "docs" / "architecture" / "knowledge"
        for name in ("DICTIONARY.json", "INDEX.json", "SEARCH.json",
                     "SEARCH.jsonl", "UPDATE.json"):
            target = knowledge_dir / name
            if target.exists():
                target.unlink()
        full = knowledge.build(self.root, snapshot=snapshot)
        full_records = {record["id"]: record for record in full["records"]}
        self.assertEqual(set(incremental), set(full_records))
        fields = ("type", "name", "qualified_name", "fingerprint",
                  "content_fingerprint", "lifecycle_status", "module")
        for record_id, record in incremental.items():
            for field in fields:
                self.assertEqual(record.get(field), full_records[record_id].get(field),
                                 f"{record_id} {field}")
        self.assertEqual(
            incremental_rels,
            {(rel["from"], rel["type"], rel["to"]) for rel in full["relationships"]})
        self.assertTrue(knowledge.validate(self.root, full)["ok"])

    # ------------------------------------------------------- plan fallbacks
    def test_interrupted_journal_forces_full_rebuild(self):
        knowledge.journal_path(self.root).write_text(json.dumps(
            {"status": "applying", "revision": self.dictionary["revision"]}),
            encoding="utf-8")
        self.add_method()
        upi.scan(self.root, self.cfg)
        self.dictionary = knowledge.refresh(self.root)
        incremental = self.dictionary["diagnostics"]["incremental"]
        self.assertEqual(incremental["mode"], "full")
        self.assertEqual(incremental["reason"], "interrupted-update")

    def test_semantic_drift_outside_changed_files_forces_full_rebuild(self):
        previous = knowledge.load(self.root)
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        baseline = knowledge._plan_refresh(self.root, snapshot, previous)
        self.assertEqual(baseline["mode"], "incremental")
        snapshot["semantic_symbols"].append({
            "file": UNCHANGED_PATH, "kind": "class", "name": "PaymentService",
            "fqname": "Billing.Application.PaymentService",
            "containing": "Billing.Application", "signature": "PaymentService",
            "start_line": 3, "end_line": 9, "provider": "csharp"})
        plan = knowledge._plan_refresh(self.root, snapshot, previous)
        self.assertEqual(plan["mode"], "full")
        self.assertEqual(plan["reason"], "semantic-input-drift")
        self.assertIn(UNCHANGED_PATH, plan["drifted_files"])

    def test_semantic_change_inside_affected_file_stays_incremental(self):
        previous = knowledge.load(self.root)
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        self.add_method()
        for item in snapshot["files"]:
            if item["path"] == SERVICE_PATH:
                item["sha256"] = "0" * 64
        snapshot["semantic_symbols"].append({
            "file": SERVICE_PATH, "kind": "method", "name": "Ping",
            "fqname": "Orders.Application.OrderStatusService.Ping",
            "containing": "Orders.Application.OrderStatusService",
            "signature": "void Ping()", "start_line": 17, "end_line": 17,
            "provider": "csharp"})
        plan = knowledge._plan_refresh(self.root, snapshot, previous)
        self.assertEqual(plan["mode"], "incremental")
        self.assertEqual(plan["affected"], [SERVICE_PATH])

    # ------------------------------------------------------- search parity
    def test_fast_search_matches_dictionary_search(self):
        queries = ["OrderStatus", "payment", "api", "Update"]
        for query in queries:
            expected = knowledge.search_page(
                knowledge.load(self.root), query=query, limit=10)
            actual, _code = knowledge.run(self.root, "search", query=query, limit=10)
            self.assertEqual([item["id"] for item in actual["results"]],
                             [item["id"] for item in expected["results"]], query)
            self.assertEqual(actual["total"], expected["total"], query)
        expected = knowledge.search_page(
            knowledge.load(self.root), query=None, record_type="class", limit=10)
        actual, _code = knowledge.run(self.root, "search", query=None,
                                      record_type="class", limit=10)
        self.assertEqual([item["id"] for item in actual["results"]],
                         [item["id"] for item in expected["results"]])
        expected = knowledge.search_page(
            knowledge.load(self.root), query="order", record_type="file",
            limit=5, fields=("id", "type"), ids_only=False)
        actual, _code = knowledge.run(self.root, "search", query="order",
                                      record_type="file", limit=5,
                                      fields="id,type")
        self.assertEqual(actual["results"], expected["results"])
        ids_only, _code = knowledge.run(self.root, "search", query="order",
                                        ids_only=True)
        self.assertEqual(ids_only["ids"],
                         knowledge.search_page(
                             knowledge.load(self.root), query="order",
                             ids_only=True)["ids"])

    def test_search_sidecar_is_invalidated_by_a_dictionary_republish(self):
        first, _code = knowledge.run(self.root, "search", query="pay", limit=5)
        self.add_method()
        self.rebuild()
        second, _code = knowledge.run(self.root, "search", query="pay", limit=5)
        self.assertEqual([item["id"] for item in second["results"]],
                         [item["id"] for item in knowledge.search_page(
                             knowledge.load(self.root), query="pay", limit=5)["results"]])
        self.assertTrue(first["results"])


if __name__ == "__main__":
    unittest.main()
