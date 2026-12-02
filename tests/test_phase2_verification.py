"""Phase 2 independent regression: semantic provider integrity and freshness.

These tests are written to fail on the pre-Phase-2 defects and pass only when
the fix is real:

* a loaded, fresh C# semantic record that yields a compiler-confirmed edge must
  be reflected in ``manifest["semantic"]["providers_available"]`` (operational),
  not reported as an empty list;
* INDEX.md must not claim "heuristic-only" while compiler-confirmed semantic
  edges exist;
* a deleted source file must leave no semantic edge and its cached record must
  be purged, so no stale relationship survives an incremental refresh;
* a full scan and an incremental refresh of the same final tree must agree on
  the semantic edge set;
* the production-reachability payload must separate a rendered chain from an
  exported-but-unrendered component and a test-only import, must stay a
  labelled static hypothesis with limitations, and must degrade to an explained
  empty structure without writing to the analysed tree.

Everything runs offline in ``tempfile.TemporaryDirectory`` roots. No provider
binary is executed: the C# driver is pointed at an absent dotnet executable, so
these tests exercise the metadata/degradation path deterministically without
.net or Node. Synthetic ``upi-semantic/1`` cache records are used to stand in
for analyzer output; their sha256 is computed over the on-disk bytes (Windows
checks out CRLF, so text-mode hashing would not match the engine's byte hash).

Regression guards that already hold are also included (no Graphify references,
no benchmark expectations leaked into routing configuration, source-budget
respect, semantic evidence consumed by the router).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import upi_testkit as tk

upi = tk.upi
REPO_ROOT = tk.REPO_ROOT

A = "backend/Orders/Application/OrderStatusService.cs"
B = "backend/Orders/Persistence/OrderRepository.cs"
C = "backend/Orders/Application/IOrderStatusService.cs"

A_SRC = """using Orders.Persistence;
namespace Orders.Application;
public class OrderStatusService {
    public void Save() { new OrderRepository().SaveStatusAsync(); }
}
"""
B_SRC = """namespace Orders.Persistence;
public class OrderRepository {
    public void SaveStatusAsync() {}
}
"""
C_SRC = """namespace Orders.Application;
public interface IOrderStatusService { void Save(); }
"""


def _sha_on_disk(root: Path, rel: str) -> str:
    return hashlib.sha256((root / rel).read_bytes()).hexdigest()


def _write_csharp_record(root: Path, rel: str, relations):
    """Write a synthetic upi-semantic/1 C# record keyed by the on-disk sha256."""
    cache = root / "docs" / "architecture" / "semantic-cache" / "csharp"
    cache.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": "upi-semantic/1",
        "provider": "csharp",
        "file": rel,
        "sha256": _sha_on_disk(root, rel),
        "status": "ok",
        "language": "csharp",
        "symbols": [],
        "relations": list(relations),
        "endpoints": [],
        "unresolved": [],
    }
    path = cache / (record["sha256"] + ".json")
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def _call_relation(frm, to):
    return {
        "from_file": frm,
        "from_symbol": "OrderStatusService.Save",
        "to_file": to,
        "to_symbol": "OrderRepository.SaveStatusAsync",
        "relation": "CALLS_METHOD",
        "confidence": "compiler-resolved",
        "evidence": "OrderRepository.SaveStatusAsync",
        "line": 3,
    }


def _semantic_config():
    return {
        "enabled": True,
        "csharp": {"enabled": True, "dotnet": "__upi_absent_dotnet__",
                   "build_if_missing": False},
        "typescript": {"enabled": False},
    }


class SemanticProviderIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        tk.install_test_config(self.root)
        target = self.root / "tools" / "upi" / "upi_config.json"
        config = json.loads(target.read_text(encoding="utf-8"))
        config["semantic"] = _semantic_config()
        target.write_text(json.dumps(config), encoding="utf-8")
        self.cfg = upi.load_config(self.root)

    def _scan(self):
        return upi.scan(self.root, self.cfg, force=True)

    # ------------------------------------------------------------------ core
    def test_providers_available_reflects_loaded_csharp_records(self):
        tk.write_files(self.root, {A: A_SRC, B: B_SRC})
        _write_csharp_record(self.root, A, [_call_relation(A, B)])
        manifest, _stats, _updated = self._scan()
        semantic = manifest.get("semantic") or {}
        providers = semantic.get("providers") or {}
        csharp = providers.get("csharp") or {}
        # A fresh record produced a compiler-confirmed semantic edge.
        self.assertGreaterEqual(int(csharp.get("edges") or 0), 1, providers)
        self.assertIn("compiler-confirmed",
                      csharp.get("edges_by_confidence") or {}, csharp)
        # ... so the provider is operational, not an empty list.
        self.assertIn("csharp", semantic.get("providers_available") or [], semantic)
        self.assertEqual(csharp.get("status"), "operational", csharp)
        # A never-executed, disabled provider must not be claimed operational.
        self.assertNotIn("typescript", semantic.get("providers_available") or [])

    def test_index_does_not_claim_heuristic_only_with_compiler_edges(self):
        tk.write_files(self.root, {A: A_SRC, B: B_SRC})
        _write_csharp_record(self.root, A, [_call_relation(A, B)])
        self._scan()
        index = (self.root / "docs" / "architecture" / "INDEX.md").read_text(encoding="utf-8")
        self.assertNotIn("heuristic-only", index.lower(), index)
        self.assertIn("operational", index.lower(), index)

    def test_deleted_source_leaves_no_semantic_edge_and_purges_record(self):
        tk.write_files(self.root, {A: A_SRC, B: B_SRC})
        _write_csharp_record(self.root, A, [_call_relation(A, B)])
        b_record = _write_csharp_record(self.root, B, [])
        self._scan()
        first = [edge for edge in upi.read_snapshot(self.root, cfg=self.cfg)["semantic_edges"]
                 if edge.get("semantic")]
        self.assertTrue(any(edge["from"] == A and edge["to"] == B for edge in first), first)
        self.assertTrue(b_record.exists())

        (self.root / B).unlink()
        _m, stats, _updated = upi.fresh(self.root, self.cfg)
        self.assertEqual(stats["deleted"], 1)

        after = [edge for edge in upi.read_snapshot(self.root, cfg=self.cfg)["semantic_edges"]
                 if edge.get("semantic")]
        touching = [edge for edge in after if edge.get("from") == B or edge.get("to") == B]
        self.assertEqual(touching, [], touching)
        self.assertFalse(b_record.exists(),
                         "an orphaned record for a deleted source must be purged")
        self.assertEqual(upi.validate(self.root, self.cfg)["warnings"], [])

    def test_full_and_incremental_index_agree_on_semantic_edges(self):
        extra = "frontend/src/features/orders/components/OrderRiskBadge.tsx"
        extra_src = "export function OrderRiskBadge() { return null; }\n"

        def build(with_extra):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            root = Path(tmp.name)
            tk.install_test_config(root)
            target = root / "tools" / "upi" / "upi_config.json"
            config = json.loads(target.read_text(encoding="utf-8"))
            config["semantic"] = _semantic_config()
            target.write_text(json.dumps(config), encoding="utf-8")
            files = {A: A_SRC, B: B_SRC, C: C_SRC}
            if with_extra:
                files[extra] = extra_src
            tk.write_files(root, files)
            _write_csharp_record(root, A, [_call_relation(A, B)])
            return root, upi.load_config(root)

        def semantic_edge_set(root, cfg):
            snapshot = upi.read_snapshot(root, cfg=cfg)
            return sorted(
                (edge["from"], edge["to"], edge["relation"], edge["confidence"])
                for edge in snapshot["semantic_edges"] if edge.get("semantic"))

        full_root, full_cfg = build(with_extra=True)
        upi.scan(full_root, full_cfg, force=True)
        full_edges = semantic_edge_set(full_root, full_cfg)

        inc_root, inc_cfg = build(with_extra=False)
        upi.scan(inc_root, inc_cfg, force=True)
        tk.write_files(inc_root, {extra: extra_src})
        upi.fresh(inc_root, inc_cfg)
        inc_edges = semantic_edge_set(inc_root, inc_cfg)

        self.assertTrue(full_edges, "expected at least one semantic edge in the fixture")
        self.assertEqual(full_edges, inc_edges)

    # ----------------------------------------------------- consumption/budget
    def test_router_consumes_semantic_evidence(self):
        tk.write_files(self.root, {A: A_SRC, B: B_SRC})
        _write_csharp_record(self.root, A, [_call_relation(A, B)])
        self._scan()
        result = upi.route(self.root, self.cfg,
                           "Inspect Order Status save persistence", budget=16000, write=False)
        intelligence = result["semantic_intelligence"]
        self.assertTrue(intelligence["enabled"])
        self.assertGreaterEqual(intelligence["semantic_edges_indexed"], 1, intelligence)

    def test_route_never_exceeds_source_budget(self):
        tk.write_files(self.root, dict(tk.BASE_FILES, **tk.STATUS_FLOW_FILES))
        self._scan()
        result = upi.route(self.root, self.cfg,
                           "Fix Order Status update not saving correctly",
                           budget=16000, write=False)
        plan = result["token_plan"]
        self.assertLessEqual(plan["source_reading_tokens"],
                             plan["available_source_budget"], plan)
        self.assertTrue(plan["hard_budget_enforced"])


class BenchmarkIntegrityTest(unittest.TestCase):
    def test_no_graphify_references_in_canonical_runtime_tree(self):
        roots = [
            REPO_ROOT / "upi.py", REPO_ROOT / "execution_graph.py",
            REPO_ROOT / "execution_flow.py", REPO_ROOT / "reachability.py",
            REPO_ROOT / "semantic_cs.py", REPO_ROOT / "semantic_ts.py",
            REPO_ROOT / "upi_config.json", REPO_ROOT / "benchmarks" / "run_benchmark.py",
            REPO_ROOT / "benchmarks" / "scenarios.json",
        ]
        for directory in ("semantic", "config", "adapters"):
            base = REPO_ROOT / directory
            if base.is_dir():
                roots.extend(path for path in base.rglob("*") if path.is_file())
        findings = []
        for path in roots:
            if not path.is_file():
                continue
            if "graphify" in path.read_text(encoding="utf-8", errors="ignore").lower():
                findings.append(path.relative_to(REPO_ROOT).as_posix())
        self.assertEqual(findings, [], findings)

    def test_benchmark_expectations_are_not_leaked_into_routing_config(self):
        scenarios = json.loads(
            (REPO_ROOT / "benchmarks" / "scenarios.json").read_text(encoding="utf-8"))
        shipped = json.loads((REPO_ROOT / "upi_config.json").read_text(encoding="utf-8"))
        # The shipped default never carries critical-flow answer keys.
        self.assertEqual(shipped.get("critical_flows"), {})
        # The shipped config and the engine source must never encode a benchmark
        # answer (task phrase or expected file). The deliberately test-only
        # fixture config is out of scope for paths: its neutral "orders" fixture
        # deliberately shares some lexical filenames with the benchmark fixture,
        # but it is never the shipped default (see tests/README.md).
        shipped_text = json.dumps(shipped, ensure_ascii=False)
        engine_text = "\n".join(
            path.read_text(encoding="utf-8", errors="ignore")
            for path in (REPO_ROOT / "upi.py", REPO_ROOT / "execution_graph.py",
                         REPO_ROOT / "execution_flow.py", REPO_ROOT / "reachability.py")
            if path.is_file())
        for scenario in scenarios["scenarios"]:
            with self.subTest(scenario=scenario["id"]):
                self.assertNotIn(scenario["task"], shipped_text)
                self.assertNotIn(scenario["task"], engine_text)
                for path in scenario["expected_files"]:
                    self.assertNotIn(path, shipped_text)
                    self.assertNotIn(path, engine_text)
        # The test-only config still must not smuggle in a benchmark task phrase.
        test_text = json.dumps(
            json.loads(tk.TEST_CONFIG.read_text(encoding="utf-8")), ensure_ascii=False)
        for scenario in scenarios["scenarios"]:
            self.assertNotIn(scenario["task"], test_text)


# ---------------------------------------------------------------------------
# Neutral reachability fixture: a react-router entry renders a page, the page
# renders a header, and the header renders a settings panel. ``SideSheet`` is
# exported but never rendered; ``TestOnlyWidget`` is imported only from a test.
# No product vocabulary is encoded anywhere.
# ---------------------------------------------------------------------------
REACH_FILES = {
    "web/src/main.tsx": (
        "import { createRoot } from 'react-dom/client';\n"
        "import { AppRoutes } from './routes/AppRoutes';\n"
        "createRoot(document.getElementById('root')!).render(<AppRoutes />);\n"
    ),
    "web/src/routes/AppRoutes.tsx": (
        "import { Route, Routes } from 'react-router-dom';\n"
        "import { DashboardPage } from '../pages/DashboardPage';\n"
        "export function AppRoutes() {\n"
        "  return (\n"
        "    <Routes>\n"
        "      <Route path=\"/\" element={<DashboardPage />} />\n"
        "    </Routes>\n"
        "  );\n"
        "}\n"
    ),
    "web/src/pages/DashboardPage.tsx": (
        "import { Header } from '../components/Header';\n"
        "export function DashboardPage() {\n"
        "  return <div><Header /></div>;\n"
        "}\n"
    ),
    "web/src/components/Header.tsx": (
        "import { PhaseSettings } from './PhaseSettings';\n"
        "export function Header() {\n"
        "  return <header><PhaseSettings /></header>;\n"
        "}\n"
    ),
    "web/src/components/PhaseSettings.tsx": (
        "export function PhaseSettings() {\n"
        "  return <section>settings</section>;\n"
        "}\n"
    ),
    "web/src/components/SideSheet.tsx": (
        "export function SideSheet() {\n"
        "  return <aside>side</aside>;\n"
        "}\n"
    ),
    "web/src/components/TestOnlyWidget.tsx": (
        "export function TestOnlyWidget() {\n"
        "  return <span>test</span>;\n"
        "}\n"
    ),
    "web/src/pages/DashboardPage.test.tsx": (
        "import { TestOnlyWidget } from '../components/TestOnlyWidget';\n"
        "it('renders', () => { render(<TestOnlyWidget />); });\n"
    ),
}


def _load_flow():
    spec = importlib.util.spec_from_file_location(
        "upi_execution_flow_under_test", REPO_ROOT / "execution_flow.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReachabilityEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        tk.install_test_config(self.root)
        tk.write_files(self.root, REACH_FILES)
        self.cfg = upi.load_config(self.root)
        upi.scan(self.root, self.cfg, force=True)
        snapshot = upi.read_snapshot(self.root, cfg=self.cfg)
        self.files, self.edges = snapshot["files"], snapshot["edges"]
        self.flow = _load_flow()
        self.payload = self.flow.production_reachability(
            self.root, self.files, self.edges, self.cfg)

    def test_rendered_chain_is_active_and_unrendered_component_is_not(self):
        payload = self.payload
        self.assertEqual(payload["schema"], "upi-reachability/1")
        routes = {(item.get("route"), item.get("component"))
                  for item in payload["route_registrations"]}
        self.assertIn(("/", "DashboardPage"), routes)
        active = {item["path"] for item in payload["active_components"]}
        self.assertIn("web/src/components/Header.tsx", active)
        self.assertIn("web/src/components/PhaseSettings.tsx", active)
        # Exported but never rendered: reachable-as-a-file at worst, never active.
        self.assertNotIn("web/src/components/SideSheet.tsx", active)
        reasons = {item["path"]: item.get("reason")
                   for item in payload["inactive_candidates"]}
        self.assertEqual(reasons.get("web/src/components/SideSheet.tsx"),
                         "no-production-importer")
        # The same input must produce the same payload.
        again = self.flow.production_reachability(
            self.root, self.files, self.edges, self.cfg)
        self.assertEqual(json.dumps(payload, sort_keys=True),
                         json.dumps(again, sort_keys=True))

    def test_test_only_reference_is_reported_and_never_active(self):
        payload = self.payload
        tested = {item["path"] for item in payload["test_only"]}
        self.assertIn("web/src/components/TestOnlyWidget.tsx", tested)
        active = {item["path"] for item in payload["active_components"]}
        self.assertNotIn("web/src/components/TestOnlyWidget.tsx", active)

    def test_payload_is_a_labelled_static_hypothesis(self):
        payload = self.payload
        self.assertEqual(payload["evidence_tier"], "statically-extracted")
        self.assertIs(payload["runtime_proven"], False)
        limitations = " ".join(payload["limitations"]).lower()
        self.assertIn("not runtime execution", limitations)
        self.assertIn("guard", limitations)
        self.assertGreaterEqual(payload["summary"]["files"], len(REACH_FILES))

    def test_degrades_without_input_and_does_not_write(self):
        def tree_digest():
            return {
                path.relative_to(self.root).as_posix():
                    hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(self.root.rglob("*")) if path.is_file()
            }

        before = tree_digest()
        empty = self.flow.production_reachability(self.root, [], [], self.cfg)
        self.assertEqual(empty["schema"], "upi-reachability/1")
        for key in ("entry_points", "route_registrations", "active_components",
                    "inactive_candidates", "lazy_loaded", "test_only",
                    "retired_or_duplicate", "shared_dependencies"):
            self.assertEqual(empty[key], [], key)
        self.assertTrue(empty["limitations"])
        self.assertEqual(before, tree_digest())


if __name__ == "__main__":
    unittest.main()
