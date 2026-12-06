"""Focused K1 knowledge-dictionary tests on a disposable neutral fixture.

These tests never read or write the repository's own dictionary, and they do not
execute any historical benchmark. They verify the knowledge-validation contract:
stable IDs, typed relationships, query behaviour, engineering-memory lifecycle,
stale detection, incremental maintenance and evidence protection.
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
        "upi_knowledge_under_test", REPO_ROOT / "knowledge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


knowledge = load_knowledge()

REPORT_PATH = "docs/reports/order-status-topic.md"
DECISION_PATH = "docs/decisions/order-status-decision.md"
SCOPE_STEM = "20260101T000000-order-status-history-abcdef"
EXTRA_FILES = {
    "backend/Orders/Bootstrap/Bootstrapper.cs": """namespace Orders.Bootstrap;

public class Bootstrapper
{
    public object Build()
    {
        var repository = new OrderRepository();
        return repository;
    }
}
""",
    "docs/reports/order-status-topic.md": """# Order status transition

Canonical report for the order status transition topic.
""",
    "docs/decisions/order-status-decision.md": """# Decision: keep the status PUT endpoint

Approved decision for the order status transition topic.
""",
    f"docs/architecture/task-scopes/{SCOPE_STEM}.json": json.dumps({
        "task": "order status transition historical audit",
        "report_path": f"docs/architecture/task-scopes/{SCOPE_STEM}.md",
        "selected_files": [
            {"path": "backend/Orders/Api/OrderStatusController.cs", "symbols": []}
        ],
    }),
    f"docs/architecture/task-scopes/{SCOPE_STEM}.md": "# Order status transition audit\n",
}


class KnowledgeK1Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        tk.install_test_config(self.root)
        tk.write_files(self.root, tk.BASE_FILES)
        tk.write_files(self.root, EXTRA_FILES)
        self.cfg = upi.load_config(self.root)
        upi.scan(self.root, self.cfg, force=True)
        self.dictionary = knowledge.build(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def records(self):
        return {record["id"]: record for record in self.dictionary["records"]}

    def rebuild(self):
        upi.scan(self.root, self.cfg)
        self.dictionary = knowledge.refresh(self.root)
        return self.records()

    def write(self, files):
        tk.write_files(self.root, files)

    # ------------------------------------------------------------- indexing
    def test_indexes_files_types_members_and_static_objects(self):
        records = self.records()
        self.assertIn("file:backend/Orders/Api/OrderStatusController.cs", records)
        self.assertIn("class:backend/Orders/Api/OrderStatusController.cs#OrderStatusController",
                      records)
        self.assertIn("method:backend/Orders/Api/OrderStatusController.cs#OrderStatusController.UpdateStatus",
                      records)
        self.assertIn("field:backend/Orders/Api/OrderStatusController.cs#OrderStatusController._orderStatusService",
                      records)
        self.assertIn("interface:backend/Orders/Application/IOrderStatusService.cs#IOrderStatusService",
                      records)
        self.assertIn("namespace:Orders.Api", records)
        self.assertIn("module:orders", records)
        objects = [record for record in records.values() if record["type"] == "object"]
        self.assertTrue(objects, "expected a statically identifiable object declaration")
        object_record = next(record for record in objects
                             if record.get("type_name") == "OrderRepository")
        self.assertEqual(object_record["instance_kind"], "static-declaration")
        self.assertIn("instantiates", {rel["type"] for rel in self.dictionary["relationships"]
                                       if rel["from"] == object_record["id"]})
        for record in records.values():
            self.assertNotIn("content", record)
            self.assertNotIn("snippet", record)
            cap = knowledge.DESC_CAP[record["type"]]
            self.assertLessEqual(len(record["description"].split()), cap, record["id"])

    def test_parameters_from_compiler_signature(self):
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        path = "backend/Orders/Application/OrderStatusService.cs"
        snapshot["semantic_symbols"].extend([
            {"file": path, "kind": "class", "name": "OrderStatusService",
             "fqname": "Orders.Application.OrderStatusService",
             "containing": "Orders.Application", "signature": "OrderStatusService",
             "start_line": 5, "end_line": 21, "provider": "csharp"},
            {"file": path, "kind": "method", "name": "UpdateStatusAsync",
             "fqname": "Orders.Application.OrderStatusService.UpdateStatusAsync",
             "containing": "Orders.Application.OrderStatusService",
             "signature": "Task UpdateStatusAsync(Guid id, Guid statusId)",
             "start_line": 11, "end_line": 15, "provider": "csharp"},
        ])
        dictionary = knowledge.build(self.root, snapshot=snapshot)
        records = {record["id"]: record for record in dictionary["records"]}
        method_id = "method:backend/Orders/Application/OrderStatusService.cs#Orders.Application.OrderStatusService.UpdateStatusAsync"
        self.assertIn(method_id, records)
        params = [record for record in records.values()
                  if record["type"] == "parameter" and record["parent_id"] == method_id]
        self.assertEqual({record["name"] for record in params}, {"id", "statusId"})
        self.assertTrue(all(record["verification_status"] == "compiler-confirmed"
                            for record in params))

    def test_stable_ids_across_unchanged_refreshes(self):
        before = {record["id"]: record for record in self.dictionary["records"]}
        second = knowledge.refresh(self.root)
        after = {record["id"]: record for record in second["records"]}
        self.assertEqual(set(before), set(after))
        sample = "file:backend/Orders/Api/OrderStatusController.cs"
        self.assertEqual(before[sample]["updated_revision"], after[sample]["updated_revision"])
        self.assertGreater(second["revision"], self.dictionary["revision"])

    def test_typed_relationship_integrity_and_validation(self):
        report = knowledge.validate(self.root, self.dictionary)
        self.assertTrue(report["ok"], report["errors"])
        ids = {record["id"] for record in self.dictionary["records"]}
        seen = set()
        for rel in self.dictionary["relationships"]:
            self.assertIn(rel["from"], ids)
            self.assertIn(rel["to"], ids)
            self.assertIn(rel["type"], knowledge.RELATION_TYPES)
            key = (rel["from"], rel["type"], rel["to"])
            self.assertNotIn(key, seen)
            seen.add(key)
            self.assertLessEqual(len(rel["description"].split()), knowledge.REL_DESC_CAP)
        implements = [rel for rel in self.dictionary["relationships"]
                      if rel["type"] == "implements"]
        self.assertTrue(implements)

    # --------------------------------------------------------------- query
    def test_search_returns_current_knowledge_before_source(self):
        knowledge.record_report(
            self.root, "order status transition", "Order status transition",
            REPORT_PATH, summary="Canonical report for order status transition",
            links=["backend/Orders/Api/OrderStatusController.cs"])
        dictionary = knowledge.load(self.root)
        results = knowledge.search(dictionary, "order status transition", limit=12)
        self.assertEqual(results[0]["id"], "task:order-status-transition")
        self.assertFalse(results[0]["historical"])
        self.assertTrue(any(result["type"] == "file" for result in results[1:]))

    def test_lookup_children_parents_relationships_docs_and_location(self):
        dictionary = knowledge.load(self.root)
        record = knowledge.get(dictionary, "file:backend/Orders/Api/OrderStatusController.cs")
        self.assertTrue(record["qualified_name"].endswith("OrderStatusController.cs"))
        child_ids = {child["id"] for child in
                     knowledge.children(dictionary, "file:backend/Orders/Api/OrderStatusController.cs")}
        self.assertIn("class:backend/Orders/Api/OrderStatusController.cs#OrderStatusController",
                      child_ids)
        chain = knowledge.parents(dictionary, "file:backend/Orders/Api/OrderStatusController.cs")
        self.assertTrue(chain)
        outgoing = knowledge.relationships(
            dictionary, "file:backend/Orders/Api/OrderStatusController.cs", direction="out")
        self.assertTrue(outgoing)
        loc = knowledge.location(dictionary, "file:backend/Orders/Api/OrderStatusController.cs",
                                root=self.root)
        self.assertTrue(loc["verified_current"])
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Canonical report", links=["backend/Orders/Api/OrderStatusController.cs"])
        docs = knowledge.related_docs(knowledge.load(self.root),
                                     "file:backend/Orders/Api/OrderStatusController.cs")
        self.assertEqual(docs[0]["id"], "task:order-status-transition")

    def test_index_based_class_diagram(self):
        text = knowledge.diagram(self.dictionary)
        self.assertTrue(text.startswith("classDiagram"))
        self.assertIn("OrderStatusController", text)
        self.assertIn("<|..", text)
        self.assertIn("implements", text)

    # --------------------------------------------------- engineering memory
    def test_report_is_updated_in_place_without_duplicate(self):
        first = knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="First version", links=["backend/Orders/Api/OrderStatusController.cs"])
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Second version", content="# Order status transition\n\nSecond version.\n",
            links=["backend/Orders/Api/OrderStatusController.cs"])
        dictionary = knowledge.load(self.root)
        tasks = [record for record in dictionary["records"]
                 if record["type"] == "task" and record.get("topic") == "order-status-transition"]
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["id"], first["id"])
        self.assertEqual(tasks[0]["canonical_path"], REPORT_PATH)
        self.assertEqual(tasks[0]["description"], "Second version")
        self.assertIn("Second version", (self.root / REPORT_PATH).read_text(encoding="utf-8"))
        links = [rel for rel in dictionary["relationships"]
                 if rel["from"] == first["id"] and rel["type"] == "documents"]
        self.assertEqual(len(links), 1)

    def test_decision_links_to_topic_and_supersession_deprioritises_old(self):
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Canonical report")
        knowledge.record_decision(
            self.root, "status-contract", "Status contract", "approved",
            "Keep the PUT status endpoint", topic="task:order-status-transition")
        knowledge.record_decision(
            self.root, "status-contract-v2", "Status contract", "proposed",
            "Move to PATCH later", topic="task:order-status-transition",
            supersedes="decision:status-contract")
        dictionary = knowledge.load(self.root)
        records = {record["id"]: record for record in dictionary["records"]}
        self.assertEqual(records["decision:status-contract"]["lifecycle_status"], "superseded")
        self.assertEqual(records["decision:status-contract"]["superseded_by"],
                         "decision:status-contract-v2")
        docs = knowledge.related_docs(dictionary, "task:order-status-transition")
        self.assertIn("decision:status-contract-v2", {item["id"] for item in docs})
        results = knowledge.search(dictionary, "status contract", record_type="decision",
                                   limit=10)
        current = [item["id"] for item in results if item["lifecycle"] == "active"]
        self.assertEqual(current[0], "decision:status-contract-v2")
        old = next(item for item in results if item["id"] == "decision:status-contract")
        self.assertTrue(old["historical"])

    def test_source_change_marks_linked_knowledge_for_verification(self):
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Canonical report",
            links=["backend/Orders/Api/OrderStatusController.cs"])
        with open(self.root / "backend/Orders/Api/OrderStatusController.cs", "a",
                  encoding="utf-8") as handle:
            handle.write("\n// changed\n")
        self.rebuild()
        task = knowledge.get(self.dictionary, "task:order-status-transition")
        self.assertEqual(task["verification_status"], "needs-verification")
        self.assertIn("file:backend/Orders/Api/OrderStatusController.cs",
                      {link["id"] for link in task["stale_links"]})
        rel = next(rel for rel in self.dictionary["relationships"]
                   if rel["from"] == task["id"] and rel["type"] == "documents"
                   and rel["to"] == "file:backend/Orders/Api/OrderStatusController.cs")
        self.assertEqual(rel["verification"], "needs-verification")
        report = knowledge.validate(self.root, self.dictionary)
        self.assertTrue(report["ok"])
        self.assertTrue(any("needs verification" in warning for warning in report["warnings"]))

    def test_deleted_source_removes_records_and_invalidates_links(self):
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Canonical report",
            links=["backend/Orders/Application/OrderReportService.cs"])
        (self.root / "backend/Orders/Application/OrderReportService.cs").unlink()
        records = self.rebuild()
        self.assertNotIn("file:backend/Orders/Application/OrderReportService.cs", records)
        task = knowledge.get(self.dictionary, "task:order-status-transition")
        self.assertEqual(task["verification_status"], "needs-verification")
        self.assertTrue(any(entry["id"] ==
                            "file:backend/Orders/Application/OrderReportService.cs"
                            for entry in self.dictionary["history"]))
        self.assertTrue(knowledge.validate(self.root, self.dictionary)["ok"])

    # ------------------------------------------------------ incrementality
    def test_new_file_new_symbol_and_modification_are_incremental(self):
        before = set(self.records())
        self.write({"backend/Orders/Domain/OrderState.cs": """namespace Orders.Domain;

public class OrderState
{
    public string Name { get; set; }
}
"""})
        records = self.rebuild()
        new_ids = set(records) - before
        self.assertIn("file:backend/Orders/Domain/OrderState.cs", new_ids)
        self.assertIn("class:backend/Orders/Domain/OrderState.cs#OrderState", new_ids)
        self.assertEqual(records["file:backend/Orders/Domain/OrderState.cs"]["lifecycle_status"],
                         "active")

    def test_file_rename_reconciles_identity_and_links(self):
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Canonical report",
            links=["backend/Orders/Application/OrderReportService.cs"])
        old = self.root / "backend/Orders/Application/OrderReportService.cs"
        new = self.root / "backend/Orders/Application/OrderReportServiceRenamed.cs"
        new.write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
        old.unlink()
        records = self.rebuild()
        new_id = "file:backend/Orders/Application/OrderReportServiceRenamed.cs"
        self.assertIn(new_id, records)
        self.assertEqual(records[new_id]["renamed_from"],
                         "backend/Orders/Application/OrderReportService.cs")
        task = knowledge.get(self.dictionary, "task:order-status-transition")
        targets = {rel["to"] for rel in self.dictionary["relationships"]
                   if rel["from"] == task["id"] and rel["type"] == "documents"}
        self.assertIn(new_id, targets)

    def test_symbol_rename_preserves_identity(self):
        path = self.root / "backend/Orders/Persistence/OrderRepository.cs"
        path.write_text(path.read_text(encoding="utf-8").replace(
            "SaveStatusAsync", "PersistStatusAsync"), encoding="utf-8")
        records = self.rebuild()
        old_id = "method:backend/Orders/Persistence/OrderRepository.cs#OrderRepository.SaveStatusAsync"
        self.assertIn(old_id, records)
        self.assertEqual(records[old_id]["name"], "PersistStatusAsync")
        self.assertEqual(records[old_id]["renamed_from"], "SaveStatusAsync")

    def test_archived_scope_is_retained_and_ranked_below_current(self):
        archived_id = f"task:scope/{SCOPE_STEM}"
        self.assertIn(archived_id, self.records())
        self.assertEqual(self.records()[archived_id]["lifecycle_status"], "archived")
        knowledge.record_report(
            self.root, "order status transition", "Order status transition", REPORT_PATH,
            summary="Canonical report for order status transition")
        results = knowledge.search(knowledge.load(self.root), "order status transition",
                                   record_type="task", limit=10)
        ids = [item["id"] for item in results]
        self.assertLess(ids.index("task:order-status-transition"), ids.index(archived_id))
        self.assertTrue(next(item for item in results
                             if item["id"] == archived_id)["historical"])
        second = knowledge.refresh(self.root)
        self.assertIn(archived_id, {record["id"] for record in second["records"]})


if __name__ == "__main__":
    unittest.main()
