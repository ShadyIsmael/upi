#!/usr/bin/env python3
"""Prepare immutable Phase 3.3-C-R2 source snapshots and recovery copies.

Uses the corrected Phase 3.3-A harness copy/materialize safety gates. Creates:

* masters under ``--master-root/<repository>`` (never a harness work/cache dir);
* a separately located recovery copy under ``--recovery-root/<repository>``;
* a canonical source-tree identity excluding VCS/generated/harness metadata;
* stability evidence from a second independent source copy and Git identity
  captured before and after copying.

Both copies are set read-only and verified unwritable afterwards. The source
application repositories are only read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import time
from itertools import combinations
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from benchmarks import phase33a_harness as harness  # noqa: E402

SPECIAL_FILES = {".snapshot-meta.json", ".upi-harness-owned.json"}
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()

# Generated trees are excluded from the snapshot copy, so their Git churn must
# not masquerade as source instability (e.g. UPI task-scope manifests).
_GIT_IGNORED_SEGMENTS = {
    ".git", "node_modules", "bin", "obj", "dist", "build", "coverage",
    "__pycache__", "artifacts", "logs", "tmp", "temp", ".tmp", "TestResults",
    "docs", "documentation",
}


def _status_path_ignored(path: str) -> bool:
    rel = path.replace("\\", "/").strip()
    if not rel:
        return True
    parts = rel.casefold().split("/")
    if any(part in _GIT_IGNORED_SEGMENTS for part in parts):
        return True
    if rel.startswith("tools/upi/") and rel != "tools/upi/upi_config.json":
        return True
    return False


def _filtered_status(text: str) -> str:
    kept = []
    for line in text.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip() if len(line) > 3 else ""
        if path.startswith('"') and path.endswith('"'):
            path = path[1:-1]
        if not _status_path_ignored(path):
            kept.append(line)
    return "\n".join(kept)


def git_state(repo: Path) -> dict[str, Any]:
    status = harness.git(repo, "status", "--porcelain=v1")
    head = harness.git(repo, "rev-parse", "HEAD")
    diff = harness.git(repo, "diff", "HEAD", "--no-color", "--no-ext-diff",
                       "--", ".", ":(exclude)docs/**")
    filtered = _filtered_status(status.stdout) if status.returncode == 0 else ""
    return {
        "head": head.stdout.strip() if head.returncode == 0 else None,
        "status_sha256": harness.sha256_text(filtered) if status.returncode == 0 else None,
        "status_entries": len([line for line in filtered.splitlines() if line.strip()]),
        "diff_head_sha256": harness.sha256_text(diff.stdout) if diff.returncode == 0 else None,
        "dirty": bool(filtered.strip()) if status.returncode == 0 else None,
        "status_sha256_all": harness.sha256_text(status.stdout) if status.returncode == 0 else None,
    }


def diff_snapshots(first: Path, second: Path, *, limit: int = 10) -> dict[str, Any]:
    """List snapshot-eligible files whose content differs between two copies."""
    def index(root: Path) -> dict[str, str]:
        rows: dict[str, str] = {}
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if _skip(rel, exclude_dependencies=True):
                continue
            rows[rel.casefold()] = hashlib.sha256(harness.normalized_bytes(path)).hexdigest()
        return rows

    left = index(first)
    right = index(second)
    changed = [rel for rel in sorted(set(left) & set(right)) if left[rel] != right[rel]]
    return {
        "content_changed": changed[:limit],
        "content_changed_count": len(changed),
        "only_first": sorted(set(left) - set(right))[:limit],
        "only_second": sorted(set(right) - set(left))[:limit],
    }


def _skip(rel: str, *, exclude_dependencies: bool) -> bool:
    if rel in SPECIAL_FILES:
        return True
    if rel == "docs/architecture" or rel.startswith("docs/architecture/"):
        return True
    parts = rel.casefold().split("/")
    if exclude_dependencies and "node_modules" in parts:
        return True
    return False


def tree_identity(root: Path, *, exclude_dependencies: bool) -> dict[str, Any]:
    """Case-stable content identity over repository-relative POSIX paths."""
    rows: list[tuple[str, str, int]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if _skip(rel, exclude_dependencies=exclude_dependencies):
            continue
        rows.append((
            rel.casefold(),
            hashlib.sha256(harness.normalized_bytes(path)).hexdigest(),
            path.stat().st_size,
        ))
    digest = hashlib.sha256()
    for rel, file_sha, size in rows:
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_sha.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(size).encode("utf-8"))
        digest.update(b"\0")
    return {"sha256": digest.hexdigest(), "file_count": len(rows)}


def assert_disjoint(paths: dict[str, Path]) -> list[dict[str, Any]]:
    checks = []
    for (name_a, path_a), (name_b, path_b) in combinations(paths.items(), 2):
        overlap = harness._paths_overlap(path_a.resolve(), path_b.resolve())
        checks.append({"a": name_a, "b": name_b, "overlap": overlap})
        if overlap:
            raise SystemExit(f"path overlap between {name_a}={path_a} and {name_b}={path_b}")
    return checks


def set_readonly(root: Path) -> int:
    changed = 0
    for path in root.rglob("*"):
        if path.is_file():
            os.chmod(path, stat.S_IREAD)
            changed += 1
    return changed


def verify_readonly(root: Path) -> dict[str, Any]:
    writable = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if os.stat(path).st_mode & stat.S_IWRITE:
            writable.append(path.relative_to(root).as_posix())
    if writable:
        raise SystemExit(f"snapshot is still writable: {writable[:5]}")
    sample = next((p for p in root.rglob("*") if p.is_file()), None)
    probe = False
    if sample is not None:
        try:
            with sample.open("ab"):
                pass
        except PermissionError:
            probe = True
    return {"files_checked": sum(1 for p in root.rglob("*") if p.is_file()),
            "writable_files": 0, "write_probe_denied": probe}


def sensitive_scan(root: Path) -> list[str]:
    found = []
    for path in root.rglob("*"):
        if path.is_file() and harness._is_sensitive_file(path.name):
            found.append(path.relative_to(root).as_posix())
    return sorted(found)


def wait_until_stable(repo: Path, *, settle_seconds: float, timeout_seconds: float) -> dict[str, Any]:
    """Block until the working tree is unchanged across a quiet window."""
    deadline = time.time() + timeout_seconds
    previous = git_state(repo)
    stable_since = time.time()
    while time.time() < deadline:
        time.sleep(min(5.0, max(1.0, settle_seconds / 3)))
        current = git_state(repo)
        if current == previous:
            if time.time() - stable_since >= settle_seconds:
                return current
        else:
            previous = current
            stable_since = time.time()
    raise SystemExit(
        f"source repository did not stabilise within {timeout_seconds}s: {repo}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pmo-source", type=Path, default=Path(r"C:\Projects\pmo"))
    parser.add_argument("--sg-source", type=Path, default=Path(r"C:\Projects\strategic-game"))
    parser.add_argument("--master-root", type=Path, default=Path(r"C:\upi-r2-snapshots\master"))
    parser.add_argument("--recovery-root", type=Path, default=Path(r"C:\upi-r2-recovery"))
    parser.add_argument("--work-root", type=Path, default=Path(r"C:\upi-r2-work"))
    parser.add_argument("--sealed-root", type=Path, default=Path(r"C:\upi-r2-sealed"))
    parser.add_argument("--typescript-5-source", type=Path,
                        default=Path(r"C:\Projects\pmo\apps\web-react\node_modules\typescript"))
    parser.add_argument("--settle-seconds", type=float, default=20.0)
    parser.add_argument("--settle-timeout", type=float, default=900.0)
    parser.add_argument("--copy-attempts", type=int, default=4)
    parser.add_argument("--identity-out", type=Path, required=True)
    args = parser.parse_args(argv)

    repositories = {
        "pmo": {"source": args.pmo_source, "extra_excluded_dirs": ["b5bf2e54cb654f7b"]},
        "strategic-game": {"source": args.sg_source, "extra_excluded_dirs": []},
    }

    paths = {
        "upi": REPO_ROOT,
        "master_root": args.master_root,
        "recovery_root": args.recovery_root,
        "work_root": args.work_root,
        "sealed_root": args.sealed_root,
    }
    for name, spec in repositories.items():
        source = spec["source"].resolve()
        if not source.is_dir():
            raise SystemExit(f"source repository missing: {source}")
        paths[f"source_{name}"] = source
    overlap_checks = assert_disjoint(paths)

    protected = [REPO_ROOT, args.pmo_source.resolve(), args.sg_source.resolve(),
                 args.sealed_root.resolve()]
    stability_dir = args.work_root / "stability"
    report: dict[str, Any] = {
        "schema": "upi-phase33c-r2-snapshot-identities/1",
        "engine_repo": str(REPO_ROOT),
        "paths": {key: str(value) for key, value in paths.items()},
        "overlap_checks": overlap_checks,
        "repositories": {},
    }

    for name, spec in repositories.items():
        source = spec["source"].resolve()
        master = args.master_root / name
        recovery = args.recovery_root / name
        cfg_source = (source / "tools" / "upi" / "upi_config.json"
                      if (source / "tools" / "upi" / "upi_config.json").is_file()
                      else source / "upi_config.json")
        if not cfg_source.is_file():
            raise SystemExit(f"required upi_config.json missing in {source}")
        second = stability_dir / name / "repo"
        for attempt in range(1, args.copy_attempts + 1):
            wait_until_stable(source, settle_seconds=args.settle_seconds,
                              timeout_seconds=args.settle_timeout)
            git_before = git_state(source)
            config_before = harness.sha256_file(cfg_source) if cfg_source.is_file() else None

            meta = harness.copy_repository_snapshot(
                name, source, master,
                typescript_5_source=args.typescript_5_source,
                protected_roots=protected,
                extra_excluded_dirs=spec["extra_excluded_dirs"],
            )
            meta_second = harness.copy_repository_snapshot(
                name, source, second,
                typescript_5_source=args.typescript_5_source,
                protected_roots=protected,
                extra_excluded_dirs=spec["extra_excluded_dirs"],
            )
            git_after = git_state(source)
            config_after = harness.sha256_file(cfg_source) if cfg_source.is_file() else None
            stable = (
                meta["source_snapshot_sha256"] == meta_second["source_snapshot_sha256"]
                and git_before == git_after
                and config_before == config_after
            )
            if stable:
                break
            print(
                f"attempt {attempt}/{args.copy_attempts}: source moved during copy for {name}; retrying",
                file=sys.stderr, flush=True,
            )
            harness._cleanup_owned_destination(master, purpose="staged-snapshot",
                                               protected_roots=protected)
            harness._cleanup_owned_destination(second, purpose="staged-snapshot",
                                               protected_roots=protected)
        else:
            raise SystemExit(f"source changed during snapshot for {name} after {args.copy_attempts} attempts")

        source_identity = tree_identity(master, exclude_dependencies=True)
        content_identity = tree_identity(master, exclude_dependencies=False)
        second_identity = tree_identity(second, exclude_dependencies=False)
        if source_identity["sha256"] == EMPTY_SHA256 or source_identity["file_count"] <= 0:
            raise SystemExit(f"empty snapshot for {name}")
        if content_identity != second_identity:
            raise SystemExit(f"second copy differs for {name}")
        if git_before != git_after:
            changed = {key: (git_before[key], git_after[key])
                       for key in git_before if git_before[key] != git_after[key]}
            raise SystemExit(f"source git identity changed during snapshot for {name}: {changed}")
        if config_before != config_after:
            raise SystemExit(f"source config changed during snapshot for {name}")
        leaks = sensitive_scan(master)
        if leaks:
            raise SystemExit(f"sensitive files leaked into snapshot for {name}: {leaks[:5]}")

        readonly_files = set_readonly(master)
        master_readonly = verify_readonly(master)

        harness.materialize_snapshot(master, recovery, protected_roots=protected)
        recovery_source_identity = tree_identity(recovery, exclude_dependencies=True)
        recovery_content_identity = tree_identity(recovery, exclude_dependencies=False)
        if recovery_source_identity != source_identity:
            raise SystemExit(f"recovery source identity differs for {name}")
        if recovery_content_identity != content_identity:
            raise SystemExit(f"recovery content identity differs for {name}")
        readonly_recovery = set_readonly(recovery)
        recovery_readonly = verify_readonly(recovery)

        report["repositories"][name] = {
            "source_path": str(source),
            "master_path": str(master),
            "recovery_path": str(recovery),
            "git": {
                "head": meta.get("git_head"),
                "dirty": meta.get("working_tree_dirty"),
                "status_sha256": meta.get("working_tree_status_sha256"),
                "status_entries": git_before["status_entries"],
                "diff_head_sha256": git_before["diff_head_sha256"],
                "before_after_equal": git_before == git_after,
            },
            "config_sha256": meta.get("config_sha256"),
            "config_before_after_equal": config_before == config_after,
            "harness_source_snapshot_sha256": meta.get("source_snapshot_sha256"),
            "harness_dependency_snapshot_sha256": meta.get("dependency_snapshot_sha256"),
            "harness_file_count": meta.get("file_count"),
            "source_tree_sha256": source_identity["sha256"],
            "source_tree_file_count": source_identity["file_count"],
            "content_tree_sha256": content_identity["sha256"],
            "content_tree_file_count": content_identity["file_count"],
            "app_dir": meta.get("app_dir"),
            "typescript_declared_version": meta.get("typescript_declared_version"),
            "typescript_supplied_version": meta.get("typescript_supplied_version"),
            "skipped_sensitive_entries": meta.get("skipped_sensitive_entries"),
            "skipped_generated_sample": (meta.get("skipped_generated_entries") or [])[:10],
            "extra_excluded_dirs": meta.get("extra_excluded_dirs"),
            "stability": {
                "second_copy_harness_sha256": meta_second.get("source_snapshot_sha256"),
                "second_copy_content_sha256": second_identity["sha256"],
                "source_stable": True,
            },
            "master_readonly": {**master_readonly, "files_marked": readonly_files},
            "recovery_readonly": {**recovery_readonly, "files_marked": readonly_recovery},
            "recovery_matches_master": True,
        }
        # the stability work copy is harness-owned scratch, not evidence
        harness._cleanup_owned_destination(second, purpose="staged-snapshot",
                                           protected_roots=protected)

    args.identity_out.parent.mkdir(parents=True, exist_ok=True)
    args.identity_out.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "ok": True,
        "identity_out": str(args.identity_out),
        "repositories": {
            name: {
                "source_tree_sha256": item["source_tree_sha256"],
                "content_tree_sha256": item["content_tree_sha256"],
                "git_head": item["git"]["head"],
                "file_count": item["source_tree_file_count"],
                "harness_file_count": item["harness_file_count"],
                "config_sha256": item["config_sha256"],
                "master": item["master_path"],
                "recovery": item["recovery_path"],
            } for name, item in report["repositories"].items()
        },
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
