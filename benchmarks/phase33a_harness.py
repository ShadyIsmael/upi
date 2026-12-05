#!/usr/bin/env python3
"""Phase 3.3-A reproducible benchmark infrastructure.

The harness compares two frozen UPI engine revisions over identical application
source snapshots. It is deliberately independent of the router:

* engines are extracted from Git revisions, never from the working tree;
* application repositories are copied to an isolated work area, read-only;
* one verified index is built per compatible engine/repository/configuration;
* every route is a subprocess with an explicit timeout;
* full raw route manifests and per-scenario results are persisted immediately;
* interrupted runs resume from persisted state;
* scoring uses only separately authored labels (``benchmark_scoring``).

It never writes to the application repositories and never substitutes a
synthetic fixture for a real repository. Fixtures require ``--allow-fixture``.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import uuid
import time
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = REPO_ROOT / "benchmarks" / ".cache" / "phase33a"
DEFAULT_OUTPUT = REPO_ROOT / "docs" / "UPI-PHASE3.3-A-EVIDENCE"
SCHEMA = "upi-benchmark-harness/1"

_IGNORED_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "bin", "obj", "dist", "build",
    "coverage", ".next", ".nuxt", "__pycache__", ".venv", "venv", ".idea",
    ".vs", ".turbo", ".cache", ".agents", ".claude", ".gemini", ".opencode",
    "TestResults", "artifacts", "db_backups", "logs", "tmp", "temp", ".tmp",
    "docs", "documentation", ".playwright-mcp", ".vercel", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox",
}

_ENGINE_FILES = (
    "upi.py", "upi.ps1", "execution_flow.py", "execution_graph.py",
    "semantic_cs.py", "semantic_ts.py", "upi_config.json",
)

_EMBEDDED_ENGINE_NAMES = {
    "upi.py", "upi.ps1", "execution_flow.py", "execution_graph.py",
    "semantic_cs.py", "semantic_ts.py",
}

_RESERVED_WINDOWS_NAMES = {
    "con", "prn", "aux", "nul",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
}


def _unsupported_windows_name(name: str) -> bool:
    """Return True for names Windows cannot store as ordinary files."""
    stem = name.split(".", 1)[0].casefold()
    return stem in _RESERVED_WINDOWS_NAMES or name.rstrip(" .") != name


OWNERSHIP_MARKER = ".upi-harness-owned.json"


def _norm_abs(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path.absolute()


def _path_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(_norm_abs(path))))


def _is_same_or_inside(candidate: Path, root: Path) -> bool:
    candidate_key = _path_key(candidate)
    root_key = _path_key(root)
    if candidate_key == root_key:
        return True
    root_prefix = root_key.rstrip("\\/") + os.sep
    return candidate_key.startswith(root_prefix)


def _paths_overlap(a: Path, b: Path) -> bool:
    return _is_same_or_inside(a, b) or _is_same_or_inside(b, a)


def _write_ownership_marker(root: Path, *, purpose: str, source: str | None = None) -> None:
    payload = {
        "schema": "upi-phase33a-owned-dir/1",
        "purpose": purpose,
        "created_at": utc_now(),
        "source": source,
    }
    root.mkdir(parents=True, exist_ok=True)
    marker = root / OWNERSHIP_MARKER
    if marker.exists():
        # A materialized copy of a read-only master inherits the read-only
        # attribute; the marker belongs to the copy, not the frozen source.
        os.chmod(marker, stat.S_IWRITE)
    marker.write_text(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _read_ownership_marker(root: Path) -> dict | None:
    path = root / OWNERSHIP_MARKER
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _assert_safe_copy_paths(
    source: Path,
    destination: Path,
    *,
    protected_roots: Iterable[Path] = (),
    purpose: str,
) -> None:
    src = _norm_abs(source)
    dst = _norm_abs(destination)
    if _paths_overlap(src, dst):
        raise SystemExit(
            f"refusing unsafe {purpose}: source and destination overlap: source={src} destination={dst}"
        )
    for root in protected_roots:
        if not root:
            continue
        root_path = Path(root)
        if _is_same_or_inside(dst, root_path):
            raise SystemExit(
                f"refusing unsafe {purpose}: destination is inside protected root: destination={dst} protected_root={_norm_abs(root_path)}"
            )


def _rmtree_owned(path: Path) -> None:
    """Remove a harness-owned tree, including read-only copies of a master."""
    def _onerror(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            raise
    shutil.rmtree(path, onerror=_onerror)


def _verify_owned_destination(destination: Path, *, purpose: str) -> None:
    marker = _read_ownership_marker(destination)
    if marker is None:
        raise SystemExit(
            f"refusing to clean unowned destination for {purpose}: {destination} (missing {OWNERSHIP_MARKER})"
        )
    if marker.get("purpose") not in {purpose, "materialized-snapshot", "staged-snapshot"}:
        raise SystemExit(
            f"refusing to clean destination with unexpected ownership purpose for {purpose}: {destination}"
        )


def _cleanup_owned_destination(destination: Path, *, purpose: str, protected_roots: Iterable[Path] = ()) -> None:
    if not destination.exists():
        return
    # never clean protected roots
    for root in protected_roots:
        if root and _is_same_or_inside(destination, Path(root)):
            raise SystemExit(
                f"refusing to clean protected destination for {purpose}: destination={_norm_abs(destination)} protected_root={_norm_abs(Path(root))}"
            )
    _verify_owned_destination(destination, purpose=purpose)
    _rmtree_owned(destination)


def _atomic_publish_directory(prepared: Path, destination: Path, *, purpose: str, protected_roots: Iterable[Path] = ()) -> None:
    for root in protected_roots:
        if root and _is_same_or_inside(destination, Path(root)):
            raise SystemExit(
                f"refusing to publish into protected destination for {purpose}: destination={_norm_abs(destination)} protected_root={_norm_abs(Path(root))}"
            )
    if destination.exists():
        marker = _read_ownership_marker(destination)
        if marker is None:
            # Allow replacing only an empty, non-protected leftover directory.
            try:
                entries = list(destination.iterdir())
            except OSError:
                entries = [object()]
            if entries:
                raise SystemExit(
                    f"refusing to replace unowned non-empty destination for {purpose}: {destination}"
                )
            destination.rmdir()
        else:
            _rmtree_owned(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(str(prepared), str(destination))



def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalized_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(normalized_bytes(path))


def sha256_text(text: str) -> str:
    return sha256_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def tree_sha256(root: Path, *, exclude_prefixes: Iterable[str] = ()) -> str:
    digest = hashlib.sha256()
    excludes = tuple(exclude_prefixes)
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix()
        if any(rel == prefix or rel.startswith(prefix.rstrip("/") + "/") for prefix in excludes):
            continue
        digest.update(rel.casefold().encode("utf-8"))
        digest.update(b"\0")
        digest.update(normalized_bytes(path))
        digest.update(b"\0")
    return digest.hexdigest()


# Harness-owned metadata files carry per-copy timestamps and must never enter a
# content identity, otherwise identical source trees hash differently.
SNAPSHOT_METADATA_FILES = (".upi-harness-owned.json", ".snapshot-meta.json")


def snapshot_tree_sha256(root: Path) -> str:
    """Deterministic content identity for a snapshot or materialized work repo."""
    return tree_sha256(
        root,
        exclude_prefixes=("docs/architecture", "node_modules", *SNAPSHOT_METADATA_FILES),
    )


def json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def json_read(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def safe_key(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "item"


def run_command(
    command: list[str],
    *,
    cwd: Path,
    timeout: float,
    log_path: Path,
    env: dict[str, str] | None = None,
    label: str = "command",
) -> dict[str, Any]:
    """Run one subprocess with an explicit timeout and a persistent log."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    record: dict[str, Any] = {
        "label": label,
        "command": command,
        "cwd": str(cwd),
        "timeout_seconds": timeout,
        "started_at": utc_now(),
    }
    try:
        proc = subprocess.run(
            command, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, env=env,
        )
        elapsed = time.perf_counter() - started
        record.update({
            "completed": True,
            "timed_out": False,
            "exit_code": proc.returncode,
            "seconds": round(elapsed, 4),
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        })
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - started
        record.update({
            "completed": False,
            "timed_out": True,
            "exit_code": None,
            "seconds": round(elapsed, 4),
            "stdout": _decode_timeout(exc.stdout),
            "stderr": _decode_timeout(exc.stderr),
        })
    except OSError as exc:
        elapsed = time.perf_counter() - started
        record.update({
            "completed": False,
            "timed_out": False,
            "exit_code": None,
            "seconds": round(elapsed, 4),
            "stdout": "",
            "stderr": f"{type(exc).__name__}: {exc}",
        })
    log_path.write_text(
        "\n".join([
            f"label: {record['label']}",
            f"started_at: {record['started_at']}",
            f"cwd: {record['cwd']}",
            f"timeout_seconds: {record['timeout_seconds']}",
            f"command: {json.dumps(record['command'])}",
            f"exit_code: {record['exit_code']}",
            f"timed_out: {record['timed_out']}",
            f"seconds: {record['seconds']}",
            "",
            "=== stdout ===",
            record["stdout"] or "",
            "",
            "=== stderr ===",
            record["stderr"] or "",
        ]),
        encoding="utf-8",
    )
    return record


def _decode_timeout(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def parse_json_output(record: dict[str, Any]) -> dict[str, Any] | None:
    text = (record.get("stdout") or "").strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            return None
        try:
            payload, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError:
            return None
    return payload if isinstance(payload, dict) else None


def find_python(explicit: str | None) -> str:
    candidates = [explicit, os.environ.get("UPI_PYTHON")]
    codex = (
        Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime"
        / "dependencies" / "python" / "python.exe"
    )
    candidates.append(str(codex))
    for name in ("python3", "python"):
        candidates.append(shutil.which(name))
    for candidate in candidates:
        if not candidate:
            continue
        if "\\WindowsApps\\" in candidate:
            continue
        try:
            proc = subprocess.run(
                [candidate, "--version"], capture_output=True, text=True, timeout=20
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if proc.returncode == 0 and re.search(r"Python\s+3\.(1[0-9]|[2-9][0-9])", proc.stdout):
            return candidate
    raise SystemExit(
        "UPI requires Python 3.10+. Pass --python or set UPI_PYTHON."
    )


def git(repo: Path, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )


def resolve_revision(rev: str) -> str:
    proc = git(REPO_ROOT, "rev-parse", "--verify", f"{rev}^{{commit}}")
    if proc.returncode != 0:
        raise SystemExit(f"cannot resolve engine revision {rev!r}: {proc.stderr.strip()}")
    return proc.stdout.strip()


def extract_engine(spec: str, cache_root: Path) -> dict[str, Any]:
    """Return an isolated engine directory for ``revision`` or ``dir:<path>``."""
    if spec.startswith("dir:"):
        directory = Path(spec[4:]).resolve()
        if not (directory / "upi.py").is_file():
            raise SystemExit(f"engine directory has no upi.py: {directory}")
        revision = "worktree"
        engine_dir = directory
        archive_sha = None
    else:
        revision = resolve_revision(spec)
        engine_dir = cache_root / "engines" / revision
        upi = engine_dir / "upi.py"
        if not upi.is_file():
            engine_dir.mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "archive", "--format=tar", revision],
                capture_output=True, timeout=300,
            )
            if proc.returncode != 0:
                raise SystemExit(
                    f"git archive failed for {revision}: "
                    f"{proc.stderr.decode('utf-8', 'replace')}"
                )
            archive_bytes = proc.stdout
            with tarfile.open(fileobj=BytesIO(archive_bytes), mode="r:") as archive:
                for member in archive.getmembers():
                    target = (engine_dir / member.name).resolve()
                    if not str(target).startswith(str(engine_dir.resolve()) + os.sep):
                        raise SystemExit(f"unsafe archive member: {member.name}")
                try:
                    archive.extractall(engine_dir, filter="data")
                except TypeError:  # Python < 3.12
                    archive.extractall(engine_dir)
        else:
            proc = subprocess.run(
                ["git", "-C", str(REPO_ROOT), "archive", "--format=tar", revision],
                capture_output=True, timeout=300, check=True,
            )
            archive_bytes = proc.stdout
        archive_sha = sha256_bytes(archive_bytes)
        tracked = git(REPO_ROOT, "show", f"{revision}:upi.py")
        if tracked.returncode != 0 or sha256_text(tracked.stdout) != sha256_file(engine_dir / "upi.py"):
            raise SystemExit(f"extracted upi.py does not match revision {revision}")

    digest = hashlib.sha256()
    required = [engine_dir / name for name in _ENGINE_FILES]
    semantic = engine_dir / "semantic"
    if semantic.is_dir():
        required.extend(sorted(
            p for p in semantic.rglob("*")
            if p.is_file()
            and not any(part in {"bin", "obj"} for part in p.relative_to(engine_dir).parts)
        ))
    config_schema = engine_dir / "config" / "upi_config.schema.json"
    if config_schema.is_file():
        required.append(config_schema)
    for path in sorted(required):
        if path.is_file():
            digest.update(path.relative_to(engine_dir).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(normalized_bytes(path))
            digest.update(b"\0")
    return {
        "spec": spec,
        "revision": revision,
        "directory": str(engine_dir),
        "fingerprint": digest.hexdigest(),
        "archive_sha256": archive_sha,
        "upi_py_sha256": sha256_file(engine_dir / "upi.py") if (engine_dir / "upi.py").is_file() else None,
        "engine_version": _engine_version(engine_dir),
    }


def _engine_version(engine_dir: Path) -> str | None:
    try:
        text = (engine_dir / "upi.py").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = re.search(r'ENGINE_VERSION\s*=\s*["\']([^"\']+)["\']', text)
    if not match:
        match = re.search(r'engine_version["\']?\s*[:=]\s*["\']([^"\']+)["\']', text)
    return match.group(1) if match else None


def _copy_ignore(directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        path = Path(directory) / name
        if path.is_symlink():
            ignored.add(name)
        elif name in _IGNORED_DIRS:
            ignored.add(name)
        elif name.startswith(".upi-") or name in {".DS_Store", "Thumbs.db"}:
            ignored.add(name)
    return ignored


# Snapshot hygiene policy (documented in the Phase 3.3-C-R2 report):
# credential-bearing files never enter a benchmark snapshot, and generated
# archive duplicates are skipped because they are not indexable source.
_SENSITIVE_FILE_NAMES = {
    ".env", ".npmrc", ".pypirc", "secrets.json", "credentials.json",
    "service-account.json",
}
_SENSITIVE_FILE_SUFFIXES = (".pfx", ".snk", ".pem", ".key")
_SENSITIVE_FILE_PREFIXES = ("id_rsa", "id_ed25519", "id_ecdsa")
_ENV_TEMPLATE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".md")
_GENERATED_ARCHIVE_SUFFIXES = (".zip",)


def _is_sensitive_file(name: str) -> bool:
    lower = name.casefold()
    if lower.startswith(".env."):
        return not lower.endswith(_ENV_TEMPLATE_SUFFIXES)
    if lower == ".env":
        return True
    if lower in _SENSITIVE_FILE_NAMES:
        return True
    if lower.startswith("appsettings.") and lower.endswith(".local.json"):
        return True
    if lower.startswith(_SENSITIVE_FILE_PREFIXES):
        return True
    return lower.endswith(_SENSITIVE_FILE_SUFFIXES)


def _is_generated_archive(name: str) -> bool:
    return name.casefold().endswith(_GENERATED_ARCHIVE_SUFFIXES)


def _find_typescript_package(repo: Path) -> tuple[Path | None, Path | None]:
    """Return (tsconfig parent, typescript package) for the nearest app program.

    The scan is depth-limited and prunes generated directories, so it never
    descends into a potentially enormous ``node_modules`` tree.
    """
    candidates: list[tuple[int, Path, Path]] = []
    for current, dirs, files in os.walk(repo, followlinks=False):
        current_path = Path(current)
        try:
            depth = len(current_path.relative_to(repo).parts)
        except ValueError:
            continue
        dirs[:] = sorted(
            name for name in dirs
            if name not in _IGNORED_DIRS and not name.startswith(".upi-")
        )
        if depth > 3:
            dirs[:] = []
            continue
        for name in ("tsconfig.app.json", "tsconfig.json"):
            if name not in files:
                continue
            parent = current_path
            package = parent / "node_modules" / "typescript"
            if (package / "package.json").is_file():
                priority = 0 if name == "tsconfig.app.json" else 1
                candidates.append((priority, parent, package))
    if not candidates:
        return None, None
    candidates.sort(key=lambda item: (item[0], len(item[1].relative_to(repo).parts)))
    _, parent, package = candidates[0]
    return parent, package


def _typescript_version(package: Path) -> str | None:
    payload = json_read(package / "package.json", {}) or {}
    return payload.get("version")


def materialize_snapshot(
    staged: Path,
    destination: Path,
    *,
    protected_roots: Iterable[Path] = (),
) -> None:
    """Copy a staged source snapshot verbatim so every engine sees identical bytes."""
    if not staged.is_dir():
        raise SystemExit(f"staged snapshot is missing: {staged}")
    _assert_safe_copy_paths(staged, destination, protected_roots=protected_roots, purpose="materialize-snapshot")
    temp_dir = destination.parent / f".tmp-{destination.name}-{uuid.uuid4().hex}"
    if temp_dir.exists():
        _rmtree_owned(temp_dir)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(staged, temp_dir)
    _write_ownership_marker(temp_dir, purpose="materialized-snapshot", source=str(staged))
    _atomic_publish_directory(temp_dir, destination, purpose="materialized-snapshot", protected_roots=protected_roots)


def copy_repository_snapshot(
    repository: str,
    source: Path,
    destination: Path,
    *,
    typescript_5_source: Path | None,
    protected_roots: Iterable[Path] = (),
    extra_excluded_dirs: Iterable[str] = (),
) -> dict[str, Any]:
    """Copy an application source snapshot, excluding generated state, engines,
    credential-bearing files and generated archive duplicates."""
    if not source.is_dir():
        raise SystemExit(f"repository does not exist: {source}")
    _assert_safe_copy_paths(source, destination, protected_roots=protected_roots, purpose="copy-repository-snapshot")
    temp_dir = destination.parent / f".tmp-{destination.name}-{uuid.uuid4().hex}"
    if temp_dir.exists():
        _rmtree_owned(temp_dir)
    temp_dir.mkdir(parents=True)
    _write_ownership_marker(temp_dir, purpose="staged-snapshot", source=str(source))
    destination_work = temp_dir

    source_config_path = (
        source / "tools" / "upi" / "upi_config.json"
        if (source / "tools" / "upi" / "upi_config.json").is_file()
        else source / "upi_config.json"
    )
    source_config = json_read(source_config_path, {}) if source_config_path.is_file() else {}
    configured_exclusions = {
        str(name).casefold() for name in (source_config or {}).get("excluded_directories", [])
    }
    configured_exclusions.update(str(name).casefold() for name in extra_excluded_dirs)
    ignored_dirs = _IGNORED_DIRS | configured_exclusions

    skipped_engine_files: list[str] = []
    skipped_generated: list[str] = []
    skipped_sensitive: list[str] = []
    copied = 0
    for current, dirs, files in os.walk(source, followlinks=False):
        current_path = Path(current)
        rel_dir = current_path.relative_to(source)
        keep_dirs = []
        for name in dirs:
            child = current_path / name
            rel = (rel_dir / name).as_posix()
            if child.is_symlink() or name.casefold() in ignored_dirs:
                skipped_generated.append(rel)
                continue
            keep_dirs.append(name)
        dirs[:] = sorted(keep_dirs)
        for name in sorted(files):
            child = current_path / name
            rel = (rel_dir / name).as_posix()
            if _unsupported_windows_name(name):
                skipped_generated.append(f"{rel} (reserved-windows-name)")
                continue
            if child.is_symlink():
                skipped_generated.append(rel)
                continue
            if _is_sensitive_file(name):
                skipped_sensitive.append(rel)
                continue
            if _is_generated_archive(name):
                skipped_generated.append(rel)
                continue
            if rel.startswith("docs/architecture/"):
                skipped_generated.append(rel)
                continue
            if rel.startswith("tools/upi/"):
                if name != "upi_config.json":
                    skipped_engine_files.append(rel)
                    continue
            target = destination_work / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(child, target)
            copied += 1

    ts_parent, ts_package = _find_typescript_package(source)
    declared_version = _typescript_version(ts_package) if ts_package else None
    supplied_package: Path | None = None
    supplied_version: str | None = None
    typescript_source: str | None = None
    if ts_parent is not None:
        if declared_version and declared_version.startswith("5."):
            supplied_package = ts_package
            typescript_source = "repository"
        elif typescript_5_source and (typescript_5_source / "package.json").is_file():
            supplied_package = typescript_5_source
            typescript_source = "harness-typescript-5"
        if supplied_package:
            target_package = (
                destination_work / ts_parent.relative_to(source) / "node_modules" / "typescript"
            )
            if target_package.exists():
                shutil.rmtree(target_package)
            shutil.copytree(supplied_package, target_package)
            supplied_version = _typescript_version(target_package)

    app_dir = ts_parent.relative_to(source).as_posix() if ts_parent else None
    config_path = source / "tools" / "upi" / "upi_config.json"
    if config_path.is_file():
        shutil.copyfile(config_path, destination_work / "tools" / "upi" / "upi_config.json")
    elif (source / "upi_config.json").is_file():
        shutil.copyfile(source / "upi_config.json", destination_work / "upi_config.json")

    source_hash = snapshot_tree_sha256(destination_work)
    dependency_hash = tree_sha256(destination_work / "node_modules") if (destination_work / "node_modules").is_dir() else None
    if ts_parent is not None and (destination_work / ts_parent.relative_to(source) / "node_modules").is_dir():
        dependency_hash = tree_sha256(destination_work / ts_parent.relative_to(source) / "node_modules")

    status = git(source, "status", "--porcelain=v1")
    head = git(source, "rev-parse", "HEAD")
    # copy-and-verify before publication
    if not source_hash or source_hash == sha256_bytes(b""):
        raise SystemExit(f"refusing to publish empty source snapshot for {repository}")
    meta = {
        "repository": repository,
        "source_path": str(source),
        "isolated_path": str(destination),
        "git_head": head.stdout.strip() if head.returncode == 0 else None,
        "working_tree_status_sha256": sha256_text(status.stdout) if status.returncode == 0 else None,
        "working_tree_dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
        "source_snapshot_sha256": source_hash,
        "dependency_snapshot_sha256": dependency_hash,
        "file_count": copied,
        "app_dir": app_dir,
        "typescript_declared_version": declared_version,
        "typescript_supplied_version": supplied_version,
        "typescript_source": typescript_source,
        "skipped_embedded_engine_files": sorted(skipped_engine_files),
        "skipped_generated_entries": sorted(skipped_generated)[:200],
        "skipped_sensitive_entries": sorted(skipped_sensitive),
        "extra_excluded_dirs": sorted(str(name) for name in extra_excluded_dirs),
        "config_sha256": sha256_file(destination_work / "tools" / "upi" / "upi_config.json")
        if (destination_work / "tools" / "upi" / "upi_config.json").is_file()
        else sha256_file(destination_work / "upi_config.json")
        if (destination_work / "upi_config.json").is_file()
        else None,
    }
    (destination_work / ".snapshot-meta.json").write_text(
        json.dumps(meta, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _atomic_publish_directory(destination_work, destination, purpose="staged-snapshot", protected_roots=protected_roots)
    return meta
def provider_conditions(
    python: str, engine: dict[str, Any], repo_meta: dict[str, Any], env: dict[str, str]
) -> dict[str, Any]:
    dotnet = shutil.which("dotnet")
    node = shutil.which("node")
    dotnet_version = None
    node_version = None
    if dotnet:
        try:
            dotnet_version = subprocess.run(
                [dotnet, "--version"], capture_output=True, text=True, timeout=30
            ).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    if node:
        try:
            node_version = subprocess.run(
                [node, "--version"], capture_output=True, text=True, timeout=30
            ).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    nuget = env.get("NUGET_PACKAGES") or str(Path.home() / ".nuget" / "packages")
    return {
        "python": python,
        "python_version": platform.python_version(),
        "dotnet": dotnet,
        "dotnet_version": dotnet_version,
        "node": node,
        "node_version": node_version,
        "typescript_declared": repo_meta.get("typescript_declared_version"),
        "typescript_supplied": repo_meta.get("typescript_supplied_version"),
        "typescript_source": repo_meta.get("typescript_source"),
        "nuget_packages": nuget,
        "engine_fingerprint": engine["fingerprint"],
        "config_sha256": repo_meta.get("config_sha256"),
        "source_snapshot_sha256": repo_meta.get("source_snapshot_sha256"),
    }


def build_csharp_analyzer(
    engine: dict[str, Any], *, timeout: float, log_dir: Path, env: dict[str, str]
) -> dict[str, Any]:
    project = Path(engine["directory"]) / "semantic" / "csharp" / "UpiSemantic.csproj"
    if not project.is_file():
        return {"present": False, "built": False, "detail": "analyzer project missing"}
    record = run_command(
        [shutil.which("dotnet") or "dotnet", "build", str(project), "-c", "Release", "--nologo"],
        cwd=project.parent, timeout=timeout,
        log_path=log_dir / "csharp-analyzer-build.log", env=env,
        label="csharp-analyzer-build",
    )
    dll = project.parent / "bin" / "Release" / "net10.0" / "upi-semantic-cs.dll"
    return {
        "present": True,
        "built": dll.is_file(),
        "dll": str(dll) if dll.is_file() else None,
        "exit_code": record.get("exit_code"),
        "timed_out": record.get("timed_out"),
        "seconds": record.get("seconds"),
        "log": str(log_dir / "csharp-analyzer-build.log"),
    }


def index_key(conditions: dict[str, Any]) -> str:
    return sha256_text(json.dumps(conditions, sort_keys=True, ensure_ascii=False))


def _parse_snapshot(index_root: Path) -> str | None:
    current = json_read(index_root / "CURRENT.json", {}) or {}
    return current.get("snapshot")


def _copy_index(source: Path, destination: Path) -> None:
    if destination.exists():
        _rmtree_owned(destination)
    shutil.copytree(source, destination)


def _jsonl_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def align_snapshot_mtimes(index_root: Path, work_repo: Path) -> dict[str, Any]:
    """Align isolated source mtimes with the verified index so reuse is warm.

    The index is content-addressed and validated against the source snapshot hash
    before this runs. Copying a snapshot does not preserve its original mtimes,
    and the router treats an mtime difference as a changed file even when the
    content is identical. Aligning only after the cache key matched keeps index
    reuse genuinely warm instead of silently re-parsing every file.
    """
    current = json_read(index_root / "CURRENT.json", {}) or {}
    snapshot = current.get("snapshot")
    if not snapshot:
        return {"aligned": 0, "missing": 0, "reason": "no-active-snapshot"}
    rows = _jsonl_rows(
        index_root / "snapshots" / snapshot / "indexes" / "files.jsonl"
    )
    aligned = 0
    missing = 0
    errors: list[str] = []
    for row in rows:
        rel = row.get("path")
        mtime_ns = row.get("mtime_ns")
        if not isinstance(rel, str) or not isinstance(mtime_ns, int):
            continue
        path = work_repo / rel
        if not path.is_file():
            missing += 1
            continue
        try:
            os.utime(path, ns=(mtime_ns, mtime_ns))
            aligned += 1
        except OSError as error:
            errors.append(f"{rel}: {error}")
    return {
        "aligned": aligned,
        "missing": missing,
        "errors": errors[:20],
        "snapshot": snapshot,
    }


def ensure_index(
    *,
    engine: dict[str, Any],
    repository: str,
    work_repo: Path,
    cache_root: Path,
    output_dir: Path,
    python: str,
    env: dict[str, str],
    conditions: dict[str, Any],
    index_timeout: float,
    validate_timeout: float,
    resume: bool,
) -> dict[str, Any]:
    key = index_key(conditions)
    cache_dir = cache_root / "indexes" / safe_key(engine["revision"]) / safe_key(repository) / key
    cache_index = cache_dir / "index"
    cache_meta = cache_dir / "meta.json"
    docs = work_repo / "docs" / "architecture"
    log_dir = output_dir / "logs" / safe_key(engine["revision"]) / safe_key(repository)
    log_dir.mkdir(parents=True, exist_ok=True)

    if resume and cache_meta.is_file() and cache_index.is_dir():
        meta = json_read(cache_meta, {}) or {}
        if meta.get("status") == "ok":
            started = time.perf_counter()
            _copy_index(cache_index, docs)
            copy_seconds = time.perf_counter() - started
            alignment = align_snapshot_mtimes(docs, work_repo)
            validate = run_command(
                [python, str(Path(engine["directory"]) / "upi.py"), "validate", "--root", str(work_repo)],
                cwd=Path(engine["directory"]), timeout=validate_timeout,
                log_path=log_dir / "index-reuse-validate.log", env=env,
                label="index-reuse-validate",
            )
            payload = parse_json_output(validate) or {}
            structural = (payload.get("structural_integrity") or {}).get("ok")
            if structural is None:
                structural = payload.get("ok") is True
            if structural:
                return {
                    **meta,
                    "reused": True,
                    "cache_key": key,
                    "cache_dir": str(cache_dir),
                    "index_reuse_seconds": round(copy_seconds, 4),
                    "reuse_validate_seconds": validate.get("seconds"),
                    "reuse_validate_exit_code": validate.get("exit_code"),
                    "reuse_validate_ok": True,
                    "mtime_alignment": alignment,
                }

    started = time.perf_counter()
    init = run_command(
        [python, str(Path(engine["directory"]) / "upi.py"), "init", "--root", str(work_repo)],
        cwd=Path(engine["directory"]), timeout=index_timeout,
        log_path=log_dir / "index-init.log", env=env, label="index-init",
    )
    init_seconds = time.perf_counter() - started
    payload = parse_json_output(init) or {}
    if init.get("timed_out"):
        return {
            "status": "index-timeout",
            "cache_key": key,
            "reused": False,
            "init_seconds": round(init_seconds, 4),
            "timeout_seconds": index_timeout,
            "log": str(log_dir / "index-init.log"),
        }
    if init.get("exit_code") not in (0, None) or not docs.is_dir():
        return {
            "status": "index-failed",
            "cache_key": key,
            "reused": False,
            "init_seconds": round(init_seconds, 4),
            "exit_code": init.get("exit_code"),
            "log": str(log_dir / "index-init.log"),
            "stdout_tail": (init.get("stdout") or "")[-2000:],
            "stderr_tail": (init.get("stderr") or "")[-2000:],
        }

    validate = run_command(
        [python, str(Path(engine["directory"]) / "upi.py"), "validate", "--root", str(work_repo)],
        cwd=Path(engine["directory"]), timeout=validate_timeout,
        log_path=log_dir / "index-validate.log", env=env, label="index-validate",
    )
    validate_payload = parse_json_output(validate) or {}
    structural = (validate_payload.get("structural_integrity") or {}).get("ok")
    if structural is None:
        structural = validate_payload.get("ok") is True
    snapshot = _parse_snapshot(docs)
    meta = {
        "status": "ok" if structural else "index-invalid",
        "engine_revision": engine["revision"],
        "engine_fingerprint": engine["fingerprint"],
        "repository": repository,
        "cache_key": key,
        "source_snapshot_sha256": conditions.get("source_snapshot_sha256"),
        "config_sha256": conditions.get("config_sha256"),
        "provider_conditions_sha256": sha256_text(json.dumps(conditions, sort_keys=True)),
        "snapshot": snapshot,
        "created_at": utc_now(),
        "init_seconds": round(init_seconds, 4),
        "validate_seconds": validate.get("seconds"),
        "validate_exit_code": validate.get("exit_code"),
        "structural_integrity": validate_payload.get("structural_integrity"),
        "warnings": validate_payload.get("warnings"),
        "errors": validate_payload.get("errors"),
        "indexed_files": (payload.get("manifest") or {}).get("files"),
        "indexed_symbols": (payload.get("manifest") or {}).get("symbols"),
        "indexed_edges": (payload.get("manifest") or {}).get("edges"),
        "reused": False,
        "index_init_log": str(log_dir / "index-init.log"),
        "index_validate_log": str(log_dir / "index-validate.log"),
    }
    if structural:
        cache_dir.mkdir(parents=True, exist_ok=True)
        _copy_index(docs, cache_index)
        json_dump(cache_meta, meta)
    return meta


def run_status(
    *, engine: dict[str, Any], work_repo: Path, python: str, env: dict[str, str],
    timeout: float, log_path: Path,
) -> dict[str, Any] | None:
    record = run_command(
        [python, str(Path(engine["directory"]) / "upi.py"), "status", "--root", str(work_repo)],
        cwd=Path(engine["directory"]), timeout=timeout, log_path=log_path,
        env=env, label="provider-status",
    )
    return parse_json_output(record), record


def _index_snapshot_dir(docs: Path) -> Path | None:
    snapshot = _parse_snapshot(docs)
    if not snapshot:
        return None
    candidate = docs / "snapshots" / snapshot
    return candidate if candidate.is_dir() else None


def enrich_route(route: dict[str, Any], docs: Path) -> dict[str, Any]:
    """Add qualified symbol identities and the manifest's own directed hops.

    Hop evidence is restricted to relationships the route itself emitted in
    ``handoff.integration_dependencies``. Index edges between two selected
    files are never promoted to observed hops: selecting both endpoints does
    not prove the route retrieved the relationship.
    """
    enriched = json.loads(json.dumps(route))
    emitted: list[dict[str, Any]] = []
    handoff = enriched.get("handoff")
    if isinstance(handoff, dict):
        for item in handoff.get("integration_dependencies") or []:
            if not isinstance(item, dict) or item.get("from") is None or item.get("to") is None:
                continue
            emitted.append({
                "from": item.get("from"),
                "to": item.get("to"),
                "relation": item.get("relation"),
                "confidence": item.get("confidence"),
                "evidence": item.get("evidence"),
                "source": "handoff.integration_dependencies",
            })
    enriched["observed_execution_hops"] = emitted
    enriched["observed_execution_hops_source"] = "handoff.integration_dependencies"
    snapshot = _index_snapshot_dir(docs)
    if not snapshot:
        return enriched
    indexes = snapshot / "indexes"

    symbols_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for name in ("semantic_symbols.jsonl", "symbols.jsonl"):
        path = indexes / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            file_key = str(record.get("file", "")).replace("\\", "/").casefold()
            symbol_name = str(record.get("name", ""))
            if not file_key or not symbol_name:
                continue
            symbols_by_key.setdefault((file_key, symbol_name.casefold()), []).append(record)
    for entry in enriched.get("selected_files") or []:
        path = str(entry.get("path", "")).replace("\\", "/").casefold()
        for symbol in entry.get("symbols") or []:
            if not isinstance(symbol, dict) or symbol.get("qualified_name"):
                continue
            name = str(symbol.get("name", ""))
            line = symbol.get("line")
            candidates = symbols_by_key.get((path, name.casefold()), [])
            chosen = None
            for record in candidates:
                start = record.get("start_line")
                end = record.get("end_line")
                if line is None or (isinstance(start, int) and isinstance(end, int)
                                    and int(start) <= int(line) <= int(end)):
                    chosen = record
                    if record.get("fqname"):
                        break
            if chosen and chosen.get("fqname"):
                symbol["qualified_name"] = chosen["fqname"]
    return enriched


def _docs_hash(docs: Path) -> str | None:
    if not docs.is_dir():
        return None
    return tree_sha256(docs)


def scenario_result_path(output_dir: Path, engine_key: str, repo: str, scenario_id: str) -> Path:
    return output_dir / "results" / engine_key / safe_key(repo) / f"{safe_key(scenario_id)}.json"


def run_route(
    *,
    engine: dict[str, Any],
    repository: str,
    work_repo: Path,
    scenario: dict[str, Any],
    mandate: dict[str, Any],
    python: str,
    env: dict[str, str],
    timeout: float,
    output_dir: Path,
    tag: str = "",
) -> dict[str, Any]:
    engine_key = safe_key(engine["revision"])
    repo_key = safe_key(repository)
    sid = safe_key(scenario["id"])
    suffix = safe_key(tag) if tag else ""
    raw_dir = output_dir / "raw" / engine_key / repo_key
    raw_path = raw_dir / f"{sid}{suffix}.json"
    log_path = output_dir / "logs" / engine_key / repo_key / f"route-{sid}{suffix}.log"
    persist = not tag
    budget = int(scenario.get("budget") or mandate.get("budget") or 16000)
    docs = work_repo / "docs" / "architecture"
    before = _docs_hash(docs)
    record = run_command(
        [
            python, str(Path(engine["directory"]) / "upi.py"), "route",
            "--task", str(scenario["task"]), "--budget", str(budget), "--no-write",
            "--root", str(work_repo),
        ],
        cwd=Path(engine["directory"]), timeout=timeout, log_path=log_path,
        env=env, label=f"route:{scenario['id']}",
    )
    after = _docs_hash(docs)
    route = parse_json_output(record)
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "engine": engine["revision"],
        "engine_fingerprint": engine["fingerprint"],
        "repository": repository,
        "scenario_id": scenario["id"],
        "task": scenario["task"],
        "budget": budget,
        "status": "ok",
        "route_seconds": record.get("seconds"),
        "timeout_seconds": timeout,
        "timed_out": record.get("timed_out"),
        "exit_code": record.get("exit_code"),
        "log": str(log_path),
        "raw_manifest": str(raw_path),
        "index_updated": route.get("index_updated") if route else None,
        "index_snapshot": route.get("snapshot") if route else None,
        "index_docs_sha256_before": before,
        "index_docs_sha256_after": after,
        "index_reused_during_route": bool(before and after and before == after),
        "created_at": utc_now(),
    }
    if record.get("timed_out"):
        result.update({"status": "route-timeout", "score_available": False})
        if persist:
            json_dump(scenario_result_path(output_dir, engine_key, repository, scenario["id"]), result)
        return result
    if record.get("exit_code") not in (0, None) or route is None:
        result.update({
            "status": "route-failed",
            "score_available": False,
            "stdout_tail": (record.get("stdout") or "")[-2000:],
            "stderr_tail": (record.get("stderr") or "")[-2000:],
        })
        if persist:
            json_dump(scenario_result_path(output_dir, engine_key, repository, scenario["id"]), result)
        return result

    json_dump(raw_path, route)
    result["raw_manifest_sha256"] = sha256_file(raw_path)
    module = _load_scoring()
    result["budget"] = module.budget_result(route, budget)
    if scenario.get("infrastructure_only") or not (scenario.get("files") or scenario.get("symbols")):
        result.update({
            "score_available": False,
            "unscored_reason": "infrastructure-only scenario has no independent labels",
        })
    else:
        enriched = enrich_route(route, docs)
        json_dump(raw_path.with_name(f"{sid}{suffix}.enriched.json"), enriched)
        result["score"] = module.score_scenario(
            scenario, enriched, requested_budget=budget,
        )
        result["score_available"] = True
        result["observed_hop_count"] = len(enriched.get("observed_execution_hops") or [])
    result["planning_state"] = route.get("planning_state")
    result["route_confidence"] = (route.get("route_confidence") or {}).get("level")
    result["primary_module"] = route.get("primary_module")
    result["selected_file_count"] = len(route.get("selected_files") or [])
    result["source_reading_tokens"] = (route.get("token_plan") or {}).get("source_reading_tokens")
    result["available_source_budget"] = (route.get("token_plan") or {}).get("available_source_budget")
    result["providers_operational"] = (route.get("semantic_intelligence") or {}).get("providers_operational")
    result["semantic_edges_used"] = (route.get("semantic_intelligence") or {}).get("semantic_edges_used")
    if persist:
        json_dump(scenario_result_path(output_dir, engine_key, repository, scenario["id"]), result)
    return result


def _load_scoring():
    path = Path(__file__).resolve().parent / "benchmark_scoring.py"
    spec = importlib.util.spec_from_file_location("upi_benchmark_scoring", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def load_scenarios(path: Path) -> dict[str, Any]:
    payload = json_read(path)
    if not isinstance(payload, dict) or not isinstance(payload.get("scenarios"), list):
        raise SystemExit(f"invalid scenario file: {path}")
    return payload


def validate_repository_source(name: str, path: Path, allow_fixture: bool) -> None:
    if "benchmarks" in path.parts and "fixtures" in path.parts and not allow_fixture:
        raise SystemExit(
            f"refusing to use fixture {path} as repository {name!r}; "
            "pass --allow-fixture only for explicit synthetic runs"
        )


def _count_source_files(root: Path) -> int:
    return sum(
        1 for path in root.rglob("*")
        if path.is_file()
        and not _is_same_or_inside(path, root / "docs" / "architecture")
        and path.name not in SNAPSHOT_METADATA_FILES
    )


def _snapshot_has_config(root: Path) -> bool:
    return (root / "tools" / "upi" / "upi_config.json").is_file() or (root / "upi_config.json").is_file()


def validate_source_integrity(
    *,
    repository: str,
    work_repo: Path,
    expected_source_hash: str | None = None,
    expected_file_count: int | None = None,
    require_config: bool = True,
) -> dict[str, Any]:
    if not work_repo.is_dir():
        raise SystemExit(f"source integrity failure for {repository}: missing work repo {work_repo}")
    file_count = _count_source_files(work_repo)
    config_present = _snapshot_has_config(work_repo)
    source_hash = snapshot_tree_sha256(work_repo)
    errors: list[str] = []
    if file_count <= 0:
        errors.append("source repository is empty")
    if require_config and not config_present:
        errors.append("required upi_config.json is missing")
    if expected_source_hash and source_hash != expected_source_hash:
        errors.append(
            f"source snapshot hash mismatch: expected {expected_source_hash} got {source_hash}"
        )
    if expected_file_count is not None and file_count != int(expected_file_count):
        errors.append(
            f"eligible source file count mismatch: expected {expected_file_count} got {file_count}"
        )
    if source_hash == sha256_bytes(b""):
        errors.append("source snapshot hash is empty-content hash")
    return {
        "repository": repository,
        "work_repo": str(work_repo),
        "source_snapshot_sha256": source_hash,
        "file_count": file_count,
        "config_present": config_present,
        "expected_source_hash": expected_source_hash,
        "expected_file_count": expected_file_count,
        "ok": not errors,
        "errors": errors,
    }


def validate_index_integrity(*, index: dict[str, Any], source_integrity: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    if index.get("status") != "ok":
        errors.append(f"index status is not ok: {index.get('status')}")
    indexed_files = index.get("indexed_files")
    if isinstance(indexed_files, int) and indexed_files <= 0:
        errors.append("index contains zero indexed files")
    if source_integrity.get("source_snapshot_sha256") and index.get("source_snapshot_sha256"):
        if source_integrity["source_snapshot_sha256"] != index["source_snapshot_sha256"]:
            errors.append("index/source snapshot hash mismatch")
    if source_integrity.get("config_sha256") and index.get("config_sha256"):
        if source_integrity["config_sha256"] != index["config_sha256"]:
            errors.append("index/config hash mismatch")
    return {"ok": not errors, "errors": errors}


def classify_route_result(result: dict[str, Any], *, source_integrity: dict[str, Any], index_integrity: dict[str, Any]) -> dict[str, Any]:
    out = dict(result)
    reasons: list[str] = []
    if not source_integrity.get("ok"):
        reasons.extend([f"source:{e}" for e in source_integrity.get("errors", [])])
    if not index_integrity.get("ok"):
        reasons.extend([f"index:{e}" for e in index_integrity.get("errors", [])])
    if out.get("status") == "ok":
        selected = out.get("selected_file_count")
        tokens = out.get("source_reading_tokens")
        source_empty = not source_integrity.get("ok") or int(source_integrity.get("file_count") or 0) <= 0
        # Explicit required gate: exit code 0 against empty/incompatible repo/index is INVALID.
        if (source_empty or not index_integrity.get("ok")) and selected == 0 and (tokens == 0 or tokens is None):
            reasons.append("route-exit-0-against-empty-or-incompatible-repository")
    if reasons:
        out["integrity_status"] = "INVALID"
        out["integrity_reasons"] = reasons
        if out.get("status") == "ok":
            out["status"] = "invalid-result"
            out["score_available"] = False
            out["unscored_reason"] = "invalid-result: " + "; ".join(reasons)
    else:
        out["integrity_status"] = "VALID"
        out["integrity_reasons"] = []
    return out


def collect_results(output_dir: Path, engine_key: str, repository: str) -> list[dict[str, Any]]:
    root = output_dir / "results" / engine_key / safe_key(repository)
    if not root.is_dir():
        return []
    rows = []
    for path in sorted(root.glob("*.json")):
        payload = json_read(path)
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def row_budget(row: dict[str, Any], module: Any) -> dict[str, Any]:
    """Return stored budget evidence or derive it from recorded token fields."""
    existing = (row.get("score") or {}).get("budget") or row.get("budget")
    if isinstance(existing, dict) and existing:
        return existing
    requested = row.get("budget") if isinstance(row.get("budget"), int) else None
    return module.budget_result(row, requested)


def aggregate_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    module = _load_scoring()
    scored = [row["score"] for row in rows if row.get("status") == "ok" and row.get("score_available")]
    budgets = [row_budget(row, module) for row in rows if row.get("status") == "ok"]
    route_seconds = [
        float(row["route_seconds"]) for row in rows
        if row.get("status") == "ok" and row.get("route_seconds") is not None
    ]
    summary: dict[str, Any] = {
        "scenario_count": len(rows),
        "scored_scenarios": len(scored),
        "unscored_scenarios": len(rows) - len(scored),
        "timeouts": {
            "route": sum(1 for row in rows if row.get("status") == "route-timeout"),
            "index": 0,
        },
        "failed_routes": sum(1 for row in rows if row.get("status") == "route-failed"),
        "warm_route_latency": module.latency_summary(route_seconds),
        "budget_violations": sum(
            1 for budget in budgets if budget.get("violation") is True
        ),
        "budget_checks": sum(
            1 for budget in budgets if budget.get("verified") is True
        ),
        "source_reading_tokens_total": sum(
            int(row.get("source_reading_tokens") or 0) for row in rows
        ),
        "scenarios": [
            {
                "id": row.get("scenario_id"),
                "status": row.get("status"),
                "route_seconds": row.get("route_seconds"),
                "timed_out": row.get("timed_out"),
                "exit_code": row.get("exit_code"),
                "planning_state": row.get("planning_state"),
                "route_confidence": row.get("route_confidence"),
                "selected_file_count": row.get("selected_file_count"),
                "source_reading_tokens": row.get("source_reading_tokens"),
                "available_source_budget": row.get("available_source_budget"),
                "index_updated": row.get("index_updated"),
                "index_reused_during_route": row.get("index_reused_during_route"),
                "score_available": row.get("score_available"),
                "unscored_reason": row.get("unscored_reason"),
                "budget": row_budget(row, module),
                "score": row.get("score"),
                "raw_manifest": row.get("raw_manifest"),
                "log": row.get("log"),
            }
            for row in rows
        ],
    }
    if scored:
        summary["metrics"] = module.aggregate_scores(scored)
    else:
        summary["metrics"] = None
    return summary


def choose_engine_label(spec: str) -> str:
    return safe_key(spec.split("=", 1)[0] if "=" in spec else spec)


def parse_named(values: list[str] | None, what: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in values or []:
        if "=" not in item:
            raise SystemExit(f"{what} must be name=value: {item!r}")
        name, value = item.split("=", 1)
        result[name] = value
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", action="append", required=True,
                        help="name=revision or name=dir:<path>; repeat for baseline/candidate")
    parser.add_argument("--repository", action="append", required=True,
                        help="name=/absolute/path; repeat; originals stay read-only")
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--python", default=None)
    parser.add_argument("--budget", type=int, default=None)
    parser.add_argument("--index-timeout", type=float, default=1800)
    parser.add_argument("--validate-timeout", type=float, default=300)
    parser.add_argument("--route-timeout", type=float, default=300)
    parser.add_argument("--build-timeout", type=float, default=900)
    parser.add_argument("--typescript-5-source", type=Path, default=None,
                        help="TypeScript 5.x package dir used when an app declares TS 6+/7")
    parser.add_argument("--allow-fixture", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--reuse-probe", dest="reuse_probe", action="store_true", default=True)
    parser.add_argument("--no-reuse-probe", dest="reuse_probe", action="store_false")
    parser.add_argument("--scenario", action="append", default=None,
                        help="limit to scenario ids (repeatable)")
    parser.add_argument("--max-work-bytes", type=int, default=None)
    parser.add_argument("--expected-snapshot", action="append", default=None,
                        help="name=sha256 expected source snapshot hash (repeatable)")
    parser.add_argument("--expected-file-count", action="append", default=None,
                        help="name=count expected eligible source file count (repeatable)")
    parser.add_argument("--protected-root", action="append", default=None,
                        help="path that must never be deleted or overwritten by the harness (repeatable)")
    args = parser.parse_args(argv)

    engines = parse_named(args.engine, "--engine")
    repositories = parse_named(args.repository, "--repository")
    expected_snapshots = parse_named(args.expected_snapshot, "--expected-snapshot")
    expected_file_counts = {k: int(v) for k, v in parse_named(args.expected_file_count, "--expected-file-count").items()}
    protected_roots = [Path(p).resolve() for p in (args.protected_root or [])]
    scenarios_doc = load_scenarios(args.scenarios)
    reference_set_sha = sha256_file(args.scenarios)
    python = find_python(args.python)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    temp_dir = args.cache_dir / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env.update({
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_NOLOGO": "1",
        "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
        "TEMP": str(temp_dir),
        "TMP": str(temp_dir),
        "TZ": "UTC",
    })

    run_id = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    state_path = args.output_dir / "state.json"
    state = json_read(state_path, {}) or {}
    if args.no_resume:
        state = {}
    state.setdefault("run_id", run_id)
    state.setdefault("completed", {})
    json_dump(state_path, state)

    engine_meta = {}
    for label, spec in engines.items():
        meta = extract_engine(spec, args.cache_dir)
        meta["label"] = label
        engine_meta[label] = meta
        json_dump(args.output_dir / "engines" / f"{safe_key(label)}.json", meta)

    repo_meta: dict[str, dict[str, Any]] = {}
    selected_ids = set(args.scenario or [])
    scenarios = [
        item for item in scenarios_doc["scenarios"]
        if not selected_ids or item.get("id") in selected_ids
    ]
    if not scenarios:
        raise SystemExit("no matching scenarios")
    for item in scenarios:
        repo = item.get("repository")
        snap = item.get("snapshot_id") or item.get("source_snapshot_sha256")
        if repo and snap:
            prior = expected_snapshots.get(repo)
            if prior and prior != snap:
                raise SystemExit(f"conflicting expected snapshot ids for {repo}: {prior} vs {snap}")
            expected_snapshots.setdefault(repo, snap)

    staged_meta: dict[str, dict[str, Any]] = {}
    for repo_name, repo_path in repositories.items():
        source = Path(repo_path).resolve()
        validate_repository_source(repo_name, source, args.allow_fixture)
        staged_dir = args.cache_dir / "source-snapshots" / safe_key(repo_name) / "repo"
        meta = copy_repository_snapshot(
            repo_name, source, staged_dir,
            typescript_5_source=args.typescript_5_source,
            protected_roots=protected_roots,
        )
        meta["staged_path"] = str(staged_dir)
        meta["staged_at"] = utc_now()
        staged_meta[repo_name] = meta
        json_dump(
            args.output_dir / "source-snapshots" / f"{safe_key(repo_name)}.json",
            meta,
        )

    all_results: list[dict[str, Any]] = []
    for label, spec in engines.items():
        engine = engine_meta[label]
        engine_key = safe_key(engine["revision"])
        build = build_csharp_analyzer(
            engine, timeout=args.build_timeout,
            log_dir=args.output_dir / "logs" / engine_key / "_engine", env=env,
        )
        json_dump(args.output_dir / "engines" / f"{safe_key(label)}-csharp-build.json", build)
        for repo_name, repo_path in repositories.items():
            meta_key = f"{engine_key}:{repo_name}"
            source_meta = staged_meta[repo_name]
            staged_dir = Path(source_meta["staged_path"])
            destination = (
                args.cache_dir / "work" / engine_key / safe_key(repo_name) / "repo"
            )
            materialize_snapshot(staged_dir, destination, protected_roots=protected_roots)
            meta = dict(source_meta)
            meta["isolated_path"] = str(destination)
            meta["engine_revision"] = engine["revision"]
            meta["materialized_source_snapshot_sha256"] = snapshot_tree_sha256(destination)
            if meta["materialized_source_snapshot_sha256"] != meta["source_snapshot_sha256"]:
                raise SystemExit(
                    f"snapshot mismatch for {repo_name} under {label}: "
                    f"{meta['materialized_source_snapshot_sha256']} != "
                    f"{meta['source_snapshot_sha256']}"
                )
            source_integrity = validate_source_integrity(
                repository=repo_name,
                work_repo=destination,
                expected_source_hash=expected_snapshots.get(repo_name),
                expected_file_count=expected_file_counts.get(repo_name),
                require_config=True,
            )
            json_dump(args.output_dir / "source-integrity" / engine_key / f"{safe_key(repo_name)}.json", source_integrity)
            if not source_integrity["ok"]:
                raise SystemExit(
                    f"source integrity gate failed for {repo_name} under {label}: {source_integrity['errors']}"
                )
            repo_meta[meta_key] = meta
            json_dump(
                args.output_dir / "repositories" / engine_key / f"{safe_key(repo_name)}.json",
                meta,
            )
            conditions = provider_conditions(python, engine, meta, env)
            index = ensure_index(
                engine=engine, repository=repo_name, work_repo=destination,
                cache_root=args.cache_dir, output_dir=args.output_dir,
                python=python, env=env, conditions=conditions,
                index_timeout=args.index_timeout, validate_timeout=args.validate_timeout,
                resume=not args.no_resume,
            )
            index["conditions"] = conditions
            index["csharp_build"] = build
            index["reference_set_sha256"] = reference_set_sha
            json_dump(
                args.output_dir / "indexes" / engine_key / f"{safe_key(repo_name)}.json",
                index,
            )
            index_integrity = validate_index_integrity(index=index, source_integrity=source_integrity)
            json_dump(args.output_dir / "index-integrity" / engine_key / f"{safe_key(repo_name)}.json", index_integrity)
            if index.get("status") != "ok" or not index_integrity["ok"]:
                all_results.append({
                    "engine": engine["revision"],
                    "repository": repo_name,
                    "scenario_id": None,
                    "status": index.get("status") if index.get("status") != "ok" else "index-integrity-failed",
                    "index": index,
                    "index_integrity": index_integrity,
                    "source_integrity": source_integrity,
                })
                continue

            status, status_record = run_status(
                engine=engine, work_repo=destination, python=python, env=env,
                timeout=args.validate_timeout,
                log_path=args.output_dir / "logs" / engine_key / safe_key(repo_name) / "provider-status.json.log",
            )
            provider_payload = {
                "status": status,
                "record": {
                    key: value for key, value in status_record.items()
                    if key not in {"stdout", "stderr"}
                },
                "stdout_tail": (status_record.get("stdout") or "")[-4000:],
                "stderr_tail": (status_record.get("stderr") or "")[-2000:],
            }
            json_dump(
                args.output_dir / "providers" / engine_key / f"{safe_key(repo_name)}.json",
                provider_payload,
            )

            repo_scenarios = [s for s in scenarios if s.get("repository", repo_name) == repo_name]
            for scenario in repo_scenarios:
                sid = safe_key(scenario["id"])
                key = (
                    f"{engine['revision']}|{repo_name}|"
                    f"{meta.get('source_snapshot_sha256')}|{sid}"
                )
                prior = json_read(
                    scenario_result_path(args.output_dir, engine_key, repo_name, scenario["id"]),
                    {},
                ) or {}
                if (
                    not args.no_resume
                    and state.get("completed", {}).get(key, {}).get("status") == "ok"
                    and prior.get("status") == "ok"
                ):
                    all_results.append(prior)
                    continue
                result = run_route(
                    engine=engine, repository=repo_name, work_repo=destination,
                    scenario=scenario, mandate=scenarios_doc, python=python, env=env,
                    timeout=args.route_timeout, output_dir=args.output_dir,
                )
                result = classify_route_result(result, source_integrity=source_integrity, index_integrity=index_integrity)
                json_dump(scenario_result_path(args.output_dir, engine_key, repo_name, scenario["id"]), result)
                state.setdefault("completed", {})[key] = {
                    "status": result.get("status"),
                    "result": str(scenario_result_path(
                        args.output_dir, engine_key, repo_name, scenario["id"]
                    )),
                    "updated_at": utc_now(),
                }
                json_dump(state_path, state)
                all_results.append(result)

            if args.reuse_probe and repo_scenarios:
                probe_scenario = repo_scenarios[0]
                probe_docs = destination / "docs" / "architecture"
                before = _docs_hash(probe_docs)
                probe = run_route(
                    engine=engine, repository=repo_name, work_repo=destination,
                    scenario=probe_scenario, mandate=scenarios_doc, python=python, env=env,
                    timeout=args.route_timeout, output_dir=args.output_dir,
                    tag="reuse-probe",
                )
                after = _docs_hash(probe_docs)
                probe_payload = {
                    "engine": engine["revision"],
                    "repository": repo_name,
                    "scenario_id": probe_scenario["id"],
                    "route_seconds": probe.get("route_seconds"),
                    "status": probe.get("status"),
                    "index_updated": probe.get("index_updated"),
                    "index_snapshot": probe.get("index_snapshot"),
                    "index_docs_sha256_before": before,
                    "index_docs_sha256_after": after,
                    "reused": bool(before and after and before == after),
                    "raw_manifest": probe.get("raw_manifest"),
                }
                json_dump(
                    args.output_dir / "reuse-probes" / engine_key / f"{safe_key(repo_name)}.json",
                    probe_payload,
                )

    grouped: dict[str, dict[str, Any]] = {}
    for label, engine in engine_meta.items():
        engine_key = safe_key(engine["revision"])
        per_repo: dict[str, Any] = {}
        for repo_name in repositories:
            rows = collect_results(args.output_dir, engine_key, repo_name)
            per_repo[repo_name] = aggregate_rows(rows)
            index = json_read(args.output_dir / "indexes" / engine_key / f"{safe_key(repo_name)}.json", {}) or {}
            per_repo[repo_name]["index"] = {
                key: index.get(key) for key in (
                    "status", "reused", "snapshot", "init_seconds",
                    "index_reuse_seconds", "reuse_validate_seconds",
                    "reuse_validate_ok", "mtime_alignment",
                    "source_snapshot_sha256", "config_sha256", "cache_key",
                    "indexed_files", "indexed_symbols", "indexed_edges",
                )
            }
            probe = json_read(
                args.output_dir / "reuse-probes" / engine_key / f"{safe_key(repo_name)}.json", {}
            ) or {}
            per_repo[repo_name]["reuse_probe"] = probe
            provider = json_read(
                args.output_dir / "providers" / engine_key / f"{safe_key(repo_name)}.json", {}
            ) or {}
            status = provider.get("status") or {}
            coverage = status.get("semantic_coverage") or {}
            per_repo[repo_name]["providers"] = {
                "providers": coverage.get("providers"),
                "coverage_percent": (coverage.get("coverage") or {}).get("coverage_percent"),
                "providers_operational": coverage.get("providers_operational"),
                "records": coverage.get("records"),
                "semantic_complete": coverage.get("semantic_complete"),
                "execution_path_complete": coverage.get("execution_path_complete"),
            }
        all_rows = [
            row for repo_name in repositories
            for row in collect_results(args.output_dir, engine_key, repo_name)
            if row.get("status") == "ok" and row.get("score_available")
        ]
        module = _load_scoring()
        code = module.aggregate_scores([row["score"] for row in all_rows]) if all_rows else None
        grouped[label] = {
            "engine": {key: engine.get(key) for key in (
                "spec", "revision", "fingerprint", "upi_py_sha256",
                "engine_version", "archive_sha256",
            )},
            "csharp_build": json_read(
                args.output_dir / "engines" / f"{safe_key(label)}-csharp-build.json", {}
            ),
            "repositories": per_repo,
            "overall_metrics": code,
        }

    document = {
        "schema": SCHEMA,
        "phase": "UPI Phase 3.3-A",
        "status": "BENCHMARK INFRASTRUCTURE READY — PENDING PO REVIEW",
        "generated_at": utc_now(),
        "run_id": run_id,
        "engines": {label: engine_meta[label] for label in engines},
        "repositories": repo_meta,
        "reference_set": {
            "path": str(args.scenarios),
            "sha256": reference_set_sha,
            "scenario_count": len(scenarios_doc["scenarios"]),
            "executed_scenario_count": len(scenarios),
        },
        "conditions": {
            "python": python,
            "python_version": platform.python_version(),
            "dotnet": shutil.which("dotnet"),
            "node": shutil.which("node"),
            "typescript_5_source": str(args.typescript_5_source) if args.typescript_5_source else None,
            "route_timeout_seconds": args.route_timeout,
            "index_timeout_seconds": args.index_timeout,
            "validate_timeout_seconds": args.validate_timeout,
        },
        "results": grouped,
        "results_files": [
            str(path) for path in sorted((args.output_dir / "results").rglob("*.json"))
        ],
        "scoring_verification": json_read(args.output_dir / "scoring-verification.json"),
        "reuse_probes": {
            f"{label}:{repo}": json_read(
                args.output_dir / "reuse-probes" / safe_key(engine["revision"])
                / f"{safe_key(repo)}.json", {}
            )
            for label, engine in engine_meta.items() for repo in repositories
        },
    }
    json_dump(args.output_dir / "phase33a-infrastructure-results.json", document)
    print(json.dumps({
        "output_dir": str(args.output_dir),
        "results": str(args.output_dir / "phase33a-infrastructure-results.json"),
        "run_id": run_id,
        "engines": {label: engine_meta[label]["revision"] for label in engines},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
