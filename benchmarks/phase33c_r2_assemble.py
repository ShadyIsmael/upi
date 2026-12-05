#!/usr/bin/env python3
"""Assemble the four Phase 3.3-C-R2 authoring lanes into one dataset.

Merges ``pmo-a.json``, ``pmo-b.json``, ``sg-a.json`` and ``sg-b.json`` from the
private working directory, enforces exclusive lane ownership and snapshot
identity, then writes the combined private reference and its runner-safe
projection. Neither output contains answers outside the private directory.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

LANES = {
    "pmo-a.json": ("pmo", 8),
    "pmo-b.json": ("pmo", 7),
    "sg-a.json": ("strategic-game", 8),
    "sg-b.json": ("strategic-game", 7),
}
REPO_ORDER = {"pmo": 0, "strategic-game": 1}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def projection(scenario: dict) -> dict:
    return {
        key: scenario.get(key)
        for key in ("id", "repository", "snapshot_id", "task", "budget",
                    "task_intent", "complexity", "architectural_layers")
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--working-dir", type=Path, required=True)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--reference-out", type=Path, required=True)
    parser.add_argument("--runner-out", type=Path, required=True)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)

    identity = load_json(args.identity)
    snapshots = {
        name: item["harness_source_snapshot_sha256"]
        for name, item in identity["repositories"].items()
    }

    scenarios: list[dict] = []
    seen: set[str] = set()
    lanes: dict[str, int] = {}
    for lane_file, (repo, expected) in LANES.items():
        payload = load_json(args.working_dir / lane_file)
        lane_scenarios = payload.get("scenarios") or []
        if not isinstance(lane_scenarios, list) or len(lane_scenarios) != expected:
            raise SystemExit(
                f"{lane_file}: expected {expected} scenarios, got {len(lane_scenarios)}"
            )
        for scenario in lane_scenarios:
            sid = scenario.get("id")
            if not sid or sid in seen:
                raise SystemExit(f"{lane_file}: duplicate or missing id {sid}")
            if scenario.get("repository") != repo:
                raise SystemExit(
                    f"{lane_file}: {sid} repository {scenario.get('repository')} != {repo}"
                )
            if scenario.get("snapshot_id") != snapshots.get(repo):
                raise SystemExit(f"{lane_file}: {sid} snapshot_id does not match master identity")
            seen.add(sid)
            scenarios.append(scenario)
        lanes[lane_file] = len(lane_scenarios)

    if len(scenarios) != 30:
        raise SystemExit(f"assembled {len(scenarios)} scenarios, expected 30")

    scenarios.sort(key=lambda item: (REPO_ORDER[item["repository"]], item["id"]))

    reference = {
        "schema": "upi-phase33c-r2-reference/1",
        "dataset": "phase33c-r2-replacement",
        "scenarios": scenarios,
    }
    runner = {
        "schema": "upi-phase33c-r2-runner/1",
        "dataset": "phase33c-r2-replacement",
        "scenarios": [projection(item) for item in scenarios],
    }
    args.reference_out.parent.mkdir(parents=True, exist_ok=True)
    args.reference_out.write_text(
        json.dumps(reference, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    args.runner_out.parent.mkdir(parents=True, exist_ok=True)
    args.runner_out.write_text(
        json.dumps(runner, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    summary = {
        "ok": True,
        "lanes": lanes,
        "scenario_count": len(scenarios),
        "by_repository": {
            repo: sum(1 for item in scenarios if item["repository"] == repo)
            for repo in REPO_ORDER
        },
        "ordered_ids": [item["id"] for item in scenarios],
        "reference_out": str(args.reference_out),
        "runner_out": str(args.runner_out),
    }
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
