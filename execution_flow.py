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


def _seed_tuples(files, scores, reasons):
    return [(float(score), file, reason) for score, file, reason in zip(scores, files, reasons)]


def _adaptive_seeds(task, ranked, anchors, lookup, terms_task, initial_seed_limit, reach):
    """Pick initial discovery seeds from ranked files, preferring reachable actives.

    Returns a list of (score, file, reason) tuples. Reachability acts as a
    gate: active components rank first; inactive candidates are retained but
    de-prioritised, never silently dropped.
    """
    candidates = []
    for score, file, reason in ranked:
        path = file["path"]
        if file.get("kind") == "test":
            continue
        item = reach.get(path)
        boost = 0.0
        if item:
            status = str(item.get("implementation_status", ""))
            reason_text = str(item.get("reason", ""))
            if status == "rendered" or "rendered-by-active" in reason_text:
                boost = 6.0
            elif status == "dependency-only":
                boost = 2.0
        candidates.append((score + boost, file, reason))
    candidates.sort(key=lambda c: (-c[0], c[1]["path"]))
    return candidates[: max(1, initial_seed_limit)]


def _reachability_order(files_out, reach, module_of):
    """Order discovered files so production-reachable actives come first.

    Inactive candidates are tagged and placed after active entries but remain
    in the result so they can be surfaced when relevant.
    """
    def sort_key(entry):
        path = entry.get("path", "")
        item = reach.get(path)
        rank = 0
        tag = []
        if item:
            status = str(item.get("implementation_status", ""))
            reason_text = str(item.get("reason", ""))
            if status == "rendered" or "rendered-by-active" in reason_text:
                rank = 0
                tag.append("reachability:active")
            elif status == "dependency-only":
                rank = 1
                tag.append("reachability:active-dependency")
            else:
                rank = 2
                tag.append("reachability:inactive")
        else:
            rank = 3
            tag.append("reachability:unobserved")
        entry["reachability_tags"] = tag
        return (rank, -entry.get("score", 0), path)
    return sorted(files_out, key=sort_key)


def _refine_seeds(task, round_files, symbols_by_path, edges, lookup, module_of,
                  terms_task, seen_paths, max_cross_module):
    """Refine seeds for the next iteration from the previous round's frontier.

    Adds alternative symbol-overlap seeds when evidence is weak, and permits
    cross-module hops up to ``max_cross_module`` without requiring a filename
    or directory match.
    """
    seed_candidates = []
    for entry in round_files:
        path = entry.get("path")
        score = entry.get("score", 0)
        file = lookup.get(path)
        if not file or path in seen_paths:
            continue
        seed_candidates.append((score, file, "refinement-frontier:" + path))
    # Alternative seeds: files sharing task terms through symbols, adjacent to
    # the frontier, across module boundaries when permitted.
    adjacency = {}
    for edge in edges:
        adjacency.setdefault(edge.get("from"), []).append(edge.get("to"))
    frontier_paths = {e.get("path") for e in round_files if e.get("path")}
    frontier_modules = {module_of.get(p) for p in frontier_paths if module_of.get(p)}
    task_symbol_terms = set()
    for term in terms_task:
        if len(term) >= 4:
            task_symbol_terms.add(term)
    extra = []
    adjacent = set()
    for src in frontier_paths:
        for tgt in adjacency.get(src, []):
            if tgt in lookup and tgt not in seen_paths and tgt not in frontier_paths:
                adjacent.add(tgt)
    for path in adjacent:
        file = lookup[path]
        if file.get("kind") == "test":
            continue
        overlap = 0
        for symbol in symbols_by_path.get(path, []):
            name = symbol.get("name") or ""
            if any(term in name.lower() for term in task_symbol_terms):
                overlap += 1
        if not overlap:
            continue
        cross = 0 if module_of.get(path) in frontier_modules else 1
        if cross and cross > max_cross_module:
            continue
        extra.append((6.0 + 2.0 * overlap, file, "alternative-seed:" + path))
    extra.sort(key=lambda c: (-c[0], c[1]["path"]))
    return seed_candidates + extra[:8]


def _semantic_edges_available(edges):
    return any(str(e.get("confidence", "")).lower() in {
        "compiler-confirmed", "statically-extracted", "inferred"} for e in edges)


def _calibrate_confidence(files_out, iterations, layers, reach, semantic_available):
    """Calibrate discovery confidence from depth, evidence and reachability.

    Returns one of "low", "medium", "high". Confidence rises with layer
    breadth, iteration coverage and reachable-actives; it falls when the
    expansion stopped early without new symbols or without reachability
    evidence to anchor it.
    """
    score = 0.0
    if len(layers) >= 3:
        score += 2.0
    elif len(layers) == 2:
        score += 1.0
    if iterations >= 2:
        score += 1.0
    if semantic_available:
        score += 1.0
    active_count = sum(1 for e in files_out
                       for t in (e.get("reachability_tags") or [])
                       if t == "reachability:active")
    if active_count >= 2:
        score += 1.0
    elif active_count == 1:
        score += 0.5
    if not files_out:
        return "low"
    if score >= 3.5:
        return "high"
    if score >= 2.0:
        return "medium"
    return "low"


def adaptive_discover(task, ranked, anchors, files, symbols_by_path, edges,
                      reachability_payload=None, cfg=None, max_files=30,
                      max_depth=5, weights=None):
    """Adaptive, iterative execution-path discovery (Agent 3).

    Runs the seed expansion over up to ``discovery.max_iterations`` rounds,
    refining the seed set each round from the previous round's frontier and
    from alternative symbol-overlap seeds when evidence is weak. Production
    reachability gates ordering: active components are preferred; inactive
    candidates are surfaced as lower-priority candidates, never silently
    dropped. Confidence is calibrated between expansion depth, evidence
    strength and reachability coverage.
    """
    cfg = cfg or {}
    disc = cfg.get("discovery", {}) if isinstance(cfg.get("discovery"), dict) else {}
    if not disc.get("enabled", True):
        base = discover(task, ranked, anchors, files, symbols_by_path, edges,
                        max_files=max_files, max_depth=max_depth, weights=weights)
        base["iterations"] = 1
        base["converged"] = True
        return base
    max_iterations = int(disc.get("max_iterations", 3))
    lookup = {item["path"]: item for item in files}
    reach = {}
    if isinstance(reachability_payload, dict):
        for bucket in ("active_components", "inactive_candidates", "shared_dependencies",
                       "lazy_loaded"):
            for item in reachability_payload.get(bucket, []) or []:
                p = item.get("path")
                if p:
                    reach[p] = item
    module_of = {item["path"]: item.get("module") for item in files}
    terms_task = terms(task)
    all_files_out = []
    seen_paths = set()
    iterations_run = 0
    converged = False
    seeds = _adaptive_seeds(task, ranked, anchors, lookup, terms_task,
                            int(disc.get("initial_seed_symbol_limit", 8)), reach)
    for iteration in range(1, max_iterations + 1):
        iterations_run = iteration
        if not seeds:
            break
        strongest = max(s[0] for s in seeds)
        frontier_seeds = [s for s in seeds if s[0] >= strongest * 0.30]
        result = discover(task, frontier_seeds, anchors, files, symbols_by_path, edges,
                          max_files=max_files, max_depth=max_depth, weights=weights)
        round_files = _reachability_order(result.get("files", []), reach, module_of)
        new_added = 0
        for entry in round_files:
            path = entry.get("path")
            if path in seen_paths:
                continue
            seen_paths.add(path)
            entry["iteration"] = iteration
            all_files_out.append(entry)
            new_added += 1
        if not round_files or new_added == 0:
            converged = True
            break
        frontier_paths = {e.get("path") for e in round_files[: max(4, int(disc.get("max_expansion_files", 12)) // 3)]}
        seeds = _refine_seeds(task, round_files, symbols_by_path, edges, lookup,
                              module_of, terms_task, seen_paths,
                              int(disc.get("max_cross_module_hops", 4)))
        frontier_paths_local = set()
        for e in round_files:
            p = e.get("path")
            if p:
                frontier_paths_local.add(p)
        seeds = [s for s in seeds if s[1]["path"] not in frontier_paths_local]
        if not seeds:
            converged = True
            break
    all_files_out.sort(key=lambda e: (-e.get("score", 0), e.get("path", "")))
    capped = all_files_out[:max_files]
    layers = sorted({e.get("layer") for e in capped if e.get("layer")})
    confidence = _calibrate_confidence(capped, iterations_run, layers, reach,
                                       _semantic_edges_available(edges))
    return {
        "files": capped,
        "layers": layers,
        "unresolved_edges": [],
        "confidence": confidence,
        "iterations": iterations_run,
        "converged": converged,
        "total_discovered": len(all_files_out),
    }
