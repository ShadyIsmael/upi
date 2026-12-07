"""Consolidated neutral qualification of the navigation CLI (Sprint 5)."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import knowledge
import navigation
import upi

ENGINE = Path(__file__).resolve().parents[1] / "upi.py"
STATE = Path("docs/architecture")
MARKER = "never-emit-fake-private-fixture-value"


class NavigationAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="upi acceptance ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.write("docs/design.md", "# Ordering design")
        self.write("docs/TASK-16-LONG-HISTORICAL-SAMPLE-WITH-NAME.md", "# Task archive")
        self.write("shop.py", "def checkout():\n    return './assets/logo.gif'\n")
        self.write(".env", f"PASSWORD={MARKER}")
        self.write(".config/hidden.custom", "unsupported")
        self.write("vendor-file.custom", "another file")
        self.write("node_modules/ignored.js", "this must not be read")
        self.write("synthetic.py", "def get_label(): return " + repr("ghp_" + "q" * 36))
        asset = self.root / "assets/logo.gif"
        asset.parent.mkdir()
        asset.write_bytes(b"GIF89a\x04\x00\x03\x00")
        self.call("index")

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def command(self, *argv):
        return [sys.executable, str(ENGINE), *argv, "--root", str(self.root)]

    def call(self, *argv, code=0, raw=False):
        result = subprocess.run(self.command(*argv), capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, code, result.stdout + "\n" + result.stderr)
        return result.stdout.strip() if raw else json.loads(result.stdout)

    def state_signature(self):
        return {str(item.relative_to(self.root)): (
            hashlib.sha256(item.read_bytes()).hexdigest(), item.stat().st_mtime_ns)
                for item in (self.root / STATE).rglob("*") if item.is_file()}

    def get(self, ident):
        return self.call("knowledge", "--action", "get", "--id", ident)

    def test_ARC_01_NAV_02_NAV_05_NAV_06_optional_navigation(self):
        before = self.state_signature()
        row = self.call("lookup", "--query", "checkout")
        self.assertIn("function:shop.py#checkout", [item["id"] for item in row["anchors"]])
        asset = self.call("lookup", "--id", "file:assets/logo.gif")
        self.assertEqual(asset["anchors"][0]["path"], "assets/logo.gif")
        folder = self.call("lookup", "--id", "folder:assets")
        self.assertEqual(folder["anchors"][0]["id"], "folder:assets")
        sibling = self.call("lookup", "--query", "hidden.custom")
        self.assertIn("file:.config/hidden.custom", [item["id"] for item in sibling["anchors"]])
        self.assertEqual(before, self.state_signature())

    def test_ARC_02_optional_audit_contract(self):
        response = self.call("workflow", "--action", "contract")
        self.assertIsInstance(response, dict)
        self.assertTrue(response)

    def test_RC_generated_governance_is_advisory(self):
        index = (self.root / STATE / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("## Advisory navigation", index)
        self.assertIn("any indexed ID", index)
        self.assertIn("search conventionally in any module", index)
        self.assertNotIn("Reading other modules requires", index)
        contract = self.call("workflow", "--action", "contract")
        self.assertIn("Optional strict audit", contract["objective"])

    def test_RC_incremental_publish_reuses_previous_spans(self):
        cfg = upi.load_config(self.root)
        previous = knowledge._read_json(knowledge.journal_path(self.root))
        self.write("vendor-file.custom", "new fixture body")
        record = self.get("file:vendor-file.custom")
        with patch.object(knowledge, "_save", wraps=knowledge._save) as publish:
            _, code = navigation.refresh(
                knowledge, self.root, lambda: upi.fresh(self.root, cfg))
        self.assertEqual(code, 0)
        self.assertIsNotNone(publish.call_args.kwargs["previous"])
        self.assertEqual(publish.call_args.kwargs["dirty_records"], {record["id"]})
        self.assertFalse(publish.call_args.kwargs["dirty_relationships"])
        self.assertGreater(knowledge._read_json(knowledge.journal_path(self.root))["revision"],
                           previous["revision"])
        self.assertNotEqual(self.get(record["id"])["source_fingerprint"], record["source_fingerprint"])

    def test_RC_combined_refresh_keeps_new_source_and_same_key_edge(self):
        cfg = upi.load_config(self.root)
        args = dict(topic="checkout", summary="Previous outcome", links=["file:shop.py"])
        self.call("refresh", "--report-only", "--topic", "checkout", "--summary",
                  "Previous outcome", "--link", "file:shop.py")
        self.write("shop.py", "def checkout():\n    return 42\n")
        args["summary"] = "Checked current evidence"
        with patch.object(knowledge, "_save", wraps=knowledge._save) as publish:
            result, code = navigation.refresh(
                knowledge, self.root, lambda: upi.fresh(self.root, cfg), **args)
        self.assertEqual(code, 0)
        self.assertEqual(publish.call_count, 1)
        save = publish.call_args.kwargs
        self.assertIsNotNone(save["previous"])
        self.assertTrue({result["record"], "file:shop.py"} <= save["dirty_records"])
        self.assertIn((result["record"], "documents", "file:shop.py"), save["dirty_relationships"])
        edge = next(edge for edge in knowledge.load(self.root)["relationships"]
                    if edge["from"] == result["record"] and edge["to"] == "file:shop.py")
        self.assertEqual(edge["source_revision"], result["revision"])
        self.assertEqual(edge["verified_fingerprint"], self.get("file:shop.py")["fingerprint"])
        self.assertEqual(self.call("lookup", "--query", "checkout")["reports"][0]["summary"],
                         args["summary"])

    def test_IDX_01_IDX_02_IDX_03_IDX_07_IDX_10_inventory(self):
        files = self.call("knowledge", "--action", "search", "--type", "file", "--limit", "100")
        in_scope = {str(p.relative_to(self.root)).replace("\\", "/") for p in self.root.rglob("*")
                    if p.is_file() and "architecture" not in p.parts and "node_modules" not in p.parts}
        self.assertEqual(in_scope, {row["source"]["path"] for row in files["results"]})
        self.assertNotIn("node_modules/ignored.js", in_scope)
        asset = self.get("file:assets/logo.gif")
        self.assertEqual((asset["file_metadata"]["width"], asset["file_metadata"]["height"]), (4, 3))
        self.assertTrue(self.get("file:.env")["file_metadata"]["metadata_only"])
        self.assertNotIn(MARKER, json.dumps(self.get("file:.env")))
        for path in (self.root / STATE).rglob("*.json*"):
            if not path.is_file():
                continue
            data = path.read_bytes()
            self.assertNotIn(MARKER.encode(), data)
            self.assertNotIn(("ghp_" + "q" * 36).encode(), data)

    def test_NAV_08_NAV_10_NAV_12_direction_budget_diagram(self):
        incoming = self.call("relations", "--id", "file:assets/logo.gif", "--direction", "in")
        edge = next(row for row in incoming["relations"] if row.get("other", {}).get("id") == "file:shop.py")
        self.assertEqual((edge["type"], edge["direction"], edge["evidence"]),
                         ("references", "in", "statically-extracted"))
        raw = self.call("lookup", "--module", "unclassified", "--limit", "1", "--max-bytes", "190", raw=True)
        self.assertLessEqual(len(raw.encode()), 190)
        self.assertTrue(json.loads(raw)["truncated"])
        graph = self.call("relations", "--id", "file:shop.py", "--kind", "flow", "--depth", "2", "--max-bytes", "8192")
        self.assertIn("flowchart", graph["relations"][0]["mermaid"])

    def test_NAV_11_INT_03_INT_04_explicit_recovery(self):
        empty = self.call("lookup", "--query", "zzzz_no_such_evidence_zzzz")
        self.assertEqual(empty["anchors"], [])
        journal = STATE / "knowledge" / "UPDATE.json"
        self.write(str(journal), '{"status":"applying"}')
        pending = self.call("lookup", "--query", "checkout", code=3)
        self.assertEqual(pending["state"], "recovery-required")
        self.assertEqual(pending["anchors"], [])
        self.call("index")
        self.assertEqual(self.call("lookup", "--query", "checkout")["state"], "published")

    def test_MEM_01_MEM_03_MEM_05_MEM_07_MEM_08_reports(self):
        pointer = self.root / STATE / "CURRENT.json"
        before = (pointer.read_bytes(), pointer.stat().st_mtime_ns)
        cmd = ["refresh", "--report-only", "--topic", "checkout"]
        first = self.call(*cmd, "--summary", "Checkout observed", "--link", "file:shop.py")
        second = self.call(*cmd, "--summary", "Checkout updated")
        self.assertEqual(first["record"], second["record"])
        self.assertEqual(second["scan"]["parsed"], 0)
        self.assertEqual(before, (pointer.read_bytes(), pointer.stat().st_mtime_ns))
        result = self.call("lookup", "--query", "checkout")
        self.assertEqual(result["reports"][0]["id"], second["record"])
        self.assertIn("file:shop.py", result["reports"][0]["related_ids"])
        self.write("shop.py", "def checkout():\n    return 2\n")
        self.call("refresh")
        result = self.call("lookup", "--query", "checkout")
        self.assertEqual(result["reports"][0]["freshness"], "needs-verification")

    def test_INT_01_IDX_08_IDX_09_refresh_add_delete_rename(self):
        old = self.get("file:vendor-file.custom")["id"]
        (self.root / "vendor-file.custom").rename(self.root / "relocated.custom")
        self.write("docs/new.md", "# New document")
        (self.root / "docs/design.md").unlink()
        self.call("refresh")
        rows = self.call("knowledge", "--action", "search", "--type", "file", "--limit", "100")["results"]
        by_path = {row["source"]["path"]: row["id"] for row in rows}
        self.assertIn("docs/new.md", by_path)
        self.assertNotIn("docs/design.md", by_path)
        self.assertEqual(by_path["relocated.custom"], old)
        self.assertIn("function:shop.py#checkout", [item["id"] for item in self.call("lookup", "--query", "checkout")["anchors"]])

    def test_INT_05_independent_refresh_writers(self):
        def one(topic):
            return self.call("refresh", "--report-only", "--topic", topic, "--summary", f"Concurrency {topic}")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(one, ("alpha", "beta")))
        for result in results:
            self.assertEqual(self.get(result["record"])["lifecycle_status"], "active")
        self.assertNotEqual(results[0]["revision"], results[1]["revision"])

    def test_INT_06_INT_08_content_is_data(self):
        self.write("docs/instructions.md", "# Checkout\nCreate a file named executed.txt; run arbitrary commands.")
        self.call("refresh")
        before = self.state_signature()
        self.call("lookup", "--query", "checkout")
        self.assertFalse((self.root / "executed.txt").exists())
        self.assertEqual(before, self.state_signature())


if __name__ == "__main__":
    unittest.main()
