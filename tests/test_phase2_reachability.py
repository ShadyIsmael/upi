"""Phase 2 production-reachability contract and behaviour tests.

The fixture is deliberately neutral: a tiny synthetic "widget" application with
one bootstrap, one route registry, one lazily loaded page, one component that is
rendered conditionally by an active file, one sheet module whose component is
rendered only from a test (but whose helper is imported by production code), one
orphan component and one near-duplicate sibling.  Nothing here names a real
application component.

Every assertion is about static evidence: the module never claims that a
component executed at runtime, so ``runtime_proven`` must stay ``False`` and
every bucket must carry the ``statically-extracted`` evidence tier.
"""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

import upi_testkit as tk

upi = tk.upi
REPO_ROOT = tk.REPO_ROOT

FLOW = REPO_ROOT / "execution_flow.py"
SCHEMA = "upi-reachability/1"
TIER = "statically-extracted"

FIXTURE = {
    "src/main.tsx": """\
import { createRoot } from "react-dom/client";
import { App } from "./App";

createRoot(document.getElementById("root") as HTMLElement).render(<App />);
""",
    "src/App.tsx": """\
import { AppRoutes } from "./AppRoutes";

export function App() {
  return <AppRoutes />;
}
""",
    "src/AppRoutes.tsx": """\
import React from "react";
import { Route, Routes } from "react-router-dom";
import { Dashboard } from "./ui/Dashboard";

const SettingsPage = React.lazy(() =>
  import("./ui/SettingsPage").then((m) => ({ default: m.SettingsPage })));

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/settings" element={<SettingsPage />} />
    </Routes>
  );
}
""",
    "src/ui/Dashboard.tsx": """\
import { WidgetHeader } from "./WidgetHeader";

export function Dashboard({ widget, canEdit }: { widget: any; canEdit: boolean }) {
  return (
    <section>
      <WidgetHeader widget={widget} canEdit={canEdit} />
    </section>
  );
}
""",
    "src/ui/WidgetHeader.tsx": """\
import { WidgetSettings } from "./WidgetSettings";
import { labelFor } from "./WidgetSettingsSheet";

export function WidgetHeader({ widget, canEdit }: { widget: any; canEdit: boolean }) {
  const label = labelFor(widget.state);
  return (
    <header>
      <h1>{label}</h1>
      {canEdit ? <WidgetSettings widget={widget} /> : null}
    </header>
  );
}
""",
    "src/ui/WidgetSettings.tsx": """\
export function WidgetSettings({ widget }: { widget: any }) {
  return (
    <form>
      <span>{widget.mode}</span>
    </form>
  );
}
""",
    # The helper is imported by active production code; the component is not
    # rendered anywhere in production, only from the test below.
    "src/ui/WidgetSettingsSheet.tsx": """\
export function labelFor(state: unknown) {
  return String(state).toUpperCase();
}

export function WidgetSettingsSheet({ widget }: { widget: any }) {
  return <aside>{labelFor(widget.state)}</aside>;
}
""",
    # Near-duplicate sibling: not imported, same stem tokens once the layout
    # suffix is stripped.
    "src/ui/WidgetSettingsPanel.tsx": """\
export function WidgetSettingsPanel({ widget }: { widget: any }) {
  return <aside>{String(widget.mode)}</aside>;
}
""",
    "src/ui/SettingsPage.tsx": """\
import { WidgetSettings } from "./WidgetSettings";

export function SettingsPage({ widget }: { widget: any }) {
  return (
    <main>
      <WidgetSettings widget={widget} />
    </main>
  );
}
""",
    "src/ui/OrphanPanel.tsx": """\
export function OrphanPanel() {
  return <div>orphan</div>;
}
""",
    # Used by the test only, so the whole module is verification-only.
    "src/lib/labels.ts": """\
export function labelForTest() {
  return "label";
}
""",
    "src/__tests__/widget-settings-sheet.test.tsx": """\
import { render } from "@testing-library/react";
import { WidgetSettingsSheet } from "../ui/WidgetSettingsSheet";
import { labelForTest } from "../lib/labels";

test("renders the sheet", () => {
  const view = render(<WidgetSettingsSheet widget={{ state: "open" }} />);
  expect(labelForTest()).toBe("label");
  expect(view).toBeTruthy();
});
""",
}


def load_flow():
    spec = importlib.util.spec_from_file_location("upi_execution_flow_under_test", FLOW)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReachabilityContractTest(unittest.TestCase):
    """The interface ``upi.py`` consumes must never raise or lie about runtime."""

    def setUp(self):
        self.flow = load_flow()

    def assert_contract(self, payload):
        self.assertIsInstance(payload, dict)
        self.assertEqual(payload["schema"], SCHEMA)
        self.assertEqual(payload["evidence_tier"], TIER)
        self.assertIs(payload["runtime_proven"], False)
        for key in ("entry_points", "route_registrations", "active_components",
                    "inactive_candidates", "lazy_loaded", "test_only",
                    "retired_or_duplicate", "shared_dependencies", "limitations"):
            self.assertIsInstance(payload[key], list, key)
        self.assertTrue(payload["limitations"], "limitations must explain the tier")

    def test_all_inputs_missing_returns_empty_structure(self):
        payload = self.flow.production_reachability(None, None, None)
        self.assert_contract(payload)
        self.assertEqual(payload["active_components"], [])
        self.assertTrue(any("no indexed files" in item for item in payload["limitations"]))

    def test_odd_input_types_do_not_raise(self):
        payload = self.flow.production_reachability(
            object(), ["not-a-dict", None, 3],
            [{"from": object(), "to": 5}, "junk", None], {"reachability": "not-a-dict"})
        self.assert_contract(payload)

    def test_missing_root_still_uses_index_metadata_only(self):
        with tempfile.TemporaryDirectory() as name:
            payload = self.flow.production_reachability(
                str(Path(name) / "missing"), [], [])
            self.assert_contract(payload)

    def test_disabled_by_configuration_is_explicit(self):
        payload = self.flow.production_reachability(
            None, [], [], {"reachability": {"enabled": False}})
        self.assert_contract(payload)
        self.assertTrue(any("disabled" in item for item in payload["limitations"]))


class ReachabilityBehaviourTest(unittest.TestCase):
    """Static evidence on a neutral synthetic application."""

    @classmethod
    def setUpClass(cls):
        cls.flow = load_flow()
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        tk.install_test_config(cls.root)
        tk.write_files(cls.root, FIXTURE)
        cls.config = upi.load_config(cls.root)
        upi.scan(cls.root, cls.config, force=True)
        snapshot = upi.read_snapshot(cls.root, cfg=cls.config, with_semantic=False)
        cls.payload = cls.flow.production_reachability(
            cls.root, snapshot["files"], snapshot["edges"], cls.config)

    # ------------------------------------------------------------- helpers
    def active(self, path):
        return next((item for item in self.payload["active_components"]
                     if item["path"] == path), None)

    def inactive(self, path):
        return next((item for item in self.payload["inactive_candidates"]
                     if item["path"] == path), None)

    # -------------------------------------------------------------- schema
    def test_payload_is_static_evidence_only(self):
        self.assertEqual(self.payload["schema"], SCHEMA)
        self.assertIs(self.payload["runtime_proven"], False)
        for record in (self.payload["active_components"]
                       + self.payload["inactive_candidates"]
                       + self.payload["lazy_loaded"]):
            self.assertEqual(record["evidence_tier"], TIER)
        self.assertTrue(any("not runtime execution" in item
                            for item in self.payload["limitations"]))

    # ------------------------------------------------------- entry points
    def test_entry_points_are_discovered_by_mechanism_not_name(self):
        kinds = {(item["path"], item["kind"]) for item in self.payload["entry_points"]}
        self.assertIn(("src/main.tsx", "bootstrap"), kinds)
        self.assertIn(("src/AppRoutes.tsx", "route-registry"), kinds)
        self.assertIn(("src/ui/Dashboard.tsx", "route-target"), kinds)
        self.assertIn(("src/ui/SettingsPage.tsx", "route-target"), kinds)

    def test_route_registrations_resolve_to_declaring_module(self):
        routes = {item["route"]: item for item in self.payload["route_registrations"]}
        self.assertEqual(routes["/"]["target"], "src/ui/Dashboard.tsx")
        self.assertEqual(routes["/settings"]["target"], "src/ui/SettingsPage.tsx")
        self.assertEqual(routes["/"]["framework"], "react-router")

    # ---------------------------------------------------- active/inactive
    def test_conditionally_rendered_component_is_active_with_its_guard(self):
        record = self.active("src/ui/WidgetSettings.tsx")
        self.assertIsNotNone(record, "rendered component must be active")
        self.assertTrue(record["reason"].startswith("rendered-by-active-file"))
        self.assertTrue(record["conditional"])
        self.assertIn("canEdit", record["conditions"])
        self.assertEqual(record["implementation_status"], "rendered")
        self.assertIn("WidgetSettings", record["exports_rendered"])
        self.assertTrue(any(parent["path"] == "src/ui/WidgetHeader.tsx"
                            and parent["line"] for parent in record["rendered_by"]))

    def test_helper_import_does_not_make_a_component_active(self):
        # The sheet module is imported by a live file, but only for its helper;
        # no production file renders its component.
        self.assertIsNone(self.active("src/ui/WidgetSettingsSheet.tsx"))
        retired = [item for item in self.payload["retired_or_duplicate"]
                   if item["path"] == "src/ui/WidgetSettingsSheet.tsx"]
        self.assertTrue(retired, "unrendered component export must be reported")
        record = next(item for item in retired if item["symbol"] == "WidgetSettingsSheet")
        self.assertEqual(record["reason"], "unrendered-component-export")
        self.assertIn("WidgetHeader.tsx", record["evidence"])
        self.assertTrue(any(entry["path"] == "src/ui/WidgetHeader.tsx"
                            and "labelFor" in entry["symbols"]
                            for entry in record["shared_helper_imports"]))
        self.assertEqual(record["effect"], "dependency-only")

    def test_helper_only_module_is_flagged_as_shared_dependency(self):
        record = next((item for item in self.payload["shared_dependencies"]
                       if item["path"] == "src/ui/WidgetSettingsSheet.tsx"), None)
        self.assertIsNotNone(record)
        self.assertEqual(record["reason"], "imported-for-shared-helpers-not-rendered")
        self.assertFalse(record["rendered_in_production"])
        self.assertEqual(record["importer_count"], 1)

    def test_orphan_module_is_inactive_without_production_importer(self):
        record = self.inactive("src/ui/OrphanPanel.tsx")
        self.assertIsNotNone(record)
        self.assertEqual(record["reason"], "no-production-importer")
        self.assertEqual(record["effect"], "unreferenced")

    def test_near_duplicate_sibling_is_reported_as_hypothesis(self):
        pairs = [item for item in self.payload["retired_or_duplicate"]
                 if item["scope"] == "pair"
                 and "src/ui/WidgetSettingsPanel.tsx" in item["paths"]]
        self.assertTrue(pairs, "sibling with the same stem tokens must be paired")
        record = pairs[0]
        self.assertEqual(record["reason"], "near-duplicate-name")
        self.assertEqual(record["effect"], "review-possible-duplicate")
        self.assertIn("not proof", record["note"])

    # ------------------------------------------------------------- lazy
    def test_lazy_component_is_detected_and_reachable(self):
        record = next((item for item in self.payload["lazy_loaded"]
                       if item["target"] == "src/ui/SettingsPage.tsx"), None)
        self.assertIsNotNone(record)
        self.assertEqual(record["path"], "src/AppRoutes.tsx")
        self.assertEqual(record["loader"], "React.lazy")
        self.assertEqual(record["exported"], "SettingsPage")
        self.assertIs(record["reachable"], True)
        page = self.active("src/ui/SettingsPage.tsx")
        self.assertIsNotNone(page)
        self.assertTrue(any(parent["lazy"] for parent in page["rendered_by"]))

    # --------------------------------------------------------- test only
    def test_test_only_symbol_and_file_are_separated(self):
        symbol_records = [item for item in self.payload["test_only"]
                          if item["scope"] == "symbol"]
        record = next((item for item in symbol_records
                       if item["path"] == "src/ui/WidgetSettingsSheet.tsx"
                       and item["symbol"] == "WidgetSettingsSheet"), None)
        self.assertIsNotNone(record, "sheet component is rendered only from tests")
        self.assertIn("src/__tests__/widget-settings-sheet.test.tsx", record["test_files"])
        file_records = [item for item in self.payload["test_only"]
                        if item["scope"] == "file"]
        paths = {item["path"] for item in file_records}
        self.assertIn("src/lib/labels.ts", paths)
        self.assertNotIn("src/ui/WidgetSettingsSheet.tsx", paths,
                         "a module with production importers is not file-scope test-only")

    def test_no_test_file_becomes_an_active_component(self):
        for record in self.payload["active_components"]:
            self.assertNotIn("__tests__", record["path"])
            self.assertFalse(record["path"].endswith(".test.tsx"))
        for record in self.payload["entry_points"]:
            self.assertNotIn("__tests__", record["path"], record)


if __name__ == "__main__":
    unittest.main()
