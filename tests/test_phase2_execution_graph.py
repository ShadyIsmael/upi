"""Phase 2 execution-graph tests: HTTP bridge and cross-layer direction.

Every fixture is synthetic and neutral (an "orders" domain). Nothing here
encodes a project path, product name or benchmark expectation; the graph is
built from in-memory file records plus heuristic edges, so no real repository
and no semantic provider is required.

Coverage:
  * literal method+path bridge client -> controller;
  * template-literal client paths (``${expr}``) and empty ``{}`` placeholders;
  * wrong-method rejection (no bridge for a different HTTP verb);
  * direction correctness (client -> controller, never reversed);
  * base-prefix (suffix) matching, ambiguity and rootless-path rejection;
  * endpoint-declaration provenance (TypeScript record endpoints are requests);
  * a full component -> hook -> api-client -> endpoint -> action -> service ->
    persistence -> domain chain.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_execution_graph():
    spec = importlib.util.spec_from_file_location(
        "upi_execution_graph_under_test", REPO_ROOT / "execution_graph.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eg = _load_execution_graph()


CLIENT = "frontend/src/features/orders/api/orders.ts"
COMPONENT = "frontend/src/features/orders/OrderList.tsx"
CONTROLLER = "backend/Orders/Api/OrderController.cs"
SERVICE = "backend/Orders/Application/OrderService.cs"
REPOSITORY = "backend/Orders/Persistence/OrderRepository.cs"
DOMAIN = "backend/Orders/Domain/Order.cs"
OTHER_CONTROLLER = "backend/Orders/Api/OrderAuditController.cs"


def file_rec(path, **extra):
    item = {"path": path, "kind": extra.pop("kind", "source"), "imports": [],
            "usings": [], "references": [], "api_requests": [], "endpoints": [],
            "api_calls": [], "routes": []}
    item.update(extra)
    return item


def endpoint(method, path, action):
    return {"method": method, "path": path,
            "normalized_path": eg.normalize_api_path(path),
            "action": action, "line": 10}


def request(method, path, line=1, symbol=None):
    item = {"method": method, "path": path,
            "normalized_path": eg.normalize_api_path(path), "line": line}
    if symbol:
        item["symbol"] = symbol
    return item


class ExecutionGraphBridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, files, heuristic_edges=(), symbols=()):
        edges, stats = eg.build_graph_edges(
            self.root, files, list(symbols), list(heuristic_edges), {})
        return edges, stats

    def edges_between(self, edges, relation, source, target):
        return [e for e in edges if e["relation"] == relation
                and e["from"] == source and e["to"] == target]

    def base_files(self, client_requests, controller_endpoints):
        return [
            file_rec(CLIENT, api_requests=list(client_requests)),
            file_rec(CONTROLLER, endpoints=list(controller_endpoints)),
        ]

    # ------------------------------------------------------------ literal
    def test_literal_method_and_path_bridge(self):
        files = self.base_files([request("GET", "/api/orders")],
                                [endpoint("GET", "api/orders", "GetAll")])
        edges, _ = self.build(files)
        found = self.edges_between(edges, "API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER)
        self.assertEqual(len(found), 1)
        edge = found[0]
        self.assertIsNone(edge.get("from_symbol"))
        self.assertEqual(edge["to_symbol"], "GetAll")
        self.assertEqual(edge["confidence"], "statically-extracted")
        self.assertEqual(edge["layer_from"], "api-client")
        self.assertEqual(edge["layer_to"], "controller")

    # --------------------------------------------- template literal paths
    def test_template_literal_path_matches_route_placeholder(self):
        files = self.base_files(
            [request("GET", "/api/orders/${encodeURIComponent(orderId)}/lines")],
            [endpoint("GET", "api/orders/{orderId:guid}/lines", "GetLines")])
        edges, _ = self.build(files)
        found = self.edges_between(edges, "API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["to_symbol"], "GetLines")
        self.assertIn("/api/orders/{var}/lines", found[0]["evidence"])

    def test_empty_placeholder_path_normalizes(self):
        # upi.py's normalizer leaves an empty "{}" as-is in ``normalized_path``.
        # The graph must recompute the key from the raw path, so the bridge is
        # still found (the old behaviour compared the stale key and missed it).
        stale = request("GET", "/api/orders/{}")
        stale["normalized_path"] = "/api/orders/{}"
        files = self.base_files([stale],
                                [endpoint("GET", "api/orders/{orderId:guid}", "GetById")])
        edges, _ = self.build(files)
        found = self.edges_between(edges, "API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["to_symbol"], "GetById")

    # -------------------------------------------------------- wrong method
    def test_wrong_method_is_rejected(self):
        files = self.base_files([request("GET", "/api/orders/{}")],
                                [endpoint("DELETE", "api/orders/{orderId:guid}", "Delete")])
        edges, _ = self.build(files)
        self.assertEqual(self.edges_between(
            edges, "API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER), [])
        self.assertEqual([e for e in edges if e["relation"] == "API_CLIENT_TO_ENDPOINT"], [])

    # ------------------------------------------------------------ direction
    def test_direction_is_client_to_controller(self):
        files = self.base_files([request("POST", "/api/orders")],
                                [endpoint("POST", "api/orders", "Create")])
        edges, _ = self.build(files)
        forward = self.edges_between(edges, "API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER)
        reverse = self.edges_between(edges, "API_CLIENT_TO_ENDPOINT", CONTROLLER, CLIENT)
        self.assertEqual(len(forward), 1)
        self.assertEqual(reverse, [])
        self.assertNotEqual(forward[0]["layer_from"], forward[0]["layer_to"])

    # -------------------------------------------------------- route prefixes
    def test_base_prefix_suffix_match_is_inferred(self):
        # The client omits the "/api" base URL; exactly one declared route has
        # the same tail, so the hop is accepted at the weaker tier.
        files = self.base_files([request("GET", "/orders/{var}")],
                                [endpoint("GET", "api/orders/{orderId:guid}", "GetById")])
        edges, _ = self.build(files)
        found = self.edges_between(edges, "API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["confidence"], "inferred")
        self.assertIn("suffix", found[0]["evidence"])

    def test_ambiguous_suffix_is_not_bridged(self):
        # Two modules declare the same tail under different version prefixes;
        # a client path matching only the tail cannot pick one honestly.
        files = self.base_files(
            [request("GET", "/orders/{var}")],
            [endpoint("GET", "api/v1/orders/{orderId:guid}", "GetById")])
        files.append(file_rec(OTHER_CONTROLLER, endpoints=[
            endpoint("GET", "api/v2/orders/{orderId:guid}", "GetById")]))
        edges, _ = self.build(files)
        self.assertEqual([e for e in edges if e["relation"] == "API_CLIENT_TO_ENDPOINT"], [])

    def test_rootless_placeholder_path_is_not_bridged(self):
        # A template whose head is a call (``${endpoints.x(id)}/lines``) loses
        # its base; it must not be pinned to an arbitrary controller.
        files = self.base_files([request("GET", "/{var}/lines")],
                                [endpoint("GET", "api/orders/{orderId:guid}/lines", "GetLines")])
        edges, _ = self.build(files)
        self.assertEqual([e for e in edges if e["relation"] == "API_CLIENT_TO_ENDPOINT"], [])

    # ------------------------------------------------- endpoint provenance
    def test_endpoint_index_tags_declaration_source(self):
        files = [file_rec(CONTROLLER, endpoints=[endpoint("GET", "api/orders", "GetAll")])]
        records = [{"file": CLIENT, "_provider": "typescript",
                    "endpoints": [{"method": "GET", "path": "/api/orders",
                                   "symbol": "ordersApi"}]}]
        index = eg._build_endpoint_index(files, records)
        entries = index[("GET", "/api/orders")]
        by_file = {entry["file"]: entry for entry in entries}
        self.assertEqual(by_file[CONTROLLER]["source"], "index")
        self.assertEqual(by_file[CLIENT]["source"], "semantic")
        self.assertEqual(by_file[CLIENT]["provider"], "typescript")

    # -------------------------------------------------------- endpoint/action
    def test_endpoint_to_action_records_the_endpoint_identity(self):
        files = [file_rec(CONTROLLER, endpoints=[
            endpoint("POST", "api/orders/{orderId:guid}/submit", "Submit")])]
        edges, _ = self.build(files)
        found = [e for e in edges if e["relation"] == "ENDPOINT_TO_ACTION"]
        self.assertEqual(len(found), 1)
        edge = found[0]
        self.assertEqual((edge["from"], edge["to"]), (CONTROLLER, CONTROLLER))
        self.assertEqual(edge["to_symbol"], "Submit")
        self.assertEqual(edge["endpoint_method"], "POST")
        self.assertEqual(edge["endpoint_path"], "/api/orders/{var}/submit")
        self.assertTrue(edge.get("self"))


class ExecutionGraphChainTest(unittest.TestCase):
    """Full UI -> hook -> api client -> endpoint -> action -> service ->
    persistence -> domain chain from static evidence only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_cross_layer_chain(self):
        files = [
            file_rec(COMPONENT),
            file_rec(CLIENT, api_requests=[
                request("POST", "/api/orders/${orderId}/submit", line=42,
                        symbol="useSubmitOrder")]),
            file_rec(CONTROLLER, endpoints=[
                endpoint("POST", "api/orders/{orderId:guid}/submit", "Submit")]),
            file_rec(SERVICE),
            file_rec(REPOSITORY),
            file_rec(DOMAIN),
        ]
        heuristic_edges = [
            # compiler-resolved hook call from the component to the api module
            {"from": COMPONENT, "to": CLIENT, "relation": "CALLS_HOOK",
             "confidence": "compiler-resolved", "evidence": "useSubmitOrder()",
             "from_symbol": "OrderList", "to_symbol": "useSubmitOrder"},
            # controller names the service type (multi-line signature / primary
            # constructor injection: no call edge is resolvable)
            {"from": CONTROLLER, "to": SERVICE, "relation": "REFERENCES_TYPE",
             "confidence": "inferred-token-match", "evidence": "OrderService"},
            # service names the repository type
            {"from": SERVICE, "to": REPOSITORY, "relation": "REFERENCES_TYPE",
             "confidence": "inferred-token-match", "evidence": "OrderRepository"},
            # repository DbSet<Order>
            {"from": REPOSITORY, "to": DOMAIN, "relation": "PERSISTS_ENTITY",
             "confidence": "inferred-dbset-name", "evidence": "Order"},
        ]
        symbols = [
            {"file": CLIENT, "name": "useSubmitOrder", "kind": "function",
             "start_line": 40, "end_line": 46},
            {"file": CONTROLLER, "name": "Submit", "kind": "function",
             "start_line": 8, "end_line": 20},
        ]
        edges, stats = eg.build_graph_edges(
            self.root, files, symbols, heuristic_edges, {})

        def one(relation, source, target):
            found = [e for e in edges if e["relation"] == relation
                     and e["from"] == source and e["to"] == target]
            self.assertEqual(len(found), 1, f"{relation} {source}->{target}")
            return found[0]

        hook = one("COMPONENT_TO_HOOK", COMPONENT, CLIENT)
        self.assertEqual(hook["to_symbol"], "useSubmitOrder")
        self.assertEqual(hook["confidence"], "compiler-confirmed")

        bridge = one("API_CLIENT_TO_ENDPOINT", CLIENT, CONTROLLER)
        self.assertEqual(bridge["to_symbol"], "Submit")
        self.assertEqual(bridge["from_symbol"], "useSubmitOrder")
        self.assertEqual(bridge["confidence"], "statically-extracted")

        action = one("ENDPOINT_TO_ACTION", CONTROLLER, CONTROLLER)
        self.assertEqual(action["endpoint_path"], "/api/orders/{var}/submit")

        to_service = one("ACTION_TO_SERVICE", CONTROLLER, SERVICE)
        self.assertEqual(to_service["confidence"], "inferred")
        self.assertIn("invocation not resolved", to_service["evidence"])

        to_repository = one("SERVICE_TO_REPOSITORY", SERVICE, REPOSITORY)
        self.assertEqual(to_repository["confidence"], "inferred")

        to_domain = one("REPOSITORY_TO_DBSET", REPOSITORY, DOMAIN)

        layers = [e.get("layer_from") for e in
                  (hook, bridge, to_service, to_repository, to_domain)]
        self.assertEqual(layers[:2], ["frontend", "api-client"])
        self.assertEqual(to_service["layer_to"], "service")
        self.assertEqual(to_repository["layer_to"], "persistence")
        self.assertEqual(to_domain["layer_to"], "domain")

        # Determinism: edges are emitted in a stable sorted order.
        ordered = sorted(edges, key=lambda e: (e["from"], e["to"], e["relation"]))
        self.assertEqual(edges, ordered)
        self.assertGreaterEqual(stats["cross_layer_edges"], 6)

    def test_type_reference_does_not_bridge_unrelated_type(self):
        files = [
            file_rec(CONTROLLER, endpoints=[endpoint("GET", "api/orders", "GetAll")]),
            file_rec(SERVICE),
        ]
        # The name appears in the controller but does not match the declared
        # type's file stem: no layer hop may be claimed from it.
        heuristic_edges = [
            {"from": CONTROLLER, "to": SERVICE, "relation": "REFERENCES_TYPE",
             "confidence": "inferred-token-match", "evidence": "OrderQuery"},
        ]
        edges, _ = eg.build_graph_edges(self.root, files, [], heuristic_edges, {})
        self.assertEqual([e for e in edges if e["relation"] == "ACTION_TO_SERVICE"], [])


if __name__ == "__main__":
    unittest.main()
