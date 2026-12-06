"""Phase 2 tests: semantic provider provenance, capability status, degradation
diagnostics, cache-record classification and router consumption of valid
semantic records.

Every test is temp-dir isolated and offline: no provider is executed, no
network access is attempted and the read-only reference repositories are not
used. Provider prerequisites that genuinely do not exist cause an explicit
skip, never a silent pass.
"""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:  # `unittest discover -s tests` already does this
    sys.path.insert(0, str(TESTS_DIR))

CONTRACT_KEYS = {
    "provider", "installed", "available", "operational", "last_executed",
    "version", "fingerprint", "record_count", "reason", "source", "errors",
}


def _load(name):
    spec = importlib.util.spec_from_file_location(
        f"phase2_{name}", REPO_ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


semantic_cs = _load("semantic_cs")
semantic_ts = _load("semantic_ts")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _cs_cfg(**overrides):
    csharp = {"enabled": True}
    csharp.update(overrides)
    return {"semantic": {"enabled": True, "csharp": csharp}}


def _ts_cfg(app_dir="app", **overrides):
    typescript = {"app_dir": app_dir, "enabled": True}
    typescript.update(overrides)
    return {"semantic": {"enabled": True, "typescript": typescript}}


def _cs_cache(root: Path) -> Path:
    return root / "docs" / "architecture" / "semantic-cache" / "csharp"


def _ts_cache(root: Path) -> Path:
    return root / "docs" / "architecture" / "semantic-cache" / "typescript"


class _TempRoot(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def assertContract(self, status, provider):
        missing = CONTRACT_KEYS - set(status)
        self.assertFalse(missing, f"provider_status missing keys: {sorted(missing)}")
        self.assertEqual(status["provider"], provider)
        self.assertIsInstance(status["installed"], bool)
        self.assertIsInstance(status["available"], bool)
        self.assertIsInstance(status["operational"], bool)
        self.assertIsInstance(status["record_count"], int)
        self.assertIsInstance(status["reason"], str)
        self.assertIn(status["source"], {"cache", "build-artifacts", "typescript-package", "none"})
        self.assertIsInstance(status["errors"], list)
        self.assertRegex(status["fingerprint"], r"^[0-9a-f]{64}$")


class ContractSignatureTest(_TempRoot):
    def test_both_drivers_expose_getattr_compatible_provider_status(self):
        for name, module in (("csharp", semantic_cs), ("typescript", semantic_ts)):
            with self.subTest(provider=name):
                fn = getattr(module, "provider_status", None)
                self.assertTrue(callable(fn), f"{name} has no provider_status")
                parameters = list(inspect.signature(fn).parameters.values())
                self.assertEqual(parameters[0].name, "cfg")
                self.assertEqual(parameters[1].name, "root")
                self.assertIsNone(parameters[1].default)
                # getattr fallback call form used by upi.py: status(cfg) must work.
                status = fn(_ts_cfg() if name == "typescript" else _cs_cfg())
                self.assertEqual(status["provider"], name)

    def test_refresh_keeps_legacy_keys(self):
        cfg = _cs_cfg()
        stats = semantic_cs.refresh(self.root, cfg, [])
        for key in ("available", "analyzed", "cached", "requested", "records"):
            self.assertIn(key, stats)
        self.assertEqual(stats["provider"], "csharp")
        self.assertIn("diagnostics", stats)


class CSharpProviderStatusTest(_TempRoot):
    def test_disabled_provider_reports_explicit_degradation(self):
        status = semantic_cs.provider_status(_cs_cfg(enabled=False), self.root)
        self.assertContract(status, "csharp")
        self.assertFalse(status["enabled"])
        self.assertFalse(status["operational"])
        self.assertIn("disabled", status["reason"])
        self.assertEqual(status["degradation"]["kind"], "disabled")
        self.assertTrue(status["degradation"]["remediation"])

    def test_fingerprint_is_stable_and_available_reflects_artifacts(self):
        first = semantic_cs.provider_status(_cs_cfg(), self.root)
        second = semantic_cs.provider_status(_cs_cfg(), self.root)
        self.assertEqual(first["fingerprint"], second["fingerprint"])
        # The bundled analyzer artifacts determine availability on this host.
        if first["installed"]:
            self.assertTrue(first["analyzer_built"])
            self.assertTrue(first["available"])
        else:
            self.assertIn("project", first["reason"].lower() + first["degradation"]["kind"])

    def test_records_are_classified_and_only_loadable_ones_are_returned(self):
        cfg = _cs_cfg()
        fingerprint = semantic_cs._provider_fingerprint(self.root, semantic_cs._csharp_cfg(cfg))
        cache = _cs_cache(self.root)
        cache.mkdir(parents=True)

        fresh_text = "namespace Demo;\npublic class Fresh {}\n"
        legacy_text = "namespace Demo;\npublic class Legacy {}\n"
        stale_text = "namespace Demo;\npublic class Stale {}\n"
        incompatible_text = "namespace Demo;\npublic class Odd {}\n"
        drifted_text = "namespace Demo;\npublic class Drifted {}\n"
        _write(self.root / "a.cs", fresh_text)
        _write(self.root / "b.cs", legacy_text)
        _write(self.root / "c.cs", stale_text)
        _write(self.root / "e.cs", incompatible_text)
        _write(self.root / "f.cs", drifted_text)

        def record(rel, sha, fingerprint_value=None, status="ok", version=semantic_cs.PROVIDER_VERSION):
            rec = {
                "schema": "upi-semantic/1", "provider": "csharp", "file": rel,
                "sha256": sha, "status": status, "language": "csharp",
                "symbols": [], "relations": [], "endpoints": [], "unresolved": [],
            }
            if fingerprint_value:
                rec["provider_fingerprint"] = fingerprint_value
                rec["provider_version"] = version
            return rec

        sha_a = _sha((self.root / "a.cs").read_bytes())
        sha_b = _sha((self.root / "b.cs").read_bytes())
        sha_e = _sha((self.root / "e.cs").read_bytes())
        sha_f = _sha((self.root / "f.cs").read_bytes())
        (cache / f"{sha_a}.json").write_text(json.dumps(record("a.cs", sha_a, fingerprint)), encoding="utf-8")
        (cache / f"{sha_b}.json").write_text(json.dumps(record("b.cs", sha_b)), encoding="utf-8")
        # stale: cache keyed by the old content hash, file bytes changed since
        stale_sha = _sha(b"old c content")
        (cache / f"{stale_sha}.json").write_text(
            json.dumps(record("c.cs", stale_sha, fingerprint)), encoding="utf-8")
        # orphaned: source file deleted
        orphan_sha = _sha(b"deleted source")
        (cache / f"{orphan_sha}.json").write_text(
            json.dumps(record("gone.cs", orphan_sha, fingerprint)), encoding="utf-8")
        # incompatible: record produced by a different provider version
        (cache / f"{sha_e}.json").write_text(
            json.dumps(record("e.cs", sha_e, fingerprint, version="0.9.0")),
            encoding="utf-8")
        # stale: analyzer logic changed after this record was written
        (cache / f"{sha_f}.json").write_text(
            json.dumps(record("f.cs", sha_f, "0" * 64)), encoding="utf-8")
        # corrupt cache file
        (cache / "deadbeef.json").write_text("{not json", encoding="utf-8")
        # analyzer output temporaries must never be treated as records
        (cache / "_provider-run.json").write_text("{}", encoding="utf-8")
        (cache / ".analyze-out-1.json").write_text("{}", encoding="utf-8")

        status = semantic_cs.provider_status(cfg, self.root)
        self.assertContract(status, "csharp")
        self.assertEqual(status["records_total"], 7, status)
        self.assertEqual(status["fresh"], 1, status)
        self.assertEqual(status["legacy"], 1, status)
        self.assertEqual(status["stale"], 2, status)
        self.assertEqual(status["orphaned"], 1, status)
        self.assertEqual(status["incompatible"], 1, status)
        self.assertEqual(status["corrupt"], 1, status)
        self.assertEqual(status["record_count"], 2)
        self.assertIn("c.cs", status["stale_files"])
        self.assertIn("f.cs", status["stale_files"])
        self.assertIn("e.cs", status["incompatible_files"])
        self.assertIn("gone.cs", status["orphaned_files"])

        loaded = semantic_cs.load_records(self.root)
        self.assertEqual(set(loaded), {"a.cs", "b.cs"})
        self.assertEqual(loaded["a.cs"]["provider_fingerprint"], fingerprint)

    def test_operational_survives_a_later_no_work_pass(self):
        # Deterministic offline artifacts: a project with a csproj and a dll is
        # "installed"; dotnet points at an existing executable so availability
        # never depends on the host SDK. No analyzer is executed here.
        proj = self.root / "semantic" / "csharp"
        _write(proj / "UpiSemantic.csproj", "<Project />")
        dll = proj / "bin" / "Debug" / "net10.0" / "upi-semantic-cs.dll"
        dll.parent.mkdir(parents=True, exist_ok=True)
        dll.write_bytes(b"")
        cfg = {"semantic": {"csharp": {"enabled": True, "project": "semantic/csharp",
                                       "dotnet": sys.executable}}}
        status = semantic_cs.provider_status(cfg, self.root)
        self.assertTrue(status["installed"], status)
        self.assertTrue(status["available"], status)
        self.assertFalse(status["operational"])
        self.assertEqual(status["degradation"]["kind"], "never-executed")

        cache = _cs_cache(self.root)
        cache.mkdir(parents=True, exist_ok=True)
        fingerprint = status["fingerprint"]
        now = "2026-01-01T00:00:00+00:00"
        journal = {"provider": "csharp", "version": semantic_cs.PROVIDER_VERSION,
                   "fingerprint": fingerprint, "schema": semantic_cs.SCHEMA,
                   "last_attempt": now, "last_success": now,
                   "last_success_fingerprint": fingerprint,
                   "last_outcome": "success", "errors": []}
        (cache / "_provider-run.json").write_text(json.dumps(journal), encoding="utf-8")
        status = semantic_cs.provider_status(cfg, self.root)
        self.assertTrue(status["operational"], status)
        self.assertFalse(status["degradation"]["degraded"])

        # A follow-up refresh with no work must not erase the success evidence.
        journal.update({"last_outcome": "no-work", "last_attempt": now})
        (cache / "_provider-run.json").write_text(json.dumps(journal), encoding="utf-8")
        status = semantic_cs.provider_status(cfg, self.root)
        self.assertTrue(status["operational"], status)

        # A success recorded for a different provider fingerprint still expires.
        journal.update({"last_success_fingerprint": "0" * 64})
        (cache / "_provider-run.json").write_text(json.dumps(journal), encoding="utf-8")
        status = semantic_cs.provider_status(cfg, self.root)
        self.assertFalse(status["operational"], status)
        self.assertEqual(status["degradation"]["kind"], "fingerprint-changed")
        self.assertIn("schema", status["last_run"])

    def test_unbuilt_or_missing_artifacts_are_diagnosed(self):
        # Point the provider at a project that does not exist: available must be
        # False with a machine-readable degradation kind, never a bare crash.
        cfg = {"semantic": {"csharp": {"enabled": True, "project": "no-such-analyzer"}}}
        status = semantic_cs.provider_status(cfg, self.root)
        self.assertFalse(status["available"])
        self.assertFalse(status["operational"])
        self.assertEqual(status["degradation"]["kind"], "project-missing")
        self.assertTrue(status["degradation"]["detail"])


class TypeScriptProviderStatusTest(_TempRoot):
    def _app(self, version=None):
        app = self.root / "app"
        _write(app / "tsconfig.app.json", '{"include": ["src"]}\n')
        _write(app / "src" / "main.ts", "export const answer = 42;\n")
        if version:
            package = {"name": "typescript", "version": version}
            _write(app / "node_modules" / "typescript" / "package.json",
                   json.dumps(package))
        return app

    def test_missing_typescript_package_is_diagnosed(self):
        self._app()
        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        self.assertContract(status, "typescript")
        self.assertFalse(status["installed"])
        self.assertFalse(status["available"])
        self.assertEqual(status["degradation"]["kind"], "typescript-missing")
        self.assertTrue(status["degradation"]["remediation"])

    def test_typescript_7_package_is_incompatible_not_silently_accepted(self):
        app = self._app(version="7.0.2")
        _write(app / "node_modules" / "typescript" / "lib" / "version.cjs", "export {};\n")
        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        self.assertTrue(status["installed"])
        self.assertFalse(status["available"])
        self.assertEqual(status["degradation"]["kind"], "typescript-incompatible")
        self.assertIn("TypeScript 5.x", status["degradation"]["detail"])
        self.assertTrue(any("TypeScript 5.x" in e for e in status["errors"]))

    def test_typescript_5_package_is_available_but_not_yet_operational(self):
        app = self._app(version="5.9.3")
        _write(app / "node_modules" / "typescript" / "lib" / "typescript.js", "module.exports = {};\n")
        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        self.assertContract(status, "typescript")
        self.assertTrue(status["installed"])
        self.assertTrue(status["available"])
        self.assertFalse(status["operational"])
        self.assertEqual(status["degradation"]["kind"], "never-executed")
        self.assertEqual(status["typescript_version"], "5.9.3")
        self.assertIn(
            str(app / "tsconfig.app.json").casefold(),
            str(status["tsconfig"]).casefold(),
        )

        # Journal evidence, not the last journal entry's label, decides whether
        # the provider ran successfully for the current fingerprint.
        cache = _ts_cache(self.root)
        cache.mkdir(parents=True, exist_ok=True)
        fingerprint = status["fingerprint"]
        journal = {"provider": "typescript", "version": semantic_ts.PROVIDER_VERSION,
                   "fingerprint": fingerprint, "schema": semantic_ts.SCHEMA,
                   "last_attempt": "2026-01-01T00:00:00+00:00",
                   "last_success": "2026-01-01T00:00:00+00:00",
                   "last_success_fingerprint": fingerprint,
                   "last_outcome": "success", "errors": []}
        (cache / "_provider-run.json").write_text(json.dumps(journal), encoding="utf-8")
        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        self.assertTrue(status["operational"], status)
        journal["last_outcome"] = "no-work"
        (cache / "_provider-run.json").write_text(json.dumps(journal), encoding="utf-8")
        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        self.assertTrue(status["operational"], status)

    def test_record_classification_and_load_records_shape(self):
        app = self._app(version="5.9.3")
        _write(app / "node_modules" / "typescript" / "lib" / "typescript.js", "module.exports = {};\n")
        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        fingerprint = status["fingerprint"]
        cache = _ts_cache(self.root)
        cache.mkdir(parents=True)

        fresh_text = "export const fresh = 1;\n"
        legacy_text = "export const legacy = 2;\n"
        stale_text = "export const stale = 3;\n"
        odd_text = "export const odd = 4;\n"
        drifted_text = "export const drifted = 5;\n"
        for name, text in (("a.ts", fresh_text), ("b.ts", legacy_text),
                           ("c.ts", stale_text), ("e.ts", odd_text),
                           ("f.ts", drifted_text)):
            _write(app / "src" / name, text)

        def record(rel, sha, fingerprint_value=None, version=semantic_ts.PROVIDER_VERSION):
            rec = {"schema": "upi-semantic/1", "provider": "typescript", "file": rel,
                   "sha256": sha, "status": "ok", "language": "typescript",
                   "symbols": [], "relations": [], "endpoints": [], "unresolved": []}
            if fingerprint_value:
                rec["provider_fingerprint"] = fingerprint_value
                rec["provider_version"] = version
            return rec

        sha_a = _sha((app / "src" / "a.ts").read_bytes())
        sha_b = _sha((app / "src" / "b.ts").read_bytes())
        sha_e = _sha((app / "src" / "e.ts").read_bytes())
        sha_f = _sha((app / "src" / "f.ts").read_bytes())
        (cache / f"{sha_a}.json").write_text(json.dumps(record("app/src/a.ts", sha_a, fingerprint)), encoding="utf-8")
        (cache / f"{sha_b}.json").write_text(json.dumps(record("app/src/b.ts", sha_b)), encoding="utf-8")
        stale_sha = _sha(b"old ts content")
        (cache / f"{stale_sha}.json").write_text(
            json.dumps(record("app/src/c.ts", stale_sha, fingerprint)), encoding="utf-8")
        orphan_sha = _sha(b"deleted ts")
        (cache / f"{orphan_sha}.json").write_text(
            json.dumps(record("app/src/gone.ts", orphan_sha, fingerprint)), encoding="utf-8")
        # incompatible: record produced by a different provider version
        (cache / f"{sha_e}.json").write_text(
            json.dumps(record("app/src/e.ts", sha_e, fingerprint, version="0.9.0")),
            encoding="utf-8")
        # stale: analyzer logic changed after this record was written
        (cache / f"{sha_f}.json").write_text(
            json.dumps(record("app/src/f.ts", sha_f, "0" * 64)), encoding="utf-8")
        (cache / "deadbeef.json").write_text("{not json", encoding="utf-8")
        (cache / "_program-run.json").write_text("{}", encoding="utf-8")

        status = semantic_ts.provider_status(_ts_cfg(), self.root)
        self.assertEqual(status["records_total"], 7, status)
        self.assertEqual(status["fresh"], 1, status)
        self.assertEqual(status["legacy"], 1, status)
        self.assertEqual(status["stale"], 2, status)
        self.assertEqual(status["orphaned"], 1, status)
        self.assertEqual(status["incompatible"], 1, status)
        self.assertEqual(status["corrupt"], 1, status)
        self.assertEqual(status["record_count"], 2)

        loaded = semantic_ts.load_records(self.root, cfg=_ts_cfg())
        self.assertEqual(set(loaded), {"records", "stale", "missing"})
        self.assertEqual(set(loaded["records"]), {"app/src/a.ts", "app/src/b.ts"})
        self.assertGreaterEqual(loaded["stale"], 1)


class RouterConsumptionTest(_TempRoot):
    """The router must consume valid semantic cache records, and published
    capability must follow evidence (records/edges), not configuration."""

    def _fixture(self, enabled):
        from upi_testkit import upi, write_files, BASE_FILES  # loaded engine

        self.upi = upi

        write_files(self.root, BASE_FILES)
        config = json.loads(json.dumps(upi.load_config(self.root)))
        config["semantic"] = {"enabled": True,
                              "csharp": {"enabled": enabled},
                              "typescript": {"enabled": False}}
        tools = self.root / "tools" / "upi"
        _write(tools / "upi_config.json", json.dumps(config))

        rel_from = "backend/Orders/Application/OrderStatusService.cs"
        rel_to = "backend/Orders/Persistence/OrderRepository.cs"
        source = (self.root / rel_from).read_bytes()
        record = {
            "schema": "upi-semantic/1",
            "provider": "csharp",
            "provider_version": semantic_cs.PROVIDER_VERSION,
            "file": rel_from,
            "sha256": _sha(source),
            "status": "ok",
            "language": "csharp",
            "symbols": [{"name": "UpdateStatusAsync", "kind": "method",
                         "start_line": 8, "end_line": 12}],
            "relations": [{
                "from_file": rel_from, "from_symbol": "UpdateStatusAsync",
                "to_file": rel_to, "to_symbol": "SaveStatusAsync",
                "relation": "CALLS_METHOD", "confidence": "compiler-resolved",
                "evidence": "fixture: compiler-resolved call",
            }],
            "endpoints": [], "unresolved": [],
        }
        cache = _cs_cache(self.root)
        cache.mkdir(parents=True, exist_ok=True)
        # Record provenance must match the installed provider, otherwise the
        # record is (correctly) excluded as incompatible by both layers.
        record["provider_fingerprint"] = semantic_cs.provider_status(config, self.root)["fingerprint"]
        (cache / f"{record['sha256']}.json").write_text(json.dumps(record), encoding="utf-8")
        return config, record

    def test_disabled_provider_records_are_not_published_operational(self):
        config, record = self._fixture(enabled=False)

        status = semantic_cs.provider_status(config, self.root)
        self.assertEqual(status["record_count"], 1, status)
        self.assertEqual(status["fresh"], 1, status)
        self.assertFalse(status["enabled"])
        self.assertFalse(status["operational"])
        self.assertEqual(status["degradation"]["kind"], "disabled")

        manifest, _stats, _updated = self.upi.scan(self.root, config, force=True)
        semantic = manifest.get("semantic") or {}
        self.assertGreaterEqual(semantic.get("edge_stats", {}).get("records_loaded", 0), 1, semantic)
        self.assertEqual(semantic.get("edge_stats", {}).get("by_provider", {}).get("csharp"), 1, semantic)
        self.assertEqual(semantic.get("providers_available"), [], semantic.get("providers"))

        result = self.upi.route(self.root, config, "Order Status update",
                                budget=16000, write=False)
        intelligence = result["semantic_intelligence"]
        self.assertTrue(intelligence["module_available"])
        self.assertGreaterEqual(intelligence["semantic_edges_indexed"], 1, intelligence)

    def test_enabled_provider_with_fresh_records_is_published_operational(self):
        from upi_testkit import upi, write_files, BASE_FILES

        self.upi = upi
        write_files(self.root, BASE_FILES)
        config = json.loads(json.dumps(upi.load_config(self.root)))
        # Enabled, but deliberately unable to execute: no analyzer build, no
        # dotnet invocation. Publishing must therefore follow record/edge
        # evidence, and the provider's own "not operational" claim must be
        # surfaced as a status conflict instead of silently winning.
        config["semantic"] = {"enabled": True,
                              "csharp": {"enabled": True,
                                         "project": "no-such-analyzer",
                                         "build_if_missing": False},
                              "typescript": {"enabled": False}}
        _write(self.root / "tools" / "upi" / "upi_config.json", json.dumps(config))

        rel_from = "backend/Orders/Application/OrderStatusService.cs"
        rel_to = "backend/Orders/Persistence/OrderRepository.cs"
        source = (self.root / rel_from).read_bytes()
        record = {
            "schema": "upi-semantic/1",
            "provider": "csharp",
            "provider_version": semantic_cs.PROVIDER_VERSION,
            "provider_fingerprint": semantic_cs.provider_status(config, self.root)["fingerprint"],
            "file": rel_from,
            "sha256": _sha(source),
            "status": "ok",
            "language": "csharp",
            "symbols": [{"name": "UpdateStatusAsync", "kind": "method",
                         "start_line": 8, "end_line": 12}],
            "relations": [{
                "from_file": rel_from, "from_symbol": "UpdateStatusAsync",
                "to_file": rel_to, "to_symbol": "SaveStatusAsync",
                "relation": "CALLS_METHOD", "confidence": "compiler-resolved",
                "evidence": "fixture: compiler-resolved call",
            }],
            "endpoints": [], "unresolved": [],
        }
        cache = _cs_cache(self.root)
        cache.mkdir(parents=True, exist_ok=True)
        (cache / f"{record['sha256']}.json").write_text(json.dumps(record), encoding="utf-8")

        status = semantic_cs.provider_status(config, self.root)
        self.assertEqual(status["records_total"], 1, status)
        self.assertEqual(status["fresh"], 1, status)
        self.assertFalse(status["installed"], status)
        self.assertFalse(status["available"], status)
        self.assertFalse(status["operational"], status)
        self.assertEqual(status["degradation"]["kind"], "project-missing")

        manifest, _stats, _updated = self.upi.scan(self.root, config, force=True)
        semantic = manifest.get("semantic") or {}
        self.assertIn("csharp", semantic.get("providers_available") or [], semantic)
        provider = (semantic.get("providers") or {}).get("csharp") or {}
        self.assertTrue(provider.get("operational"), provider)
        self.assertEqual(provider.get("records_fresh"), 1, provider)
        self.assertEqual(provider.get("provider_version"), semantic_cs.PROVIDER_VERSION, provider)
        self.assertEqual(provider.get("provider_fingerprint"),
                         record["provider_fingerprint"], provider)
        self.assertIn("provider reports operational=False",
                      provider.get("status_conflict") or "", provider)

        result = self.upi.route(self.root, config, "Order Status update",
                                budget=16000, write=False)
        intelligence = result["semantic_intelligence"]
        self.assertIn("csharp", intelligence["providers_available"], intelligence)
        self.assertGreaterEqual(intelligence["semantic_edges_indexed"], 1, intelligence)


if __name__ == "__main__":
    unittest.main()
