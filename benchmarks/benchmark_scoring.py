"""Bounded, independently labeled scoring for UPI benchmark scenarios.

This module is deliberately pure: it never imports the routing engine, never
reads a repository, and never uses a benchmark answer to influence routing.
Reference labels are supplied by a separately authored scenario file.

Invariants
----------
* Repository-relative paths are normalized before any union or intersection.
* Every numerator is a cardinality of a deduplicated set.
* Every ratio is bounded to ``[0, 1]`` by construction and defensively clamped.
* Overlapping selected line ranges are merged, never summed.
* A symbol can be credited at most once per reference identity.
* Execution hops are directed: ``from``/``to``/``relation`` must all match.
* Precision only counts selected files that carry a relevance label; unjudged
  selections are reported separately instead of being silently rewarded.
"""
from __future__ import annotations

import ast
import math
import posixpath
import re
import unicodedata
from typing import Any, Iterable

POSITIVE_LABELS = {"critical", "relevant", "supporting"}
RELEVANCE_LABELS = POSITIVE_LABELS | {"irrelevant", "unjudged"}
CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}


class BenchmarkInputError(ValueError):
    """Raised when a scenario or route cannot be scored without guessing."""


def normalize_repo_path(value: str, repo_root: str | None = None) -> str:
    """Return a case-stable repository-relative POSIX path.

    Windows paths are case-insensitive in practice, so identity keys are
    casefolded. Paths that are absolute, contain a drive, or escape the root are
    rejected instead of being silently rewritten.
    """
    raw = unicodedata.normalize("NFC", str(value or "")).strip().replace("\\", "/")
    if not raw:
        raise BenchmarkInputError("repository path is empty")

    if repo_root:
        root = unicodedata.normalize("NFC", str(repo_root)).replace("\\", "/").rstrip("/")
        root_key = root.casefold()
        raw_key = raw.casefold()
        if raw_key == root_key:
            raise BenchmarkInputError("repository path resolves to the repository root")
        if raw_key.startswith(root_key + "/"):
            raw = raw[len(root) + 1 :]

    if raw.startswith("//") or raw.startswith("/"):
        raise BenchmarkInputError(f"absolute path is outside the repository root: {value}")
    if len(raw) >= 2 and raw[1] == ":":
        raise BenchmarkInputError(f"absolute path is outside the repository root: {value}")

    normalized = posixpath.normpath(raw)
    if normalized in {"", "."}:
        raise BenchmarkInputError("repository path resolves to the repository root")
    if normalized == ".." or normalized.startswith("../"):
        raise BenchmarkInputError(f"repository path escapes its root: {value}")
    return normalized.casefold()


def normalize_symbol_identity(value: str) -> str:
    """Normalize a qualified symbol identity without erasing case."""
    text = unicodedata.normalize("NFC", str(value or "")).strip()
    return " ".join(text.split())


def short_symbol_name(value: str) -> str:
    """Return the final callable/type name from a qualified identity."""
    text = normalize_symbol_identity(value).replace("::", ".").replace("/", ".").replace("+", ".")
    return text.rsplit(".", 1)[-1].strip()


def merge_ranges(ranges: Iterable[Any] | None) -> list[list[int]]:
    """Merge overlapping or adjacent 1-based inclusive line ranges."""
    valid: list[tuple[int, int]] = []
    for item in ranges or []:
        if isinstance(item, dict):
            start = item.get("start", item.get("start_line"))
            end = item.get("end", item.get("end_line"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            start, end = item[0], item[1]
        else:
            continue
        try:
            start, end = max(1, int(start)), int(end)
        except (TypeError, ValueError):
            continue
        if end >= start:
            valid.append((start, end))

    merged: list[list[int]] = []
    for start, end in sorted(valid):
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def range_contains(ranges: Iterable[Any] | None, line: int | None) -> bool:
    if line is None:
        return True
    try:
        line = int(line)
    except (TypeError, ValueError):
        return False
    return any(start <= line <= end for start, end in merge_ranges(ranges))


def _ratio(numerator: int, denominator: int) -> dict[str, Any]:
    numerator = max(0, int(numerator))
    denominator = max(0, int(denominator))
    if denominator:
        numerator = min(numerator, denominator)
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": round(numerator / denominator, 8) if denominator else None,
    }


def _selected_files(route: dict[str, Any]) -> list[dict[str, Any]]:
    for candidate in (
        route.get("selected_files"),
        (route.get("retrieval_payload") or {}).get("selected_files"),
        (route.get("manifest") or {}).get("selected_files"),
    ):
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
    return []


def _qualified_identity(symbol: Any) -> str | None:
    if not isinstance(symbol, dict):
        return None
    for key in (
        "qualified_identity", "qualified_name", "qualifiedName",
        "fqname", "symbol_id", "fqn", "identity",
    ):
        value = symbol.get(key)
        if value:
            return normalize_symbol_identity(value)
    return None


def _route_symbols(
    route: dict[str, Any], repo_root: str | None,
) -> list[dict[str, Any]]:
    """Collect route symbol evidence, deduplicated by (path, identity, line)."""
    found: dict[tuple[str, str, int | None], dict[str, Any]] = {}
    for entry in _selected_files(route):
        path = entry.get("path")
        if not path:
            continue
        path_key = normalize_repo_path(path, repo_root)
        merged = merge_ranges(entry.get("line_ranges") or entry.get("ranges"))
        kind = str(entry.get("kind") or "source").casefold()
        if kind == "test":
            continue
        for symbol in entry.get("symbols") or []:
            if isinstance(symbol, str):
                name = normalize_symbol_identity(symbol)
                qualified = None
                line = None
            elif isinstance(symbol, dict):
                name = normalize_symbol_identity(
                    symbol.get("name") or symbol.get("symbol") or ""
                )
                qualified = _qualified_identity(symbol)
                try:
                    line = int(symbol["line"]) if symbol.get("line") is not None else None
                except (TypeError, ValueError):
                    line = None
            else:
                continue
            if not name and not qualified:
                continue
            if line is not None and merged and not range_contains(merged, line):
                # A symbol outside every selected range is not retrieved evidence.
                continue
            key = (path_key, qualified or name, line)
            found.setdefault(key, {
                "path": path_key,
                "name": short_symbol_name(qualified or name),
                "qualified": qualified,
                "line": line,
                "ranges": merged,
            })
    return list(found.values())


def _reference_files(
    scenario: dict[str, Any], repo_root: str | None,
) -> dict[str, str]:
    labels: dict[str, str] = {}
    for item in scenario.get("files") or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        path = normalize_repo_path(item["path"], repo_root)
        label = str(item.get("label", "unjudged")).strip().casefold()
        if label not in RELEVANCE_LABELS:
            raise BenchmarkInputError(f"unknown relevance label {label!r} for {path}")
        previous = labels.get(path)
        if previous is not None and previous != label:
            raise BenchmarkInputError(
                f"conflicting relevance labels for {path}: {previous}, {label}"
            )
        labels[path] = label
    return labels


def _reference_symbols(
    scenario: dict[str, Any], repo_root: str | None,
) -> list[dict[str, Any]]:
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for item in scenario.get("symbols") or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        identity = _qualified_identity(item)
        if not identity:
            raise BenchmarkInputError(
                "every reference symbol requires a qualified identity"
            )
        path = normalize_repo_path(item["path"], repo_root)
        key = (path, identity.casefold())
        line = item.get("line")
        try:
            line = int(line) if line is not None else None
        except (TypeError, ValueError):
            line = None
        seen.setdefault(key, {
            "path": path,
            "identity": identity,
            "name": short_symbol_name(identity),
            "line": line,
            "label": str(item.get("label", "critical")).casefold(),
        })
    return list(seen.values())


def _symbol_matches(reference: dict[str, Any], route_symbols: list[dict[str, Any]]) -> bool:
    for symbol in route_symbols:
        if symbol["path"] != reference["path"]:
            continue
        if reference["line"] is not None and symbol["line"] is not None:
            if int(reference["line"]) != int(symbol["line"]):
                continue
        route_qualified = symbol["qualified"]
        if route_qualified:
            return (
                route_qualified.casefold() == reference["identity"].casefold()
                or short_symbol_name(route_qualified).casefold()
                == reference["name"].casefold()
            )
        if symbol["name"].casefold() == reference["name"].casefold():
            return True
    return False


def _hop_node(value: Any, repo_root: str | None) -> tuple[str, str]:
    if isinstance(value, dict):
        if value.get("path"):
            return "file", normalize_repo_path(str(value["path"]), repo_root)
        if value.get("symbol") or value.get("id"):
            return "symbol", normalize_symbol_identity(
                str(value.get("symbol") or value.get("id"))
            )
        raise BenchmarkInputError("hop endpoint object needs path or symbol")
    text = normalize_symbol_identity(str(value))
    if not text:
        raise BenchmarkInputError("hop endpoint is empty")
    if "/" in text or "\\" in text:
        try:
            return "file", normalize_repo_path(text, repo_root)
        except BenchmarkInputError:
            pass
    return "symbol", text


def _normalize_relation(value: Any) -> str:
    return normalize_symbol_identity(value).casefold().replace("-", "_").replace(" ", "_")


_RELATION_FAMILIES = {
    "calls": {
        "calls", "calls_api", "calls_api_endpoint", "calls_api_route",
        "calls_imported_symbol", "calls_method", "calls_typed_method",
        "component_to_hook", "service_to_repository", "action_to_service",
        "endpoint_to_action", "invokes",
    },
    "uses_type": {
        "uses_type", "references_type", "uses_namespace", "imports",
        "implements_interface", "type_reference",
    },
}


def _relations_match(required: str, observed: str) -> bool:
    req = _normalize_relation(required)
    obs = _normalize_relation(observed)
    if not req or not obs:
        return req == obs
    if req == obs:
        return True
    for family in _RELATION_FAMILIES.values():
        if req in family and obs in family:
            return True
    # Generic prefix family: "calls" matches "calls_*".
    if req == "calls" and obs.startswith("calls_"):
        return True
    if obs == "calls" and req.startswith("calls_"):
        return True
    return False


def _hop_identity(item: Any, repo_root: str | None) -> tuple[tuple[str, str], tuple[str, str], str]:
    if not isinstance(item, dict):
        raise BenchmarkInputError("execution hop must be an object")
    source = item.get("from", item.get("source", item.get("from_path")))
    target = item.get("to", item.get("target", item.get("to_path")))
    if source is None or target is None:
        raise BenchmarkInputError("execution hop requires from and to")
    relation = _normalize_relation(item.get("relation", ""))
    return _hop_node(source, repo_root), _hop_node(target, repo_root), relation


def _reference_hops(
    scenario: dict[str, Any], repo_root: str | None,
) -> tuple[set[tuple[Any, Any, str]], int]:
    required: set[tuple[Any, Any, str]] = set()
    non_applicable = 0
    for item in scenario.get("execution_hops") or []:
        if item.get("applicable", True) is False:
            non_applicable += 1
            continue
        required.add(_hop_identity(item, repo_root))
    return required, non_applicable


def _selected_path_set(route: dict[str, Any], repo_root: str | None) -> set[str]:
    return {
        normalize_repo_path(item["path"], repo_root)
        for item in _selected_files(route)
        if item.get("path")
    }


def route_emitted_hops(route: dict[str, Any]) -> list[dict[str, Any]]:
    """Return directed relationships the route manifest itself emitted.

    Only ``handoff.integration_dependencies`` qualifies: it is structured,
    directed and produced from retrieval evidence. Selecting both endpoint
    files is not, by itself, a retrieved hop, so index graph edges that the
    route never emitted are deliberately not accepted here.
    """
    handoff = route.get("handoff")
    if not isinstance(handoff, dict):
        return []
    hops: list[dict[str, Any]] = []
    for item in handoff.get("integration_dependencies") or []:
        if not isinstance(item, dict):
            continue
        if item.get("from") is None or item.get("to") is None:
            continue
        hops.append(item)
    return hops


def _observed_hops(
    route: dict[str, Any], repo_root: str | None, selected_paths: set[str],
    route_symbols: list[dict[str, Any]],
) -> tuple[set[tuple[Any, Any, str]], int]:
    """Observed directed hops, restricted to evidence the route actually retrieved."""
    candidates = (
        route.get("observed_execution_hops"),
        route.get("execution_hops"),
        (route.get("execution_path") or {}).get("observed_hops"),
        (route.get("semantic_intelligence") or {}).get("observed_execution_hops"),
    )
    raw: list[Any] = []
    for entries in candidates:
        if isinstance(entries, list):
            raw = list(entries)
            break
    # The manifest's own directed edges are always admissible evidence; an
    # index-derived edge that the route never emitted is not.
    raw.extend(route_emitted_hops(route))

    selected_symbol_paths = {symbol["path"] for symbol in route_symbols}
    observed: set[tuple[Any, Any, str]] = set()
    rejected = 0
    for item in raw:
        try:
            source, target, relation = _hop_identity(item, repo_root)
        except BenchmarkInputError:
            rejected += 1
            continue
        endpoints = [source, target]
        if any(kind == "file" and value not in selected_paths for kind, value in endpoints):
            rejected += 1
            continue
        if any(kind == "symbol" for kind, _ in endpoints):
            # Symbol hops need symbol evidence in a selected file, not just a path.
            names = {symbol["name"].casefold() for symbol in route_symbols}
            if not all(
                kind != "symbol" or short_symbol_name(value).casefold() in names
                for kind, value in endpoints
            ):
                rejected += 1
                continue
        observed.add((source, target, relation))
    return observed, rejected


def _confidence_level(route: dict[str, Any]) -> str | None:
    confidence = route.get("route_confidence", route.get("confidence"))
    if isinstance(confidence, dict):
        confidence = confidence.get("level")
    value = str(confidence).strip().casefold() if confidence is not None else ""
    return value if value in CONFIDENCE_ORDER else None


def _implementation_ready(route: dict[str, Any]) -> bool | None:
    if isinstance(route.get("implementation_ready"), bool):
        return route["implementation_ready"]
    for key in ("readiness", "implementation_readiness"):
        value = route.get(key)
        if isinstance(value, dict) and isinstance(value.get("implementation_ready"), bool):
            return value["implementation_ready"]
    return None


_READINESS_DIMENSIONS = ("retrieval", "execution_path", "implementation", "verification")


def _readiness_coverage(route: dict[str, Any]) -> dict[str, Any]:
    """Assess readiness coverage as dimensions, never as scenario counts."""
    readiness = route.get("readiness")
    if not isinstance(readiness, dict):
        return {
            "numerator": 0, "denominator": 0, "value": None,
            "assessable": False, "scenario_assessed": False,
            "dimensions": {}, "dimension_basis": None,
        }
    dimensions = readiness.get("readiness_coverage_dimensions")
    if isinstance(dimensions, dict) and dimensions:
        assessed = {str(key): value is True for key, value in dimensions.items()}
        numerator = sum(1 for value in assessed.values() if value)
        denominator = len(assessed)
        route_value = readiness.get("readiness_coverage")
        value = route_value if isinstance(route_value, (int, float)) else numerator / denominator
        return {
            "numerator": numerator,
            "denominator": denominator,
            "value": round(max(0.0, min(1.0, float(value))), 8),
            "assessable": True,
            "scenario_assessed": True,
            "dimensions": assessed,
            "dimension_basis": "readiness_coverage_dimensions",
            "route_value": route_value,
        }
    component = {
        name: isinstance(readiness.get(name), dict)
        and ("score" in readiness[name] or readiness[name].get("assessed") is True)
        for name in _READINESS_DIMENSIONS
    }
    if any(component.values()):
        numerator = sum(1 for value in component.values() if value)
        return {
            "numerator": numerator,
            "denominator": len(_READINESS_DIMENSIONS),
            "value": round(numerator / len(_READINESS_DIMENSIONS), 8),
            "assessable": True,
            "scenario_assessed": True,
            "dimensions": component,
            "dimension_basis": "readiness_components",
        }
    route_value = readiness.get("readiness_coverage")
    if isinstance(route_value, (int, float)):
        value = max(0.0, min(1.0, float(route_value)))
        return {
            "numerator": round(value * 4), "denominator": 4,
            "value": round(value, 8), "assessable": True,
            "scenario_assessed": True, "dimensions": {},
            "dimension_basis": "reported_scalar", "route_value": route_value,
        }
    return {
        "numerator": 0, "denominator": 0, "value": None,
        "assessable": False, "scenario_assessed": False,
        "dimensions": {}, "dimension_basis": None,
    }


def budget_result(route: dict[str, Any], requested_budget: int | None) -> dict[str, Any]:
    """Return the hard-budget evidence for one route.

    The result is independent of retrieval labels so it can also verify an
    infrastructure-only route that is not otherwise scored.
    """
    token_plan = route.get("token_plan") or {}
    source_tokens = token_plan.get("source_reading_tokens")
    available = token_plan.get("available_source_budget")
    if source_tokens is None:
        source_tokens = route.get("source_reading_tokens")
    if available is None:
        available = route.get("available_source_budget")
    try:
        source_tokens = int(source_tokens) if source_tokens is not None else None
        available = int(available) if available is not None else None
    except (TypeError, ValueError):
        source_tokens, available = None, None
    verified = source_tokens is not None and available is not None
    under_cap = verified and source_tokens <= available
    cap_ok = None
    if requested_budget is not None and available is not None:
        cap_ok = available <= math.floor(requested_budget * 0.60)
    violation = None
    if verified and requested_budget is not None:
        violation = (not under_cap) or (not cap_ok)
    return {
        "requested_budget": requested_budget,
        "source_reading_tokens": source_tokens,
        "available_source_budget": available,
        "verified": verified,
        "source_within_available_cap": under_cap if verified else None,
        "available_cap_within_60_percent": cap_ok,
        "violation": violation,
    }


def score_scenario(
    scenario: dict[str, Any],
    route: dict[str, Any],
    *,
    repo_root: str | None = None,
    requested_budget: int | None = None,
) -> dict[str, Any]:
    """Score one route against independently authored labels.

    ``route`` is the parsed JSON emitted by ``upi.py route`` (or a wrapper that
    preserves it under ``retrieval_payload``/``manifest``).
    """
    labels = _reference_files(scenario, repo_root)
    selected_entries = _selected_files(route)
    selected_paths = _selected_path_set(route, repo_root)
    if requested_budget is None:
        requested_budget = scenario.get("budget")

    critical_paths = {path for path, label in labels.items() if label == "critical"}
    judged_selected = {path for path in selected_paths if path in labels}
    positive_selected = {
        path for path in judged_selected if labels[path] in POSITIVE_LABELS
    }
    critical_files_found = selected_paths & critical_paths

    references = _reference_symbols(scenario, repo_root)
    critical_symbols = [item for item in references if item.get("label") == "critical"]
    route_symbols = _route_symbols(route, repo_root)
    matched_symbols = [ref for ref in critical_symbols if _symbol_matches(ref, route_symbols)]

    required_hops, non_applicable_hops = _reference_hops(scenario, repo_root)
    observed_hops, rejected_hops = _observed_hops(
        route, repo_root, selected_paths, route_symbols
    )
    found_hops = set()
    missing_hops = []
    for req in required_hops:
        matched = any(
            req[0] == obs[0] and req[1] == obs[1] and _relations_match(req[2], obs[2])
            for obs in observed_hops
        )
        if matched:
            found_hops.add(req)
        else:
            missing_hops.append(req)
    missing_hops = sorted(missing_hops, key=str)

    confidence_ceiling = scenario.get("confidence_ceiling")
    confidence = _confidence_level(route)
    confidence_assessable = (
        isinstance(confidence_ceiling, str)
        and confidence_ceiling.casefold() in CONFIDENCE_ORDER
        and confidence in CONFIDENCE_ORDER
    )
    false_confidence = bool(
        confidence_assessable
        and CONFIDENCE_ORDER[confidence] > CONFIDENCE_ORDER[confidence_ceiling.casefold()]
    )

    ready_label = scenario.get("implementation_ready")
    ready_observed = _implementation_ready(route)
    readiness_assessable = isinstance(ready_label, bool) and isinstance(ready_observed, bool)
    false_ready = bool(readiness_assessable and ready_observed and not ready_label)
    missed_ready = bool(readiness_assessable and ready_label and not ready_observed)

    readiness_coverage = _readiness_coverage(route)
    budget = budget_result(route, requested_budget)

    return {
        "scenario_id": scenario.get("id"),
        "repository": scenario.get("repository"),
        "critical_file_recall": _ratio(len(critical_files_found), len(critical_paths)),
        "critical_symbol_recall": _ratio(len(matched_symbols), len(critical_symbols)),
        "labeled_precision": _ratio(len(positive_selected), len(judged_selected)),
        "applicable_execution_hop_completeness": _ratio(
            len(found_hops), len(required_hops)
        ),
        "false_confidence": {
            "count": int(false_confidence),
            "assessable": confidence_assessable,
            "expected_ceiling": confidence_ceiling,
            "observed": confidence,
        },
        "false_implementation_ready": {
            "count": int(false_ready),
            "missed": int(missed_ready),
            "assessable": readiness_assessable,
            "expected": ready_label,
            "observed": ready_observed,
        },
        "readiness_coverage": readiness_coverage,
        "counts": {
            "selected_files": len(selected_paths),
            "selected_entries": len(selected_entries),
            "judged_selected_files": len(judged_selected),
            "unjudged_selected_files": len(selected_paths - judged_selected),
            "critical_reference_files": len(critical_paths),
            "critical_reference_symbols": len(critical_symbols),
            "reference_symbols": len(references),
            "selected_symbol_evidence": len(route_symbols),
            "required_hops": len(required_hops),
            "non_applicable_hops": non_applicable_hops,
            "rejected_hop_evidence": rejected_hops,
        },
        "found_critical_files": sorted(critical_files_found),
        "missing_critical_files": sorted(critical_paths - selected_paths),
        "irrelevant_selected_files": sorted(
            path for path, label in labels.items()
            if label == "irrelevant" and path in selected_paths
        ),
        "unjudged_selected_files": sorted(selected_paths - judged_selected),
        "found_critical_symbols": sorted(
            f"{item['path']}::{item['identity']}" for item in matched_symbols
        ),
        "missing_critical_symbols": sorted(
            f"{item['path']}::{item['identity']}"
            for item in critical_symbols if item not in matched_symbols
        ),
        "found_execution_hops": [list(hop) for hop in sorted(found_hops, key=str)],
        "missing_execution_hops": [list(hop) for hop in missing_hops],
        "non_applicable_execution_hops": non_applicable_hops,
        "budget": budget,
    }


def aggregate_scores(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate raw numerators/denominators; never average rounded ratios."""
    metrics = (
        "critical_file_recall",
        "critical_symbol_recall",
        "labeled_precision",
        "applicable_execution_hop_completeness",
    )
    aggregate: dict[str, Any] = {"scenario_count": len(rows)}
    for metric in metrics:
        numerator = sum(int((row.get(metric) or {}).get("numerator", 0)) for row in rows)
        denominator = sum(int((row.get(metric) or {}).get("denominator", 0)) for row in rows)
        aggregate[metric] = _ratio(numerator, denominator)

    confidence_rows = [
        row["false_confidence"] for row in rows
        if row.get("false_confidence", {}).get("assessable")
    ]
    ready_rows = [
        row["false_implementation_ready"] for row in rows
        if row.get("false_implementation_ready", {}).get("assessable")
    ]
    readiness_num = sum(
        int(row.get("readiness_coverage", {}).get("numerator", 0)) for row in rows
    )
    readiness_den = sum(
        int(row.get("readiness_coverage", {}).get("denominator", 0)) for row in rows
    )
    readiness_scenarios = sum(
        1 for row in rows
        if row.get("readiness_coverage", {}).get("scenario_assessed")
    )
    aggregate["false_confidence_cases"] = {
        "numerator": sum(row["count"] for row in confidence_rows),
        "denominator": len(confidence_rows),
    }
    aggregate["false_implementation_ready_cases"] = {
        "numerator": sum(row["count"] for row in ready_rows),
        "denominator": len(ready_rows),
        "missed": sum(row.get("missed", 0) for row in ready_rows),
    }
    # Readiness coverage counts assessed dimensions; scenario counts are kept
    # separate so a 4-dimension-per-route total is never reported as scenarios.
    readiness_coverage = _ratio(readiness_num, readiness_den)
    readiness_coverage["scenarios_assessed"] = readiness_scenarios
    readiness_coverage["dimensions_assessed"] = readiness_num
    readiness_coverage["dimensions_total"] = readiness_den
    readiness_coverage["dimension_scope"] = "readiness_dimensions_not_scenarios"
    aggregate["readiness_coverage"] = readiness_coverage
    aggregate["readiness_scenarios_assessed"] = readiness_scenarios
    aggregate["hard_budget_violations"] = sum(
        int(row.get("budget", {}).get("violation") is True) for row in rows
    )
    aggregate["zero_critical_file_recall_routes"] = sum(
        1 for row in rows
        if (row.get("critical_file_recall") or {}).get("denominator", 0) > 0
        and (row.get("critical_file_recall") or {}).get("numerator", 0) == 0
    )
    aggregate["nonzero_denominator_scenarios"] = {
        metric: sum(1 for row in rows if (row.get(metric) or {}).get("denominator", 0) > 0)
        for metric in metrics
    }
    return aggregate


def percentile_nearest_rank(values: Iterable[float], percentile: float) -> float | None:
    """Deterministic nearest-rank percentile (no interpolation)."""
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    if not 0 < percentile <= 1:
        raise ValueError("percentile must be in (0, 1]")
    rank = max(1, math.ceil(percentile * len(ordered)))
    return ordered[rank - 1]


def latency_summary(values: Iterable[float]) -> dict[str, Any]:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return {"count": 0, "median": None, "p95": None, "max": None}
    return {
        "count": len(ordered),
        "median": percentile_nearest_rank(ordered, 0.50),
        "p95": percentile_nearest_rank(ordered, 0.95),
        "max": ordered[-1],
    }
