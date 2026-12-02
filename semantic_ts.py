"""TypeScript Compiler API semantic provider for UPI (project-agnostic).

Runs semantic/typescript/analyze.mjs (Node + the target app's own
`typescript` package) over the whole configured TypeScript program once per
refresh batch, then caches one "upi-semantic/1" JSON record per source file
under docs/architecture/semantic-cache/typescript/<sha256>.json.

Loaded via importlib like execution_flow.py. Never raises: missing
node/typescript or analyzer failures surface as {"available": False, ...} /
{"available": True, "error": ...}.

Config (cfg.get("semantic", {}).get("typescript", {})):
    enabled            bool   default True
    app_dir            str    default "." (repo root; "." auto-discovers the
                      nearest tsconfig program directory from the repo root)
    tsconfig           str    optional tsconfig file name relative to app_dir
                      (analyzer falls back to tsconfig.app.json/tsconfig.json)
    cache_dir          str    default "docs/architecture/semantic-cache/typescript"
    node               str    node executable override (default: "node" on PATH)
    batch_size         int    files per analyzer invocation (default 250)
    timeout_seconds    int    per-batch timeout (default 900)
    include_extensions list  default [".ts", ".tsx", ".js", ".jsx"]

Node 24+ is required; the `typescript` package must be installed under the
resolved app_dir or the repo root. Otherwise the provider degrades to
unavailable and the engine stays heuristic-only.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

SCHEMA = "upi-semantic/1"
DEFAULT_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx")
DEFAULT_APP_DIR = "."
_ANALYZE_SCRIPT = Path(__file__).resolve().parent / "semantic" / "typescript" / "analyze.mjs"
_SKIP_DIRS = {"node_modules", "dist", "tmp", ".git", "coverage", "build", ".next",
              ".nuxt", ".turbo", ".cache", "out", "vendor", ".venv", "__pycache__"}


def _cfg(cfg):
    sem = (cfg or {}).get("semantic", {}) if isinstance(cfg, dict) else {}
    ts_cfg = sem.get("typescript", {}) if isinstance(sem, dict) else {}
    return {
        "enabled": bool(ts_cfg.get("enabled", True)),
        "app_dir": str(ts_cfg.get("app_dir") or DEFAULT_APP_DIR).replace("\\", "/").strip("/") or DEFAULT_APP_DIR,
        "tsconfig": ts_cfg.get("tsconfig"),
        "cache_dir": str(ts_cfg.get("cache_dir", "docs/architecture/semantic-cache/typescript")).replace("\\", "/"),
        "node": ts_cfg.get("node") or "node",
        "batch_size": int(ts_cfg.get("batch_size", 250) or 250),
        "timeout_seconds": int(ts_cfg.get("timeout_seconds", 900) or 900),
        "extensions": tuple(ts_cfg.get("include_extensions") or DEFAULT_EXTENSIONS),
    }


def _in_app(rel: str, app_dir: str) -> bool:
    """True when rel is the app dir itself or lives under it ("." = whole repo)."""
    rel = rel.replace("\\", "/")
    if app_dir in ("", "."):
        return True
    return rel == app_dir or rel.startswith(f"{app_dir}/")


def _find_tsconfig_dir(root: Path, tsconfig: str | None, max_depth: int = 2) -> str | None:
    """Nearest directory (from the repo root) that holds a tsconfig program.

    Deterministic: breadth-first by depth, then alphabetically by relative path.
    Returns a repo-relative posix dir, or None when no tsconfig is found.
    """
    names = [tsconfig] if tsconfig else ["tsconfig.app.json", "tsconfig.json"]
    root = Path(root)
    level = [root]
    for _ in range(max_depth + 1):
        nxt = []
        for directory in sorted(level, key=lambda p: p.as_posix()):
            try:
                if any((directory / n).is_file() for n in names):
                    rel = directory.relative_to(root).as_posix()
                    return "." if rel in ("", ".") else rel.strip("/")
                for child in sorted(directory.iterdir(), key=lambda p: p.name):
                    if not child.is_dir():
                        continue
                    if child.name in _SKIP_DIRS or child.name.startswith("."):
                        continue
                    nxt.append(child)
            except OSError:
                continue
        level = nxt
        if not level:
            break
    return None


def _resolve_app_dir(root: Path, app_dir: str, tsconfig: str | None = None) -> str:
    """Resolve the effective app dir. "." means auto-discover the tsconfig root."""
    rel = str(app_dir or DEFAULT_APP_DIR).replace("\\", "/").strip("/")
    if rel and rel != ".":
        return rel
    return _find_tsconfig_dir(root, tsconfig) or DEFAULT_APP_DIR


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _provider_fingerprint() -> str:
    """Invalidate compiler records when provider or analyzer logic changes."""
    digest = hashlib.sha256()
    for path in (Path(__file__).resolve(), _ANALYZE_SCRIPT):
        try:
            digest.update(path.read_bytes())
        except OSError:
            digest.update(f"missing:{path}".encode("utf-8"))
    return digest.hexdigest()


def _is_candidate(rel: str, app_dir: str, extensions) -> bool:
    rel = rel.replace("\\", "/")
    if not _in_app(rel, app_dir):
        return False
    return rel.lower().endswith(tuple(e.lower() for e in extensions))


def _cache_dir(root: Path, cfg) -> Path:
    return root / cfg["cache_dir"]


def _record_path(cache_dir: Path, sha: str) -> Path:
    return cache_dir / f"{sha}.json"


def _fresh_record(cache_dir: Path, rel: str, sha: str) -> dict | None:
    """Return cached record for rel path if it exists and matches sha."""
    p = _record_path(cache_dir, sha)
    if not p.is_file():
        return None
    try:
        record = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if record.get("schema") != SCHEMA:
        return None
    if record.get("file") != rel or record.get("sha256") != sha:
        return None
    if record.get("status") not in ("ok", "partial"):
        return None
    return record


def _typescript_available(root: Path, cfg) -> tuple[bool, str | None]:
    if not _ANALYZE_SCRIPT.is_file():
        return False, f"analyzer script missing: {_ANALYZE_SCRIPT}"
    node = shutil.which(cfg["node"]) if cfg["node"] != "node" else shutil.which("node")
    if not node:
        return False, "node executable not found on PATH (Node 24+ required)"
    app_ts = root / cfg["app_dir"] / "node_modules" / "typescript" / "package.json"
    root_ts = root / "node_modules" / "typescript" / "package.json"
    if app_ts.is_file() or root_ts.is_file():
        return True, None
    return False, "typescript package not installed under the app dir or repo root"


def _iter_source_files(root: Path, cfg):
    """All analyzer-relevant source files under the tsconfig include set.

    Restricted to <app_dir>/src (the tsconfig "include") and prunes
    generated/vendor directories so node_modules/dist are never walked.
    """
    app = root / cfg["app_dir"]
    src = app / "src"
    base = src if src.is_dir() else app
    out = []
    if not base.is_dir():
        return out
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        name = p.name.lower()
        if name.endswith((".ts", ".tsx", ".js", ".jsx", ".mts", ".cts")):
            rel = p.relative_to(root).as_posix()
            sha = _sha256(p)
            if sha:
                out.append((rel, sha))
    return out


def _program_key(root: Path, cfg) -> str:
    h = hashlib.sha256()
    tsconfig = cfg.get("tsconfig") or "tsconfig.app.json"
    for rel in (tsconfig, "tsconfig.json", "package.json"):
        p = root / cfg["app_dir"] / rel
        if p.is_file():
            h.update(rel.encode())
            h.update(_sha256(p).encode() if _sha256(p) else b"")
    for rel, sha in _iter_source_files(root, cfg):
        h.update(rel.encode())
        h.update(b"\0")
        h.update(sha.encode())
        h.update(b"\0")
    return h.hexdigest()


def _run_node(root: Path, cfg, files: list[str], cache_dir: Path) -> tuple[list[dict], str | None]:
    """Run analyze.mjs for one batch; returns (records, error)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as lf:
        lf.write("\n".join(files))
        list_path = lf.name
    out_path = cache_dir / f".analyze-out-{int(time.time() * 1000)}.json"
    cmd = [
        cfg["node"], str(_ANALYZE_SCRIPT),
        "--root", str(root),
        "--app-dir", cfg["app_dir"],
    ]
    if cfg.get("tsconfig"):
        cmd += ["--tsconfig", cfg["tsconfig"]]
    cmd += ["--files-file", list_path, "--out", str(out_path)]
    error = None
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=cfg["timeout_seconds"], cwd=str(root),
        )
        if proc.returncode != 0:
            error = f"analyzer exited {proc.returncode}: {(proc.stderr or proc.stdout or '')[:400]}"
        elif not out_path.is_file():
            error = "analyzer produced no output file"
        else:
            try:
                data = json.loads(out_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                error = f"analyzer output not JSON: {exc}"
            else:
                if data.get("error"):
                    error = str(data["error"])
                else:
                    return list(data.get("records", [])), None
    except subprocess.TimeoutExpired:
        error = f"analyzer timed out after {cfg['timeout_seconds']}s"
    except OSError as exc:
        error = f"failed to run analyzer: {exc}"
    finally:
        try:
            Path(list_path).unlink(missing_ok=True)
        except OSError:
            pass
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass
    return [], error


def refresh(root, cfg, changed_files) -> dict:
    """Analyze changed frontend files; cache per-file semantic records.

    Returns a stats dict; never raises.
    """
    started = time.time()
    stats = {
        "available": True,
        "provider": "typescript",
        "schema": SCHEMA,
        "app_dir": None,
        "candidates": 0,
        "cached": 0,
        "analyzed": 0,
        "batches": 0,
        "records_written": 0,
        "relations": 0,
        "endpoints": 0,
        "unresolved": 0,
        "errors": [],
        "elapsed_seconds": 0.0,
    }
    try:
        root = Path(root)
        cfg = _cfg(cfg)
        cfg["app_dir"] = _resolve_app_dir(root, cfg["app_dir"], cfg.get("tsconfig"))
        stats["app_dir"] = cfg["app_dir"]
        if not cfg["enabled"]:
            stats["skipped"] = "disabled"
            return stats
        ok, reason = _typescript_available(root, cfg)
        if not ok:
            stats["available"] = False
            stats["reason"] = reason
            return stats

        cache_dir = _cache_dir(root, cfg)
        cache_dir.mkdir(parents=True, exist_ok=True)
        run_cache = cache_dir / "_program-run.json"
        program_key = _program_key(root, cfg)
        provider_fingerprint = _provider_fingerprint()
        try:
            stored_run = json.loads(run_cache.read_text(encoding="utf-8")) if run_cache.is_file() else {}
        except (OSError, json.JSONDecodeError):
            stored_run = {}

        # Compiler-resolved records depend on the complete TypeScript program.
        # Rebuild the whole app when any source/config changes, or when the
        # provider/analyzer changes, so unchanged importers cannot retain stale
        # JSX, call, or type-resolution edges.
        full_reindex_reason = None
        if stored_run.get("key") != program_key:
            full_reindex_reason = "typescript-program-changed"
        elif stored_run.get("provider_fingerprint") != provider_fingerprint:
            full_reindex_reason = "provider-or-analyzer-changed"

        if full_reindex_reason:
            candidates = [rel for rel, _ in _iter_source_files(root, cfg)]
            stats["full_reindex_reason"] = full_reindex_reason
        else:
            candidates = []
            seen = set()
            for changed in changed_files or []:
                rel = str(changed).replace("\\", "/").lstrip("./")
                if rel in seen or not _is_candidate(rel, cfg["app_dir"], cfg["extensions"]):
                    continue
                seen.add(rel)
                if (root / rel).is_file():
                    candidates.append(rel)
        stats["candidates"] = len(candidates)
        if not candidates:
            stats["elapsed_seconds"] = round(time.time() - started, 3)
            return stats

        # Skip matching records only during an incremental run. A full reindex
        # intentionally rewrites same-source-hash records produced by old logic.
        todo = []  # (rel, sha)
        for rel in candidates:
            sha = _sha256(root / rel)
            if not sha:
                continue
            if not full_reindex_reason and _fresh_record(cache_dir, rel, sha) is not None:
                stats["cached"] += 1
            else:
                todo.append((rel, sha))

        if not todo:
            stats["elapsed_seconds"] = round(time.time() - started, 3)
            return stats

        # batch analyzer invocations
        batch_size = max(1, cfg["batch_size"])
        sha_by_rel = dict(todo)
        for i in range(0, len(todo), batch_size):
            batch = todo[i:i + batch_size]
            files = [rel for rel, _ in batch]
            stats["batches"] += 1
            records, error = _run_node(root, cfg, files, cache_dir)
            if error:
                stats["errors"].append(error)
                continue
            for record in records:
                rel = str(record.get("file", "")).replace("\\", "/")
                sha = record.get("sha256") or sha_by_rel.get(rel)
                expected = sha_by_rel.get(rel)
                if not sha or (expected and sha != expected):
                    # never cache a record whose content hash disagrees
                    stats["errors"].append(f"sha mismatch for {rel}; record dropped")
                    continue
                try:
                    out = _record_path(cache_dir, sha)
                    out.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
                    stats["records_written"] += 1
                except OSError as exc:
                    stats["errors"].append(f"cache write failed for {rel}: {exc}")
                stats["analyzed"] += 1
                stats["relations"] += len(record.get("relations", []))
                stats["endpoints"] += len(record.get("endpoints", []))
                stats["unresolved"] += len(record.get("unresolved", []))
        # Publish the whole-program cache marker only after every expected file
        # has been analyzed. An incomplete batch must remain stale so the next
        # refresh retries the full reindex instead of accepting partial results.
        if not stats["errors"] and stats["analyzed"] == len(todo):
            try:
                run_cache.write_text(json.dumps({
                    "key": program_key,
                    "schema": SCHEMA,
                    "provider_fingerprint": provider_fingerprint,
                    "updated": time.time(),
                }), encoding="utf-8")
            except OSError:
                pass

        stats["elapsed_seconds"] = round(time.time() - started, 3)
        return stats
    except Exception as exc:  # never raise
        stats["available"] = True
        stats["error"] = f"{type(exc).__name__}: {exc}"
        stats["elapsed_seconds"] = round(time.time() - started, 3)
        return stats


def load_records(root, paths=None, cfg=None) -> dict:
    """Read cached records for repo-relative paths (or all cached records).

    Returns {"records": {path: record}, "stale": int, "missing": int}.
    Stale entries (content sha no longer matches) are skipped.
    """
    root = Path(root)
    cfg = _cfg(cfg)
    cache_dir = _cache_dir(root, cfg)
    out = {"records": {}, "stale": 0, "missing": 0}
    if not cache_dir.is_dir():
        return out

    wanted = None
    if paths is not None:
        wanted = {str(p).replace("\\", "/").lstrip("./") for p in paths}

    for p in sorted(cache_dir.glob("*.json")):
        if p.name.startswith("_") or p.name.startswith(".analyze-out"):
            continue
        try:
            record = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if record.get("schema") != SCHEMA:
            continue
        rel = str(record.get("file", "")).replace("\\", "/")
        if wanted is not None and rel not in wanted:
            continue
        sha = record.get("sha256")
        if not sha:
            out["stale"] += 1
            continue
        current = _sha256(root / rel) if rel else None
        if current != sha:
            out["stale"] += 1
            continue
        out["records"][rel] = record
        if wanted is not None and rel in wanted:
            wanted.discard(rel)
    if wanted is not None:
        out["missing"] = len(wanted)
    return out


def main(argv=None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="UPI TypeScript semantic refresh")
    parser.add_argument("--root", default=".")
    parser.add_argument("--files", default="", help="comma separated repo-relative paths")
    parser.add_argument("--config", default=None, help="path to upi_config.json (optional)")
    args = parser.parse_args(argv)

    cfg = None
    if args.config:
        try:
            cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cfg = None
    files = [f.strip() for f in args.files.split(",") if f.strip()]
    stats = refresh(args.root, cfg, files)
    sys.stdout.write(json.dumps(stats, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
