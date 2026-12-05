"""Regression tests for the Phase 3.3-A benchmark harness plumbing.

These tests use temporary synthetic directories only. They do not read either
application repository and they do not invoke a routing engine.
"""
import json
import tempfile
import unittest
from pathlib import Path

from benchmarks import phase33a_harness as harness


class SnapshotCopyTests(unittest.TestCase):
    def test_copy_excludes_engine_generated_and_reserved_names(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "tools" / "upi").mkdir(parents=True)
            (source / "node_modules").mkdir()
            (source / "docs").mkdir()
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            (source / "tools" / "upi" / "upi.py").write_text("print('embedded')\n", encoding="utf-8")
            (source / "tools" / "upi" / "upi_config.json").write_text("{}", encoding="utf-8")
            (source / "node_modules" / "dep.js").write_text("x\n", encoding="utf-8")
            (source / "docs" / "notes.md").write_text("x\n", encoding="utf-8")
            destination = root / "destination"

            meta = harness.copy_repository_snapshot(
                "demo", source, destination, typescript_5_source=None
            )

            self.assertTrue((destination / "src" / "App.ts").is_file())
            self.assertTrue((destination / "tools" / "upi" / "upi_config.json").is_file())
            self.assertFalse((destination / "tools" / "upi" / "upi.py").exists())
            self.assertFalse((destination / "node_modules").exists())
            self.assertFalse((destination / "docs").exists())
            self.assertEqual(meta["file_count"], 2)

    def test_copy_excludes_sensitive_files_generated_archives_and_extra_dirs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "stray-bundle").mkdir()
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            (source / ".env").write_text("TOKEN=secret\n", encoding="utf-8")
            (source / ".env.example").write_text("TOKEN=\n", encoding="utf-8")
            (source / "id_rsa").write_text("private\n", encoding="utf-8")
            (source / "cert.pem").write_text("cert\n", encoding="utf-8")
            (source / "appsettings.Production.local.json").write_text("{}", encoding="utf-8")
            (source / "assets.zip").write_bytes(b"PK\x03\x04")
            (source / "stray-bundle" / "runtime.dll").write_bytes(b"MZ")
            destination = root / "destination"

            meta = harness.copy_repository_snapshot(
                "demo", source, destination, typescript_5_source=None,
                extra_excluded_dirs=["stray-bundle"],
            )

            self.assertTrue((destination / "src" / "App.ts").is_file())
            self.assertTrue((destination / ".env.example").is_file())
            self.assertFalse((destination / ".env").exists())
            self.assertFalse((destination / "id_rsa").exists())
            self.assertFalse((destination / "cert.pem").exists())
            self.assertFalse((destination / "appsettings.Production.local.json").exists())
            self.assertFalse((destination / "assets.zip").exists())
            self.assertFalse((destination / "stray-bundle").exists())
            self.assertEqual(
                meta["skipped_sensitive_entries"],
                [".env", "appsettings.Production.local.json", "cert.pem", "id_rsa"],
            )
            self.assertIn("assets.zip", meta["skipped_generated_entries"])

    def test_materialized_snapshots_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("const a = 1\n", encoding="utf-8")
            staged = root / "staged"
            first = root / "work-a"
            second = root / "work-b"
            harness.copy_repository_snapshot(
                "demo", source, staged, typescript_5_source=None
            )
            harness.materialize_snapshot(staged, first)
            harness.materialize_snapshot(staged, second)
            self.assertEqual(
                harness.snapshot_tree_sha256(first),
                harness.snapshot_tree_sha256(second),
            )

    def test_snapshot_identity_is_stable_across_copies(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("const a = 1\n", encoding="utf-8")
            first = root / "first"
            second = root / "second"
            meta_first = harness.copy_repository_snapshot(
                "demo", source, first, typescript_5_source=None
            )
            meta_second = harness.copy_repository_snapshot(
                "demo", source, second, typescript_5_source=None
            )
            self.assertEqual(
                meta_first["source_snapshot_sha256"],
                meta_second["source_snapshot_sha256"],
            )
            self.assertEqual(
                harness.snapshot_tree_sha256(first),
                harness.snapshot_tree_sha256(second),
            )

    def test_reused_index_mtimes_are_aligned_to_the_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            work = root / "work"
            (work / "src").mkdir(parents=True)
            source_file = work / "src" / "App.ts"
            source_file.write_text("const a = 1\n", encoding="utf-8")
            docs = root / "docs" / "architecture"
            indexes = docs / "snapshots" / "snap-1" / "indexes"
            indexes.mkdir(parents=True)
            (docs / "CURRENT.json").write_text(
                json.dumps({"snapshot": "snap-1"}), encoding="utf-8"
            )
            desired = 1_700_000_000_000_000_000
            (indexes / "files.jsonl").write_text(
                json.dumps({
                    "path": "src/App.ts", "size_bytes": 11, "mtime_ns": desired,
                }) + "\n",
                encoding="utf-8",
            )

            alignment = harness.align_snapshot_mtimes(docs, work)

            self.assertEqual(alignment["aligned"], 1)
            self.assertEqual(alignment["missing"], 0)
            self.assertEqual(source_file.stat().st_mtime_ns, desired)

    def test_reserved_windows_names_are_detected(self):
        for name in ("nul", "NUL", "con.txt", "COM1", "lpt9.log", "trailing."):
            self.assertTrue(harness._unsupported_windows_name(name), name)
        for name in ("null", "console", "app.ts", "nulx"):
            self.assertFalse(harness._unsupported_windows_name(name), name)


class HashingAndPathTests(unittest.TestCase):
    def test_tree_hash_normalizes_line_endings_and_detects_content(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            (Path(first) / "a.ts").write_bytes(b"one\ntwo\n")
            (Path(second) / "a.ts").write_bytes(b"one\r\ntwo\r\n")
            self.assertEqual(
                harness.tree_sha256(Path(first)),
                harness.tree_sha256(Path(second)),
            )
            (Path(second) / "a.ts").write_bytes(b"one\r\nthree\r\n")
            self.assertNotEqual(
                harness.tree_sha256(Path(first)),
                harness.tree_sha256(Path(second)),
            )

    def test_safe_key_is_stable_and_bounded(self):
        self.assertEqual(harness.safe_key("a b/c:d"), "a-b-c-d")
        self.assertEqual(harness.safe_key("///"), "item")
        self.assertEqual(harness.safe_key("alpha-1.2_3"), "alpha-1.2_3")

    def test_result_paths_are_scoped_by_engine_and_repository(self):
        path = harness.scenario_result_path(
            Path("out"), "engine-a", "repo/one", "scenario:1"
        )
        self.assertEqual(
            path.as_posix(),
            "out/results/engine-a/repo-one/scenario-1.json",
        )

    def test_parse_json_output_tolerates_leading_log_noise(self):
        record = {"stdout": "warning: notice\n{\"ok\": true}\n", "stderr": ""}
        self.assertEqual(harness.parse_json_output(record), {"ok": True})


class EnrichmentTests(unittest.TestCase):
    def _snapshot(self, root: Path) -> None:
        docs = root / "docs" / "architecture"
        indexes = docs / "snapshots" / "snap-1" / "indexes"
        indexes.mkdir(parents=True)
        (docs / "CURRENT.json").write_text(
            json.dumps({"snapshot": "snap-1"}), encoding="utf-8"
        )
        (indexes / "symbols.jsonl").write_text(
            "\n".join([
                json.dumps({
                    "file": "src/api/Api.cs", "name": "Save",
                    "start_line": 10, "end_line": 20,
                }),
                json.dumps({
                    "file": "src/ui/Ui.ts", "name": "submit",
                    "start_line": 1, "end_line": 5,
                }),
            ]) + "\n",
            encoding="utf-8",
        )
        (indexes / "semantic_symbols.jsonl").write_text(
            json.dumps({
                "file": "src/api/Api.cs", "name": "Save",
                "fqname": "Demo.Api.Save",
                "start_line": 10, "end_line": 20,
            }) + "\n",
            encoding="utf-8",
        )
        (indexes / "dependencies.jsonl").write_text(
            json.dumps({
                "from": "src/ui/Ui.ts", "to": "src/api/Api.cs",
                "relation": "CALLS_API_ENDPOINT",
                "from_symbol": "submit", "to_symbol": "Save",
                "confidence": "same-method-source-call",
            }) + "\n",
            encoding="utf-8",
        )
        (indexes / "semantic_graph.jsonl").write_text("", encoding="utf-8")

    def test_enrichment_qualifies_symbols_and_keeps_only_emitted_hops(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._snapshot(root)
            route = {
                "selected_files": [
                    {
                        "path": "src/api/Api.cs",
                        "line_ranges": [[10, 20]],
                        "symbols": [{"name": "Save", "line": 12}],
                    },
                    {
                        "path": "src/ui/Ui.ts",
                        "line_ranges": [[1, 5]],
                        "symbols": [{"name": "submit", "line": 1}],
                    },
                ],
                "handoff": {"integration_dependencies": [{
                    "from": "src/ui/Ui.ts", "to": "src/api/Api.cs",
                    "relation": "CALLS_API_ENDPOINT", "evidence": "submit -> Save",
                }]},
            }
            enriched = harness.enrich_route(route, root / "docs" / "architecture")
            api = next(
                item for item in enriched["selected_files"]
                if item["path"].endswith("Api.cs")
            )
            self.assertEqual(api["symbols"][0]["qualified_name"], "Demo.Api.Save")
            self.assertEqual(len(enriched["observed_execution_hops"]), 1)
            hop = enriched["observed_execution_hops"][0]
            self.assertEqual(hop["from"], "src/ui/Ui.ts")
            self.assertEqual(hop["to"], "src/api/Api.cs")
            self.assertEqual(hop["relation"], "CALLS_API_ENDPOINT")

    def test_index_edge_between_selected_files_is_not_promoted_to_a_hop(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._snapshot(root)
            # The index contains Ui.ts -> Api.cs, but the manifest emitted no
            # relationship; selecting both files is not a retrieved hop.
            route = {
                "selected_files": [
                    {"path": "src/api/Api.cs", "line_ranges": [[10, 20]]},
                    {"path": "src/ui/Ui.ts", "line_ranges": [[1, 5]]},
                ]
            }
            enriched = harness.enrich_route(route, root / "docs" / "architecture")
            self.assertEqual(enriched["observed_execution_hops"], [])

    def test_hop_with_unselected_endpoint_is_excluded(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._snapshot(root)
            route = {
                "selected_files": [
                    {
                        "path": "src/ui/Ui.ts",
                        "line_ranges": [[1, 5]],
                        "symbols": [{"name": "submit", "line": 1}],
                    },
                ]
            }
            enriched = harness.enrich_route(route, root / "docs" / "architecture")
            self.assertEqual(enriched["observed_execution_hops"], [])


class AggregateRowTests(unittest.TestCase):
    def test_aggregate_reports_timeouts_separately_from_successes(self):
        rows = [
            {
                "status": "ok", "score_available": True,
                "route_seconds": 1.0, "source_reading_tokens": 10,
                "score": {"budget": {"violation": False}},
            },
            {
                "status": "ok", "score_available": True,
                "route_seconds": 3.0, "source_reading_tokens": 20,
                "score": {"budget": {"violation": True}},
            },
            {
                "status": "route-timeout", "score_available": False,
                "route_seconds": 240.0,
            },
        ]
        summary = harness.aggregate_rows(rows)
        self.assertEqual(summary["scenario_count"], 3)
        self.assertEqual(summary["scored_scenarios"], 2)
        self.assertEqual(summary["timeouts"]["route"], 1)
        self.assertEqual(summary["warm_route_latency"]["count"], 2)
        self.assertEqual(summary["warm_route_latency"]["median"], 1.0)
        self.assertEqual(summary["budget_violations"], 1)

    def test_aggregate_preserves_index_write_and_unscored_evidence(self):
        rows = [{
            "status": "ok", "score_available": False,
            "unscored_reason": "infrastructure-only scenario has no independent labels",
            "route_seconds": 1.0, "index_updated": False,
            "index_reused_during_route": True,
            "budget": 16_000,
            "source_reading_tokens": 9_600,
            "available_source_budget": 9_600,
        }]
        summary = harness.aggregate_rows(rows)
        scenario = summary["scenarios"][0]
        self.assertIs(scenario["index_updated"], False)
        self.assertIs(scenario["index_reused_during_route"], True)
        self.assertEqual(
            scenario["unscored_reason"],
            "infrastructure-only scenario has no independent labels",
        )
        self.assertEqual(summary["budget_checks"], 1)
        self.assertEqual(summary["budget_violations"], 0)
        self.assertIs(scenario["budget"]["verified"], True)



class SafetyRegressionTests(unittest.TestCase):
    def test_copy_refuses_source_destination_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "repo"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                harness.copy_repository_snapshot(
                    "demo", source, source, typescript_5_source=None
                )
            # source must remain intact
            self.assertTrue((source / "src" / "App.ts").is_file())
            self.assertEqual((source / "src" / "App.ts").read_text(encoding="utf-8"), "export const a = 1\n")

    def test_copy_refuses_destination_inside_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            destination = source / "nested"
            with self.assertRaises(SystemExit):
                harness.copy_repository_snapshot(
                    "demo", source, destination, typescript_5_source=None
                )
            self.assertTrue((source / "src" / "App.ts").is_file())

    def test_copy_refuses_source_inside_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / "dest"
            source = destination / "repo"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                harness.copy_repository_snapshot(
                    "demo", source, destination, typescript_5_source=None
                )
            self.assertTrue((source / "src" / "App.ts").is_file())

    def test_materialize_refuses_overlap(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            staged = root / "staged"
            (staged / "src").mkdir(parents=True)
            (staged / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                harness.materialize_snapshot(staged, staged)
            self.assertTrue((staged / "src" / "App.ts").is_file())

    def test_copy_refuses_case_insensitive_identity_on_windows(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "Repo"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            alias = root / "repo"
            # On case-insensitive Windows this is the same path; on other OS this may be different.
            # The guard must refuse when paths resolve to same location.
            if harness._path_key(source) == harness._path_key(alias):
                with self.assertRaises(SystemExit):
                    harness.copy_repository_snapshot("demo", source, alias, typescript_5_source=None)
                self.assertTrue((source / "src" / "App.ts").is_file())
            else:
                self.skipTest("case-insensitive path identity not applicable on this filesystem")

    def test_protected_root_blocks_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            protected = root / "protected"
            destination = protected / "staged"
            protected.mkdir(parents=True)
            with self.assertRaises(SystemExit):
                harness.copy_repository_snapshot(
                    "demo", source, destination, typescript_5_source=None, protected_roots=[protected]
                )
            self.assertFalse(destination.exists())

    def test_publish_refuses_unowned_nonempty_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepared = root / "prepared"
            destination = root / "dest"
            prepared.mkdir()
            (prepared / "x.txt").write_text("x", encoding="utf-8")
            destination.mkdir()
            (destination / "keep.txt").write_text("keep", encoding="utf-8")
            with self.assertRaises(SystemExit):
                harness._atomic_publish_directory(prepared, destination, purpose="staged-snapshot")
            self.assertEqual((destination / "keep.txt").read_text(encoding="utf-8"), "keep")

    def test_copy_replaces_only_empty_unowned_leftover(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            (source / "src").mkdir(parents=True)
            (source / "src" / "App.ts").write_text("export const a = 1\n", encoding="utf-8")
            destination = root / "dest"
            destination.mkdir()  # empty leftover
            meta = harness.copy_repository_snapshot(
                "demo", source, destination, typescript_5_source=None
            )
            self.assertTrue((destination / "src" / "App.ts").is_file())
            self.assertEqual(meta["file_count"], 1)
            self.assertTrue((destination / harness.OWNERSHIP_MARKER).is_file())

    def test_source_integrity_rejects_empty_repo(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            work = root / "repo"
            work.mkdir()
            result = harness.validate_source_integrity(
                repository="demo", work_repo=work, expected_source_hash=None, expected_file_count=None
            )
            self.assertFalse(result["ok"])
            self.assertTrue(any("empty" in e for e in result["errors"]))

    def test_classify_marks_empty_repo_route_invalid(self):
        result = {
            "status": "ok",
            "selected_file_count": 0,
            "source_reading_tokens": 0,
            "score_available": True,
        }
        source_integrity = {"ok": False, "errors": ["source repository is empty"], "file_count": 0, "source_snapshot_sha256": "x"}
        index_integrity = {"ok": False, "errors": ["index contains zero indexed files"]}
        classified = harness.classify_route_result(result, source_integrity=source_integrity, index_integrity=index_integrity)
        self.assertEqual(classified["status"], "invalid-result")
        self.assertEqual(classified["integrity_status"], "INVALID")


if __name__ == "__main__":
    unittest.main()
