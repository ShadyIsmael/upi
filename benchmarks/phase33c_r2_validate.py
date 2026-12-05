#!/usr/bin/env python3
"""Validate the Phase 3.3-C-R2 replacement dataset (structure/schema/integrity only).

Does not score routes, does not call UPI, and never prints reference answers.
Checks file/symbol/hop source existence against immutable master snapshots and
enforces the replacement-dataset coverage minima.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

LABELS = {"critical", "relevant", "supporting", "irrelevant", "unjudged"}
CONFIDENCE = {"low", "medium", "high"}
COMPLEXITY = {"low", "medium", "high"}
FORBIDDEN_RUNNER_FIELDS = (
    "files", "symbols", "execution_hops", "source_evidence", "readiness_rationale",
    "required_verification_actions", "ambiguities", "alternative_valid_implementations",
    "confidence_ceiling", "implementation_ready", "coverage_tags", "readiness_expected",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def norm(path: str) -> str:
    return str(path).replace("\\", "/").lstrip("./")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runner", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--snapshot", action="append", default=[], help="name=path")
    parser.add_argument("--expected-count", type=int, default=30)
    parser.add_argument("--min-tag", action="append", default=[], help="tag=count")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)

    snapshots = {}
    for item in args.snapshot:
        name, path = item.split("=", 1)
        snapshots[name] = Path(path)

    runner = load_json(Path(args.runner))
    reference = load_json(Path(args.reference))
    rsc = runner.get("scenarios", [])
    psc = reference.get("scenarios", [])
    errors: list[str] = []
    warnings: list[str] = []

    if len(rsc) != args.expected_count:
        errors.append(f"runner scenario count {len(rsc)} != {args.expected_count}")
    if len(psc) != args.expected_count:
        errors.append(f"reference scenario count {len(psc)} != {args.expected_count}")

    ids: set[str] = set()
    by_repo: dict[str, int] = {}
    tag_counts: dict[str, int] = {}
    readiness = {"positive": 0, "negative": 0}

    for scenario in psc:
        sid = scenario.get("id")
        if not sid or sid in ids:
            errors.append(f"duplicate/missing id {sid}")
        ids.add(sid)
        repo = scenario.get("repository")
        by_repo[repo] = by_repo.get(repo, 0) + 1
        snapshot = snapshots.get(repo)
        if not snapshot:
            errors.append(f"{sid}: no snapshot for repository {repo}")
            continue
        if not scenario.get("task"):
            errors.append(f"{sid}: missing task")
        if scenario.get("complexity") not in COMPLEXITY:
            errors.append(f"{sid}: bad complexity {scenario.get('complexity')}")
        if scenario.get("confidence_ceiling") not in CONFIDENCE:
            errors.append(f"{sid}: bad confidence_ceiling")
        if not isinstance(scenario.get("implementation_ready"), bool):
            errors.append(f"{sid}: implementation_ready not bool")
        else:
            readiness["positive" if scenario["implementation_ready"] else "negative"] += 1
        tags = scenario.get("coverage_tags")
        if not isinstance(tags, list) or not tags:
            errors.append(f"{sid}: coverage_tags missing or empty")
        else:
            for tag in set(tags):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1
        if not scenario.get("architectural_layers"):
            warnings.append(f"{sid}: architectural_layers empty")
        if not scenario.get("source_evidence"):
            warnings.append(f"{sid}: source_evidence empty")

        seen_paths: dict[str, str] = {}
        critical = 0
        for item in scenario.get("files", []):
            path = norm(item.get("path", ""))
            label = item.get("label")
            if label not in LABELS:
                errors.append(f"{sid}: bad label {label} for {path}")
            if path in seen_paths and seen_paths[path] != label:
                errors.append(f"{sid}: conflicting label {path}")
            seen_paths[path] = label
            if not (snapshot / path).is_file():
                errors.append(f"{sid}: missing file {path}")
            if label == "critical":
                critical += 1
        if critical == 0:
            errors.append(f"{sid}: no critical files")

        seen_symbols: set[tuple[str, str, str]] = set()
        for symbol in scenario.get("symbols", []):
            path = norm(symbol.get("path", ""))
            if not (snapshot / path).is_file():
                errors.append(f"{sid}: missing symbol file {path}")
            identity = (symbol.get("qualified_name") or symbol.get("qualified_identity")
                        or symbol.get("symbol_id"))
            if not identity:
                errors.append(f"{sid}: symbol missing qualified identity {path}")
            line = symbol.get("line")
            key = (path, str(identity), str(line))
            if key in seen_symbols:
                errors.append(f"{sid}: duplicate symbol {path} {identity} {line}")
            seen_symbols.add(key)
            if isinstance(line, int):
                try:
                    lines = (snapshot / path).read_text(encoding="utf-8", errors="replace").splitlines()
                    if line < 1 or line > len(lines):
                        errors.append(f"{sid}: symbol line out of range {path}:{line}")
                except OSError as error:
                    errors.append(f"{sid}: cannot read {path}: {error}")
        if not seen_symbols:
            errors.append(f"{sid}: no symbols")

        for hop in scenario.get("execution_hops", []):
            if hop.get("applicable", True) not in (True, False):
                errors.append(f"{sid}: bad applicable")
            if not str(hop.get("relation", "")).strip():
                errors.append(f"{sid}: empty hop relation")
            for end in ("from", "to"):
                value = hop.get(end)
                if isinstance(value, str):
                    candidate = norm(value)
                    if "/" in candidate and not (snapshot / candidate).is_file():
                        errors.append(f"{sid}: missing hop endpoint {candidate}")
                elif isinstance(value, dict):
                    path = value.get("path")
                    if path and not (snapshot / norm(path)).is_file():
                        errors.append(f"{sid}: missing hop endpoint {path}")
            if hop.get("applicable", True) and not hop.get("evidence"):
                warnings.append(f"{sid}: applicable hop missing evidence")

    rids = [s.get("id") for s in rsc]
    pids = [s.get("id") for s in psc]
    if rids != pids:
        errors.append("runner/reference id order mismatch")
    for rs, ps in zip(rsc, psc):
        for key in ("id", "repository", "snapshot_id", "task", "budget"):
            if rs.get(key) != ps.get(key):
                errors.append(f"{rs.get('id')}: runner/ref mismatch {key}")
        for forbidden in FORBIDDEN_RUNNER_FIELDS:
            if forbidden in rs:
                errors.append(f"{rs.get('id')}: runner contains forbidden {forbidden}")

    minimums = {}
    for item in args.min_tag:
        tag, count = item.split("=", 1)
        minimums[tag] = int(count)
    for tag, minimum in minimums.items():
        actual = tag_counts.get(tag, 0)
        if actual < minimum:
            errors.append(f"coverage tag {tag}: {actual} < required {minimum}")

    report = {
        "ok": not errors,
        "expected_count": args.expected_count,
        "scenario_count": len(psc),
        "counts_by_repository": by_repo,
        "readiness": readiness,
        "coverage_tag_counts": tag_counts,
        "required_minima": minimums,
        "errors": errors,
        "warnings": warnings,
        "runner_sha256": sha256_file(Path(args.runner)),
        "reference_sha256": sha256_file(Path(args.reference)),
    }
    payload = json.dumps(report, indent=2)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
