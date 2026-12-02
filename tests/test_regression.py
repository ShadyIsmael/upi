"""Focused regression tests for the canonical, neutral UPI consolidation.

These guard the properties that the Phase-1 consolidation promised: no
benchmark-contaminated vocabulary in the engine, a neutral empty-flow default,
project-override replacement semantics, graceful semantic degradation,
deterministic routing and truthful validate exit codes.
"""
import copy
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import upi_testkit as tk

upi = tk.upi
REPO_ROOT = tk.REPO_ROOT

CONTAMINATION_TERMS = ("graphify", "benchmark_flows", "acceptance_phase3")
DEFAULT_VOCABULARY_TERMS = (
    "pmo", "fopx", "nexus", "strategic-game", "strategic_game",
    "gameplay", "economy", "project-status", "project_status",
)
RUNTIME_SOURCE_SUFFIXES = {".py", ".ps1", ".json", ".mjs", ".cs", ".csproj"}


def runtime_source_files():
    roots = [REPO_ROOT / "upi.py", REPO_ROOT / "upi.ps1",
             REPO_ROOT / "execution_flow.py", REPO_ROOT / "execution_graph.py",
             REPO_ROOT / "semantic_cs.py", REPO_ROOT / "semantic_ts.py",
             REPO_ROOT / "upi_config.json"]
    for directory in ("semantic", "config", "adapters"):
        base = REPO_ROOT / directory
        if base.is_dir():
            roots.extend(path for path in base.rglob("*") if path.is_file())
    return sorted({path for path in roots
                   if path.is_file() and path.suffix.lower() in RUNTIME_SOURCE_SUFFIXES})


def walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from walk_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk_strings(item)


class UpIRegressionTest(unittest.TestCase):
    def make_project(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        tk.install_test_config(root)
        tk.write_files(root, tk.BASE_FILES)
        return root, upi.load_config(root)

    # ------------------------------------------------------- contamination
    def test_runtime_sources_contain_no_benchmark_contamination(self):
        findings = []
        files = runtime_source_files()
        self.assertTrue(files, "runtime source discovery produced no files")
        for path in files:
            text = path.read_text(encoding="utf-8", errors="ignore").lower()
            for term in CONTAMINATION_TERMS:
                if term in text:
                    findings.append(f"{path.relative_to(REPO_ROOT).as_posix()}: {term}")
        self.assertEqual(findings, [], findings)
        # A sanity check that the scan is actually inspecting the engine.
        self.assertIn(REPO_ROOT / "upi.py", files)

    # ------------------------------------------------------ neutral default
    def test_packaged_default_config_is_neutral_and_empty_flow(self):
        config = json.loads((REPO_ROOT / "upi_config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["critical_flows"], {})
        self.assertEqual(config["typescript_aliases"], {})
        self.assertEqual(config.get("execution_graph", {}).get("layer_rules", []), [])
        self.assertEqual(config["schema_version"], 2)
        serialized = json.dumps(config, ensure_ascii=False).lower()
        for term in DEFAULT_VOCABULARY_TERMS:
            self.assertNotIn(term, serialized, term)
        aliases = json.dumps(config.get("module_aliases", {}), ensure_ascii=False).lower()
        self.assertNotIn("project", aliases)
        for value in walk_strings(config):
            self.assertFalse(
                re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/)", value),
                f"absolute path in default config: {value!r}")

    # ---------------------------------------------------- override semantics
    def test_project_override_replaces_packaged_default(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        override = {
            "schema_version": 2,
            "module_aliases": {"solo": ["solotoken"]},
            "module_path_rules": {"solo": ["solo/**"]},
            "critical_flows": {"override_only_flow": {"title": "x", "steps": []}},
            "semantic": {"enabled": False,
                         "csharp": {"enabled": False},
                         "typescript": {"enabled": False}},
        }
        target = root / "tools" / "upi" / "upi_config.json"
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps(override), encoding="utf-8")
        tk.write_files(root, {"solo/WidgetService.cs":
                              "namespace Solo;\npublic class WidgetService {}\n"})
        config = upi.load_config(root)
        self.assertEqual(set(config["module_aliases"]), {"solo"})
        self.assertNotIn("frontend", config["module_aliases"])
        self.assertEqual(set(config["critical_flows"]), {"override_only_flow"})
        upi.scan(root, config, force=True)
        result = upi.route(root, config, "solotoken", budget=16000, write=False)
        self.assertEqual(result["primary_module"], "solo")
        # The packaged default is untouched by a project override.
        packaged = json.loads((REPO_ROOT / "upi_config.json").read_text(encoding="utf-8"))
        self.assertEqual(packaged["critical_flows"], {})

    # ------------------------------------------------- semantic degradation
    def test_semantic_disabled_still_inits_routes_validates(self):
        root, config = self.make_project()
        self.assertFalse(config["semantic"]["enabled"])
        manifest, _stats, _updated = upi.scan(root, config, force=True)
        self.assertFalse(manifest["semantic"].get("providers_available"))
        self.assertTrue(upi.validate(root, config)["ok"])
        result = upi.route(root, config, "Inspect Order Status catalog", write=False)
        self.assertTrue(result["selected_files"])
        self.assertEqual(upi.determine_module("مراجعة الطلبات",
                                              [{"path": "backend/Orders/Api/OrderStatusController.cs",
                                                "module": "orders", "kind": "api"}],
                                              config)[0], "orders")

    def test_semantic_enabled_with_providers_off_degrades_gracefully(self):
        root, config = self.make_project()
        config = copy.deepcopy(config)
        config["semantic"]["enabled"] = True
        config["semantic"]["csharp"]["enabled"] = False
        config["semantic"]["typescript"]["enabled"] = False
        settings = upi.semantic_settings(config)
        self.assertTrue(settings["enabled"])
        self.assertFalse(settings["csharp"]["enabled"])
        self.assertFalse(settings["typescript"]["enabled"])
        manifest, _stats, _updated = upi.scan(root, config, force=True)
        self.assertTrue(upi.validate(root, config)["ok"])
        result = upi.route(root, config, "Fix Order Status update not saving correctly", write=False)
        self.assertTrue(result["selected_files"])
        self.assertIn(result["planning_state"],
                      {"focused", "focused-with-uncertainty",
                       "critical-path-incomplete", "needs-targeted-discovery"})
        if upi._EXEC_GRAPH is not None:
            semantic = upi._EXEC_GRAPH.refresh_semantic(root, config, ["a.cs"])
            self.assertTrue(all(item.get("reason") == "disabled-by-config"
                                for item in semantic.values()), semantic)

    # ------------------------------------------------------- determinism
    def test_route_is_deterministic_for_identical_inputs(self):
        root, config = self.make_project()
        tk.write_files(root, tk.STATUS_FLOW_FILES)
        upi.scan(root, config, force=True)

        def signature(payload):
            selected = [
                (item["path"], tuple(tuple(pair) for pair in item["line_ranges"]),
                 item["reading_tokens"], item["read_mode"])
                for item in payload["selected_files"]
            ]
            return {
                "primary_module": payload["primary_module"],
                "planning_state": payload["planning_state"],
                "selected": selected,
                "summary": payload["selection_summary"],
                "source_tokens": payload["token_plan"]["source_reading_tokens"],
                "critical": (payload["critical_path_coverage"] or {}).get("flow_id"),
            }

        first = signature(upi.route(root, config,
                                    "Fix Order Status update not saving correctly",
                                    budget=16000, write=False))
        second = signature(upi.route(root, config,
                                     "Fix Order Status update not saving correctly",
                                     budget=16000, write=False))
        self.assertEqual(first, second)
        self.assertTrue(all(not Path(path).is_absolute() for path, *_ in first["selected"]))

    # ----------------------------------------------------- validate exit codes
    def test_validate_exit_code_zero_when_consistent(self):
        root, config = self.make_project()
        upi.scan(root, config, force=True)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(upi.main(["validate", "--root", str(root)]), 0)

    def test_validate_exit_code_nonzero_on_tampered_index(self):
        root, config = self.make_project()
        upi.scan(root, config, force=True)
        snapshot = upi.current_snapshot(root)
        manifest_file = snapshot / "manifest.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        manifest["schema_version"] = 999
        manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(upi.main(["validate", "--root", str(root)]), 2)

    def test_validate_exit_code_three_on_stale_index(self):
        root, config = self.make_project()
        upi.scan(root, config, force=True)
        tk.write_files(root, {"backend/Orders/Api/OrderAuditController.cs":
                              '[Route("api/orders")]\npublic class OrderAuditController {}\n'})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(upi.main(["validate", "--root", str(root)]), 3)


if __name__ == "__main__":
    unittest.main()
