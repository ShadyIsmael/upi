"""Focused K3 tests: engineering memory, living documentation and quality.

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
        "upi_knowledge_under_test_k3", REPO_ROOT / "knowledge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


knowledge = load_knowledge()

REPORT_A = "docs/reports/k3-alpha.md"
REPORT_B = "docs/reports/k3-beta.md"
REPORT_C = "docs/reports/k3-canonical.md"
FILE_A = "backend/Orders/Api/OrderStatusController.cs"
FILE_B = "backend/Orders/Persistence/OrderRepository.cs"
SCOPE_STEM = "20260101T000000-k3-history-abcdef"
EXTRA_FILES = {
    f"docs/architecture/task-scopes/{SCOPE_STEM}.json": json.dumps({
        "task": "k3 historical audit",
        "report_path": f"docs/architecture/task-scopes/{SCOPE_STEM}.md",
        "selected_files": [{"path": FILE_A, "symbols": []}],
    }),
    f"docs/architecture/task-scopes/{SCOPE_STEM}.md": "# K3 historical audit\n",
}


class KnowledgeK3Test(unittest.TestCase):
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

    # ------------------------------------------------------------ helpers
    def report(self, topic, path, summary, links=None):
        return knowledge.record_report(
            self.root, topic, topic.title(), path, summary=summary,
            links=links or [], content=f"# {topic}\n\n{summary}\n")

    def records(self):
        return {record["id"]: record for record in knowledge.load(self.root)["records"]}

    def rebuild(self):
        upi.scan(self.root, self.cfg)
        self.dictionary = knowledge.refresh(self.root)
        return {record["id"]: record for record in self.dictionary["records"]}

    def set_limits(self, **values):
        path = self.root / "tools" / "upi" / "upi_config.json"
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg["knowledge"] = {"documentation_limits": values}
        path.write_text(json.dumps(cfg), encoding="utf-8")

    # -------------------------------------------------- engineering memory
    def test_engineering_memory_types_are_stable_and_related(self):
        self.report("k3 memory", REPORT_A, "Memory topic", [FILE_A])
        outcome = knowledge.record_knowledge(
            self.root, "outcome", "k3 memory", "Memory outcome",
            "Delivered the memory slice", links=[FILE_A], status="completed",
            verification="statically-extracted")
        issue = knowledge.record_knowledge(
            self.root, "issue", "k3 flaky", "Flaky index",
            "Index drifts after config edit", links=[FILE_A], status="open",
            root_cause="cache key ignored the config hash")
        knowledge.record_knowledge(
            self.root, "solution", "k3 fix", "Fix cache",
            "Recompute the cache key", links=[FILE_A], status="implemented",
            verification="statically-extracted")
        knowledge.record_knowledge(
            self.root, "workflow", "k3 flow", "Release flow",
            "Build then validate then route", links=[FILE_A], status="active")
        knowledge.record_knowledge(
            self.root, "verification", "k3 verify", "Suite",
            "Knowledge suite passes", links=[FILE_A], status="passed",
            verification="statically-extracted")
        knowledge.record_knowledge(
            self.root, "blocker", "k3 blocker", "Blocked",
            "PO approval pending", links=[FILE_B], status="open")
        before = self.records()
        repeated = knowledge.record_knowledge(
            self.root, "outcome", "k3 memory", "Memory outcome",
            "Delivered the memory slice again", links=[FILE_A],
            status="completed", verification="statically-extracted")
        after = self.records()
        self.assertEqual(outcome["id"], "outcome:k3-memory")
        self.assertEqual(repeated["id"], outcome["id"])
        self.assertEqual(len([record for record in after.values()
                              if record["type"] == "outcome"]), 1)
        self.assertEqual(after[issue["id"]]["root_cause"],
                         "cache key ignored the config hash")
        self.assertEqual(after[issue["id"]]["status"], "open")
        self.assertEqual(after[outcome["id"]]["description"],
                         "Delivered the memory slice again")
        self.assertEqual(before[outcome["id"]]["created_revision"],
                         after[outcome["id"]]["created_revision"])
        related = {rel["type"] for rel in knowledge.load(self.root)["relationships"]
                   if rel["from"] == outcome["id"]}
        self.assertIn("documents", related)
        report = knowledge.validate(self.root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["quality"]["orphan_records"], [])

    # ------------------------------------------------------- lifecycle ops
    def test_replace_keeps_id_and_relationships(self):
        task = self.report("k3 replace", REPORT_C, "Original report", [FILE_A])
        before = [rel for rel in knowledge.load(self.root)["relationships"]
                  if rel["from"] == task["id"]]
        result = knowledge.replace_record(
            self.root, task["id"], summary="Replaced summary", reason="source verified")
        record = self.records()[result["id"]]
        self.assertEqual(record["id"], task["id"])
        self.assertEqual(record["description"], "Replaced summary")
        self.assertEqual(record["replace_history"][0]["description"],
                         "Original report")
        after = [rel for rel in knowledge.load(self.root)["relationships"]
                 if rel["from"] == task["id"]]
        self.assertEqual([(rel["to"], rel["type"]) for rel in after],
                         [(rel["to"], rel["type"]) for rel in before])
        self.assertTrue(knowledge.validate(self.root)["ok"])

    def test_merge_consolidates_and_preserves_history(self):
        self.report("k3 merge", REPORT_A, "Merge topic", [FILE_A])
        canonical = knowledge.record_knowledge(
            self.root, "business_rule", "k3-rule", "Rule A",
            "Orders require a status", links=[FILE_A], status="active")
        duplicate = knowledge.record_knowledge(
            self.root, "business_rule", "k3-rule-dup", "Rule A duplicate",
            "Orders require a status value", links=[FILE_B], status="active")
        consumer = knowledge.record_knowledge(
            self.root, "solution", "k3-consumer", "Consumer",
            "Uses the rule", links=[duplicate["id"]], status="proposed")
        result = knowledge.merge_records(
            self.root, canonical["id"], [duplicate["id"]], reason="duplicate rule")
        records = self.records()
        self.assertEqual(records[canonical["id"]]["lifecycle_status"], "active")
        self.assertIn(duplicate["id"], records[canonical["id"]]["aliases"])
        self.assertEqual(records[canonical["id"]]["merge_history"][0]["description"],
                         "Orders require a status value")
        self.assertEqual(records[duplicate["id"]]["lifecycle_status"], "superseded")
        self.assertEqual(records[duplicate["id"]]["merged_into"], canonical["id"])
        self.assertEqual(records[duplicate["id"]]["superseded_by"], canonical["id"])
        rels = knowledge.load(self.root)["relationships"]
        consumer_targets = {rel["to"] for rel in rels
                            if rel["from"] == consumer["id"] and rel["type"] == "documents"}
        self.assertEqual(consumer_targets, {canonical["id"]})
        self.assertTrue(any(rel["from"] == canonical["id"] and rel["type"] == "supersedes"
                            and rel["to"] == duplicate["id"] for rel in rels))
        self.assertGreaterEqual(result["retargeted_relationships"], 2)
        journal = json.loads(knowledge.journal_path(self.root).read_text(encoding="utf-8"))
        self.assertEqual(journal["status"], "committed")
        report = knowledge.validate(self.root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["quality"]["broken_references"], [])

    def test_unsafe_merge_is_refused_atomically(self):
        rule = knowledge.record_knowledge(
            self.root, "business_rule", "k3-a", "Rule A", "Rule one", status="active")
        issue = knowledge.record_knowledge(
            self.root, "issue", "k3-b", "Issue", "Issue one", status="open")
        revision_before = knowledge.load(self.root)["revision"]
        before = knowledge.dictionary_path(self.root).read_bytes()
        with self.assertRaises(ValueError):
            knowledge.merge_records(self.root, rule["id"], [issue["id"]])
        self.assertEqual(knowledge.dictionary_path(self.root).read_bytes(), before)
        self.assertEqual(knowledge.load(self.root)["revision"], revision_before)
        knowledge.supersede_record(self.root, rule["id"], issue["id"])
        archived = knowledge.record_knowledge(
            self.root, "business_rule", "k3-c", "Rule C", "Rule three", status="active")
        revision_before = knowledge.load(self.root)["revision"]
        before = knowledge.dictionary_path(self.root).read_bytes()
        with self.assertRaises(ValueError):
            knowledge.merge_records(self.root, archived["id"], [rule["id"]])
        self.assertEqual(knowledge.dictionary_path(self.root).read_bytes(), before)
        self.assertEqual(knowledge.load(self.root)["revision"], revision_before)

    def test_supersede_preserves_history_and_demotes_ranking(self):
        self.report("k3 decision", REPORT_A, "Decision topic", [FILE_A])
        old = knowledge.record_decision(
            self.root, "k3-old", "Old contract", "approved",
            "Keep the PUT contract", topic="task:k3-decision")
        new = knowledge.record_decision(
            self.root, "k3-new", "New contract", "approved",
            "Move to PATCH contract", topic="task:k3-decision")
        knowledge.supersede_record(self.root, old["id"], new["id"],
                                   reason="contract revision")
        records = self.records()
        self.assertEqual(records[old["id"]]["lifecycle_status"], "superseded")
        self.assertEqual(records[old["id"]]["superseded_by"], new["id"])
        results = knowledge.search(knowledge.load(self.root), "contract",
                                   record_type="decision", limit=10)
        active = [item["id"] for item in results if not item["historical"]]
        self.assertEqual(active, [new["id"]])
        self.assertTrue(next(item for item in results
                             if item["id"] == old["id"])["historical"])
        self.assertTrue(knowledge.validate(self.root)["ok"])

    # --------------------------------------------------------- quality
    def test_conflicting_decisions_are_confirmed_but_not_deleted(self):
        self.report("k3 conflict", REPORT_A, "Conflict topic", [FILE_A])
        approved = knowledge.record_decision(
            self.root, "k3-approve", "Approved", "approved",
            "Ship the endpoint", topic="task:k3-conflict")
        rejected = knowledge.record_decision(
            self.root, "k3-reject", "Rejected", "rejected",
            "Do not ship the endpoint", topic="task:k3-conflict")
        quality = knowledge.quality_report(self.root)
        conflict = next(item for item in quality["conflicts"]
                        if item["kind"] == "status-conflict")
        self.assertEqual(set(conflict["records"]),
                         {approved["id"], rejected["id"]})
        report = knowledge.validate(self.root)
        self.assertTrue(report["ok"])
        self.assertTrue(any("Knowledge conflict" in warning
                            for warning in report["warnings"]))
        records = self.records()
        self.assertEqual(records[approved["id"]]["lifecycle_status"], "active")
        self.assertEqual(records[rejected["id"]]["lifecycle_status"], "active")

    def test_suspected_duplication_requires_review_not_merge(self):
        first = knowledge.record_knowledge(
            self.root, "workflow", "k3-flow-a", "Deploy flow",
            "Build then validate then deploy the release safely", status="active")
        second = knowledge.record_knowledge(
            self.root, "workflow", "k3-flow-b", "Deploy flow",
            "Build then validate then deploy the release safely", status="active")
        quality = knowledge.quality_report(self.root)
        pair = next(item for item in quality["suspected_duplication"]
                    if set(item["records"]) == {first["id"], second["id"]})
        self.assertTrue(pair["review_required"])
        self.assertEqual(quality["counts"]["suspected_duplication"], 1)
        records = self.records()
        self.assertEqual(records[first["id"]]["lifecycle_status"], "active")
        self.assertEqual(records[second["id"]]["lifecycle_status"], "active")
        self.assertFalse(any(rel["type"] == "supersedes"
                             for rel in knowledge.load(self.root)["relationships"]))

    def test_stale_orphan_and_broken_reference_detection(self):
        task = self.report("k3 stale", REPORT_A, "Stale topic", [FILE_A])
        self.report("k3 keep", REPORT_B, "Keep topic", [FILE_B])
        orphan = knowledge.record_knowledge(
            self.root, "solution", "k3-orphan", "Orphan", "Unlinked solution",
            status="proposed")
        with open(self.root / FILE_A, "a", encoding="utf-8") as handle:
            handle.write("\n// drift\n")
        self.rebuild()
        quality = knowledge.quality_report(self.root)
        self.assertIn(task["id"], {item["id"] for item in quality["outdated"]})
        self.assertIn(orphan["id"],
                      {item["id"] for item in quality["orphan_records"]})
        (self.root / REPORT_B).unlink()
        quality = knowledge.quality_report(self.root)
        broken = {item["id"] for item in quality["broken_references"]
                  if item["kind"] == "missing-report"}
        self.assertIn("task:k3-keep", broken)

    def test_freshness_marks_only_affected_linked_knowledge(self):
        alpha = self.report("k3 alpha", REPORT_A, "Alpha topic", [FILE_A])
        beta = self.report("k3 beta", REPORT_B, "Beta topic", [FILE_B])
        beta_revision = self.records()[beta["id"]]["updated_revision"]
        with open(self.root / FILE_A, "a", encoding="utf-8") as handle:
            handle.write("\n// changed\n")
        records = self.rebuild()
        self.assertEqual(records[alpha["id"]]["verification_status"],
                         "needs-verification")
        self.assertTrue(records[alpha["id"]]["stale_links"])
        self.assertEqual(records[beta["id"]]["verification_status"], "unverified")
        self.assertFalse(records[beta["id"]].get("stale_links"))
        self.assertEqual(records[beta["id"]]["updated_revision"], beta_revision)
        quality = knowledge.quality_report(self.root)
        self.assertEqual({item["id"] for item in quality["outdated"]}, {alpha["id"]})

    def test_configurable_limits_cap_writes_and_flag_excess(self):
        long_task = self.report("k3 limits", REPORT_A,
                                "Token limit subject stays short", [FILE_A])
        self.set_limits(canonical_topic_report=3, relationship_description=2,
                        final_task_summary=4, progress_update=2,
                        file_description=5, class_description=4,
                        method_description=3)
        limited = knowledge.record_knowledge(
            self.root, "workflow", "k3-limited", "Limited",
            "one two three four five", links=[FILE_A], status="active")
        self.assertLessEqual(len(limited["description"].split()), 3)
        rel = next(item for item in knowledge.load(self.root)["relationships"]
                   if item["from"] == limited["id"] and item["type"] == "documents")
        self.assertLessEqual(len(rel["description"].split()), 2)
        report = knowledge.validate(self.root)
        self.assertIn(long_task["id"],
                      {item["id"] for item in report["quality"]["excessive_length"]})
        self.assertTrue(any("Documentation over limit" in warning
                            for warning in report["warnings"]))

    def test_missing_evidence_and_unverified_claims(self):
        solution = knowledge.record_knowledge(
            self.root, "solution", "k3-claim", "Claim", "Implemented the fix",
            status="implemented")
        quality = knowledge.quality_report(self.root)
        self.assertIn(solution["id"],
                      {item["id"] for item in quality["unverified_claims"]})
        knowledge.record_knowledge(
            self.root, "solution", "k3-claim", "Claim", "Implemented the fix",
            verification="statically-extracted")
        quality = knowledge.quality_report(self.root)
        self.assertNotIn(solution["id"],
                         {item["id"] for item in quality["unverified_claims"]})
        dictionary = knowledge.load(self.root)
        for record in dictionary["records"]:
            if record["id"] == solution["id"]:
                record["evidence"] = []
        knowledge._save(self.root, dictionary)
        report = knowledge.validate(self.root)
        self.assertIn(solution["id"],
                      {item["id"] for item in report["quality"]["missing_evidence"]})

    # -------------------------------------------------------- finalize
    def test_finalize_records_outcome_updates_in_place_and_reports_gaps(self):
        payload, code = knowledge.finalize(self.root, outcome={
            "topic": "k3 finalize", "summary": "K3 slice delivered",
            "status": "completed", "links": [FILE_A],
            "verification": "statically-extracted"})
        self.assertEqual(code, 0, payload["validation"]["warnings"])
        self.assertEqual(payload["outcome"], "outcome:k3-finalize")
        self.assertIn(f"task:scope/{SCOPE_STEM}",
                      {item["id"] for item in payload["pending_post_task_updates"]})
        self.assertTrue(payload["automated"] and payload["manual"])
        self.assertIn("quality", payload["validation"])
        second, code = knowledge.finalize(self.root)
        self.assertEqual(second["outcome"], None)
        self.assertEqual(second["pending_post_task_updates"], [])
        third, code = knowledge.finalize(self.root, outcome={
            "topic": "k3 finalize", "summary": "K3 slice rechecked",
            "status": "completed", "links": [FILE_A],
            "verification": "statically-extracted"})
        outcomes = [record for record in knowledge.load(self.root)["records"]
                    if record["type"] == "outcome"]
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]["description"], "K3 slice rechecked")
        self.assertEqual(third["outcome"], "outcome:k3-finalize")


if __name__ == "__main__":
    unittest.main()
