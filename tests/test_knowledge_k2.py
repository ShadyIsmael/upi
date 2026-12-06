"""Focused K2 tests: identity, relationships, queries, storage and incrementality.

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
        "upi_knowledge_under_test_k2", REPO_ROOT / "knowledge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


knowledge = load_knowledge()

SERVICE_PATH = "backend/Orders/Application/OrderStatusService.cs"
SERVICE_CLASS = f"class:{SERVICE_PATH}#OrderStatusService"
SERVICE_METHOD = f"method:{SERVICE_PATH}#OrderStatusService.UpdateStatusAsync"
REPOSITORY_PATH = "backend/Orders/Persistence/OrderRepository.cs"
REPOSITORY_CLASS = f"class:{REPOSITORY_PATH}#OrderRepository"
CONTROLLER_PATH = "backend/Orders/Api/OrderStatusController.cs"
FRONTEND_CLIENT = "frontend/src/shared/api.ts"
VERIFICATION = {"compiler-confirmed", "statically-extracted", "inferred",
                "unverified", "needs-verification"}


class KnowledgeK2Test(unittest.TestCase):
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

    def rebuild(self):
        upi.scan(self.root, self.cfg)
        self.dictionary = knowledge.refresh(self.root)
        return self.records()

    # ------------------------------------------------------------- identity
    def test_overload_signatures_get_distinct_stable_ids(self):
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        base = {
            "file": SERVICE_PATH, "kind": "class", "name": "OrderStatusService",
            "fqname": "Orders.Application.OrderStatusService",
            "containing": "Orders.Application", "signature": "OrderStatusService",
            "start_line": 5, "end_line": 21, "provider": "csharp",
        }
        snapshot["semantic_symbols"].extend([
            base,
            {"file": SERVICE_PATH, "kind": "method", "name": "UpdateStatusAsync",
             "fqname": "Orders.Application.OrderStatusService.UpdateStatusAsync",
             "containing": "Orders.Application.OrderStatusService",
             "signature": "Task UpdateStatusAsync(Guid id, Guid statusId)",
             "start_line": 11, "end_line": 15, "provider": "csharp"},
            {"file": SERVICE_PATH, "kind": "method", "name": "UpdateStatusAsync",
             "fqname": "Orders.Application.OrderStatusService.UpdateStatusAsync",
             "containing": "Orders.Application.OrderStatusService",
             "signature": "Task UpdateStatusAsync(Guid id, Guid statusId, Guid actorId)",
             "start_line": 11, "end_line": 15, "provider": "csharp"},
        ])
        dictionary = knowledge.build(self.root, snapshot=snapshot)
        records = {record["id"]: record for record in dictionary["records"]}
        qualified = f"{SERVICE_PATH}#Orders.Application.OrderStatusService.UpdateStatusAsync"
        two_arg = knowledge.rid("method", f"{qualified}(Guid,Guid)")
        three_arg = knowledge.rid("method", f"{qualified}(Guid,Guid,Guid)")
        self.assertIn(two_arg, records)
        self.assertIn(three_arg, records)
        self.assertEqual(records[two_arg]["signature"],
                         "Task UpdateStatusAsync(Guid id, Guid statusId)")
        second = knowledge.build(self.root, snapshot=snapshot)
        self.assertEqual({record["id"] for record in second["records"]}, set(records))

    def test_rename_is_reconciled_from_content_not_source_line(self):
        target = self.root / REPOSITORY_PATH
        target.write_text(target.read_text(encoding="utf-8").replace(
            "SaveStatusAsync", "PersistStatusAsync"), encoding="utf-8")
        records = self.rebuild()
        old_id = f"method:{REPOSITORY_PATH}#OrderRepository.SaveStatusAsync"
        self.assertIn(old_id, records)
        record = records[old_id]
        self.assertEqual(record["name"], "PersistStatusAsync")
        self.assertEqual(record["renamed_from"], "SaveStatusAsync")
        self.assertNotEqual(record["id"], f"method:{REPOSITORY_PATH}#OrderRepository.PersistStatusAsync")
        self.assertTrue(knowledge.validate(self.root, self.dictionary)["ok"])

    def test_ambiguous_rename_requires_verification(self):
        source = (self.root / REPOSITORY_PATH).read_text(encoding="utf-8")
        for index in (1, 2):
            tk.write_files(self.root, {f"backend/Orders/Copy{index}.cs": f"""namespace Orders.Persistence;

public class OrderRepositoryCopy{index}
{{
    public Task Renamed{index}(Guid id, Guid statusId)
    {{
        return Task.CompletedTask;
    }}
}}
"""})
        target = self.root / REPOSITORY_PATH
        target.write_text(source.replace(
            "    public Task SaveStatusAsync(Guid id, Guid statusId)\n"
            "    {\n        return Task.CompletedTask;\n    }\n", ""),
            encoding="utf-8")
        records = self.rebuild()
        self.assertNotIn(f"method:{REPOSITORY_PATH}#OrderRepository.SaveStatusAsync",
                         records)
        candidates = [record for record in records.values()
                      if record.get("rename_fingerprint")
                      and record["name"] in ("Renamed1", "Renamed2")
                      and record["type"] == "method"]
        self.assertEqual(len(candidates), 2)
        for record in candidates:
            self.assertTrue(record.get("identity_ambiguous"))
            self.assertEqual(record["verification_status"], "needs-verification")
        report = knowledge.validate(self.root, self.dictionary)
        self.assertTrue(report["ok"], report["errors"])
        self.assertTrue(any("needs verification" in warning
                            for warning in report["warnings"]))

    # -------------------------------------------------------- relationships
    def test_relationships_preserve_direction_type_and_verification(self):
        outgoing = knowledge.relationships(self.dictionary, SERVICE_CLASS,
                                           direction="out")
        self.assertTrue(outgoing)
        self.assertTrue(all(row["direction"] == "out" for row in outgoing))
        self.assertTrue(all(row["type"] in knowledge.RELATION_TYPES for row in outgoing))
        self.assertTrue(all(row["verification"] in VERIFICATION for row in outgoing))
        inheritance = knowledge.relationships(self.dictionary, SERVICE_CLASS,
                                              direction="out",
                                              category="inheritance")
        self.assertEqual([row["type"] for row in inheritance], ["implements"])
        self.assertEqual(inheritance[0]["verification"], "statically-extracted")
        incoming = knowledge.relationships(self.dictionary,
                                           f"file:{REPOSITORY_PATH}",
                                           direction="in")
        self.assertTrue(incoming)
        self.assertTrue(all(row["direction"] == "in" for row in incoming))
        self.assertTrue(any(SERVICE_PATH in row["from"] for row in incoming))

    def test_traverse_multi_hop_depth_and_integrity(self):
        start = f"file:{SERVICE_PATH}"
        one = knowledge.traverse(self.dictionary, start, depth=1, direction="out")
        two = knowledge.traverse(self.dictionary, start, depth=2, direction="out")
        self.assertGreaterEqual(len(two["nodes"]), len(one["nodes"]))
        self.assertTrue(all(node["depth"] <= 2 for node in two["nodes"]))
        ids = {record["id"] for record in self.dictionary["records"]}
        for edge in two["edges"]:
            self.assertIn(edge["from"], ids)
            self.assertIn(edge["to"], ids)
            self.assertIn(edge["verification"], VERIFICATION)
        limited = knowledge.traverse(self.dictionary, start, depth=3,
                                     direction="out", limit=3)
        self.assertLessEqual(len(limited["nodes"]), 3)

    def test_impact_reports_incoming_dependencies_and_documents(self):
        result = knowledge.impact(self.dictionary, f"file:{REPOSITORY_PATH}", depth=3)
        affected = {node["id"] for node in result["affected"]}
        self.assertTrue(any(item.startswith("file:") for item in affected))
        self.assertTrue(any(SERVICE_PATH in item for item in affected))
        self.assertEqual(result["affected_total"], len(result["affected"]))
        self.assertIn("orders", {row["module"] for row in result["modules"]})
        self.assertIsInstance(result["documents"], list)

    def test_http_edges_are_typed_and_filterable(self):
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        snapshot["edges"].append({
            "from": FRONTEND_CLIENT, "to": CONTROLLER_PATH,
            "relation": "CALLS_API_ENDPOINT", "confidence": "statically-extracted",
            "evidence": "PUT /api/orders/{id}/status -> UpdateStatus",
        })
        dictionary = knowledge.build(self.root, snapshot=snapshot)
        payload = knowledge.http_edges(dictionary)
        self.assertEqual(payload["total"], 1)
        edge = payload["edges"][0]
        self.assertEqual(edge["from"], f"file:{FRONTEND_CLIENT}")
        self.assertEqual(edge["to"], f"file:{CONTROLLER_PATH}")
        self.assertIsNotNone(edge["from_module"])
        http_rows = knowledge.relationships(dictionary, f"file:{FRONTEND_CLIENT}",
                                            direction="out", category="http")
        self.assertEqual(len(http_rows), 1)
        self.assertEqual(http_rows[0]["category"], "http")

    def test_module_dependencies_are_aggregated(self):
        rows = [rel for rel in self.dictionary["relationships"]
                if rel["type"] == "depends-on"
                and rel["from"].startswith("module:")
                and rel["to"].startswith("module:")]
        self.assertTrue(rows)
        for rel in rows:
            self.assertEqual(rel["category"], "dependency")
            self.assertIn("edges", rel["description"])

    # -------------------------------------------------------------- queries
    def test_search_pagination_ids_only_and_field_projection(self):
        page = knowledge.search_page(self.dictionary, query="order", limit=3, offset=0)
        self.assertEqual(page["limit"], 3)
        self.assertLessEqual(len(page["results"]), 3)
        self.assertGreaterEqual(page["total"], len(page["results"]))
        offset_page = knowledge.search_page(self.dictionary, query="order", limit=3,
                                            offset=3)
        ids = [row["id"] for row in page["results"]]
        offset_ids = [row["id"] for row in offset_page["results"]]
        self.assertFalse(set(ids) & set(offset_ids))
        compact = knowledge.search_page(self.dictionary, query="order", limit=3,
                                        fields=("id", "type"))
        self.assertTrue(all(set(row) == {"id", "type"} for row in compact["results"]))
        only = knowledge.search_page(self.dictionary, query="order", limit=3,
                                     ids_only=True)
        self.assertEqual(len(only["ids"]), len(page["results"]))
        self.assertNotIn("results", only)

    def test_context_returns_descriptions_before_excerpts(self):
        payload = knowledge.context(self.dictionary, SERVICE_CLASS, depth=1)
        self.assertEqual(payload["record"]["id"], SERVICE_CLASS)
        self.assertIn("description", payload["record"])
        self.assertTrue(payload["children"])
        self.assertTrue(payload["relationships"])
        self.assertNotIn("content", payload["record"])
        self.assertNotIn("snippet", payload["record"])

    def test_fast_paths_match_full_dictionary_queries(self):
        dictionary = knowledge.load(self.root)
        record = knowledge.get_record(self.root, SERVICE_CLASS)
        self.assertEqual(record, knowledge.get(dictionary, SERVICE_CLASS))
        self.assertEqual(knowledge.get_children(self.root, SERVICE_CLASS),
                         knowledge.children(dictionary, SERVICE_CLASS))
        self.assertEqual(knowledge.get_parents(self.root, SERVICE_CLASS),
                         knowledge.parents(dictionary, SERVICE_CLASS))
        location = knowledge.location_for(self.root, SERVICE_CLASS)
        self.assertTrue(location["verified_current"])
        self.assertTrue(str(location["absolute_path"]).replace("\\", "/")
                        .endswith(SERVICE_PATH))

    def test_cli_actions_dispatch_without_full_payload(self):
        payload, code = knowledge.run(self.root, "search", query="order", limit=2,
                                      ids_only=True)
        self.assertEqual(code, 0)
        self.assertEqual(len(payload["ids"]), 2)
        traverse_payload, code = knowledge.run(self.root, "traverse",
                                               record_id=f"file:{SERVICE_PATH}",
                                               depth=1, direction="out")
        self.assertEqual(code, 0)
        self.assertTrue(traverse_payload["nodes"])
        impact_payload, code = knowledge.run(self.root, "impact",
                                             record_id=REPOSITORY_CLASS, depth=2)
        self.assertEqual(code, 0)
        self.assertIn("affected", impact_payload)
        context_payload, code = knowledge.run(self.root, "context",
                                              record_id=SERVICE_CLASS)
        self.assertEqual(code, 0)
        self.assertEqual(context_payload["record"]["id"], SERVICE_CLASS)
        http_payload, code = knowledge.run(self.root, "http")
        self.assertEqual(code, 0)
        self.assertIn("edges", http_payload)

    # ------------------------------------------------------------- diagrams
    def test_diagram_kinds_and_filters_are_generated_on_demand(self):
        class_text = knowledge.diagram(self.dictionary, kind="class",
                                       module="orders")
        self.assertTrue(class_text.startswith("classDiagram"))
        flow_text = knowledge.diagram(self.dictionary, kind="flow",
                                      record_id=f"file:{SERVICE_PATH}", depth=1)
        self.assertTrue(flow_text.startswith("flowchart"))
        impact_text = knowledge.diagram(self.dictionary, kind="impact",
                                        record_id=REPOSITORY_CLASS, depth=1)
        self.assertTrue(impact_text.startswith("flowchart"))
        module_text = knowledge.diagram(self.dictionary, kind="module")
        self.assertTrue(module_text.startswith("flowchart"))
        objects_text = knowledge.diagram(self.dictionary, kind="objects")
        self.assertTrue(objects_text.startswith("flowchart"))
        first = knowledge.diagram(self.dictionary, kind="flow",
                                  record_id=f"file:{SERVICE_PATH}", depth=1)
        second = knowledge.diagram(self.dictionary, kind="flow",
                                   record_id=f"file:{SERVICE_PATH}", depth=1)
        self.assertEqual(first, second)

    # ---------------------------------------------------- incrementality
    def test_single_file_change_updates_only_affected_records(self):
        before = {record["id"]: record for record in self.dictionary["records"]}
        before_revision = self.dictionary["revision"]
        pristine = self.root / SERVICE_PATH
        pristine.write_text(pristine.read_text(encoding="utf-8").replace(
            "await this.SaveChangesAsync();",
            "await this.SaveChangesAsync();\n        await Task.Delay(0);"),
            encoding="utf-8")
        records = self.rebuild()
        method = records[SERVICE_METHOD]
        self.assertEqual(method["updated_revision"], before_revision + 1)
        self.assertEqual(method["created_revision"],
                         before[SERVICE_METHOD]["created_revision"])
        untouched = f"file:{REPOSITORY_PATH}"
        self.assertEqual(records[untouched]["updated_revision"],
                         before[untouched]["updated_revision"])
        self.assertEqual(set(before), set(records))
        self.assertTrue(knowledge.validate(self.root, self.dictionary)["ok"])

    def test_index_sidecar_tampering_is_detected_and_recovered(self):
        index = self.root / "docs/architecture/knowledge/INDEX.json"
        dictionary_file = self.root / "docs/architecture/knowledge/DICTIONARY.json"
        self.assertTrue(index.exists())
        dictionary_file.write_bytes(dictionary_file.read_bytes() + b"\n")
        report = knowledge.validate(self.root, knowledge.load(self.root))
        self.assertTrue(any("sidecar" in warning for warning in report["warnings"]))
        record = knowledge.get_record(self.root, SERVICE_CLASS)
        self.assertEqual(record["id"], SERVICE_CLASS)
        knowledge.refresh(self.root)
        restored = json.loads(index.read_text(encoding="utf-8"))
        self.assertEqual(restored["schema"], knowledge.INDEX_SCHEMA)
        report = knowledge.validate(self.root)
        self.assertFalse(any("sidecar" in warning for warning in report["warnings"]))

    def test_legacy_schema_migrates_without_identity_loss(self):
        stored = knowledge.load(self.root)
        stored["schema"] = "upi-knowledge/1"
        knowledge._save(self.root, stored)
        refreshed = knowledge.refresh(self.root)
        self.assertEqual(refreshed["schema"], knowledge.KNOWLEDGE_SCHEMA)
        self.assertEqual({record["id"] for record in refreshed["records"]},
                         {record["id"] for record in stored["records"]})


if __name__ == "__main__":
    unittest.main()
