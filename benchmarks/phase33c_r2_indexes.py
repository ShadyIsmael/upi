#!/usr/bin/env python3
"""Build isolated Phase 3.3-C-R2 indexes for both frozen engines.

Each engine/repository pair materializes the immutable master snapshot into a
disjoint work directory, initializes a fresh index, validates structural and
semantic evidence, and re-verifies that the master snapshot is unchanged and
still read-only. No acceptance scenario is routed.
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import phase33a_harness as harness  # noqa: E402

ENGINES = {
    "baseline-0704ab8": "0704ab8cbe2140946742c25fc9f3966f4d8e5512",
    "candidate-edb2d62": "edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b",
}


def make_writable(root: Path) -> int:
    """Clear read-only bits inherited from an immutable master copy."""
    cleared = 0
    for current, dirs, files in os.walk(root):
        for name in dirs + files:
            path = Path(current) / name
            try:
                mode = os.stat(path).st_mode
            except OSError:
                continue
            if mode & stat.S_IWRITE:
                continue
            os.chmod(path, mode | stat.S_IWRITE)
            cleared += 1
    return cleared


def verify_readonly(root: Path) -> dict[str, Any]:
    writable_files: list[str] = []
    writable_dirs = 0
    for current, dirs, files in os.walk(root):
        for name in dirs:
            try:
                if os.stat(Path(current) / name).st_mode & stat.S_IWRITE:
                    writable_dirs += 1
            except OSError:
                pass
        for name in files:
            path = Path(current) / name
            try:
                if os.stat(path).st_mode & stat.S_IWRITE:
                    writable_files.append(str(path.relative_to(root)))
            except OSError:
                pass
    probe = False
    sample = next((Path(current) / name for current, _, files in os.walk(root) for name in files), None)
    if sample is not None:
        try:
            with sample.open("ab"):
                pass
        except PermissionError:
            probe = True
    return {
        "readonly": not writable_files and probe,
        "writable_files": writable_files[:20],
        "writable_file_count": len(writable_files),
        "writable_directory_count": writable_dirs,
        "write_probe_denied": probe,
    }


def build_engine_lane(
    label: str,
    spec: str,
    *,
    repositories: dict[str, Any],
    args: argparse.Namespace,
    env: dict[str, str],
    protected: list[Path],
) -> dict[str, Any]:
    started = time.monotonic()
    engine = harness.extract_engine(spec, args.cache_root)
    engine_short = harness.safe_key(engine["revision"])[:8]
    print(f"[{label}] {engine['revision'][:8]} extracted; building C# analyzer",
          file=sys.stderr, flush=True)
    build = harness.build_csharp_analyzer(
        engine, timeout=args.build_timeout,
        log_dir=args.output_dir / "logs" / engine_short / "_engine", env=env,
    )
    print(f"[{label}] C# analyzer built ({time.monotonic() - started:.0f}s)",
          file=sys.stderr, flush=True)
    payload: dict[str, Any] = {
        "revision": engine["revision"],
        "fingerprint": engine["fingerprint"],
        "version": engine.get("version"),
        "csharp_build": build,
        "repositories": {},
    }
    for repo_name, snap in repositories.items():
        repo_started = time.monotonic()
        print(f"[{label}] indexing {repo_name}", file=sys.stderr, flush=True)
        master = Path(snap["master_path"])
        master_before = harness.snapshot_tree_sha256(master)
        if master_before != snap["harness_source_snapshot_sha256"]:
            raise SystemExit(f"master identity drifted before indexing: {repo_name}")
        work = args.work_root / engine_short / harness.safe_key(repo_name) / "repo"
        harness.materialize_snapshot(master, work, protected_roots=protected)
        writable_cleared = make_writable(work)
        work_hash = harness.snapshot_tree_sha256(work)
        if work_hash != snap["harness_source_snapshot_sha256"]:
            raise SystemExit(f"materialized identity mismatch: {engine_short}:{repo_name}")
        repo_meta = dict(snap)
        repo_meta.update({
            "isolated_path": str(work),
            "source_snapshot_sha256": work_hash,
            "engine_revision": engine["revision"],
        })
        conditions = harness.provider_conditions(args.python, engine, repo_meta, env)
        config_path = work / "tools" / "upi" / "upi_config.json"
        if not config_path.is_file():
            config_path = work / "upi_config.json"
        config_payload = harness.json_read(config_path, {}) or {}
        semantic_config = {
            "semantic_enabled": bool((config_payload.get("semantic") or {}).get("enabled")),
            "csharp_enabled": bool(((config_payload.get("semantic") or {}).get("csharp") or {}).get("enabled")),
            "typescript_enabled": bool(((config_payload.get("semantic") or {}).get("typescript") or {}).get("enabled")),
            "schema_version": config_payload.get("schema_version"),
        }
        index = harness.ensure_index(
            engine=engine, repository=repo_name, work_repo=work,
            cache_root=args.cache_root, output_dir=args.output_dir,
            python=args.python, env=env, conditions=conditions,
            index_timeout=args.index_timeout,
            validate_timeout=args.validate_timeout, resume=False,
        )
        status_payload, status_record = harness.run_status(
            engine=engine, work_repo=work, python=args.python, env=env,
            timeout=args.validate_timeout,
            log_path=args.output_dir / "logs" / engine_short / harness.safe_key(repo_name) / "status.log",
        ) or (None, None)
        work_hash_after = harness.snapshot_tree_sha256(work)
        master_after = harness.snapshot_tree_sha256(master)
        readonly = verify_readonly(master)
        checks = {
            "engine_revision_exact": engine["revision"] == harness.resolve_revision(spec),
            "source_identity_master_work": master_before == work_hash == work_hash_after,
            "master_unchanged": master_before == master_after,
            "master_readonly": bool(readonly["readonly"]),
            "index_status_ok": index.get("status") == "ok",
            "index_nonempty": int(index.get("indexed_files") or 0) > 0,
            "index_source_hash_matches": index.get("source_snapshot_sha256") == work_hash,
            "index_config_hash_matches": index.get("config_sha256") == snap.get("config_sha256"),
            "structural_integrity_ok": bool((index.get("structural_integrity") or {}).get("ok")),
            "index_snapshot_present": bool(index.get("snapshot")),
        }
        status_summary = {}
        if isinstance(status_payload, dict):
            status_summary = {
                "ok": status_payload.get("ok"),
                "semantic_coverage": status_payload.get("semantic_coverage"),
                "semantic": status_payload.get("semantic"),
                "snapshot": status_payload.get("snapshot"),
                "warnings": status_payload.get("warnings"),
                "errors": status_payload.get("errors"),
            }
        payload["repositories"][repo_name] = {
            "conditions": conditions,
            "semantic_config": semantic_config,
            "cache_key": index.get("cache_key"),
            "index": {key: index.get(key) for key in (
                "status", "snapshot", "indexed_files", "indexed_symbols",
                "indexed_edges", "init_seconds", "validate_exit_code",
                "structural_integrity", "warnings", "errors",
            )},
            "status": status_summary,
            "checks": checks,
            "master_readonly": readonly,
            "work_writable_bits_cleared": writable_cleared,
            "readiness": "ready" if all(checks.values()) else "not-ready",
        }
        print(f"[{label}] {repo_name} indexed in {time.monotonic() - repo_started:.0f}s "
              f"({payload['repositories'][repo_name]['readiness']})",
              file=sys.stderr, flush=True)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, default=Path(r"C:\r2w"))
    parser.add_argument("--cache-root", type=Path, default=Path(r"C:\upi-r2-cache"))
    parser.add_argument("--output-dir", type=Path, default=Path(r"C:\upi-r2-work\index-output"))
    parser.add_argument("--master-root", type=Path, default=Path(r"C:\upi-r2-snapshots\master"))
    parser.add_argument("--recovery-root", type=Path, default=Path(r"C:\upi-r2-recovery"))
    parser.add_argument("--sealed-root", type=Path, default=Path(r"C:\upi-r2-sealed"))
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--index-timeout", type=float, default=3600)
    parser.add_argument("--validate-timeout", type=float, default=600)
    parser.add_argument("--build-timeout", type=float, default=1800)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args(argv)

    identity = json.loads(args.identity.read_text(encoding="utf-8"))
    repositories = identity["repositories"]
    env = dict(os.environ)
    env.update({
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_NOLOGO": "1",
        "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
        "TZ": "UTC",
    })
    temp_dir = args.cache_root / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    env.update({"TEMP": str(temp_dir), "TMP": str(temp_dir)})

    protected = [REPO_ROOT.resolve(), Path(r"C:\Projects\pmo").resolve(),
                 Path(r"C:\Projects\strategic-game").resolve(),
                 args.master_root.resolve(), args.recovery_root.resolve(),
                 args.sealed_root.resolve()]

    payloads: dict[str, dict[str, Any]] = {}

    def run_lane(item: tuple[str, str]) -> None:
        label, spec = item
        payloads[label] = build_engine_lane(
            label, spec, repositories=repositories, args=args, env=env,
            protected=protected,
        )

    with ThreadPoolExecutor(max_workers=len(ENGINES)) as pool:
        list(pool.map(run_lane, ENGINES.items()))

    report: dict[str, Any] = {
        "schema": "upi-phase33c-r2-index-readiness/1",
        "generated_at": harness.utc_now(),
        "engines": {label: payloads[label] for label in ENGINES},
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "ok": all(
            item["readiness"] == "ready"
            for engine in report["engines"].values()
            for item in engine["repositories"].values()
        ),
        "json_out": str(args.json_out),
        "engines": {
            label: {
                "revision": engine["revision"],
                "repositories": {
                    repo: {
                        "readiness": item["readiness"],
                        "indexed_files": item["index"]["indexed_files"],
                        "indexed_symbols": item["index"]["indexed_symbols"],
                        "indexed_edges": item["index"]["indexed_edges"],
                        "snapshot": item["index"]["snapshot"],
                        "checks": item["checks"],
                    } for repo, item in engine["repositories"].items()
                },
            } for label, engine in report["engines"].items()
        },
    }
    print(json.dumps(summary, indent=2))
    return 0 if summary["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
