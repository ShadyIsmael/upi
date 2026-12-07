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

Phase 2 provenance model
------------------------
Records cached by this driver carry ``provider_version`` and
``provider_fingerprint`` (sha256 over this driver + analyze.mjs), and the cache
holds a run journal (``_provider-run.json``) recording the last execution,
TypeScript/Node versions, outcome and errors. ``provider_status(cfg, root=None)``
is the integration contract consumed by upi.py; it separates installed /
available / operational / previously-executed facts and classifies cache records
as fresh, legacy (no fingerprint), stale, orphaned, incompatible or corrupt.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

PROVIDER = "typescript"
PROVIDER_VERSION = "1.3.1"
SCHEMA = "upi-semantic/1"
DEFAULT_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx")
DEFAULT_APP_DIR = "."
RUN_META_NAME = "_provider-run.json"
LOADABLE_STATUSES = ("ok", "partial")
LOADABLE_STATES = {"fresh", "legacy"}
_ANALYZE_SCRIPT = Path(__file__).resolve().parent / "semantic" / "typescript" / "analyze.mjs"
_SKIP_DIRS = {"node_modules", "dist", "tmp", ".git", "coverage", "build", ".next",
              ".nuxt", ".turbo", ".cache", "out", "vendor", ".venv", "__pycache__"}

_NODE_VERSION_CACHE = {}


def _now_iso():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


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


def _fresh_record(cache_dir: Path, rel: str, sha: str, fingerprint: str | None = None) -> dict | None:
    """Return cached record for rel path if it exists, matches sha and was
    produced by the currently installed provider logic.

    A record with no fingerprint (legacy) is not considered fresh so the next
    refresh rewrites it with provenance; it stays loadable until then.
    """
    p = _record_path(cache_dir, sha)
    if not p.is_file():
        return None
    try:
        record = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if _classify(record, fingerprint or _provider_fingerprint()) != "fresh":
        return None
    if record.get("file") != rel or record.get("sha256") != sha:
        return None
    return record


def _classify(record: dict | None, fingerprint: str | None) -> str:
    """Record provenance state (see module docstring)."""
    if not isinstance(record, dict):
        return "corrupt"
    if record.get("schema") != SCHEMA:
        return "incompatible"
    if record.get("status") not in LOADABLE_STATUSES:
        return "incompatible"
    version = record.get("provider_version")
    if version and str(version) != PROVIDER_VERSION:
        return "incompatible"
    stored = record.get("provider_fingerprint")
    if not stored:
        return "legacy"
    if fingerprint is None:
        return "legacy"
    # Analyzer-logic drift is staleness, not corruption: the record is
    # re-analyzed on the next refresh rather than trusted as current.
    return "fresh" if str(stored) == str(fingerprint) else "stale"


def _run_meta_path(cache_dir: Path) -> Path:
    return Path(cache_dir) / RUN_META_NAME


def _read_run_meta(cache_dir: Path) -> dict:
    try:
        meta = json.loads(_run_meta_path(cache_dir).read_text(encoding="utf-8"))
        return meta if isinstance(meta, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_run_meta(cache_dir: Path, meta: dict) -> None:
    try:
        cache_dir = Path(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = _run_meta_path(cache_dir)
        tmp = path.with_suffix(f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def _scan_cache(root: Path, cfg, fingerprint: str) -> dict:
    """Classify every cached TypeScript record."""
    cache_dir = _cache_dir(Path(root), cfg)
    result = {
        "cache_dir": str(cache_dir),
        "total": 0,
        "fresh": 0, "legacy": 0, "stale": 0, "orphaned": 0,
        "incompatible": 0, "corrupt": 0,
        "stale_files": [], "orphaned_files": [], "incompatible_files": [],
    }
    if not cache_dir.is_dir():
        return result
    try:
        files = sorted(cache_dir.glob("*.json"))
    except OSError:
        return result
    for p in files:
        if p.name.startswith("_") or p.name.startswith("."):
            continue  # run journal / analyzer temporaries
        result["total"] += 1
        try:
            record = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            result["corrupt"] += 1
            continue
        rel = str(record.get("file") or "").replace("\\", "/")
        if not rel:
            result["corrupt"] += 1
            continue
        src = Path(root) / rel
        try:
            if not src.is_file():
                result["orphaned"] += 1
                if len(result["orphaned_files"]) < 100:
                    result["orphaned_files"].append(rel)
                continue
            current = _sha256(src)
        except OSError:
            result["corrupt"] += 1
            continue
        if not current or current != record.get("sha256"):
            result["stale"] += 1
            if len(result["stale_files"]) < 100:
                result["stale_files"].append(rel)
            continue
        state = _classify(record, fingerprint)
        result[state] = result.get(state, 0) + 1
        if state == "incompatible" and len(result["incompatible_files"]) < 100:
            result["incompatible_files"].append(rel)
        elif state == "stale" and len(result["stale_files"]) < 100:
            result["stale_files"].append(rel)
    return result


def _node_version(node: str | None) -> str | None:
    if not node:
        return None
    if node in _NODE_VERSION_CACHE:
        return _NODE_VERSION_CACHE[node][0]
    version = None
    try:
        proc = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=30)
        if proc.returncode == 0:
            version = (proc.stdout or "").strip() or None
    except Exception:  # noqa: BLE001 - probe only
        version = None
    _NODE_VERSION_CACHE[node] = (version,)
    return version


def _resolve_node(cfg) -> str | None:
    return shutil.which(cfg["node"])


def _typescript_package(root: Path, cfg) -> dict:
    """Locate the app's TypeScript package and judge compiler-API capability.

    Mirrors analyze.mjs: the app-local package wins, the repo root is the
    fallback. Capability is judged statically: TypeScript 6+/7 packages resolve
    to native-preview entry points that do not expose ts.sys/ts.createProgram,
    and analyze.mjs rejects them at runtime.
    """
    candidates = [
        Path(root) / cfg["app_dir"] / "node_modules" / "typescript",
        Path(root) / "node_modules" / "typescript",
    ]
    for pkg_dir in candidates:
        pkg_json = pkg_dir / "package.json"
        if not pkg_json.is_file():
            continue
        try:
            package = json.loads(pkg_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            package = {}
        version = str(package.get("version") or "unknown")
        major = 0
        try:
            major = int(version.split(".", 1)[0])
        except ValueError:
            major = 0
        api_lib = pkg_dir / "lib" / "typescript.js"
        capable = major > 0 and major < 6 and api_lib.is_file()
        reason = None
        if not capable:
            if major >= 6:
                reason = (f"typescript {version} at {pkg_dir} resolves to the native "
                          "preview entry point (no ts.sys/ts.createProgram); "
                          "TypeScript 5.x is required")
            else:
                reason = f"typescript {version} at {pkg_dir} has no lib/typescript.js compiler API"
        return {"path": str(pkg_dir), "version": version, "capable": capable,
                "reason": reason, "source": "app" if pkg_dir == candidates[0] else "root"}
    return {"path": None, "version": None, "capable": False,
            "reason": "typescript package not installed under the app dir or repo root",
            "source": "none"}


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


def _strip_json_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(^|[^:])//[^\n]*", r"\1", text)
    return re.sub(r",(\s*[}\]])", r"\1", text)


def _read_tsconfig(path: Path) -> dict:
    try:
        data = json.loads(_strip_json_comments(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _tsconfig_target(base: Path, spec: str) -> Path | None:
    """Resolve an ``extends``/``references`` path to a local tsconfig.

    Package presets under ``node_modules`` are excluded: they cannot change
    without a dependency install, which the provider fingerprint already covers.
    """
    raw = str(spec or "").replace("\\", "/").strip()
    if not raw:
        return None
    candidate = base / raw
    options = [candidate, candidate.with_name(candidate.name + ".json"),
               candidate / "tsconfig.json"]
    for option in options:
        try:
            if not option.is_file():
                continue
            resolved = option.resolve()
        except OSError:
            continue
        if "node_modules" in resolved.parts:
            return None
        return resolved
    return None


def _program_sources(base: Path) -> list[tuple[str, str]]:
    out = []
    try:
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if any(part in _SKIP_DIRS for part in path.parts):
                continue
            if path.name.lower().endswith((".ts", ".tsx", ".js", ".jsx", ".mts", ".cts")):
                sha = _sha256(path)
                if sha:
                    out.append((path.as_posix(), sha))
    except OSError:
        return out
    return out


def _config_closure(root: Path, cfg) -> tuple[list[Path], list[tuple[str, str]]]:
    """tsconfig files reached through ``extends``/``references`` and the
    sources of referenced projects.

    A shared library compiled by a referenced tsconfig changes the program that
    resolves app imports, but lives outside the app's ``src`` tree. Its config
    and sources therefore join the whole-program key.
    """
    app = root / cfg["app_dir"]
    tsconfig = cfg.get("tsconfig") or "tsconfig.app.json"
    queue = [app / tsconfig, app / "tsconfig.json"]
    configs: list[Path] = []
    extra_sources: list[tuple[str, str]] = []
    seen: set[Path] = set()
    external_dirs: set[Path] = set()
    while queue and len(seen) < 64:
        current = queue.pop(0)
        try:
            current = current.resolve()
        except OSError:
            continue
        if current in seen or not current.is_file():
            continue
        seen.add(current)
        configs.append(current)
        data = _read_tsconfig(current)
        extends = data.get("extends")
        if isinstance(extends, str):
            target = _tsconfig_target(current.parent, extends)
            if target:
                queue.append(target)
        references = data.get("references")
        if isinstance(references, list):
            for item in references:
                if not isinstance(item, dict):
                    continue
                target = _tsconfig_target(current.parent, str(item.get("path") or ""))
                if target:
                    queue.append(target)
                    try:
                        target.relative_to(app)
                    except ValueError:
                        external_dirs.add(target.parent)
    for directory in sorted(external_dirs):
        extra_sources.extend(_program_sources(directory))
    return configs, extra_sources


def _program_key(root: Path, cfg) -> str:
    h = hashlib.sha256()
    configs, referenced_sources = _config_closure(root, cfg)
    for config in configs:
        try:
            rel = config.relative_to(root).as_posix()
        except ValueError:
            rel = config.as_posix()
        sha = _sha256(config)
        h.update(rel.encode())
        h.update(b"\0")
        h.update(sha.encode() if sha else b"")
        h.update(b"\0")
    for rel in ("package.json", "tsconfig.json", "tsconfig.app.json"):
        p = root / cfg["app_dir"] / rel
        if p.is_file():
            h.update(rel.encode())
            h.update(_sha256(p).encode() if _sha256(p) else b"")
    for rel, sha in _iter_source_files(root, cfg):
        h.update(rel.encode())
        h.update(b"\0")
        h.update(sha.encode())
        h.update(b"\0")
    for rel, sha in referenced_sources:
        h.update(b"ref\0")
        h.update(rel.encode())
        h.update(b"\0")
        h.update(sha.encode())
        h.update(b"\0")
    return h.hexdigest()


def _run_node(root: Path, cfg, files: list[str], cache_dir: Path) -> tuple[list[dict], str | None, dict]:
    """Run analyze.mjs for one batch; returns (records, error, meta)."""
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
    meta = {}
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
                if isinstance(data.get("meta"), dict):
                    meta = data["meta"]
                if data.get("error"):
                    error = str(data["error"])
                else:
                    return list(data.get("records", [])), None, meta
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
    return [], error, meta


def refresh(root, cfg, changed_files) -> dict:
    """Analyze changed frontend files; cache per-file semantic records.

    Returns a stats dict; never raises. Existing keys are preserved; Phase 2
    adds provider/provenance keys, a run journal and cache diagnostics.
    """
    started = time.time()
    root = Path(root)
    cfg = _cfg(cfg)
    cfg["app_dir"] = _resolve_app_dir(root, cfg["app_dir"], cfg.get("tsconfig"))
    provider_fingerprint = _provider_fingerprint()
    stats = {
        "available": True,
        "provider": PROVIDER,
        "provider_version": PROVIDER_VERSION,
        "provider_fingerprint": provider_fingerprint,
        "schema": SCHEMA,
        "app_dir": cfg["app_dir"],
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
    cache_dir = _cache_dir(root, cfg)

    def _finish(result):
        diag = _scan_cache(root, cfg, provider_fingerprint)
        result["diagnostics"] = {
            "total": diag["total"],
            "fresh": diag["fresh"],
            "legacy": diag["legacy"],
            "stale": diag["stale"],
            "orphaned": diag["orphaned"],
            "incompatible": diag["incompatible"],
            "corrupt": diag["corrupt"],
        }
        result["elapsed_seconds"] = round(time.time() - started, 3)
        return result

    def _journal(outcome, **extra):
        previous = _read_run_meta(cache_dir)
        meta = {
            **previous,
            "provider": PROVIDER,
            "version": PROVIDER_VERSION,
            "fingerprint": provider_fingerprint,
            "schema": SCHEMA,
            "last_attempt": _now_iso(),
            "last_outcome": outcome,
        }
        if outcome == "success":
            meta["last_success"] = meta["last_attempt"]
            meta["last_success_fingerprint"] = provider_fingerprint
        meta.update(extra)
        _write_run_meta(cache_dir, meta)

    try:
        if not cfg["enabled"]:
            stats["skipped"] = "disabled"
            stats["available"] = False
            stats["reason"] = "semantic.typescript.enabled is false"
            _journal("disabled", errors=[])
            return _finish(stats)
        ok, reason = _typescript_available(root, cfg)
        if not ok:
            stats["available"] = False
            stats["reason"] = reason
            _journal("unavailable", errors=[reason])
            return _finish(stats)

        cache_dir.mkdir(parents=True, exist_ok=True)
        run_cache = cache_dir / "_program-run.json"
        program_key = _program_key(root, cfg)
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
            _journal("no-work", errors=[])
            return _finish(stats)

        # Skip matching records only during an incremental run. A full reindex
        # intentionally rewrites same-source-hash records produced by old logic.
        todo = []  # (rel, sha)
        for rel in candidates:
            sha = _sha256(root / rel)
            if not sha:
                continue
            if not full_reindex_reason and _fresh_record(
                    cache_dir, rel, sha, provider_fingerprint) is not None:
                stats["cached"] += 1
            else:
                todo.append((rel, sha))

        if not todo:
            _journal("no-work", errors=[])
            return _finish(stats)

        # batch analyzer invocations
        batch_size = max(1, cfg["batch_size"])
        sha_by_rel = dict(todo)
        ts_meta = {}
        for i in range(0, len(todo), batch_size):
            batch = todo[i:i + batch_size]
            files = [rel for rel, _ in batch]
            stats["batches"] += 1
            records, error, meta = _run_node(root, cfg, files, cache_dir)
            if meta:
                ts_meta = meta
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
                record = dict(record)
                # Stamp provider provenance at cache-write time.
                record["provider_version"] = PROVIDER_VERSION
                record["provider_fingerprint"] = provider_fingerprint
                try:
                    out = _record_path(cache_dir, sha)
                    from project_inventory import sanitized_value
                    out.write_text(json.dumps(sanitized_value(record), ensure_ascii=False), encoding="utf-8")
                    stats["records_written"] += 1
                except OSError as exc:
                    stats["errors"].append(f"cache write failed for {rel}: {exc}")
                stats["analyzed"] += 1
                stats["relations"] += len(record.get("relations", []))
                stats["endpoints"] += len(record.get("endpoints", []))
                stats["unresolved"] += len(record.get("unresolved", []))
        if ts_meta:
            stats["typescript_version"] = ts_meta.get("typescript_version")
            stats["node_version"] = ts_meta.get("node")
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
            _journal("success", files_analyzed=stats["analyzed"],
                     typescript_version=ts_meta.get("typescript_version"),
                     node_version=ts_meta.get("node"),
                     errors=[])
        else:
            _journal("failed", errors=stats["errors"][-20:])

        return _finish(stats)
    except Exception as exc:  # never raise
        stats["available"] = True
        stats["error"] = f"{type(exc).__name__}: {exc}"
        stats["errors"].append(stats["error"])
        return _finish(stats)


def load_records(root, paths=None, cfg=None) -> dict:
    """Read cached records for repo-relative paths (or all cached records).

    Returns {"records": {path: record}, "stale": int, "missing": int}.
    Stale entries (content sha or provider fingerprint changed) are skipped, as
    are records whose schema, status or provider version is incompatible with
    the installed provider; legacy records without a fingerprint remain
    loadable.
    """
    root = Path(root)
    cfg = _cfg(cfg)
    cache_dir = _cache_dir(root, cfg)
    fingerprint = _provider_fingerprint()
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
        if _classify(record, fingerprint) not in LOADABLE_STATES:
            continue  # incompatible with the installed provider
        out["records"][rel] = record
        if wanted is not None and rel in wanted:
            wanted.discard(rel)
    if wanted is not None:
        out["missing"] = len(wanted)
    return out


def _pick_tsconfig(root: Path, cfg) -> str | None:
    names = [cfg["tsconfig"]] if cfg.get("tsconfig") else ["tsconfig.app.json", "tsconfig.json"]
    for name in names:
        path = Path(root) / cfg["app_dir"] / str(name)
        if path.is_file():
            return str(path)
    return None


def provider_status(cfg, root=None):
    """Report TypeScript provider capability with evidence, never raising.

    The return dict is the integration contract consumed by upi.py (via
    ``getattr(module, "provider_status", None)``). Required keys:
    provider, installed, available, operational, last_executed, version,
    fingerprint, record_count, reason, source, errors.
    Diagnostic extras: enabled, node, node_version, typescript (path/version/
    capable/source), tsconfig, app_dir, cache_dir, records_total, fresh, legacy,
    stale, orphaned, incompatible, corrupt, last_run, degradation.
    """
    root_p = Path(root).resolve() if root is not None else Path.cwd()
    cfg = _cfg(cfg)
    cfg["app_dir"] = _resolve_app_dir(root_p, cfg["app_dir"], cfg.get("tsconfig"))
    fingerprint = _provider_fingerprint()
    node = _resolve_node(cfg)
    node_version = _node_version(node)
    package = _typescript_package(root_p, cfg)
    tsconfig = _pick_tsconfig(root_p, cfg)
    cache_dir = _cache_dir(root_p, cfg)
    run_meta = _read_run_meta(cache_dir)
    diag = _scan_cache(root_p, cfg, fingerprint)

    script_present = _ANALYZE_SCRIPT.is_file()
    installed = bool(script_present and node and package["path"])
    available = bool(installed and package["capable"] and tsconfig)
    # A later "no-work" pass must not erase the evidence of an earlier success:
    # operational tracks the last successful run's fingerprint, not the last
    # journal entry's outcome.
    success_fp = str(run_meta.get("last_success_fingerprint") or "")
    if not success_fp and run_meta.get("last_outcome") == "success":
        success_fp = str(run_meta.get("fingerprint") or "")
    operational = bool(
        available
        and run_meta.get("last_success")
        and success_fp == fingerprint
    )
    record_count = diag["fresh"] + diag["legacy"]
    errors = list(run_meta.get("errors") or [])[-10:]
    if package.get("reason") and package.get("reason") not in errors:
        errors.append(package["reason"])
    last_executed = run_meta.get("last_success") or run_meta.get("last_attempt")

    if not cfg["enabled"]:
        reason = "disabled by config (semantic.typescript.enabled=false)"
        degradation = {"degraded": True, "kind": "disabled",
                       "detail": reason,
                       "remediation": "set semantic.typescript.enabled=true"}
    elif not script_present:
        reason = f"analyzer script missing: {_ANALYZE_SCRIPT}"
        degradation = {"degraded": True, "kind": "analyzer-missing",
                       "detail": reason, "remediation": "install semantic/typescript with the engine"}
    elif not node:
        reason = "node executable not found on PATH (Node 24+ required)"
        degradation = {"degraded": True, "kind": "node-missing",
                       "detail": reason, "remediation": "install Node 24+ or set semantic.typescript.node"}
    elif not package["path"]:
        reason = "typescript package not installed under the app dir or repo root"
        degradation = {"degraded": True, "kind": "typescript-missing",
                       "detail": reason,
                       "remediation": "install the app's own typescript 5.x dependency"}
    elif not package["capable"]:
        reason = package["reason"] or "installed typescript package is not a usable compiler API"
        degradation = {"degraded": True, "kind": "typescript-incompatible",
                       "detail": reason,
                       "remediation": "install TypeScript 5.x in the analysed app"}
    elif not tsconfig:
        reason = f"no tsconfig under {Path(root_p) / cfg['app_dir']}"
        degradation = {"degraded": True, "kind": "tsconfig-missing",
                       "detail": reason,
                       "remediation": "set semantic.typescript.app_dir/tsconfig to the app's program"}
    elif not operational:
        outcome = run_meta.get("last_outcome")
        if outcome == "failed":
            reason = f"last analyzer run failed: {(run_meta.get('errors') or ['unknown'])[-1]}"
            kind = "last-run-failed"
        elif outcome == "unavailable":
            reason = f"last analyzer run was unavailable: {(run_meta.get('errors') or ['unknown'])[-1]}"
            kind = "last-run-unavailable"
        elif outcome:
            reason = f"last recorded run is {outcome}; no successful run for the current provider fingerprint"
            kind = "fingerprint-changed"
        else:
            reason = "provider is available but has never executed for this repository/cache"
            kind = "never-executed"
        degradation = {"degraded": True, "kind": kind, "detail": reason,
                       "remediation": "run UPI refresh (or init) to execute the TypeScript analyzer"}
    else:
        reason = "operational: analyzer executed successfully for the current provider fingerprint"
        degradation = {"degraded": False, "kind": None, "detail": "", "remediation": ""}
        if diag["legacy"]:
            reason += f"; {diag['legacy']} legacy record(s) to re-analyze"
        if diag["stale"] or diag["orphaned"] or diag["incompatible"]:
            reason += (f"; cache has {diag['stale']} stale, {diag['orphaned']} orphaned, "
                       f"{diag['incompatible']} incompatible record(s)")

    source = "cache" if diag["total"] else ("typescript-package" if installed else "none")
    return {
        "provider": PROVIDER,
        "installed": installed,
        "available": available,
        "operational": operational,
        "last_executed": last_executed,
        "version": PROVIDER_VERSION,
        "fingerprint": fingerprint,
        "record_count": record_count,
        "reason": reason,
        "source": source,
        "errors": errors,
        "enabled": bool(cfg["enabled"]),
        "node": node,
        "node_version": node_version,
        "typescript": package,
        "typescript_version": package.get("version"),
        "tsconfig": tsconfig,
        "app_dir": cfg["app_dir"],
        "cache_dir": cfg["cache_dir"],
        "records_total": diag["total"],
        "fresh": diag["fresh"],
        "legacy": diag["legacy"],
        "stale": diag["stale"],
        "orphaned": diag["orphaned"],
        "incompatible": diag["incompatible"],
        "corrupt": diag["corrupt"],
        "stale_files": diag["stale_files"],
        "orphaned_files": diag["orphaned_files"],
        "incompatible_files": diag["incompatible_files"],
        "last_run": run_meta or None,
        "degradation": degradation,
    }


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
