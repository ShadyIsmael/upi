"""Focused K4 tests: knowledge-first search, indexed retrieval and context.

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
        "upi_knowledge_under_test_k4", REPO_ROOT / "knowledge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


knowledge = load_knowledge()

SERVICE_PATH = "backend/Orders/Application/OrderStatusService.cs"
SERVICE_FILE = f"file:{SERVICE_PATH}"
SERVICE_CLASS = f"class:{SERVICE_PATH}#OrderStatusService"
REPOSITORY_PATH = "backend/Orders/Persistence/OrderRepository.cs"
REPOSITORY_FILE = f"file:{REPOSITORY_PATH}"
REPOSITORY_CLASS = f"class:{REPOSITORY_PATH}#OrderRepository"
CONTROLLER_FILE = "file:backend/Orders/Api/OrderStatusController.cs"
VERIFICATION = {"compiler-confirmed", "statically-extracted", "inferred",
                "unverified", "needs-verification"}


class KnowledgeK4Test(unittest.TestCase):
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

    # ------------------------------------------------------------ helpers
    def report(self, topic, title, summary, links=None, stem=None):
        path = f"docs/reports/{stem or topic}.md"
        return knowledge.record_report(
            self.root, topic, title, path, summary=summary,
            links=links or [], content=f"# {title}\n\n{summary}\n")

    def search(self, query=None, **options):
        payload, code = knowledge.run(self.root, "search", query=query, **options)
        self.assertEqual(code, 0)
        return payload

    def ids(self, payload):
        return [row["id"] for row in payload["results"]]

    def rebuild(self):
        upi.scan(self.root, self.cfg)
        self.dictionary = knowledge.refresh(self.root)
        return self.dictionary

    # -------------------------------------------------- relevance ordering
    def test_relevant_report_outranks_weaker_source_match(self):
        report = self.report("k4 relevant", "Orders persistence policy",
                             "Orders persistence rules for repositories", [])
        unrelated = self.report("k4 unrelated", "Billing invoice policy",
                                "Invoice settlement guidance", [])
        payload = self.search("orders persistence", limit=10)
        ids = self.ids(payload)
        self.assertEqual(ids[0], report["id"])
        self.assertNotIn(unrelated["id"], ids)
        self.assertTrue(any(row["type"] == "file" for row in payload["results"]))
        self.assertTrue(payload["results"][0]["current"])

    def test_equal_relevance_prefers_current_knowledge_over_source(self):
        alias = knowledge.record_knowledge(
            self.root, "bug", "k4-equal", "OrderRepository",
            "The repository name is overloaded in operator runbooks",
            status="open")
        payload = self.search("OrderRepository", limit=20)
        ids = self.ids(payload)
        self.assertIn(alias["id"], ids)
        self.assertLess(ids.index(alias["id"]), ids.index(REPOSITORY_FILE))
        records = {row["id"]: row for row in knowledge.load(self.root)["records"]}
        knowledge_view = knowledge._search_view(records[alias["id"]])
        source_view = knowledge._search_view(records[REPOSITORY_CLASS])
        tied = sorted([(knowledge_view, 50), (source_view, 50)],
                      key=lambda item: knowledge._search_sort_key(*item))
        self.assertEqual(tied[0][0]["id"], alias["id"])
        self.assertEqual(tied[1][0]["id"], REPOSITORY_CLASS)

    def test_stale_knowledge_is_flagged_and_not_ranked_current(self):
        issue = knowledge.record_knowledge(
            self.root, "issue", "k4-stale", "Status transition defect",
            "Status transitions lose state", links=[SERVICE_FILE],
            status="open")
        with open(self.root / SERVICE_PATH, "a", encoding="utf-8") as handle:
            handle.write("\n// edited\n")
        records = {row["id"]: row for row in self.rebuild()["records"]}
        self.assertEqual(records[issue["id"]]["verification_status"],
                         "needs-verification")
        payload = self.search("status transition defect", limit=10)
        row = next(item for item in payload["results"] if item["id"] == issue["id"])
        self.assertTrue(row["stale"])
        self.assertTrue(row["historical"])
        self.assertFalse(row["current"])
        source = self.search("OrderStatusService", limit=10)
        self.assertTrue(any(item["current"] for item in source["results"]))

    def test_superseded_decision_is_retained_as_historical(self):
        old = knowledge.record_decision(
            self.root, "k4-storage-old", "Alpha storage decision", "approved",
            "Store status updates in the orders database")
        new = knowledge.record_decision(
            self.root, "k4-storage-new", "Alpha storage decision v2", "approved",
            "Store status updates in the orders database with audit", supersedes=old["id"])
        records = {row["id"]: row for row in knowledge.load(self.root)["records"]}
        self.assertEqual(records[old["id"]]["lifecycle_status"], "superseded")
        payload = self.search("alpha storage decision", limit=10)
        rows = {row["id"]: row for row in payload["results"]}
        self.assertIn(old["id"], rows)
        self.assertTrue(rows[old["id"]]["historical"])
        self.assertEqual(rows[old["id"]]["lifecycle"], "superseded")
        self.assertIn(new["id"], rows)
        self.assertTrue(rows[new["id"]]["current"])
        self.assertFalse(rows[old["id"]]["current"])
        self.assertTrue(knowledge.validate(self.root, knowledge.load(self.root))["ok"])

    # ------------------------------------------------------- exact symbols
    def test_exact_id_and_qualified_symbol_retrieval(self):
        payload = self.search(REPOSITORY_CLASS, limit=5)
        self.assertEqual(payload["results"][0]["id"], REPOSITORY_CLASS)
        self.assertEqual(payload["results"][0]["score"] >= 70, True)
        exact = self.search("OrderRepository.UpdateStatusAsync", limit=5)
        self.assertIsInstance(exact["total"], int)
        typed = self.search("OrderRepository", record_type="class", limit=10)
        self.assertTrue(typed["results"])
        self.assertTrue(all(row["type"] == "class" for row in typed["results"]))
        fields = self.search("OrderRepository", limit=3, fields="id,type")
        self.assertTrue(all(set(row) == {"id", "type"} for row in fields["results"]))
        ids_only = self.search("OrderRepository", limit=3, ids_only=True)
        self.assertEqual(len(ids_only["ids"]), len(fields["results"]))
        self.assertNotIn("results", ids_only)

    def test_compound_identifier_segments_are_searchable(self):
        expected = knowledge.search_page(
            knowledge.load(self.root), query="status", limit=50)
        self.assertIn(SERVICE_CLASS, [row["id"] for row in expected["results"]])
        fast = knowledge._fast_search_page(self.root, query="status", limit=50)
        self.assertEqual(self.ids(fast), [row["id"] for row in expected["results"]])
        self.assertIn("status", knowledge._terms("OrderStatusService"))
        self.assertEqual(knowledge._terms("get_order_status"),
                         ["get", "order", "status"])
        self.assertIn("http", knowledge._terms("HTTPServer"))

    def test_overloaded_methods_are_both_discoverable(self):
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        qualified = f"Orders.Application.OrderStatusService.UpdateStatusAsync"
        snapshot["semantic_symbols"].extend([
            {"file": SERVICE_PATH, "kind": "method", "name": "UpdateStatusAsync",
             "fqname": qualified, "containing": "Orders.Application.OrderStatusService",
             "signature": "Task UpdateStatusAsync(Guid id, Guid statusId)",
             "start_line": 11, "end_line": 15, "provider": "csharp"},
            {"file": SERVICE_PATH, "kind": "method", "name": "UpdateStatusAsync",
             "fqname": qualified, "containing": "Orders.Application.OrderStatusService",
             "signature": "Task UpdateStatusAsync(Guid id, Guid statusId, Guid actorId)",
             "start_line": 11, "end_line": 15, "provider": "csharp"},
        ])
        dictionary = knowledge.build(self.root, snapshot=snapshot)
        records = {row["id"]: row for row in dictionary["records"]}
        two = knowledge.rid("method", f"{SERVICE_PATH}#{qualified}(Guid,Guid)")
        three = knowledge.rid("method", f"{SERVICE_PATH}#{qualified}(Guid,Guid,Guid)")
        self.assertIn(two, records)
        self.assertIn(three, records)
        payload = self.search("UpdateStatusAsync", limit=20)
        self.assertIn(two, self.ids(payload))
        self.assertIn(three, self.ids(payload))
        signatures = {two: records[two]["signature"],
                      three: records[three]["signature"]}
        self.assertEqual(len(set(signatures.values())), 2)

    # ------------------------------------------------------ relationships
    def test_indexed_relationships_and_traversal_match_dictionary(self):
        dictionary = knowledge.load(self.root)
        fast = knowledge.relationships_for(self.root, SERVICE_CLASS, direction="out")
        slow = knowledge.relationships(dictionary, SERVICE_CLASS, direction="out")
        self.assertEqual(
            sorted((row["type"], row["direction"], (row["other"] or {}).get("id"))
                   for row in fast),
            sorted((row["type"], row["direction"], (row["other"] or {}).get("id"))
                   for row in slow))
        self.assertTrue(all(row["verification"] in VERIFICATION for row in fast))
        indexed = knowledge.traverse_for(self.root, SERVICE_FILE, depth=2)
        full = knowledge.traverse(dictionary, SERVICE_FILE, depth=2, direction="out")
        self.assertEqual({node["id"] for node in indexed["nodes"]},
                         {node["id"] for node in full["nodes"]})
        self.assertEqual(
            sorted((edge["from"], edge["type"], edge["to"]) for edge in indexed["edges"]),
            sorted((edge["from"], edge["type"], edge["to"]) for edge in full["edges"]))
        self.assertIn(REPOSITORY_FILE,
                      {node["id"] for node in indexed["nodes"]})
        impact = knowledge.impact_for(self.root, REPOSITORY_CLASS, depth=3)
        impact_full = knowledge.impact(dictionary, REPOSITORY_CLASS, depth=3)
        self.assertEqual(impact["affected_total"],
                         impact_full["affected_total"])

    def test_execution_path_is_static_and_reports_uncertainty(self):
        found = knowledge.execution_path(self.root, CONTROLLER_FILE,
                                         target=REPOSITORY_FILE, depth=4)
        self.assertTrue(found["found"])
        self.assertEqual(found["path"][0], CONTROLLER_FILE)
        self.assertEqual(found["path"][-1], REPOSITORY_FILE)
        self.assertTrue(all(edge["verification"] in VERIFICATION
                            for edge in found["edges"]))
        self.assertIn("runtime", found["uncertainty"].lower())
        missing = knowledge.execution_path(
            self.root, CONTROLLER_FILE,
            target="file:backend/Billing/PaymentService.cs", depth=1)
        self.assertFalse(missing["found"])
        self.assertIn("not proof", missing["uncertainty"])
        walk = knowledge.execution_path(self.root, CONTROLLER_FILE, depth=2)
        self.assertIsNone(walk["found"])
        self.assertEqual(walk["verification"], "static-relationships-only")

    # --------------------------------------------------- progressive context
    def test_progressive_context_levels_and_delta(self):
        level1 = knowledge.context_for(self.root, SERVICE_CLASS, level=1)
        self.assertEqual(level1["record"]["id"], SERVICE_CLASS)
        self.assertNotIn("source", level1["record"])
        self.assertNotIn("relationships", level1)
        level2 = knowledge.context_for(self.root, SERVICE_CLASS, level=2)
        self.assertIn("source", level2["record"])
        self.assertIn(level2["record"]["verification"], VERIFICATION)
        self.assertEqual(level2["record"]["source"]["path"], SERVICE_PATH)
        self.assertIn("related_knowledge", level2)
        self.assertNotIn("relationships", level2)
        level3 = knowledge.context_for(self.root, SERVICE_FILE, level=3)
        self.assertTrue(level3["relationships"])
        self.assertTrue(level3["dependencies"])
        self.assertTrue(level3["children"])
        self.assertNotIn("source_ranges", level3)
        delta = knowledge.context_for(self.root, SERVICE_CLASS, level=3, delta=True)
        self.assertNotIn("description", delta["record"])
        self.assertNotIn("related_knowledge", delta)
        self.assertIn("relationships", delta)
        level4 = knowledge.context_for(
            self.root, SERVICE_FILE, level=4, source_ranges=[(1, 3)])
        self.assertTrue(level4["source_ranges"]["ranges"])
        self.assertIn("using Orders.Persistence;",
                      level4["source_ranges"]["ranges"][0]["content"])
        empty = knowledge.context_for(self.root, SERVICE_FILE, level=4)
        self.assertIsNone(empty["source_ranges"])
        self.assertIn("No source ranges requested", empty["source_ranges_note"])

    def test_context_byte_and_token_limits(self):
        payload = knowledge.context_for(
            self.root, SERVICE_FILE, level=4, source_ranges=[(1, 400)],
            max_bytes=300)
        self.assertIn("limits", payload)
        self.assertLessEqual(len(payload["source_ranges"]["ranges"][0]["content"]
                               .encode("utf-8")), 300)
        self.assertTrue(payload.get("truncated") or payload.get("exceeds_limit"))
        tokens = knowledge.context_for(
            self.root, SERVICE_FILE, level=3, max_tokens=120)
        self.assertIn("limits", tokens)
        self.assertEqual(tokens["limits"]["max_tokens"], 120)
        self.assertGreater(tokens["limits"]["estimated_tokens"], 0)
        capped = self.search("orders", limit=40, max_tokens=100)
        self.assertIn("limits", capped)
        self.assertLessEqual(len(capped["results"]), 40)
        self.assertTrue(capped.get("truncated") or capped.get("exceeds_limit")
                        or capped["count"] == len(capped["results"]))

    # ---------------------------------------------- incremental maintenance
    def test_incremental_search_index_maintenance_and_ordinals(self):
        before = knowledge._read_search_index(self.root)
        self.assertIsNotNone(before)
        untouched = f"file:{REPOSITORY_PATH}"
        ordinal_before = before["ordinals"][untouched]
        path = self.root / SERVICE_PATH
        path.write_text(path.read_text(encoding="utf-8").replace(
            "    private Task SaveChangesAsync()",
            "    public void Ping() { }\n\n    private Task SaveChangesAsync()"),
            encoding="utf-8")
        dictionary = self.rebuild()
        self.assertEqual(dictionary["diagnostics"]["incremental"]["mode"],
                         "incremental")
        ping = f"method:{SERVICE_PATH}#OrderStatusService.Ping"
        self.assertIn(ping, self.ids(self.search("Ping", limit=5)))
        after = knowledge._read_search_index(self.root)
        self.assertEqual(after["ordinals"][untouched], ordinal_before)
        self.assertIn(ping, after["ordinals"])
        self.assertEqual(len(after["ids"]), len(self.dictionary["records"]))
        report = self.report("k4 memory", "Runbook memory",
                             "Operational runbook for status transitions", [])
        refreshed = knowledge._read_search_index(self.root)
        self.assertEqual(refreshed["ordinals"][untouched], ordinal_before)
        self.assertIn(report["id"], refreshed["ordinals"])
        self.assertIn(report["id"], self.ids(self.search("runbook memory", limit=5)))
        self.assertTrue(knowledge.validate(self.root, self.dictionary)["ok"])

    def test_corrupt_or_interrupted_publication_falls_back_and_recovers(self):
        expected = self.ids(self.search("order", limit=5))
        knowledge.search_index_path(self.root).write_text("{broken", encoding="utf-8")
        fallback, code = knowledge.run(self.root, "search", query="order", limit=5)
        self.assertEqual(code, 0)
        self.assertEqual([row["id"] for row in fallback["results"]], expected)
        self.assertIsNone(knowledge._fast_search_page(self.root, query="order"))
        self.rebuild()
        self.assertIsNotNone(knowledge._read_search_index(self.root))
        self.assertEqual(self.ids(self.search("order", limit=5)), expected)
        knowledge.journal_path(self.root).write_text(json.dumps(
            {"status": "applying", "revision": self.dictionary["revision"]}),
            encoding="utf-8")
        dictionary = self.rebuild()
        incremental = dictionary["diagnostics"]["incremental"]
        self.assertEqual(incremental["mode"], "full")
        self.assertEqual(incremental["reason"], "interrupted-update")
        self.assertTrue(knowledge.validate(self.root, dictionary)["ok"])
        self.assertTrue(self.ids(self.search("order", limit=5)))

    # ----------------------------------------------------------- integrity
    def test_adjacency_integrity_has_no_dangling_relationships(self):
        dictionary = knowledge.load(self.root)
        ids = {row["id"] for row in dictionary["records"]}
        adjacency = json.loads(
            knowledge.adjacency_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(adjacency["schema"], knowledge.ADJACENCY_SCHEMA)
        self.assertEqual(adjacency["count"], len(dictionary["relationships"]))
        self.assertEqual(sum(len(value) for value in adjacency["out"].values()),
                         len(dictionary["relationships"]))
        for rel in dictionary["relationships"]:
            self.assertIn(rel["from"], ids)
            self.assertIn(rel["to"], ids)
            self.assertIn(rel["verification"], VERIFICATION)
            self.assertIn(rel["type"], knowledge.RELATION_TYPES)
        (self.root / "backend/Orders/Application/OrderReportService.cs").unlink()
        dictionary = self.rebuild()
        ids = {row["id"] for row in dictionary["records"]}
        for rel in dictionary["relationships"]:
            self.assertIn(rel["from"], ids)
            self.assertIn(rel["to"], ids)
        self.assertTrue(knowledge.validate(self.root, dictionary)["ok"])

    def test_adjacency_spans_follow_body_only_publication(self):
        self.report("runbook", "Runbook", "short summary")
        self.report("runbook", "Runbook", "a much longer summary " * 20)
        index, _reader = knowledge._read_index(self.root)
        adjacency = knowledge._read_adjacency(self.root)
        self.assertIsNotNone(adjacency)
        spans = sorted({(span[0], span[1]) for group in ("out", "in")
                        for values in adjacency[group].values()
                        for span in values})
        self.assertEqual(spans, sorted({(start, size) for start, size
                                        in index["relationship_offsets"]}))
        for span in spans:
            self.assertIsNotNone(knowledge._expand_relationship_bytes(
                knowledge._read_spans(self.root, [span])[0], index))
        payload = knowledge.relationships_for(self.root, SERVICE_CLASS, limit=500)
        expected = knowledge.relationships(
            knowledge.load(self.root), SERVICE_CLASS, limit=500)
        self.assertEqual([row["id"] for row in payload],
                         [row["id"] for row in expected])
        self.assertTrue(knowledge.context_for(
            self.root, SERVICE_CLASS, level=3)["record"])

    def test_fast_search_matches_exhaustive_for_all_query_shapes(self):
        dictionary = knowledge.load(self.root)
        queries = ["OrderStatus", "status", "repository", "UpdateStatusAsync",
                   "payment", "orders", "save", REPOSITORY_CLASS, "zzz-none"]
        for query in queries:
            slow = knowledge.search_page(dictionary, query=query, limit=15)
            fast = knowledge._fast_search_page(self.root, query=query, limit=15)
            self.assertIsNotNone(fast, query)
            self.assertEqual(self.ids(fast), [row["id"] for row in slow["results"]],
                             query)
            self.assertEqual(fast["total"], slow["total"], query)
        for options in ({"record_type": "class"}, {"record_type": "file"},
                        {"module": "orders"}, {"record_type": "method",
                                               "module": "orders"}):
            slow = knowledge.search_page(dictionary, limit=40, **options)
            fast = knowledge._fast_search_page(self.root, limit=40, **options)
            self.assertEqual(self.ids(fast), [row["id"] for row in slow["results"]],
                             options)
            self.assertEqual(fast["total"], slow["total"], options)
        modules = {row["module"] for row in
                   knowledge._fast_search_page(self.root, module="orders",
                                               limit=200)["results"]}
        self.assertEqual(modules, {"orders"})
        self.assertTrue(knowledge.validate(self.root, dictionary)["ok"])


if __name__ == "__main__":
    unittest.main()
