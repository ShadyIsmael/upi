"""Focused K5 tests: mandatory knowledge-first lifecycle and closure gating.

All lifecycles run on disposable neutral fixture repositories. The suite never
reads or writes this repository's workflow ledger or knowledge dictionary.
"""
import importlib.util
import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import upi_testkit as tk

upi = tk.upi
REPO_ROOT = tk.REPO_ROOT

FILE_A = "backend/Orders/Api/OrderStatusController.cs"
FILE_B = "backend/Orders/Persistence/OrderRepository.cs"
REPORT = "docs/reports/k5-report.md"


def load_workflow():
    spec = importlib.util.spec_from_file_location(
        "upi_workflow_under_test_k5", REPO_ROOT / "workflow.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_knowledge():
    spec = importlib.util.spec_from_file_location(
        "upi_knowledge_under_test_k5", REPO_ROOT / "knowledge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


workflow = load_workflow()
knowledge = load_knowledge()

FINALIZE_OK = {
    "validation": {"ok": True, "warnings": []},
    "pending_post_task_updates": 0,
    "automated": ["source record and relationship refresh"],
}
FINALIZE_ERROR = {"validation": {"ok": False, "warnings": [], "errors": ["bad"]},
                  "pending_post_task_updates": 0}
TARGET = "outcome:k5-demo"
LOOKUP = {TARGET: {"exists": True, "created_revision": 6, "updated_revision": 6}}


class WorkflowK5Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        tk.install_test_config(self.root)
        tk.write_files(self.root, tk.BASE_FILES)
        (self.root / "docs" / "reports").mkdir(parents=True)
        (self.root / REPORT).write_text("# K5 report\n\nBody.\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    # ---------------------------------------------------------------- helpers
    def begin(self, **options):
        kwargs = dict(task="K5 lifecycle", agent="agent-a",
                      freshness={"snapshot": "snapshot-1", "updated": False,
                                 "validated": True},
                      knowledge_baseline={"revision": 5, "available": True})
        kwargs.update(options)
        return workflow.begin(self.root, **kwargs)

    def record(self, task_id, step, agent="agent-a", **evidence):
        return workflow.record_step(self.root, task_id=task_id, step=step,
                                    agent=agent, evidence=evidence)

    def complete_steps(self, task_id, changed=(FILE_A,), agent="agent-a",
                       knowledge_op="outcome", knowledge_id=TARGET,
                       knowledge_exists=False):
        self.record(task_id, "memory", agent=agent, query="orders status",
                    knowledge_ids=[knowledge_id])
        self.record(task_id, "dictionary", agent=agent, query="OrderStatusController")
        self.record(task_id, "relationships", agent=agent,
                    knowledge_ids=[knowledge_id])
        self.record(task_id, "source", agent=agent,
                    files=[f"{FILE_A}:10-40", f"{FILE_B}:1-20"],
                    justification="entry point and repository named by task")
        self.record(task_id, "implement", agent=agent, changed_files=list(changed),
                    note="implemented")
        self.record(task_id, "verify", agent=agent, command="python -m unittest",
                    exit_code=0)
        if knowledge_op:
            self.record(task_id, "knowledge_update", agent=agent,
                        knowledge_op=knowledge_op, knowledge_id=knowledge_id,
                        knowledge_exists=knowledge_exists)
        else:
            self.record(task_id, "knowledge_update", agent=agent,
                        no_change="no knowledge change")

    def close(self, task_id, **options):
        kwargs = dict(finalize_result=FINALIZE_OK, finalize_code=0,
                      knowledge_lookup=LOOKUP,
                      freshness={"snapshot": "snapshot-2", "updated": False,
                                 "validated": True})
        kwargs.update(options)
        return workflow.close(self.root, task_id=task_id, **kwargs)

    def ledger(self, task_id):
        return json.loads(workflow.task_path(self.root, task_id).read_text(encoding="utf-8"))

    # --------------------------------------------------------------- contract
    def test_contract_matches_shipped_artifact(self):
        shipped = json.loads((REPO_ROOT / "integrations" /
                              "workflow-contract.json").read_text(encoding="utf-8"))
        self.assertEqual(shipped, workflow.contract())
        self.assertEqual(shipped["schema"], "upi-workflow-contract/1")
        self.assertEqual(len(shipped["steps"]), 10)
        self.assertEqual([step["id"] for step in shipped["steps"]],
                         list(workflow.STEP_IDS))
        boundaries = shipped["enforcement_boundaries"]
        self.assertTrue(boundaries["mechanical"])
        self.assertTrue(boundaries["instructional"])
        self.assertIn("cannot prove", boundaries["statement"])

    # ---------------------------------------------------------------- closure
    def test_full_implementation_lifecycle_closes(self):
        task = self.begin()
        self.complete_steps(task["task_id"])
        payload, code = self.close(task["task_id"])
        self.assertEqual(code, 0)
        self.assertTrue(payload["closed"])
        stored = self.ledger(task["task_id"])
        self.assertEqual(stored["status"], "closed")
        self.assertTrue(stored["steps"]["maintain"])
        self.assertTrue(stored["steps"]["finalize"])
        self.assertEqual(stored["closure"]["finalize_exit_code"], 0)

    def test_missing_mandatory_step_blocks_closure(self):
        task = self.begin()
        self.record(task["task_id"], "memory", query="orders")
        self.record(task["task_id"], "dictionary", query="orders")
        payload, code = self.close(task["task_id"])
        self.assertEqual(code, 4)
        self.assertFalse(payload["closed"])
        self.assertIn("relationships", payload["missing_steps"])
        self.assertEqual(self.ledger(task["task_id"])["status"], "open")
        status = workflow.status(self.root, task["task_id"])
        self.assertIn("implement", status["missing_steps"])

    def test_closure_blocks_without_knowledge_finalize(self):
        task = self.begin()
        self.complete_steps(task["task_id"])
        payload, code = self.close(task["task_id"], finalize_result=None)
        self.assertEqual(code, 5)
        self.assertFalse(payload["closed"])
        self.assertIn("finalize", " ".join(payload["errors"]).lower())

    def test_finalize_validation_errors_block_closure(self):
        task = self.begin()
        self.complete_steps(task["task_id"])
        payload, code = self.close(task["task_id"], finalize_result=FINALIZE_ERROR,
                                   finalize_code=2)
        self.assertEqual(code, 5)
        self.assertFalse(payload["closed"])

    def test_stale_index_blocks_no_change_closure_without_finalize(self):
        task = self.begin(mode="no-change")
        for step, evidence in (
            ("memory", {"query": "orders"}),
            ("dictionary", {"query": "orders"}),
            ("relationships", {"knowledge_ids": [TARGET]}),
            ("source", {"justification": "no source reading required"}),
            ("implement", {"no_change": "answered from knowledge only"}),
            ("verify", {"no_change": "no code changed"}),
            ("knowledge_update", {"no_change": "no knowledge change"}),
        ):
            self.record(task["task_id"], step, **evidence)
        payload, code = self.close(
            task["task_id"], finalize_result=None,
            freshness={"snapshot": "snapshot-2", "updated": True, "validated": True})
        self.assertEqual(code, 5)
        self.assertFalse(payload["closed"])

    def test_no_change_mode_closes_with_deferred_maintenance(self):
        task = self.begin(mode="no-change")
        for step, evidence in (
            ("memory", {"query": "orders"}),
            ("dictionary", {"query": "orders"}),
            ("relationships", {"knowledge_ids": [TARGET]}),
            ("source", {"justification": "no source reading required"}),
            ("implement", {"no_change": "answered from knowledge only"}),
            ("verify", {"no_change": "no code changed"}),
            ("knowledge_update", {"no_change": "no knowledge change"}),
        ):
            self.record(task["task_id"], step, **evidence)
        payload, code = self.close(task["task_id"], finalize_result=None)
        self.assertEqual(code, 0)
        stored = self.ledger(task["task_id"])
        self.assertIn("no-change", stored["closure"]["deferred"])

    def test_abandoned_task_cannot_close(self):
        task = self.begin()
        workflow.abandon(self.root, task_id=task["task_id"], reason="superseded")
        payload, code = self.close(task["task_id"])
        self.assertEqual(code, 5)
        self.assertFalse(payload["closed"])
        payload, code = self.close(task["task_id"])
        self.assertEqual(code, 5)
        self.assertFalse(payload["closed"])

    # -------------------------------------------------------------- knowledge
    def test_duplicate_create_refused_at_step_time(self):
        task = self.begin()
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "knowledge_update",
                        knowledge_op="create", knowledge_id=TARGET,
                        knowledge_exists=True)

    def test_duplicate_report_prevention_at_closure(self):
        task = self.begin()
        self.complete_steps(task["task_id"], knowledge_op="create")
        payload, code = self.close(
            task["task_id"],
            knowledge_lookup={TARGET: {"exists": True, "created_revision": 2,
                                       "updated_revision": 6}})
        self.assertEqual(code, 5)
        self.assertIn("Duplicate report prevention", " ".join(payload["errors"]))

    def test_knowledge_record_must_advance_after_baseline(self):
        task = self.begin()
        self.complete_steps(task["task_id"], knowledge_op="update",
                            knowledge_exists=True)
        payload, code = self.close(
            task["task_id"],
            knowledge_lookup={TARGET: {"exists": True, "created_revision": 1,
                                       "updated_revision": 5}})
        self.assertEqual(code, 5)
        self.assertIn("not updated during the task", " ".join(payload["errors"]))

    def test_referenced_records_must_resolve_at_closure(self):
        task = self.begin()
        self.complete_steps(task["task_id"])
        self.record(task["task_id"], "memory", query="another topic",
                    knowledge_ids=["outcome:missing"])
        lookup = dict(LOOKUP)
        lookup["outcome:missing"] = {"exists": False, "created_revision": 0,
                                     "updated_revision": 0}
        payload, code = self.close(task["task_id"], knowledge_lookup=lookup)
        self.assertEqual(code, 5)
        self.assertIn("Referenced knowledge record not found",
                      " ".join(payload["errors"]))

    def test_missing_knowledge_record_blocks_closure(self):
        task = self.begin()
        self.complete_steps(task["task_id"])
        payload, code = self.close(
            task["task_id"],
            knowledge_lookup={TARGET: {"exists": False, "created_revision": 0,
                                       "updated_revision": 0}})
        self.assertEqual(code, 5)
        self.assertIn("not found", " ".join(payload["errors"]))

    def test_knowledge_update_requires_operation_and_op_rules(self):
        task = self.begin()
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "knowledge_update", knowledge_id=TARGET)
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "knowledge_update", knowledge_op="update",
                        knowledge_id=TARGET, knowledge_exists=False)
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "knowledge_update", knowledge_op="create",
                        knowledge_id=TARGET)

    # ------------------------------------------------------------------ scope
    def test_out_of_scope_change_requires_justified_expansion(self):
        task = self.begin(owns=["backend/Orders/Api/**"])
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "implement", changed_files=[FILE_B])
        with self.assertRaises(workflow.WorkflowError):
            workflow.expand(self.root, task_id=task["task_id"], agent="agent-a",
                            reason="", files=[FILE_B])
        expanded = workflow.expand(self.root, task_id=task["task_id"],
                                   agent="agent-a",
                                   reason="repository symbol named by the task",
                                   files=[FILE_B])
        self.assertEqual(len(expanded["scope"]["expansions"]), 1)
        self.record(task["task_id"], "implement", changed_files=[FILE_B])
        self.assertIn(FILE_B, self.ledger(task["task_id"])["changed_files"])

    def test_unsafe_and_missing_paths_refused(self):
        task = self.begin()
        for bad in ("../outside.cs", "/etc/passwd", "C:/Windows/win.ini",
                    "backend/Orders/Missing.cs"):
            with self.assertRaises(workflow.WorkflowError):
                self.record(task["task_id"], "source", files=[bad],
                            justification="probe")
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "implement", changed_files=[bad])

    def test_source_step_requires_justification(self):
        task = self.begin()
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "source", files=[FILE_A])
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "source")
        recorded = self.record(task["task_id"], "source",
                               justification="no source reading required")
        self.assertEqual(recorded["completed_steps"].count("source"), 1)

    # --------------------------------------------------------- fallback router
    def test_fallback_manifest_requires_reason(self):
        manifest = self.root / "docs" / "architecture" / "task-scopes" / "m.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("{}", encoding="utf-8")
        with self.assertRaises(workflow.WorkflowError):
            self.begin(manifest="docs/architecture/task-scopes/m.json")
        task = self.begin(manifest="docs/architecture/task-scopes/m.json",
                          fallback_reason="dictionary search found no structural anchor")
        self.assertEqual(task["manifest"]["kind"], "legacy-adaptive-router-fallback")
        with self.assertRaises(workflow.WorkflowError):
            self.begin(fallback_reason="reason without manifest")

    # ------------------------------------------------------ multi-agent support
    def test_parallel_agents_share_knowledge_and_detect_conflicts(self):
        task = self.begin(owns=["backend/Orders/Api/**"])
        workflow.join(self.root, task_id=task["task_id"], agent="agent-b",
                      owns=["docs/reports/**"])
        with self.assertRaises(workflow.WorkflowError):
            workflow.join(self.root, task_id=task["task_id"], agent="agent-c",
                          owns=["backend/Orders/Api/OrderStatusController.cs"])
        self.complete_steps(task["task_id"], agent="agent-a", changed=[FILE_A])
        self.record(task["task_id"], "dictionary", agent="agent-b",
                    query="report topic", knowledge_ids=[TARGET])
        status = workflow.status(self.root, task["task_id"])
        self.assertEqual([entry["id"] for entry in status["agents"]],
                         ["agent-a", "agent-b"])
        self.assertIn(TARGET, status["reuse_knowledge"])

    def test_steps_require_joined_agent_and_reject_automatic_steps(self):
        task = self.begin()
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "memory", agent="stranger", query="x")
        for automatic in ("freshness", "maintain", "finalize"):
            with self.assertRaises(workflow.WorkflowError):
                self.record(task["task_id"], automatic)
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "unknown-step")

    def test_relationship_and_memory_steps_need_evidence(self):
        task = self.begin()
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "relationships")
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "memory")
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "dictionary")

    # ------------------------------------------------------------- reporting
    def test_verification_records_exit_code(self):
        task = self.begin()
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "verify", command="pytest")
        self.record(task["task_id"], "verify", command="pytest", exit_code=1)
        record = self.ledger(task["task_id"])["steps"]["verify"][0]
        self.assertEqual(record["outcome"], "failed")
        self.assertEqual(record["exit_code"], 1)

    def test_report_only_mode_requires_a_knowledge_update(self):
        task = self.begin(mode="report-only")
        for step, evidence in (
            ("memory", {"query": "reports"}),
            ("dictionary", {"query": "reports"}),
            ("relationships", {"knowledge_ids": [TARGET]}),
            ("source", {"justification": "no source reading required"}),
            ("implement", {"changed_files": [REPORT]}),
            ("verify", {"command": "word-count docs/reports/k5-report.md",
                        "exit_code": 0}),
            ("verify", {"command": "grep -c K5 docs/reports/k5-report.md",
                        "exit_code": 0}),
        ):
            self.record(task["task_id"], step, **evidence)
        payload, code = self.close(task["task_id"])
        self.assertEqual(code, 4)
        self.assertIn("knowledge_update", payload["missing_steps"])

    def test_report_only_rejects_no_change_shortcuts(self):
        task = self.begin(mode="report-only")
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "implement", no_change="no report")
        with self.assertRaises(workflow.WorkflowError):
            self.record(task["task_id"], "knowledge_update",
                        no_change="no knowledge change")

    def test_list_and_journal_are_append_only(self):
        task = self.begin()
        listing = workflow.list_tasks(self.root)
        self.assertEqual(listing["count"], 1)
        journal = workflow.journal_path(self.root)
        before = journal.read_text(encoding="utf-8").splitlines()
        self.record(task["task_id"], "memory", query="orders")
        after = journal.read_text(encoding="utf-8").splitlines()
        self.assertEqual(after[:len(before)], before)
        self.assertGreater(len(after), len(before))
        events = [json.loads(line)["event"] for line in after]
        self.assertIn("begin", events)
        self.assertIn("step:memory", events)

    # -------------------------------------------------------------- safety
    def test_workflow_writes_only_under_its_directory(self):
        before = self.snapshot_tree()
        task = self.begin()
        self.complete_steps(task["task_id"])
        self.close(task["task_id"])
        after = self.snapshot_tree()
        changed = sorted(set(before.items()) ^ set(after.items()))
        paths = {rel for rel, _ in changed}
        for rel in paths:
            self.assertTrue(rel.startswith("docs/architecture/workflow/"), rel)
        self.assertIn(f"docs/architecture/workflow/tasks/{task['task_id']}.json", paths)

    def test_preexisting_change_is_flagged_not_claimed(self):
        old = time.time() - 7200
        os.utime(self.root / FILE_B, (old, old))
        task = self.begin(now=time.time())
        self.complete_steps(task["task_id"], changed=[FILE_B])
        payload, code = self.close(task["task_id"])
        self.assertEqual(code, 0)
        self.assertTrue(any("pre-existing" in item for item in payload["warnings"]))

    # -------------------------------------------------------------- recovery
    def test_recovery_restores_backup_and_reports_unrecoverable(self):
        task = self.begin()
        self.record(task["task_id"], "memory", query="orders")
        path = workflow.task_path(self.root, task["task_id"])
        path.write_text("{ truncated", encoding="utf-8")
        result = workflow.recover(self.root)
        self.assertTrue(result["ok"])
        self.assertIn(task["task_id"], result["recovered"])
        self.assertEqual(workflow.status(self.root, task["task_id"])["status"], "open")

        path.unlink()
        Path(str(path) + ".bak").unlink()
        result = workflow.recover(self.root, task["task_id"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["unrecoverable"][0]["task_id"], task["task_id"])

    def test_closure_is_idempotence_guarded(self):
        task = self.begin()
        self.complete_steps(task["task_id"])
        self.assertEqual(self.close(task["task_id"])[1], 0)
        with self.assertRaises(workflow.WorkflowError):
            self.close(task["task_id"])

    # ------------------------------------------------------------ CLI end to end
    def test_cli_lifecycle_runs_real_freshness_and_finalize(self):
        cfg = upi.load_config(self.root)
        upi.scan(self.root, cfg, force=True)
        knowledge.build(self.root)

        def cli(*args):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = upi.main(["workflow", "--root", str(self.root), *args])
            payload = json.loads(buffer.getvalue()) if buffer.getvalue().strip() else {}
            return code, payload

        code, begun = cli("--action", "begin", "--task", "K5 CLI check",
                          "--agent", "cli-agent")
        self.assertEqual(code, 0)
        task_id = begun["task_id"]
        self.assertEqual(begun["knowledge_baseline"]["revision"] >= 0, True)

        steps = [
            ("memory", ["--query", "orders status",
                        "--id", "document:docs/reports/k5-report.md"]),
            ("dictionary", ["--query", "OrderStatusController"]),
            ("relationships", ["--id", "document:docs/reports/k5-report.md"]),
            ("source", ["--file", f"{FILE_A}:10-40",
                        "--justification", "task entry point"]),
            ("implement", ["--changed-file", REPORT]),
            ("verify", ["--command", "word-count", "--exit-code", "0"]),
            ("knowledge_update", ["--knowledge-op", "outcome",
                                  "--id", "outcome:k5-cli-check"]),
        ]
        for step, extra in steps:
            code, payload = cli("--action", "step", "--task-id", task_id,
                                "--step", step, "--agent", "cli-agent", *extra)
            self.assertEqual(code, 0, (step, payload))

        code, closed = cli("--action", "close", "--task-id", task_id,
                           "--agent", "cli-agent", "--topic", "k5-cli-check",
                           "--title", "K5 CLI check",
                           "--summary", "Lifecycle validated through the CLI",
                           "--status", "completed")
        self.assertEqual(code, 0, closed)
        self.assertTrue(closed["closed"])
        record = knowledge.get_record(self.root, "outcome:k5-cli-check")
        self.assertIsNotNone(record)
        self.assertGreaterEqual(record["updated_revision"], 1)

        code, status = cli("--action", "status", "--task-id", task_id)
        self.assertEqual(code, 0)
        self.assertEqual(status["status"], "closed")

    # -------------------------------------------------------------- utilities
    def snapshot_tree(self):
        rows = {}
        for path in sorted(self.root.rglob("*")):
            if path.is_file():
                rel = path.relative_to(self.root).as_posix()
                rows[rel] = path.stat().st_mtime_ns
        return rows


if __name__ == "__main__":
    unittest.main()
