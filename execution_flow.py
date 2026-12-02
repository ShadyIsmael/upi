"""Generic, source-evidence execution-flow expansion for UPI routes."""
from __future__ import annotations

import importlib.util
from pathlib import Path, PurePosixPath
import re


FLOW_RELATIONS = {
    "RENDERS_COMPONENT": 16,
    "CALLS_API_ENDPOINT": 16,
    "CALLS_IMPORTED_SYMBOL": 15,
    "CALLS_TYPED_METHOD": 14,
    "IMPLEMENTS_INTERFACE": 12,
    "PERSISTS_ENTITY": 9,
    "PERSISTS_CHANGES": 8,
}


REACHABILITY_SCHEMA = "upi-reachability/1"
_REACHABILITY_MODULE = None
_REACHABILITY_ERROR = None


def _reachability_module():
    """Load the optional reachability helper once; never raise on a broken tree."""
    global _REACHABILITY_MODULE, _REACHABILITY_ERROR
    if _REACHABILITY_MODULE is not None or _REACHABILITY_ERROR is not None:
        return _REACHABILITY_MODULE
    try:
        spec = importlib.util.spec_from_file_location(
            "upi_reachability", Path(__file__).with_name("reachability.py")
        )
        if spec is None or spec.loader is None:
            _REACHABILITY_ERROR = "reachability.py could not be loaded from the engine directory"
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _REACHABILITY_MODULE = module
    except Exception as exc:  # pragma: no cover - defensive degradation
        _REACHABILITY_ERROR = f"{type(exc).__name__}: {exc}"
        return None
    return _REACHABILITY_MODULE


def _empty_reachability(limitation):
    return {
        "schema": REACHABILITY_SCHEMA,
        "evidence_tier": "statically-extracted",
        "runtime_proven": False,
        "entry_points": [],
        "route_registrations": [],
        "active_components": [],
        "inactive_candidates": [],
        "lazy_loaded": [],
        "test_only": [],
        "retired_or_duplicate": [],
        "shared_dependencies": [],
        "summary": {"files": 0, "scanned": 0, "reachable": 0},
        "limitations": [str(limitation)] if limitation else [],
    }


def production_reachability(root, files, edges, cfg=None):
    """Static production-reachability evidence for an indexed repository.

    Contract: returns ``upi-reachability/1`` with ``entry_points``,
    ``route_registrations``, ``active_components``, ``inactive_candidates``,
    ``lazy_loaded``, ``test_only``, ``retired_or_duplicate``,
    ``shared_dependencies`` and ``limitations``. It is read-only, requires no
    semantic provider, and returns an empty, explained structure instead of
    raising on odd input.

    Reachability is a static hypothesis over source evidence; it is never a
    claim of runtime execution (``runtime_proven`` is always ``False``).
    """
    module = _reachability_module()
    if module is None:
        return _empty_reachability(
            f"production reachability unavailable: {_REACHABILITY_ERROR or 'helper missing'}")
    try:
        payload = module.production_reachability(root, files, edges, cfg)
    except Exception as exc:  # pragma: no cover - the helper is already guarded
        return _empty_reachability(
            f"production reachability failed: {type(exc).__name__}: {exc}")
    if not isinstance(payload, dict) or payload.get("schema") != REACHABILITY_SCHEMA:
        return _empty_reachability("production reachability returned an unexpected payload")
    for key in ("entry_points", "route_registrations", "active_components",
                "inactive_candidates", "lazy_loaded", "test_only",
                "retired_or_duplicate", "shared_dependencies", "limitations"):
        if not isinstance(payload.get(key), list):
            payload[key] = []
    payload.setdefault("evidence_tier", "statically-extracted")
    payload.setdefault("runtime_proven", False)
    return payload


def terms(value):
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value)
    value = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", value)
    return {word.lower() for word in re.findall(r"[A-Za-z0-9]+", value) if len(word) > 2}


def _flow_layer(path, file):
    name = PurePosixPath(path).name.lower()
    if file.get("kind") == "test":
        return "verification"
    if name.endswith((".tsx", ".jsx", ".vue", ".razor")):
        return "frontend"
    if "/features/" in path.lower() and "/api/" not in path.lower():
        return "frontend"
    if file.get("endpoints") or name.endswith("controller.cs"):
        return "controller"
    if file.get("kind") == "persistence" or "/persistence/" in path.lower():
        return "persistence"
    if any(marker in name for marker in ("service", "handler", "workflow", "processor")):
        return "service"
    if name.startswith("i") and name.endswith(".cs"):
        return "contract"
    return "support"


def discover(task, ranked, anchors, files, symbols_by_path, edges, *, max_files=30, max_depth=5, weights=None):
    """Expand topical seeds across modules using indexed call/contract evidence.

    Returns candidate records with source provenance. It deliberately does not
    assert that inferred edges are runtime execution or DI resolution.
    """
    lookup = {item["path"]: item for item in files}
    task_terms = terms(task)
    rank_by_path = {item[1]["path"]: item[0] for item in ranked}
    relation_weights = weights or FLOW_RELATIONS
    adjacency = {}
    for edge in edges:
        weight = relation_weights.get(edge.get("relation"))
        if weight is None:
            continue
        adjacency.setdefault(edge["from"], []).append((edge["to"], edge, weight, False))
        if edge["relation"] in {
            "RENDERS_COMPONENT", "CALLS_API_ENDPOINT", "IMPLEMENTS_INTERFACE", "PERSISTS_ENTITY"
        }:
            adjacency.setdefault(edge["to"], []).append((edge["from"], edge, weight - 2, True))

    seeds = [item for item in ranked if item[1]["path"] in lookup and item[1].get("kind") != "test"][:8]
    if not seeds:
        return {"files": [], "layers": [], "unresolved_edges": [], "confidence": "low"}

    strongest = max(score for score, _, _ in seeds)
    frontier = [(file["path"], score, 0, reason) for score, file, reason in seeds
                if score >= strongest * .32]
    best = {}
    provenance = {}
    expanded_nodes = 0
    while frontier and expanded_nodes < max_files * 2:
        path, score, depth, why = frontier.pop(0)
        if score <= best.get(path, -1) or depth > max_depth:
            continue
        best[path] = score
        expanded_nodes += 1
        provenance[path] = why
        if depth == max_depth:
            continue
        source_symbols = {symbol["name"] for symbol in anchors.get(path, [])}
        edge_candidates = []
        for target, edge, weight, reverse in adjacency.get(path, []):
            if target not in lookup:
                continue
            # Production execution expansion must never enter a test file.
            # Tests are surfaced separately as verification candidates.
            if lookup[target].get("kind") == "test":
                continue
            edge_symbol = edge.get("to_symbol" if reverse else "from_symbol")
            target_symbol = edge.get("from_symbol" if reverse else "to_symbol")
            evidence_terms = terms(edge.get("evidence", ""))
            topical = rank_by_path.get(target, 0)
            # Require a call-site symbol, operation term, or direct topical match
            # to avoid expanding a generic namespace/import graph.
            if (edge_symbol and source_symbols and edge_symbol not in source_symbols
                    and edge["relation"] in {"CALLS_IMPORTED_SYMBOL", "CALLS_TYPED_METHOD"}):
                continue
            if not (edge_symbol or (evidence_terms & task_terms) or topical >= strongest * .20):
                continue
            next_score = score * .62 + weight + topical * .18 - depth * 2
            if next_score < strongest * .16:
                continue
            relation_confidence = edge.get("confidence", "unknown")
            edge_candidates.append((next_score, target, edge, depth, target_symbol))
        edge_candidates.sort(key=lambda item: (-item[0], item[1]))
        for next_score, target, edge, depth, target_symbol in edge_candidates[:6]:
            frontier.append((target, next_score, depth + 1, {
                "from": path,
                "relation": edge["relation"],
                "evidence": edge.get("evidence", ""),
                "confidence": relation_confidence,
                "symbol": target_symbol,
            }))

    files_out = []
    for path, score in sorted(best.items(), key=lambda item: (-item[1], item[0]))[:max_files]:
        file = lookup[path]
        proof = provenance[path]
        symbols = symbols_by_path.get(path, [])
        if isinstance(proof, dict) and proof.get("symbol"):
            symbols = [symbol for symbol in symbols if symbol["name"] == proof["symbol"]] or symbols
        relevant = sorted(
            symbols,
            key=lambda symbol: (-len(terms(symbol["name"]) & task_terms), symbol["start_line"]),
        )[:5]
        files_out.append({
            "path": path,
            "score": round(score, 2),
            "layer": _flow_layer(path, file),
            "symbols": [{"name": symbol["name"], "line": symbol["start_line"],
                         "end_line": symbol["end_line"]} for symbol in relevant],
            "provenance": proof,
        })
    layers = sorted({item["layer"] for item in files_out})
    return {
        "files": files_out,
        "layers": layers,
        "unresolved_edges": [],
        "confidence": "medium" if len(layers) >= 2 else "low",
    }
