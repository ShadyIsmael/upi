"""Phase 2 index integrity: provider-scoped invalidation and semantic validation.

Covers the freshness contract that is independent of provider execution:

* a provider fingerprint is content-only: changing the runtime binary path
  (``dotnet``/``node``) never invalidates cached records;
* analysis-affecting provider configuration does invalidate exactly that
  provider's records, leaving the other provider untouched;
* fresh records survive an unavailable provider (verification-only audit),
  while deleted, sha-mismatched and incompatible records are purged;
* unresolved semantic facts are classified by root cause rather than blamed on
  the engine;
* a structurally valid index still reports semantic coverage limits and
  incomplete execution intelligence (structural integrity is not coverage);
* production-reachability evidence is exposed in the route manifest as a
  labelled static hypothesis.
"""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import upi_testkit as tk

upi = tk.upi

CS_VERSION = upi._provider_version(upi._semantic_provider_module("csharp")) or ""


def _cfg(**overrides):
    cfg = {
        "semantic": {
            "enabled": True,
            "csharp": {
                "enabled": True,
                "dotnet": "C:/does-not-exist/dotnet.exe",
                "project": "semantic/csharp",
                "configuration": "Release",
                "project_namespaces": [],
                "batch_size": 200,
            },
            "typescript": {
                "enabled": False,
                "node": "C:/does-not-exist/node.exe",
                "app_dir": ".",
                "tsconfig": "",
                "batch_size": 250,
            },
        }
    }
    for key, value in overrides.items():
        cfg[key] = value
    return cfg


def _sha(root: Path, rel: str) -> str:
    return hashlib.sha256((root / rel).read_bytes()).hexdigest()


def _record(root: Path, rel: str, provider: str = "csharp", sha: str | None = None) -> Path:
    cache = upi.semantic_cache_dir(root, _cfg(), provider)
    cache.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": upi.SEMANTIC_RECORD_SCHEMA,
        "provider": provider,
        "file": rel,
        "sha256": sha if sha is not None else _sha(root, rel),
        "status": "ok",
        "provider_version": CS_VERSION,
        "relations": [],
    }
    path = cache / (record["sha256"] + ".json")
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


class ProviderFingerprintTest(unittest.TestCase):
    def test_runtime_binary_paths_do_not_invalidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = _cfg()
            moved = copy.deepcopy(base)
            moved["semantic"]["csharp"]["dotnet"] = "D:/other/dotnet.exe"
            moved["semantic"]["typescript"]["node"] = "D:/other/node.exe"
            self.assertEqual(
                upi.semantic_provider_fingerprint(root, base, "csharp")["fingerprint"],
                upi.semantic_provider_fingerprint(root, moved, "csharp")["fingerprint"],
            )
            self.assertEqual(
                upi.semantic_provider_fingerprint(root, base, "typescript")["fingerprint"],
                upi.semantic_provider_fingerprint(root, moved, "typescript")["fingerprint"],
            )

    def test_analysis_config_changes_invalidate_only_that_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = _cfg()
            base["semantic"]["typescript"]["enabled"] = True
            changed = copy.deepcopy(base)
            changed["semantic"]["csharp"]["batch_size"] = 50
            before = upi.semantic_provider_fingerprints(root, base)
            after = upi.semantic_provider_fingerprints(root, changed)
            self.assertNotEqual(before["csharp"], after["csharp"])
            self.assertEqual(before["typescript"], after["typescript"])

    def test_fingerprint_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = upi.semantic_provider_fingerprint(root, _cfg(), "csharp")
            second = upi.semantic_provider_fingerprint(root, _cfg(), "csharp")
            self.assertEqual(first["fingerprint"], second["fingerprint"])


class CacheAuditTest(unittest.TestCase):
    def test_fresh_records_survive_unavailable_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tk.write_files(root, {"src/Service.cs": "class Service {}\n"})
            path = _record(root, "src/Service.cs")
            audit = upi.audit_semantic_cache(root, _cfg(), {"src/Service.cs"}, purge=True)
            stats = audit["providers"]["csharp"]
            self.assertEqual(stats["fresh"], 1)
            self.assertEqual(stats["removed"], 0)
            self.assertEqual(stats["records"], 1)
            self.assertTrue(path.exists())

    def test_deleted_and_stale_records_are_purged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tk.write_files(root, {"src/Service.cs": "class Service {}\n"})
            deleted = _record(root, "src/Gone.cs", sha="0" * 64)
            stale = _record(root, "src/Service.cs", sha="1" * 64)
            audit = upi.audit_semantic_cache(root, _cfg(), {"src/Service.cs"}, purge=True)
            stats = audit["providers"]["csharp"]
            self.assertEqual(stats["orphaned"], 1)
            self.assertEqual(stats["stale"], 1)
            self.assertEqual(stats["removed"], 2)
            self.assertFalse(deleted.exists())
            self.assertFalse(stale.exists())

    def test_invalidation_is_provider_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tk.write_files(root, {"src/Service.cs": "class Service {}\n", "web/panel.ts": "export {};\n"})
            cs = _record(root, "src/Service.cs", provider="csharp")
            ts = _record(root, "web/panel.ts", provider="typescript")
            cfg = _cfg()
            cfg["semantic"]["typescript"]["enabled"] = True
            audit = upi.audit_semantic_cache(root, cfg, {"src/Service.cs", "web/panel.ts"},
                                             invalidate=("csharp",), purge=True)
            self.assertEqual(audit["providers"]["csharp"]["removed"], 1)
            self.assertEqual(audit["providers"]["typescript"]["fresh"], 1)
            self.assertFalse(cs.exists())
            self.assertTrue(ts.exists())

    def test_incompatible_provider_version_is_not_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tk.write_files(root, {"src/Service.cs": "class Service {}\n"})
            cache = upi.semantic_cache_dir(root, _cfg(), "csharp")
            cache.mkdir(parents=True, exist_ok=True)
            record = {
                "schema": upi.SEMANTIC_RECORD_SCHEMA, "provider": "csharp",
                "file": "src/Service.cs", "sha256": _sha(root, "src/Service.cs"),
                "status": "ok", "provider_version": "0.0.1",
            }
            (cache / (record["sha256"] + ".json")).write_text(json.dumps(record), encoding="utf-8")
            audit = upi.audit_semantic_cache(root, _cfg(), {"src/Service.cs"}, purge=False)
            self.assertEqual(audit["providers"]["csharp"]["incompatible"], 1)
            self.assertEqual(audit["providers"]["csharp"]["fresh"], 0)


class UnresolvedClassificationTest(unittest.TestCase):
    def test_classes_are_assigned_by_evidence(self):
        records = [
            {"kind": "import", "detail": "NuGet package not referenced in project"},
            {"kind": "call", "detail": "dynamic reflection dispatch"},
            {"kind": "parse", "detail": "unsupported syntax"},
            {"kind": "file", "detail": "analysis timeout"},
            {"kind": "call", "detail": "unresolved call target"},
            {"kind": "edge", "detail": "resolution-failed", "file": "a.cs"},
            {"kind": "edge", "detail": "resolution-failed", "file": "b.cs"},
        ]
        result = upi.classify_unresolved(records, {"a.cs": "ok", "b.cs": "stale"})
        classes = result["by_class"]
        self.assertEqual(result["total"], 7)
        self.assertEqual(classes["external-dependency"], 1)
        self.assertEqual(classes["dynamic-reference"], 1)
        self.assertEqual(classes["unsupported-syntax"], 1)
        self.assertEqual(classes["analyzer-limitation"], 1)
        self.assertEqual(classes["missing-symbol"], 1)
        # Only the fresh record can be a resolution defect; the stale one is not.
        self.assertEqual(classes["genuine-defect"], 1)
        self.assertEqual(classes["unclassified"], 1)


class StructuralVersusSemanticTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        tk.write_files(self.root, tk.BASE_FILES)
        config = self.root / "tools" / "upi" / "upi_config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps(_cfg()), encoding="utf-8")
        self.cfg = upi.load_config(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_valid_index_reports_semantic_limits(self):
        manifest, _stats, _updated = upi.scan(self.root, self.cfg, force=True)
        semantic = manifest["semantic"]
        self.assertFalse(semantic["providers"]["csharp"]["operational"])
        self.assertNotEqual(semantic.get("coverage_limits"), None)
        report = upi.validate(self.root, self.cfg)
        self.assertTrue(report["ok"], report.get("errors"))
        result = upi.route(self.root, self.cfg, "update order status", write=False)
        self.assertFalse(result["semantic_intelligence"]["semantic_complete"])
        self.assertFalse(result["semantic_intelligence"]["execution_path_complete"])


class ReachabilitySurfaceTest(unittest.TestCase):
    def test_route_manifest_exposes_static_reachability(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tk.write_files(root, tk.BASE_FILES)
            tk.install_test_config(root)
            cfg = upi.load_config(root)
            upi.scan(root, cfg, force=True)
            result = upi.route(root, cfg, "update order status", budget=16000)
            reachability = result["reachability"]
            self.assertIs(reachability["runtime_proven"], False)
            self.assertEqual(set(reachability["summary"]), set(upi.REACHABILITY_BUCKETS))
            self.assertIn("selected_evidence", reachability)
            self.assertIsInstance(reachability["limitations"], list)
            text = (root / result["report_path"]).read_text(encoding="utf-8")
            self.assertIn("Production reachability (static evidence)", text)


if __name__ == "__main__":
    unittest.main()
