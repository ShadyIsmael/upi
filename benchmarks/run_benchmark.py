#!/usr/bin/env python3
"""Reproducible neutral benchmark for the canonical UPI router.

The harness copies ``benchmarks/fixtures/orders-demo`` into a temporary
directory, runs ``upi.py init`` and then one ``upi.py route --no-write`` per
scenario from ``benchmarks/scenarios.json`` as subprocesses, and scores the
selected file set against the fixture's visible regression expectations.

The fixture, scenarios and expectations are deliberately exposed: this is a
regression baseline, not a blinded acceptance benchmark.  Nothing here is
installed into ``upi_config.json`` and no critical flows are configured, so the
router cannot be tuned to these answers.

Outputs (deterministic ordering, no temp paths or timestamps in ``retrieval``):

* ``benchmarks/results/upi-benchmark-orders-demo.json``
* ``benchmarks/results/upi-benchmark-orders-demo.md``
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
ENGINE = REPO_ROOT / "upi.py"
FIXTURE = HERE / "fixtures" / "orders-demo"
SCENARIOS = HERE / "scenarios.json"
DEFAULT_PREFIX = HERE / "results" / "upi-benchmark-orders-demo"


def _normalized_bytes(path: Path) -> bytes:
    # Checkout line endings (core.autocrlf) must not change benchmark identity.
    return path.read_bytes().replace(b"\r\n", b"\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(_normalized_bytes(path))
    return digest.hexdigest()


def fixture_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(_normalized_bytes(path))
        digest.update(b"\0")
    return digest.hexdigest()


def engine_command(args, python: str | None, use_ps1: bool):
    if use_ps1:
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(REPO_ROOT / "upi.ps1"), *args]
    python = python or os.environ.get("UPI_PYTHON") or sys.executable
    return [python, str(ENGINE), *args]


def run_engine(root: Path, args, python, use_ps1) -> dict:
    command = engine_command([*args, "--root", str(root)], python, use_ps1)
    proc = subprocess.run(
        command, cwd=str(REPO_ROOT), capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "engine command failed ({code}): {cmd}\n{err}".format(
                code=proc.returncode, cmd=" ".join(command), err=proc.stderr.strip()))
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"engine produced non-JSON output: {exc}\n{proc.stdout[:1000]}") from exc


def ordered_unique(values):
    return sorted(set(values))


def score_scenario(scenario: dict, route: dict) -> dict:
    expected = ordered_unique(scenario["expected_files"])
    selected_entries = sorted(route["selected_files"], key=lambda item: item["path"])
    selected = [item["path"] for item in selected_entries]
    selected_set = set(selected)
    expected_set = set(expected)
    found = ordered_unique(selected_set & expected_set)
    recall = len(found) / len(expected) if expected else 0.0
    precision = len(found) / len(selected) if selected else 0.0
    token_plan = route.get("token_plan") or {}
    source_tokens = token_plan.get("source_reading_tokens")
    available = token_plan.get("available_source_budget")
    return {
        "id": scenario["id"],
        "task": scenario["task"],
        "expected_primary_module": scenario.get("expected_primary_module"),
        "expected_hop": scenario.get("expected_hop"),
        "primary_module": route.get("primary_module"),
        "module_matched": route.get("primary_module") == scenario.get("expected_primary_module"),
        "planning_state": route.get("planning_state"),
        "route_confidence": (route.get("route_confidence") or {}).get("level"),
        "critical_flow": ((route.get("critical_path_coverage") or {}).get("flow_id")),
        "selected_count": len(selected),
        "selected_files": [
            {"path": item["path"], "reading_tokens": item["reading_tokens"],
             "read_mode": item["read_mode"]}
            for item in selected_entries
        ],
        "expected_files": expected,
        "found_files": found,
        "missing_files": ordered_unique(expected_set - selected_set),
        "outside_reference": ordered_unique(selected_set - expected_set),
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "source_reading_tokens": source_tokens,
        "available_source_budget": available,
        "budget_respected": (source_tokens is not None and available is not None
                             and source_tokens <= available),
    }


def aggregate(rows):
    expected_total = sum(len(row["expected_files"]) for row in rows)
    selected_total = sum(row["selected_count"] for row in rows)
    found_total = sum(len(row["found_files"]) for row in rows)
    return {
        "scenarios": len(rows),
        "expected_total": expected_total,
        "selected_total": selected_total,
        "found_total": found_total,
        "recall_weighted": round(found_total / expected_total, 4) if expected_total else 0.0,
        "precision_weighted": round(found_total / selected_total, 4) if selected_total else 0.0,
        "recall_macro": round(sum(row["recall"] for row in rows) / len(rows), 4) if rows else 0.0,
        "precision_macro": round(sum(row["precision"] for row in rows) / len(rows), 4) if rows else 0.0,
        "module_accuracy": sum(1 for row in rows if row["module_matched"]),
        "budget_violations": sum(1 for row in rows if not row["budget_respected"]),
        "zero_recall_routes": sum(1 for row in rows if not row["found_files"]),
        "selected_reading_tokens_total": sum(row["source_reading_tokens"] or 0 for row in rows),
    }


def retrieval_payload(engine_hash, fixture_hash, indexed_files, budget, rows):
    return {
        "engine_sha256": engine_hash,
        "fixture_sha256": fixture_hash,
        "fixture": "benchmarks/fixtures/orders-demo",
        "budget": budget,
        "indexed_files": indexed_files,
        "scenarios": rows,
        "aggregate": aggregate(rows),
    }


def render_markdown(payload, runtime) -> str:
    agg = payload["aggregate"]
    lines = [
        "# UPI neutral benchmark — orders-demo",
        "",
        "Regression baseline over the **exposed** synthetic fixture "
        "`benchmarks/fixtures/orders-demo`. It is not a blinded acceptance result and "
        "cannot establish generalization. Expected file sets live only in "
        "`benchmarks/scenarios.json`; the shipped `upi_config.json` keeps empty "
        "`critical_flows`, so no router answer is configured.",
        "",
        f"- Engine `upi.py` SHA-256: `{payload['engine_sha256']}`",
        f"- Fixture tree SHA-256: `{payload['fixture_sha256']}`",
        f"- Indexed fixture files: {payload['indexed_files']}",
        f"- Planning budget: {payload['budget']} tokens (hard source cap "
        f"{round(payload['budget'] * 0.60)}); `--no-write`; no critical flows active",
        f"- Retrieval SHA-256: `{runtime['retrieval_sha256']}`",
        "",
        "| Scenario | Module | Planning state | Selected | Expected | Found | Recall | Precision | Source tokens |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload["scenarios"]:
        lines.append("| {id} | {module} | {state} | {sel} | {exp} | {found} | {rec:.1%} | {prec:.1%} | {tok} |".format(
            id=row["id"], module=row["primary_module"], state=row["planning_state"],
            sel=row["selected_count"], exp=len(row["expected_files"]),
            found=len(row["found_files"]), rec=row["recall"], prec=row["precision"],
            tok=row["source_reading_tokens"]))
    lines += [
        "",
        "## Aggregate",
        "",
        f"- Weighted recall: **{agg['recall_weighted']:.1%}** "
        f"({agg['found_total']}/{agg['expected_total']})",
        f"- Weighted precision: **{agg['precision_weighted']:.1%}** "
        f"({agg['found_total']}/{agg['selected_total']})",
        f"- Macro recall / precision: {agg['recall_macro']:.1%} / {agg['precision_macro']:.1%}",
        f"- Primary-module accuracy: {agg['module_accuracy']}/{agg['scenarios']}",
        f"- Budget violations: {agg['budget_violations']}; zero-recall routes: {agg['zero_recall_routes']}",
        f"- Selected source-reading tokens (sum): {agg['selected_reading_tokens_total']}",
        "",
        "## Per-scenario misses",
        "",
    ]
    for row in payload["scenarios"]:
        lines.append(f"- `{row['id']}` missing: "
                     + (", ".join(f"`{p}`" for p in row["missing_files"]) or "none"))
    lines += [
        "",
        "## Reproduction",
        "",
        "```bash",
        "python benchmarks/run_benchmark.py --python <path-to-python-3.10+>",
        "# or on Windows:",
        "python benchmarks/run_benchmark.py --use-ps1",
        "```",
        "",
        "The harness copies the fixture to a temporary directory before every run; it never "
        "writes `docs/architecture/` inside this repository. Two consecutive runs produce an "
        "identical `retrieval` payload (same SHA-256); only the `runtime` block (wall clock, "
        "route seconds, interpreter path) differs.",
        "",
        "Route seconds: "
        + ", ".join(f"{key}={value:.3f}s" for key, value in sorted(runtime["route_seconds"].items())),
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python", help="Explicit Python 3.10+ interpreter for upi.py "
                                         "(default: UPI_PYTHON or this interpreter)")
    parser.add_argument("--use-ps1", action="store_true",
                        help="Run through .\\upi.ps1 instead of an explicit interpreter")
    parser.add_argument("--budget", type=int, default=None,
                        help="Route budget (default: scenarios.json budget, 16000)")
    parser.add_argument("--output-prefix", type=Path, default=DEFAULT_PREFIX,
                        help="Prefix for the .json and .md result files")
    parser.add_argument("--scenario", action="append", default=None,
                        help="Limit to a scenario id (repeatable)")
    args = parser.parse_args(argv)

    if not FIXTURE.is_dir():
        parser.error(f"fixture not found: {FIXTURE}")
    definition = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    budget = args.budget or definition.get("budget") or 16000
    scenarios = sorted(definition["scenarios"], key=lambda item: item["id"])
    if args.scenario:
        wanted = set(args.scenario)
        scenarios = [item for item in scenarios if item["id"] in wanted]
        if not scenarios:
            parser.error("no matching scenarios")

    engine_hash = sha256_file(ENGINE)
    fixture_hash = fixture_sha256(FIXTURE)
    rows = []
    route_seconds = {}
    with tempfile.TemporaryDirectory(prefix="upi-benchmark-") as tmp:
        root = Path(tmp) / "orders-demo"
        shutil.copytree(FIXTURE, root)
        try:
            init_result = run_engine(root, ["init"], args.python, args.use_ps1)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        indexed_files = init_result.get("manifest", {}).get("files")
        for scenario in scenarios:
            started = time.perf_counter()
            try:
                route = run_engine(
                    root,
                    ["route", "--task", scenario["task"], "--budget", str(budget), "--no-write"],
                    args.python, args.use_ps1,
                )
            except RuntimeError as exc:
                print(str(exc), file=sys.stderr)
                return 2
            elapsed = time.perf_counter() - started
            rows.append(score_scenario(scenario, route))
            route_seconds[scenario["id"]] = elapsed

    payload = retrieval_payload(engine_hash, fixture_hash, indexed_files, budget, rows)
    retrieval_json = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                indent=2).encode("utf-8")
    runtime = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python": args.python or os.environ.get("UPI_PYTHON") or sys.executable,
        "use_ps1": bool(args.use_ps1),
        "route_seconds": route_seconds,
        "retrieval_sha256": hashlib.sha256(retrieval_json).hexdigest(),
    }
    document = {**payload, "runtime": runtime}
    args.output_prefix.parent.mkdir(parents=True, exist_ok=True)
    json_path = args.output_prefix.with_suffix(".json")
    md_path = args.output_prefix.with_suffix(".md")
    json_path.write_text(json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    md_path.write_text(render_markdown(payload, runtime), encoding="utf-8")
    print(json.dumps({
        "output_json": str(json_path),
        "output_md": str(md_path),
        "retrieval_sha256": runtime["retrieval_sha256"],
        "aggregate": payload["aggregate"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
