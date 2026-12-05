#!/usr/bin/env python3
"""Score preserved route manifests against a sealed reference set.

Reads raw route JSON written by the Phase 3.3-A harness and scores it with
``benchmark_scoring``. It never runs the engine and never prints answer paths.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from benchmarks.benchmark_scoring import aggregate_scores, score_scenario  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, required=True,
                        help="root containing <engine_revision>/<repository>/<scenario_id>.json")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--repository", action="append", default=[],
                        help="limit to repository keys (repeatable)")
    parser.add_argument("--budget", type=int, default=16000)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args(argv)

    reference = json.loads(args.reference.read_text(encoding="utf-8"))
    repositories = set(args.repository)
    scenarios = {
        item["id"]: item for item in reference.get("scenarios", [])
        if not repositories or item.get("repository") in repositories
    }
    engines = sorted({
        path.name for path in args.raw_dir.iterdir()
        if path.is_dir() and any(path.glob("*/*.json"))
    })
    if not engines:
        raise SystemExit(f"no engine result directories under {args.raw_dir}")

    output = {"schema": "upi-phase33c-r2-rescore/1", "budget": args.budget, "engines": {}}
    for engine in engines:
        rows = []
        missing = []
        for scenario_id in sorted(scenarios):
            scenario = scenarios[scenario_id]
            path = args.raw_dir / engine / scenario["repository"] / f"{scenario_id}.json"
            if not path.is_file():
                missing.append(scenario_id)
                continue
            route = json.loads(path.read_text(encoding="utf-8"))
            rows.append(score_scenario(scenario, route, requested_budget=args.budget))
        output["engines"][engine] = {
            "scenario_count": len(rows),
            "missing": missing,
            "aggregate": aggregate_scores(rows) if rows else None,
            "rows": [
                {
                    "scenario_id": row["scenario_id"],
                    "critical_file_recall": row["critical_file_recall"],
                    "critical_symbol_recall": row["critical_symbol_recall"],
                    "labeled_precision": row["labeled_precision"],
                    "applicable_execution_hop_completeness": row["applicable_execution_hop_completeness"],
                    "false_confidence": row["false_confidence"]["count"],
                    "false_ready": row["false_implementation_ready"]["count"],
                    "missed_ready": row["false_implementation_ready"]["missed"],
                    "readiness_coverage": row["readiness_coverage"],
                    "budget_violation": row["budget"]["violation"],
                    "required_hops": row["counts"]["required_hops"],
                    "rejected_hop_evidence": row["counts"]["rejected_hop_evidence"],
                }
                for row in rows
            ],
        }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        engine: {
            "scenario_count": payload["scenario_count"],
            "missing": payload["missing"],
            "critical_file_recall": (payload["aggregate"] or {}).get("critical_file_recall"),
            "applicable_execution_hop_completeness": (payload["aggregate"] or {}).get(
                "applicable_execution_hop_completeness"),
        }
        for engine, payload in output["engines"].items()
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
