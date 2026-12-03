#!/usr/bin/env python3
"""Deterministic scoring-verification cases for Phase 3.3-A.

Runs bounded, synthetic, independently labeled cases through
``benchmark_scoring`` and writes a machine-readable pass/fail document. It never
touches a real repository or a routing engine.

Usage:
    python benchmarks/phase33a_scoring_verification.py --output <path.json>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import benchmark_scoring as scoring


def _route(files: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    payload = {"selected_files": files}
    payload.update(extra)
    return payload


def _entry(path: str, ranges: list[list[int]], symbols: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"path": path, "line_ranges": ranges}
    if symbols:
        item["symbols"] = symbols
    return item


def _case(name: str, requirement: str, check) -> dict[str, Any]:
    try:
        detail = check()
        return {
            "case": name,
            "requirement": requirement,
            "passed": detail.pop("passed"),
            "detail": detail,
        }
    except Exception as exc:  # noqa: BLE001 - verification must record, not crash
        return {
            "case": name,
            "requirement": requirement,
            "passed": False,
            "error": f"{type(exc).__name__}: {exc}",
        }


def complete_case() -> dict[str, Any]:
    scenario = {
        "id": "complete",
        "files": [
            {"path": "src/Api.cs", "label": "critical"},
            {"path": "src/Ui.ts", "label": "critical"},
            {"path": "src/Other.cs", "label": "irrelevant"},
        ],
        "symbols": [
            {"path": "src/Api.cs", "qualified_name": "Demo.Api.Save", "line": 12},
        ],
        "execution_hops": [
            {"from": "src/Ui.ts", "to": "src/Api.cs", "relation": "CALLS"},
        ],
        "confidence_ceiling": "high",
        "implementation_ready": True,
    }
    route = _route(
        [
            _entry("src/Api.cs", [[10, 20]], [{"name": "Save", "line": 12, "qualified_name": "Demo.Api.Save"}]),
            _entry("src/Ui.ts", [[1, 5]], [{"name": "submit", "line": 1}]),
        ],
        observed_execution_hops=[
            {"from": "src/Ui.ts", "to": "src/Api.cs", "relation": "CALLS"},
        ],
        route_confidence={"level": "high"},
        readiness={"implementation_ready": True, "readiness_coverage_dimensions": {"a": True, "b": True}},
        token_plan={"source_reading_tokens": 10, "available_source_budget": 100},
    )
    result = scoring.score_scenario(scenario, route, requested_budget=1000)
    passed = (
        result["critical_file_recall"]["value"] == 1.0
        and result["critical_symbol_recall"]["value"] == 1.0
        and result["labeled_precision"]["value"] == 1.0
        and result["applicable_execution_hop_completeness"]["value"] == 1.0
        and result["false_confidence"]["count"] == 0
        and result["false_implementation_ready"]["count"] == 0
        and result["readiness_coverage"]["value"] == 1.0
    )
    return {"passed": passed, "scores": {k: result[k] for k in (
        "critical_file_recall", "critical_symbol_recall", "labeled_precision",
        "applicable_execution_hop_completeness",
    )}}


def partial_case() -> dict[str, Any]:
    scenario = {
        "id": "partial",
        "files": [
            {"path": "src/A.cs", "label": "critical"},
            {"path": "src/B.cs", "label": "critical"},
            {"path": "src/Ui.ts", "label": "critical"},
            {"path": "src/Other.cs", "label": "irrelevant"},
        ],
        "symbols": [
            {"path": "src/A.cs", "qualified_name": "Demo.A.Run", "line": 3},
            {"path": "src/B.cs", "qualified_name": "Demo.B.Run", "line": 3},
        ],
    }
    route = _route([
        _entry("src/A.cs", [[1, 10]], [{"name": "Run", "line": 3, "qualified_name": "Demo.A.Run"}]),
        _entry("src/Other.cs", [[1, 10]]),
    ])
    result = scoring.score_scenario(scenario, route, requested_budget=1000)
    recall = result["critical_file_recall"]
    passed = (
        recall == {"numerator": 1, "denominator": 3, "value": 0.33333333}
        and result["critical_symbol_recall"] == {"numerator": 1, "denominator": 2, "value": 0.5}
        and result["labeled_precision"] == {"numerator": 1, "denominator": 2, "value": 0.5}
        and result["counts"]["unjudged_selected_files"] == 0
        and result["irrelevant_selected_files"] == ["src/other.cs"]
    )
    return {"passed": passed, "critical_file_recall": recall}


def zero_case() -> dict[str, Any]:
    scenario = {"id": "zero", "files": [{"path": "src/A.cs", "label": "critical"}]}
    result = scoring.score_scenario(scenario, _route([]), requested_budget=1000)
    passed = (
        result["critical_file_recall"] == {"numerator": 0, "denominator": 1, "value": 0.0}
        and result["labeled_precision"]["denominator"] == 0
        and result["labeled_precision"]["value"] is None
    )
    return {"passed": passed, "critical_file_recall": result["critical_file_recall"],
            "labeled_precision": result["labeled_precision"]}


def duplicate_and_overlap_case() -> dict[str, Any]:
    scenario = {
        "id": "duplicates",
        "files": [
            {"path": "src/A.cs", "label": "critical"},
            {"path": "src/A.cs", "label": "critical"},
            {"path": "SRC\\a.cs", "label": "critical"},
        ],
        "symbols": [
            {"path": "src/A.cs", "qualified_name": "Demo.A.Run", "line": 3},
            {"path": "src/A.cs", "qualified_name": "Demo.A.Run", "line": 3},
        ],
    }
    route = _route([
        _entry("src/A.cs", [[1, 10], [8, 20]], [{"name": "Run", "line": 3, "qualified_name": "Demo.A.Run"}]),
        _entry("SRC/A.CS", [[1, 10]], [{"name": "Run", "line": 3, "qualified_name": "Demo.A.Run"}]),
    ])
    result = scoring.score_scenario(scenario, route, requested_budget=1000)
    passed = (
        result["critical_file_recall"] == {"numerator": 1, "denominator": 1, "value": 1.0}
        and result["critical_symbol_recall"] == {"numerator": 1, "denominator": 1, "value": 1.0}
        and result["counts"]["selected_files"] == 1
        and result["counts"]["selected_entries"] == 2
    )
    return {"passed": passed, "counts": result["counts"],
            "recall": result["critical_file_recall"]}


def recall_cap_case() -> dict[str, Any]:
    scenario = {
        "id": "cap",
        "files": [{"path": "src/A.cs", "label": "critical"}],
        "symbols": [{"path": "src/A.cs", "qualified_name": "Demo.A.Run", "line": 3}],
    }
    route = _route([
        _entry("src/A.cs", [[1, 10]], [{"name": "Run", "line": 3, "qualified_name": "Demo.A.Run"}]),
        _entry("src/A.cs", [[1, 10]], [{"name": "Run", "line": 3, "qualified_name": "Demo.A.Run"}]),
    ])
    result = scoring.score_scenario(scenario, route, requested_budget=1000)
    passed = (
        result["critical_file_recall"]["value"] <= 1.0
        and result["critical_symbol_recall"]["value"] <= 1.0
        and result["critical_file_recall"]["numerator"] <= result["critical_file_recall"]["denominator"]
    )
    return {"passed": passed, "critical_file_recall": result["critical_file_recall"]}


def hops_case() -> dict[str, Any]:
    scenario = {
        "id": "hops",
        "files": [
            {"path": "src/A.cs", "label": "critical"},
            {"path": "src/B.cs", "label": "critical"},
        ],
        "execution_hops": [
            {"from": "src/A.cs", "to": "src/B.cs", "relation": "CALLS"},
            {"from": "src/B.cs", "to": "src/A.cs", "relation": "CALLS"},
            {"from": "src/A.cs", "to": "src/C.cs", "relation": "CALLS"},
            {"from": "src/A.cs", "to": "src/B.cs", "relation": "IMPLEMENTS", "applicable": False},
        ],
    }
    route = _route(
        [_entry("src/A.cs", [[1, 10]]), _entry("src/B.cs", [[1, 10]])],
        observed_execution_hops=[
            {"from": "src/B.cs", "to": "src/A.cs", "relation": "CALLS"},
        ],
    )
    result = scoring.score_scenario(scenario, route, requested_budget=1000)
    completeness = result["applicable_execution_hop_completeness"]
    passed = (
        completeness == {"numerator": 1, "denominator": 3, "value": 0.33333333}
        and result["counts"]["non_applicable_hops"] == 1
        and len(result["missing_execution_hops"]) == 2
    )
    return {"passed": passed, "completeness": completeness,
            "missing": result["missing_execution_hops"]}


def confidence_and_readiness_case() -> dict[str, Any]:
    scenario = {
        "id": "confidence",
        "files": [{"path": "src/A.cs", "label": "irrelevant"}],
        "confidence_ceiling": "low",
        "implementation_ready": False,
    }
    route = _route(
        [_entry("src/A.cs", [[1, 10]])],
        route_confidence={"level": "high"},
        readiness={"implementation_ready": True, "readiness_coverage_dimensions": {"a": True, "b": False}},
    )
    result = scoring.score_scenario(scenario, route, requested_budget=1000)
    passed = (
        result["false_confidence"] == {
            "count": 1, "assessable": True, "expected_ceiling": "low", "observed": "high",
        }
        and result["false_implementation_ready"]["count"] == 1
        and result["readiness_coverage"] == {
            "numerator": 1, "denominator": 2, "value": 0.5,
            "assessable": True, "route_value": None,
        }
    )
    return {"passed": passed, "false_confidence": result["false_confidence"],
            "false_implementation_ready": result["false_implementation_ready"],
            "readiness_coverage": result["readiness_coverage"]}


def unassessable_readiness_case() -> dict[str, Any]:
    result = scoring.score_scenario(
        {"id": "unassessable", "files": []},
        _route([]),
        requested_budget=1000,
    )
    passed = (
        result["false_confidence"]["assessable"] is False
        and result["false_implementation_ready"]["assessable"] is False
        and result["readiness_coverage"]["assessable"] is False
    )
    return {"passed": passed, "readiness_coverage": result["readiness_coverage"]}


def budget_case() -> dict[str, Any]:
    route = _route([], token_plan={"source_reading_tokens": 700, "available_source_budget": 700})
    result = scoring.score_scenario({"id": "budget", "files": []}, route, requested_budget=1000)
    budget = result["budget"]
    passed = (
        budget["verified"] is True
        and budget["source_within_available_cap"] is True
        and budget["available_cap_within_60_percent"] is False
        and budget["violation"] is True
    )
    return {"passed": passed, "budget": budget}


def path_rejection_case() -> dict[str, Any]:
    rejected = []
    for value in ("C:\\repo\\src\\A.cs", "/etc/passwd", "../outside.cs"):
        try:
            scoring.normalize_repo_path(value)
        except scoring.BenchmarkInputError:
            rejected.append(value)
    return {"passed": len(rejected) == 3, "rejected": rejected}


def latency_case() -> dict[str, Any]:
    summary = scoring.latency_summary([4.0, 1.0, 3.0, 2.0, 5.0])
    passed = summary == {"count": 5, "median": 3.0, "p95": 5.0, "max": 5.0}
    return {"passed": passed, "latency": summary}


CASES = [
    ("complete-retrieval", "All labeled dimensions score 1.0", complete_case),
    ("partial-retrieval", "Raw numerator/denominator retained", partial_case),
    ("zero-retrieval", "Zero recall with undefined precision", zero_case),
    ("duplicate-symbols-and-overlap", "Duplicates and overlapping ranges cannot inflate", duplicate_and_overlap_case),
    ("recall-cap", "Recall cannot exceed 100 percent", recall_cap_case),
    ("directed-hops", "Missing, wrong-direction and non-applicable hops", hops_case),
    ("false-confidence-and-ready", "False high confidence and false implementation-ready", confidence_and_readiness_case),
    ("unassessable-readiness", "Absent readiness is unassessable, not a pass", unassessable_readiness_case),
    ("hard-budget", "Budget cap violation is explicit", budget_case),
    ("path-rejection", "Absolute and escaping paths are rejected", path_rejection_case),
    ("latency", "Nearest-rank median/p95/max", latency_case),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    results = [_case(name, requirement, check) for name, requirement, check in CASES]
    document = {
        "schema": "upi-phase33a-scoring-verification/1",
        "module": "benchmarks/benchmark_scoring.py",
        "case_count": len(results),
        "passed_count": sum(1 for item in results if item["passed"]),
        "all_passed": all(item["passed"] for item in results),
        "cases": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "all_passed": document["all_passed"]}))
    return 0 if document["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
