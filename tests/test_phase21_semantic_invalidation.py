"""Phase 2.1 dependency-aware semantic invalidation (SEM-03).

These tests fail on the pre-2.1 providers and pass only when invalidation is
genuinely dependency-aware:

* changing a declaration reanalyses every unchanged file that previously
  resolved a relation into it, transitively;
* deleting/renaming a declaration reanalyses its former consumers;
* a build-configuration change (csproj, props/targets, global.json) triggers a
  conservative, explicitly reported full reanalysis;
* a partial prior record (``partial-compilation``) does **not** widen one
  incremental refresh into a whole-project reanalysis: per-file analysis means
  dependents' stored facts stay valid, and partial coverage remains reported
  separately;
* a dependency-only change leaves full-scan and incremental indexes equal;
* the TypeScript whole-program key tracks referenced projects and config files,
  and removal of a listed source forces a full reindex.

No analyzer binary is executed: provider entry points are stubbed. Engine-level
cases use the real ``upi.scan``/``upi.fresh`` pipeline with a deterministic stub
that writes ``upi-semantic/1`` records for the requested files, so the planner
and the index are exercised while the compiler stays offline.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import upi_testkit as tk

upi = tk.upi
REPO_ROOT = tk.REPO_ROOT

A = "lib/A.cs"
B = "lib/B.cs"
C = "lib/C.cs"

SOURCES = {
    A: "namespace Lib;\npublic class A { public void Declare() {} }\n",
    B: "namespace Lib;\npublic class B { public void Use() { new A().Declare(); } }\n",
    C: "namespace Lib;\npublic class C { public void Chain() { new B().Use(); } }\n",
}


def _rel(frm: str, to: str, name: str = "CALLS_METHOD") -> dict:
    return {
        "from_file": frm,
        "from_symbol": "x",
        "to_file": to,
        "to_symbol": "y",
        "relation": name,
        "confidence": "compiler-resolved",
        "evidence": "stub",
        "line": 1,
    }


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cs = _load_module("semantic_cs_invalidation_under_test", "semantic_cs.py")
ts = _load_module("semantic_ts_invalidation_under_test", "semantic_ts.py")


def _cs_config() -> dict:
    return {"semantic": {"enabled": True,
                         "csharp": {"enabled": True, "dotnet": sys.executable,
                                    "build_if_missing": False},
                         "typescript": {"enabled": False}}}


def _record(root: Path, cfg: dict, rel: str, relations, unresolved=None) -> Path:
    cache = cs._cache_dir(root, cs._csharp_cfg(cfg))
    cache.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256((root / rel).read_bytes()).hexdigest()
    record = {
        "schema": "upi-semantic/1",
        "provider": "csharp",
        "file": rel,
        "sha256": sha,
        "status": "ok",
        "language": "csharp",
        "symbols": [],
        "relations": list(relations),
        "endpoints": [],
        "unresolved": list(unresolved or []),
    }
    path = cache / (sha + ".json")
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


class AnalyzerStub:
    """Records entry-point calls; optionally writes plausible provider output."""

    def __init__(self, module, writer=None):
        self.module = module
        self.writer = writer
        self.calls = []

    def __call__(self, root, cfg_section, cache_dir, rel_paths, fingerprint=""):
        self.calls.append(list(rel_paths))
        if self.writer is not None:
            self.writer(Path(root), cache_dir, rel_paths)
        return {"available": True, "summary": {}}

    @property
    def last(self) -> set:
        return set(self.calls[-1]) if self.calls else set()


class CSharpDependencyInvalidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = _cs_config()
        self.stub = AnalyzerStub(cs)
        original = cs._run_analyzer
        cs._run_analyzer = self.stub
        self.addCleanup(setattr, cs, "_run_analyzer", original)

    def _write(self, files):
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_changed_declaration_reanalyses_unchanged_dependents(self):
        self._write({A: SOURCES[A], B: SOURCES[B]})
        _record(self.root, self.cfg, B, [_rel(B, A)])
        before = (self.root / B).read_bytes()

        self._write({A: SOURCES[A] + "// signature change\n"})
        stats = cs.refresh(self.root, self.cfg, [A])

        self.assertEqual(self.stub.last, {A, B})
        self.assertEqual((self.root / B).read_bytes(), before)
        self.assertEqual(stats["reason"], "dependency-closure")
        self.assertGreaterEqual(stats["dependency_closure"], 1)

    def test_transitive_dependents_included(self):
        self._write(SOURCES)
        _record(self.root, self.cfg, B, [_rel(B, A)])
        _record(self.root, self.cfg, C, [_rel(C, B)])
        self._write({A: SOURCES[A] + "// change\n"})
        cs.refresh(self.root, self.cfg, [A])
        self.assertEqual(self.stub.last, {A, B, C})

    def test_removed_declaration_reanalyses_former_consumers(self):
        self._write(SOURCES)
        _record(self.root, self.cfg, B, [_rel(B, A)])
        _record(self.root, self.cfg, C, [_rel(C, B)])
        (self.root / A).unlink()

        stats = cs.refresh(self.root, self.cfg, [A])

        self.assertEqual(self.stub.last, {B, C})
        self.assertEqual(stats["removed_seeds"], 1)
        self.assertEqual(stats["reason"], "dependency-closure")

    def test_build_config_change_forces_conservative_reanalysis(self):
        self._write({A: SOURCES[A], B: SOURCES[B],
                     "proj/App.csproj": "<Project></Project>\n"})
        cs.refresh(self.root, self.cfg, [A])  # records the baseline signature

        self._write({"proj/App.csproj": "<Project><PropertyGroup/></Project>\n"})
        stats = cs.refresh(self.root, self.cfg, [])

        self.assertEqual(self.stub.last, {A, B})
        self.assertEqual(stats["reason"], "build-config-changed")
        self.assertTrue(stats["conservative_reanalysis"])

    def test_partial_prior_record_does_not_force_whole_project_reanalysis(self):
        self._write(SOURCES)
        _record(self.root, self.cfg, B, [],
                unresolved=[{"kind": "partial-compilation", "detail": "diagnostics"}])
        self._write({A: SOURCES[A] + "// change\n"})
        stats = cs.refresh(self.root, self.cfg, [A])
        self.assertEqual(self.stub.last, {A})
        self.assertEqual(stats["reason"], "content-changed")
        self.assertNotIn("conservative_reanalysis", stats)

    def test_empty_change_list_does_no_work(self):
        self._write({A: SOURCES[A], B: SOURCES[B]})
        stats = cs.refresh(self.root, self.cfg, [])
        self.assertEqual(self.stub.calls, [])
        self.assertEqual(stats["reason"], "no-changed-files")


class SemanticAuditTest(unittest.TestCase):
    def test_unindexed_but_existing_source_is_not_orphaned(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        target = tk.install_test_config(root)
        config = json.loads(target.read_text(encoding="utf-8"))
        config["semantic"] = {"enabled": True, "csharp": {"enabled": False},
                              "typescript": {"enabled": True}}
        target.write_text(json.dumps(config), encoding="utf-8")
        cfg = upi.load_config(root)
        rel = "web/src/globals.d.ts"
        tk.write_files(root, {rel: "declare const x: number;\n"})
        sha = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        cache = root / "docs" / "architecture" / "semantic-cache" / "typescript"
        cache.mkdir(parents=True, exist_ok=True)
        (cache / (sha + ".json")).write_text(json.dumps({
            "schema": "upi-semantic/1", "provider": "typescript", "file": rel,
            "sha256": sha, "status": "ok", "provider_version": "1.3.1",
            "symbols": [], "relations": [], "endpoints": [], "unresolved": [],
        }), encoding="utf-8")

        listed = upi.list_source(root, cfg)
        self.assertNotIn(rel, listed)  # .d.ts is intentionally unindexed
        audit = upi.audit_semantic_cache(root, cfg, listed)
        stats = audit["providers"]["typescript"]

        self.assertEqual(stats["orphaned"], 0)
        self.assertEqual(stats["removed"], 0)
        self.assertEqual(stats["fresh"], 1)
        self.assertTrue((cache / (sha + ".json")).is_file())


class SemanticCoverageTest(unittest.TestCase):
    """Coverage never exceeds 100 % when records outnumber indexed sources."""

    def test_coverage_counts_only_indexed_sources(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        target = tk.install_test_config(root)
        config = json.loads(target.read_text(encoding="utf-8"))
        config["semantic"] = {"enabled": True,
                              "csharp": {"enabled": True, "dotnet": sys.executable,
                                         "build_if_missing": False},
                              "typescript": {"enabled": False}}
        target.write_text(json.dumps(config), encoding="utf-8")
        tk.write_files(root, {A: SOURCES[A],
                              "Generated.g.cs": "namespace Lib;\npublic class G {}\n"})
        cfg = upi.load_config(root)

        module = upi._EXEC_GRAPH._load_provider_module("csharp")
        c = module._csharp_cfg(cfg)
        fingerprint = module._provider_fingerprint(root, c)
        cache = module._cache_dir(root, c)
        cache.mkdir(parents=True, exist_ok=True)
        for rel in (A, "Generated.g.cs"):
            sha = hashlib.sha256((root / rel).read_bytes()).hexdigest()
            (cache / (sha + ".json")).write_text(json.dumps({
                "schema": "upi-semantic/1", "provider": "csharp", "file": rel,
                "sha256": sha, "status": "ok", "language": "csharp",
                "provider_version": module.PROVIDER_VERSION,
                "provider_fingerprint": fingerprint,
                "symbols": [], "relations": [], "endpoints": [], "unresolved": [],
            }), encoding="utf-8")

        original = module._run_analyzer
        module._run_analyzer = lambda *a, **k: {"available": False, "summary": {}}
        self.addCleanup(setattr, module, "_run_analyzer", original)

        upi.scan(root, cfg, force=True)
        report = upi.validate(root, cfg)
        cov = report["semantic_coverage"]["coverage"]["providers"]["csharp"]
        self.assertEqual(cov["eligible_files"], 1, "only A.cs is indexed")
        self.assertEqual(cov["recorded_files"], 1, "the unindexed .g.cs is not counted")
        self.assertLessEqual(cov["coverage_percent"], 100.0)


class EngineDependencyEquivalenceTest(unittest.TestCase):
    """Full and incremental indexes must agree after a declaration-only change."""

    def setUp(self):
        if upi._EXEC_GRAPH is None:
            self.fail("execution_graph did not load; the semantic engine is unavailable")
        self.module = upi._EXEC_GRAPH._load_provider_module("csharp")
        if self.module is None:
            self.fail("semantic_cs provider could not be loaded by the engine")
        original = self.module._run_analyzer

        deps = {B: A, C: B}

        def writer(root, cache_dir, rels):
            cache_dir.mkdir(parents=True, exist_ok=True)
            for rel in rels:
                sha = hashlib.sha256((root / rel).read_bytes()).hexdigest()
                relations = [_rel(rel, deps[rel])] if rel in deps else []
                record = {
                    "schema": "upi-semantic/1", "provider": "csharp", "file": rel,
                    "sha256": sha, "status": "ok", "language": "csharp",
                    "symbols": [], "relations": relations, "endpoints": [],
                    "unresolved": [],
                }
                (cache_dir / (sha + ".json")).write_text(
                    json.dumps(record), encoding="utf-8")

        self.stub = AnalyzerStub(self.module, writer)
        self.module._run_analyzer = self.stub
        self.addCleanup(setattr, self.module, "_run_analyzer", original)

    def _project(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        target = tk.install_test_config(root)
        config = json.loads(target.read_text(encoding="utf-8"))
        config["semantic"] = {"enabled": True,
                              "csharp": {"enabled": True, "dotnet": sys.executable,
                                         "build_if_missing": False},
                              "typescript": {"enabled": False}}
        target.write_text(json.dumps(config), encoding="utf-8")
        tk.write_files(root, files)
        return root, upi.load_config(root)

    @staticmethod
    def _edges(root, cfg):
        snapshot = upi.read_snapshot(root, cfg=cfg)
        return sorted((edge["from"], edge["to"], edge["relation"])
                      for edge in snapshot["semantic_edges"] if edge.get("semantic"))

    def test_full_and_incremental_agree_after_dependency_only_change(self):
        root, cfg = self._project(SOURCES)
        upi.scan(root, cfg, force=True)
        self.assertTrue(self._edges(root, cfg))

        tk.write_files(root, {A: SOURCES[A] + "// updated declaration\n"})
        _manifest, stats, _updated = upi.fresh(root, cfg)
        self.assertEqual(stats["deleted"], 0)
        incremental = self._edges(root, cfg)

        final = dict(SOURCES, **{A: SOURCES[A] + "// updated declaration\n"})
        clean_root, clean_cfg = self._project(final)
        upi.scan(clean_root, clean_cfg, force=True)
        full = self._edges(clean_root, clean_cfg)

        self.assertTrue(incremental)
        self.assertEqual(full, incremental)
        self.assertIn((B, A, "CALLS_METHOD"), incremental)
        self.assertIn((C, B, "CALLS_METHOD"), incremental)


class TypeScriptProgramInvalidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.files = {
            "app/tsconfig.app.json": json.dumps({
                "compilerOptions": {"jsx": "react-jsx"},
                "include": ["src"],
                "references": [{"path": "../libs/ui"}],
            }),
            "app/src/main.tsx": "export const Main = 1;\n",
            "app/src/extra.tsx": "export const Extra = 2;\n",
            "libs/ui/tsconfig.json": json.dumps({"compilerOptions": {}}),
            "libs/ui/src/Button.tsx": "export const Button = 3;\n",
        }
        tk.write_files(self.root, self.files)
        self.cfg = {"semantic": {"enabled": True, "typescript": {
            "enabled": True, "app_dir": "app", "tsconfig": "tsconfig.app.json",
            "cache_dir": "docs/architecture/semantic-cache/typescript"}}}
        original_available = ts._typescript_available
        original_run = ts._run_node
        ts._typescript_available = lambda root, cfg: (True, None)
        ts._run_node = self._fake_run
        self.addCleanup(setattr, ts, "_typescript_available", original_available)
        self.addCleanup(setattr, ts, "_run_node", original_run)

    def _fake_run(self, root, cfg, files, cache_dir):
        records = []
        for rel in files:
            sha = hashlib.sha256((Path(root) / rel).read_bytes()).hexdigest()
            records.append({
                "schema": "upi-semantic/1", "provider": "typescript",
                "file": rel, "sha256": sha, "status": "ok",
                "language": "typescript", "symbols": [], "relations": [],
                "endpoints": [], "unresolved": [],
            })
        return records, None, {"typescript_version": "5.9.3", "node": "v24"}

    def _refresh(self, changed):
        return ts.refresh(self.root, self.cfg, changed)

    def test_referenced_project_source_change_forces_full_reindex(self):
        first = self._refresh([])
        self.assertEqual(first["analyzed"], 2)
        # The first run establishes the program key; a repeat is a no-op.
        self.assertEqual(self._refresh([])["analyzed"], 0)

        self.files["libs/ui/src/Button.tsx"] = "export const Button = 4;\n"
        tk.write_files(self.root, {"libs/ui/src/Button.tsx": self.files["libs/ui/src/Button.tsx"]})
        second = self._refresh([])

        self.assertEqual(second.get("full_reindex_reason"), "typescript-program-changed")
        self.assertEqual(second["analyzed"], 2)

    def test_tsconfig_change_forces_full_reindex(self):
        self._refresh([])
        self.files["app/tsconfig.app.json"] = json.dumps({
            "compilerOptions": {"jsx": "react-jsx", "strict": True},
            "include": ["src"],
            "references": [{"path": "../libs/ui"}],
        })
        tk.write_files(self.root, {"app/tsconfig.app.json": self.files["app/tsconfig.app.json"]})
        stats = self._refresh([])
        self.assertEqual(stats.get("full_reindex_reason"), "typescript-program-changed")

    def test_removed_listed_source_forces_full_reindex(self):
        self._refresh([])
        (self.root / "app/src/extra.tsx").unlink()
        stats = self._refresh(["app/src/extra.tsx"])
        self.assertEqual(stats.get("full_reindex_reason"), "typescript-program-changed")
        self.assertEqual(stats["analyzed"], 1)


if __name__ == "__main__":
    unittest.main()