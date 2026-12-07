"""UPI Phase 3 - C# semantic records orchestrator (project-agnostic).

Drives the Roslyn-based analyzer under semantic/csharp and manages the on-disk
cache at docs/architecture/semantic-cache/csharp/<sha256>.json.

Public interface (loaded via importlib like execution_flow.py):
    refresh(root, cfg, changed_files) -> dict
    load_records(root, paths=None) -> dict
    provider_status(cfg, root=None) -> dict      (Phase 2 provenance/status API)

Config keys read from cfg.get("semantic", {}).get("csharp", {}):
    enabled            bool   default True
    dotnet             str    dotnet executable (default "dotnet")
    project            str    analyzer project dir rel to root
                         (default: the bundled semantic/csharp project, falling
                         back to tools/upi/semantic/csharp for old layouts)
    configuration      str    build configuration (default "Release")
    cache_dir          str    rel cache dir
                         (default "docs/architecture/semantic-cache/csharp")
    batch_size         int    files per analyzer invocation (default 200)
    timeout_seconds    int    per-invocation timeout (default 300)
    build_if_missing   bool   run `dotnet build` when dll absent (default True)
    project_namespaces list   optional namespace prefixes marking project symbols
                         (default [] = no namespace constraint/preference).
                         Passed to the analyzer as --namespace-prefixes.

Requires .NET SDK 10 and a one-time NuGet restore of
Microsoft.CodeAnalysis.CSharp 4.14.0 to build the analyzer. Missing
dotnet/SDK/NuGet access degrades to {"available": False, ...} and the engine
stays heuristic-only; nothing here is fatal.

Phase 2 provenance model
------------------------
Every record written by the analyzer carries ``provider_version`` and
``provider_fingerprint`` (a sha256 over the driver + analyzer sources and the
project file). This lets the driver distinguish:

    fresh         schema/file/sha match and the fingerprint matches the
                  currently installed provider
    legacy        valid record with no fingerprint (written before provenance
                  existed); still loadable, re-analyzed on the next refresh
    stale         the source file exists but its bytes, or the provider
                  fingerprint, changed since analysis (re-analyzed next refresh)
    orphaned      the record names a source file that no longer exists
    incompatible  schema, status or provider version does not match this provider
    corrupt       the cache file is not readable JSON

A per-cache run journal (``_provider-run.json``) records the last execution,
its fingerprint, outcome and errors, so "installed", "available", "operational"
and "previously executed" are separate, evidence-backed facts.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

PROVIDER = "csharp"
PROVIDER_VERSION = "1.3.1"
SCHEMA = "upi-semantic/1"
DEFAULT_CACHE_DIR = "docs/architecture/semantic-cache/csharp"
DEFAULT_PROJECT = "semantic/csharp"
LEGACY_PROJECT = "tools/upi/semantic/csharp"
DEFAULT_CONFIG = "Release"
RUN_META_NAME = "_provider-run.json"
EXCLUDED_PARTS = {
    ".git", ".svn", ".hg", "node_modules", "bin", "obj", "dist", "build",
    "coverage", ".next", ".nuxt", "__pycache__", ".venv", "venv", ".idea",
    ".vs", ".turbo", ".cache", ".tmp", ".verification", ".api-current",
    ".playwright-mcp", ".codex", ".devin", ".vscode", "testresults",
    "artifacts", "db_backups", "packages", ".nuget", "docs", "documentation",
}
FRESH_STATUSES = {"ok", "partial", "skipped"}
LOADABLE_STATES = {"fresh", "legacy"}
# Configuration that can change compilation/resolution for every source file in
# a project: a change here forces a conservative full reanalysis.
BUILD_CONFIG_SUFFIXES = {".csproj", ".props", ".targets", ".sln"}
BUILD_CONFIG_NAMES = {
    "global.json", "nuget.config", "directory.build.props",
    "directory.build.targets", "directory.packages.props", "packages.lock.json",
}

_DOTNET_VERSION_CACHE = {}


def _now_iso():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def _csharp_cfg(cfg):
    sem = (cfg or {}).get("semantic", {}) if isinstance(cfg, dict) else {}
    c = sem.get("csharp", {}) if isinstance(sem, dict) else {}
    raw_ns = c.get("project_namespaces") or []
    if isinstance(raw_ns, str):
        raw_ns = [part.strip() for part in raw_ns.split(",")]
    namespaces = [str(p).strip() for p in raw_ns if str(p).strip()]
    return {
        "enabled": c.get("enabled", True),
        "dotnet": c.get("dotnet", "dotnet"),
        "project": c.get("project"),  # None -> auto-discover the bundled project
        "configuration": c.get("configuration", DEFAULT_CONFIG),
        "cache_dir": c.get("cache_dir", DEFAULT_CACHE_DIR),
        "batch_size": int(c.get("batch_size", 200)),
        "timeout_seconds": int(c.get("timeout_seconds", 300)),
        "build_if_missing": c.get("build_if_missing", True),
        "project_namespaces": namespaces,
    }


def _project_dir(root, c):
    """Resolve the analyzer project dir: config wins, else the bundled project."""
    project = c.get("project")
    if project:
        p = Path(project)
        return p if p.is_absolute() else Path(root) / p
    for rel in (DEFAULT_PROJECT, LEGACY_PROJECT):
        if (Path(root) / rel / "UpiSemantic.csproj").is_file():
            return Path(root) / rel
    return Path(__file__).resolve().parent / "semantic" / "csharp"


def _is_cs_source(rel):
    p = PurePosixPath(rel)
    if p.suffix.lower() != ".cs":
        return False
    parts = {part.lower() for part in p.parts[:-1]}
    return not (parts & EXCLUDED_PARTS) and not any(
        part.startswith(".") for part in p.parts[:-1]
    )


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _cache_dir(root, c):
    cd = c["cache_dir"]
    p = Path(cd)
    return p if p.is_absolute() else Path(root) / cd


def _record_path(cache_dir, sha):
    return cache_dir / f"{sha}.json"


def _read_record(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            rec = json.load(fh)
        return rec if isinstance(rec, dict) else None
    except Exception:
        return None


def _provider_fingerprint(root, c=None):
    """sha256 over the driver, analyzer sources and project file.

    Deterministic across builds (source-derived, not binary-derived), so a
    rebuild with identical sources keeps records valid while any logic change
    invalidates them. Falls back to the built dll when sources are absent.
    """
    c = c or _csharp_cfg({})
    proj = _project_dir(root, c)
    parts = [Path(__file__).resolve(), proj / "UpiSemantic.csproj"]
    try:
        parts.extend(sorted(proj.glob("*.cs")))
    except OSError:
        pass
    digest = hashlib.sha256()
    found = False
    for path in parts:
        try:
            data = path.read_bytes()
        except OSError:
            digest.update(f"missing:{path.name}".encode("utf-8"))
            continue
        found = True
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
    if not found:
        dll = _analyzer_dll(root, c)
        if dll is not None:
            try:
                digest.update(dll.read_bytes())
            except OSError:
                pass
    return digest.hexdigest()


def _classify(rec, fingerprint):
    """State of a cache record whose source file exists with a matching sha."""
    if rec is None:
        return "corrupt"
    if rec.get("schema") != SCHEMA:
        return "incompatible"
    if rec.get("status") not in FRESH_STATUSES:
        return "incompatible"
    version = rec.get("provider_version")
    if version and str(version) != PROVIDER_VERSION:
        return "incompatible"
    stored = rec.get("provider_fingerprint")
    if not stored:
        return "legacy"
    # Analyzer-logic drift is staleness, not corruption: the record is
    # re-analyzed on the next refresh rather than trusted as current.
    return "fresh" if str(stored) == fingerprint else "stale"


def _fresh(rec_path, rel, sha, fingerprint):
    """True only for a record produced by the currently installed provider logic.

    Legacy records (no fingerprint) are loadable but not fresh, so the next
    refresh re-analyzes them and stamps provenance.
    """
    rec = _read_record(rec_path)
    return (
        rec is not None
        and rec.get("sha256") == sha
        and rec.get("file") == rel
        and _classify(rec, fingerprint) == "fresh"
    )


def _build_config_paths(root):
    """Every build configuration file that can change C# resolution.

    Walked from the filesystem, not the engine's indexed source list, because
    ``.csproj`` is only indexed when a repository opts into that extension.
    Vendor/output trees are pruned; they never contain project configuration
    that the analyzer reads.
    """
    found = set()
    prune = EXCLUDED_PARTS | {"node_modules", ".git", ".venv", "venv", "dist",
                              "coverage", ".tmp", ".idea"}
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in prune)
        for name in files:
            lowered = name.lower()
            if lowered in BUILD_CONFIG_NAMES or \
                    PurePosixPath(lowered).suffix in BUILD_CONFIG_SUFFIXES:
                found.add(Path(current) / name)
    return sorted(found)


def _eligible_sources(root):
    """Every analyzable C# source, repo-relative and excluding vendor trees."""
    out = []
    prune = EXCLUDED_PARTS | {"node_modules", ".git", ".venv", "venv", "dist",
                              "coverage", ".tmp", ".idea"}
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in prune)
        for name in files:
            if not name.lower().endswith(".cs"):
                continue
            rel = (Path(current) / name).relative_to(root).as_posix()
            if _is_cs_source(rel):
                out.append(rel)
    return sorted(out)


def _config_signature(paths):
    digest = hashlib.sha256()
    for path in paths:
        try:
            relative = path.as_posix().encode("utf-8")
            payload = path.read_bytes()
        except OSError:
            continue
        digest.update(relative)
        digest.update(b"\0")
        digest.update(payload)
        digest.update(b"\0")
    return digest.hexdigest()


def _remember_build_signature(path, signature):
    """Persist the build-config signature inside the provider cache only."""
    if not signature:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(signature + "\n", encoding="utf-8")
    except OSError:
        pass


def _prior_edges(cache_dir, fingerprint):
    """``{dependent_file: {declaration_file, ...}}`` from loadable records."""
    edges = {}
    try:
        files = sorted(cache_dir.glob("*.json"))
    except OSError:
        return edges
    for path in files:
        if path.name.startswith("_") or path.name.startswith("."):
            continue
        rec = _read_record(path)
        if not rec or rec.get("provider") != PROVIDER:
            continue
        if _classify(rec, fingerprint) not in LOADABLE_STATES:
            continue
        target = rec.get("file")
        if not target:
            continue
        for rel in rec.get("relations") or []:
            declared = rel.get("to_file")
            if declared and declared != target:
                edges.setdefault(declared, set()).add(target)
    return edges


def _dependency_closure(cache_dir, fingerprint, seeds):
    """Transitive reverse dependency closure of the changed declarations.

    A signature, overload or namespace change alters resolution in every file
    that previously resolved a relation into the changed file, even though the
    consumer's own bytes are unchanged. Consumers whose relations are reported
    unresolved force a whole-project reanalysis instead (see ``refresh``).
    """
    edges = _prior_edges(cache_dir, fingerprint)
    closure = set()
    frontier = set(seeds)
    while frontier:
        dependents = set()
        for declared in frontier:
            dependents |= edges.get(declared, set())
        dependents -= closure | set(seeds)
        if not dependents:
            break
        closure |= dependents
        frontier = dependents
    return closure


def _analyzer_dll(root, c):
    proj = _project_dir(root, c)
    tfm = "net10.0"
    cand = proj / "bin" / c["configuration"] / tfm / "upi-semantic-cs.dll"
    if cand.exists():
        return cand
    # fall back to any configuration
    b = proj / "bin"
    if b.exists():
        for dll in b.glob(f"*/{tfm}/upi-semantic-cs.dll"):
            return dll
    return None


def _dotnet_version(dotnet):
    """Cached `dotnet --version` probe (None when it cannot be executed)."""
    key = str(dotnet)
    if key in _DOTNET_VERSION_CACHE:
        return _DOTNET_VERSION_CACHE[key][0]
    version = None
    try:
        proc = subprocess.run(
            [str(dotnet), "--version"], capture_output=True, text=True, timeout=30
        )
        if proc.returncode == 0:
            version = (proc.stdout or "").strip().splitlines()[-1].strip() or None
    except Exception:  # noqa: BLE001 - probe only
        version = None
    _DOTNET_VERSION_CACHE[key] = (version,)
    return version


def _dotnet_path(c):
    dotnet = c["dotnet"]
    which = shutil.which(dotnet)
    if which:
        return which
    if Path(dotnet).exists():
        return str(Path(dotnet))
    return None


def _ensure_analyzer(root, c):
    """Return (dll_path_or_None, error_or_None)."""
    dll = _analyzer_dll(root, c)
    if dll is not None:
        return dll, None
    if not c["build_if_missing"]:
        return None, "analyzer dll not built and build_if_missing=false"
    dotnet = c["dotnet"]
    if shutil.which(dotnet) is None and not Path(dotnet).exists():
        return None, f"dotnet executable not found: {dotnet}"
    proj = _project_dir(root, c) / "UpiSemantic.csproj"
    if not proj.exists():
        return None, f"analyzer project missing: {proj}"
    try:
        proc = subprocess.run(
            [dotnet, "build", str(proj), "-c", c["configuration"], "--nologo"],
            cwd=str(root), capture_output=True, text=True,
            timeout=c["timeout_seconds"],
        )
    except Exception as exc:  # noqa: BLE001
        return None, f"dotnet build failed: {exc}"
    dll = _analyzer_dll(root, c)
    if dll is None:
        tail = (proc.stderr or proc.stdout or "")[-800:]
        return None, f"dotnet build produced no dll: {tail}"
    return dll, None


def _run_analyzer(root, c, cache_dir, rel_paths, fingerprint=""):
    """Invoke analyzer for a batch of repo-relative .cs paths."""
    dll, err = _ensure_analyzer(root, c)
    if dll is None:
        return {"available": False, "reason": err}
    dotnet = c["dotnet"]
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", delete=False, encoding="utf-8", newline="\n"
    ) as tf:
        tf.write("\n".join(rel_paths))
        list_file = tf.name
    staged = None
    try:
        import re
        from project_inventory import sanitized, sanitized_value
        cache_dir.mkdir(parents=True, exist_ok=True)
        staged = tempfile.TemporaryDirectory(prefix="upi-cs-unpublished-", dir=cache_dir.parent)
        cmd = [
            dotnet, str(dll),
            "--root", str(root),
            "--cache", staged.name,
            "--files-file", list_file,
            "--provider-version", PROVIDER_VERSION,
        ]
        if fingerprint:
            cmd += ["--provider-fingerprint", fingerprint]
        namespaces = c.get("project_namespaces") or []
        if namespaces:
            cmd += ["--namespace-prefixes", ",".join(namespaces)]
        proc = subprocess.run(
            cmd, cwd=str(root), capture_output=True, text=True,
            timeout=c["timeout_seconds"],
        )
        out = (proc.stdout or "").strip().splitlines()
        summary = None
        for line in reversed(out):
            line = line.strip()
            if line.startswith("{"):
                try:
                    summary = json.loads(line)
                    break
                except Exception:
                    continue
        if proc.returncode != 0 and summary is None:
            return {
                "available": False,
                "reason": f"analyzer exited {proc.returncode}: {sanitized((proc.stderr or chr(32))[-400:])}",
            }
        for artifact in Path(staged.name).glob("*.json"):
            if not re.fullmatch(r"[a-fA-F0-9]{64}\.json", artifact.name):
                continue
            value = sanitized_value(json.loads(artifact.read_text(encoding="utf-8")))
            artifact.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            os.replace(artifact, cache_dir / artifact.name)
        return {"available": True, "summary": sanitized_value(summary or {})}
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": f"analyzer timed out after {c['timeout_seconds']}s"}
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"analyzer invocation failed: {exc}"}
    finally:
        if staged is not None:
            staged.cleanup()
        try:
            os.unlink(list_file)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Run journal and cache diagnostics
# ---------------------------------------------------------------------------

def _run_meta_path(cache_dir):
    return Path(cache_dir) / RUN_META_NAME


def _read_run_meta(cache_dir):
    try:
        with open(_run_meta_path(cache_dir), "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}


def _write_run_meta(cache_dir, meta):
    try:
        cache_dir = Path(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = _run_meta_path(cache_dir)
        tmp = path.with_suffix(f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def _scan_cache(root, c, fingerprint):
    """Classify every cache record: fresh/legacy/stale/orphaned/incompatible/corrupt."""
    root = Path(root)
    cache_dir = _cache_dir(root, c)
    result = {
        "cache_dir": str(cache_dir),
        "total": 0,
        "fresh": 0, "legacy": 0, "stale": 0, "orphaned": 0,
        "incompatible": 0, "corrupt": 0,
        "records": [], "orphaned_files": [], "stale_files": [],
        "incompatible_files": [],
    }
    if not cache_dir.is_dir():
        return result
    try:
        files = sorted(cache_dir.glob("*.json"))
    except OSError:
        return result
    for jf in files:
        if jf.name.startswith("_") or jf.name.startswith("."):
            continue  # run journal / analyzer temporaries, not records
        result["total"] += 1
        rec = _read_record(jf)
        rel = (rec or {}).get("file")
        if not rel:
            result["corrupt"] += 1
            continue
        rel = str(rel).replace("\\", "/")
        abs_path = root / rel
        try:
            if not abs_path.is_file():
                result["orphaned"] += 1
                if len(result["orphaned_files"]) < 100:
                    result["orphaned_files"].append(rel)
                continue
            sha = _sha256_file(abs_path)
        except OSError:
            result["corrupt"] += 1
            continue
        if sha != rec.get("sha256"):
            result["stale"] += 1
            if len(result["stale_files"]) < 100:
                result["stale_files"].append(rel)
            continue
        state = _classify(rec, fingerprint)
        result[state] = result.get(state, 0) + 1
        if state in LOADABLE_STATES and len(result["records"]) < 5000:
            result["records"].append(rel)
        if state == "incompatible" and len(result["incompatible_files"]) < 100:
            result["incompatible_files"].append(rel)
        elif state == "stale" and len(result["stale_files"]) < 100:
            result["stale_files"].append(rel)
    return result


# ---------------------------------------------------------------------------
# refresh / load
# ---------------------------------------------------------------------------

def refresh(root, cfg, changed_files):
    """Analyze changed .cs files and update the semantic cache.

    Returns a dict; never raises. On analyzer unavailability returns
    {"available": False, "reason": ...}. The return dict is backward compatible;
    Phase 2 adds provider/provenance keys and cache diagnostics.
    """
    c = _csharp_cfg(cfg)
    root_p = Path(root)
    cache_dir = _cache_dir(root_p, c)
    fingerprint = _provider_fingerprint(root_p, c)
    stats = {
        "available": True,
        "provider": PROVIDER,
        "provider_version": PROVIDER_VERSION,
        "provider_fingerprint": fingerprint,
        "analyzed": 0,
        "cached": 0,
        "requested": len(changed_files or []),
        "records": {},
        "errors": [],
    }

    def _finish(result):
        diag = _scan_cache(root_p, c, fingerprint)
        result["diagnostics"] = {
            "total": diag["total"],
            "fresh": diag["fresh"],
            "legacy": diag["legacy"],
            "stale": diag["stale"],
            "orphaned": diag["orphaned"],
            "incompatible": diag["incompatible"],
            "corrupt": diag["corrupt"],
        }
        return result

    if not c["enabled"]:
        return _finish({**stats, "available": False,
                        "reason": "semantic.csharp.enabled is false"})
    if not root_p.is_dir():
        return _finish({**stats, "available": False,
                        "reason": f"root not found: {root}"})

    # Seeds: changed .cs files (present) and removed/renamed .cs paths. A
    # removed declaration is still a seed: its previous consumers must be
    # recompiled even though the declaration's bytes no longer exist.
    seeds = set()
    removed = set()
    for raw in changed_files or []:
        rel = str(raw).replace("\\", "/").lstrip("/")
        if not _is_cs_source(rel):
            continue
        if (root_p / rel).is_file():
            seeds.add(rel)
        else:
            removed.add(rel)

    # A build-configuration change (csproj, Directory.Build.*, global.json,
    # NuGet files) can alter resolution for every compilation unit. The exact
    # impact is not derivable from prior relations, so the reanalysis is
    # conservative and explicitly reported.
    build_configs = _build_config_paths(root_p)
    build_sig_file = cache_dir / "_build-config.sha256"
    build_signature = _config_signature(build_configs) if build_configs else ""
    previous_build = ""
    try:
        if build_sig_file.is_file():
            previous_build = build_sig_file.read_text(encoding="utf-8").strip()
    except OSError:
        previous_build = ""
    # The first observation only records a baseline (init/backfill already
    # analyses everything); a later difference means the build graph moved.
    build_changed = bool(build_signature) and bool(previous_build) \
        and build_signature != previous_build

    closure = set()
    if changed_files is None:
        stats["reason"] = "no-changed-files"
    elif build_changed:
        stats["reason"] = "build-config-changed"
        stats["conservative_reanalysis"] = True
        closure = set(_eligible_sources(root_p))
    elif seeds or removed:
        # Per-file analysis means a previously partial record does not corrupt
        # its dependents' stored facts; partial coverage stays reported through
        # `semantic_coverage` (SEM-04) and never widens the incremental scope.
        closure = _dependency_closure(cache_dir, fingerprint, seeds | removed)
        closure = {rel for rel in closure if _is_cs_source(rel)
                   and (root_p / rel).is_file()}
        if closure:
            stats["reason"] = "dependency-closure"
        else:
            stats["reason"] = "content-changed"
    else:
        stats["reason"] = "no-changed-files"

    todo = []  # (rel, sha)
    already = 0
    for rel in sorted(seeds | closure):
        abs_path = root_p / rel
        try:
            sha = _sha256_file(abs_path)
        except OSError:
            continue
        # A dependent is forced even when its own bytes (and cache record) are
        # unchanged: the declaration it resolved against moved.
        if rel not in closure and _fresh(_record_path(cache_dir, sha), rel, sha, fingerprint):
            already += 1
            continue
        todo.append((rel, sha))

    stats["cached"] = already
    stats["dependency_closure"] = len(closure)
    stats["removed_seeds"] = len(removed)
    if build_signature:
        stats["build_signature"] = build_signature[:16]
    if not todo:
        _remember_build_signature(build_sig_file, build_signature)
        prev = _read_run_meta(cache_dir)
        success_fp = str(prev.get("last_success_fingerprint") or "")
        if not success_fp and prev.get("last_outcome") == "success":
            success_fp = str(prev.get("fingerprint") or "")
        _write_run_meta(cache_dir, {
            **prev,
            "provider": PROVIDER,
            "version": PROVIDER_VERSION,
            "fingerprint": fingerprint,
            "schema": SCHEMA,
            "last_attempt": _now_iso(),
            "last_outcome": "no-work",
            "last_success": prev.get("last_success"),
            "last_success_fingerprint": success_fp,
            "errors": [],
        })
        return _finish(stats)

    # dotnet availability check up-front for a clean degradation.
    dotnet = c["dotnet"]
    if shutil.which(dotnet) is None and not Path(dotnet).exists():
        reason = f"dotnet executable not found: {dotnet}"
        _write_run_meta(cache_dir, {
            **_read_run_meta(cache_dir),
            "provider": PROVIDER, "version": PROVIDER_VERSION,
            "fingerprint": fingerprint, "schema": SCHEMA,
            "last_attempt": _now_iso(), "last_outcome": "unavailable",
            "errors": [reason],
        })
        return _finish({**stats, "available": False, "reason": reason})

    batch_size = max(1, c["batch_size"])
    summary = {}
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        rels = [rel for rel, _ in batch]
        result = _run_analyzer(root_p, c, cache_dir, rels, fingerprint)
        if not result.get("available"):
            reason = result.get("reason", "analyzer failed")
            stats["errors"].append(reason)
            _write_run_meta(cache_dir, {
                **_read_run_meta(cache_dir),
                "provider": PROVIDER, "version": PROVIDER_VERSION,
                "fingerprint": fingerprint, "schema": SCHEMA,
                "last_attempt": _now_iso(), "last_outcome": "failed",
                "errors": [reason],
            })
            return _finish({**stats, "available": False, "reason": reason})
        summary = result.get("summary") or {}
        stats["analyzed"] += len(batch)

    # Load back the fresh records for the analyzed files.
    records = {}
    for rel, sha in todo:
        rec = _read_record(_record_path(cache_dir, sha))
        if rec is not None and rec.get("file") == rel:
            records[rel] = rec
    stats["records"] = records
    if summary.get("error_count"):
        stats["errors"].extend(str(e) for e in (summary.get("errors") or []))
    stats["analyzer"] = {
        "processed": summary.get("processed"),
        "written": summary.get("written"),
        "cached": summary.get("cached"),
        "skipped": summary.get("skipped"),
        "unavailable": summary.get("unavailable"),
        "error_count": summary.get("error_count"),
    }
    prev = _read_run_meta(cache_dir)
    _write_run_meta(cache_dir, {
        "provider": PROVIDER,
        "version": PROVIDER_VERSION,
        "fingerprint": fingerprint,
        "schema": SCHEMA,
        "last_attempt": _now_iso(),
        "last_success": _now_iso(),
        "last_success_fingerprint": fingerprint,
        "last_outcome": "success",
        "files_analyzed": stats["analyzed"],
        "analyzer": stats["analyzer"],
        "errors": stats["errors"][-20:],
        "previous_outcome": prev.get("last_outcome"),
    })
    _remember_build_signature(build_sig_file, build_signature)
    return _finish(stats)


def load_records(root, paths=None):
    """Return {repo_rel_path: record} for cached semantic records.

    paths: iterable of repo-relative .cs paths, or None for all cached records.
    Stale records (source bytes or provider fingerprint changed since analysis)
    and records whose schema, status or provider version is incompatible with
    the installed provider are skipped; legacy records without a fingerprint are
    still returned (they are re-analyzed on the next refresh).
    """
    root_p = Path(root)
    out = {}
    c = _csharp_cfg({})
    cache_dir = _cache_dir(root_p, c)
    if not cache_dir.is_dir():
        return out
    fingerprint = _provider_fingerprint(root_p, c)
    if paths is not None:
        wanted = {str(p).replace("\\", "/").lstrip("/") for p in paths}
    else:
        wanted = None
    try:
        files = sorted(cache_dir.glob("*.json"))
    except OSError:
        return out
    for jf in files:
        if jf.name.startswith("_") or jf.name.startswith("."):
            continue
        rec = _read_record(jf)
        if rec is None or rec.get("schema") != SCHEMA:
            continue
        rel = str(rec.get("file") or "").replace("\\", "/")
        if not rel or (wanted is not None and rel not in wanted):
            continue
        abs_path = root_p / rel
        try:
            if not abs_path.is_file():
                continue
            if _sha256_file(abs_path) != rec.get("sha256"):
                continue  # stale
        except OSError:
            continue
        if _classify(rec, fingerprint) not in LOADABLE_STATES:
            continue  # incompatible with the installed provider
        out[rel] = rec
    return out


# ---------------------------------------------------------------------------
# Provider status (Phase 2)
# ---------------------------------------------------------------------------

def provider_status(cfg, root=None):
    """Report C# provider capability with evidence, never raising.

    The return dict is the integration contract consumed by upi.py (via
    ``getattr(module, "provider_status", None)``). Required keys:
    provider, installed, available, operational, last_executed, version,
    fingerprint, record_count, reason, source, errors.
    Diagnostic extras: enabled, dotnet, dotnet_version, analyzer_dll,
    analyzer_built, cache_dir, records_total, fresh, legacy, stale, orphaned,
    incompatible, corrupt, last_run, degradation.
    """
    root_p = Path(root).resolve() if root is not None else Path.cwd()
    c = _csharp_cfg(cfg)
    fingerprint = _provider_fingerprint(root_p, c)
    proj = _project_dir(root_p, c)
    csproj = proj / "UpiSemantic.csproj"
    dll = _analyzer_dll(root_p, c)
    dotnet = _dotnet_path(c)
    dotnet_version = _dotnet_version(dotnet) if dotnet else None
    run_meta = _read_run_meta(_cache_dir(root_p, c))
    diag = _scan_cache(root_p, c, fingerprint)

    project_present = csproj.is_file()
    analyzer_built = dll is not None
    installed = project_present and analyzer_built
    available = bool(dotnet) and (analyzer_built or (project_present and c["build_if_missing"]))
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
    last_executed = run_meta.get("last_success") or run_meta.get("last_attempt")

    if not c["enabled"]:
        reason = "disabled by config (semantic.csharp.enabled=false)"
        degradation = {"degraded": True, "kind": "disabled",
                       "detail": reason,
                       "remediation": "set semantic.csharp.enabled=true"}
    elif not project_present:
        reason = f"analyzer project missing: {csproj}"
        degradation = {"degraded": True, "kind": "project-missing",
                       "detail": reason,
                       "remediation": "install semantic/csharp with the engine"}
    elif not dotnet:
        reason = f"dotnet executable not found: {c['dotnet']}"
        degradation = {"degraded": True, "kind": "dotnet-missing",
                       "detail": reason,
                       "remediation": "install .NET SDK 10+ or set semantic.csharp.dotnet"}
    elif not analyzer_built:
        reason = "analyzer not built (no upi-semantic-cs.dll); refresh will build it"
        degradation = {"degraded": True, "kind": "analyzer-not-built",
                       "detail": reason,
                       "remediation": "run UPI refresh/init with network or a populated NuGet cache"}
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
                       "remediation": "run UPI refresh (or init) to execute the C# analyzer"}
    else:
        reason = "operational: analyzer executed successfully for the current provider fingerprint"
        degradation = {"degraded": False, "kind": None, "detail": "", "remediation": ""}
        if diag["legacy"]:
            reason += f"; {diag['legacy']} legacy record(s) to re-analyze"
        if diag["stale"] or diag["orphaned"] or diag["incompatible"]:
            reason += (f"; cache has {diag['stale']} stale, {diag['orphaned']} orphaned, "
                       f"{diag['incompatible']} incompatible record(s)")

    source = "cache" if diag["total"] else ("build-artifacts" if installed else "none")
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
        "error": errors[-1] if errors else None,
        "enabled": bool(c["enabled"]),
        "dotnet": dotnet,
        "dotnet_version": dotnet_version,
        "analyzer_project": str(proj),
        "analyzer_dll": str(dll) if dll else None,
        "analyzer_built": analyzer_built,
        "cache_dir": c["cache_dir"],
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


def _cli(argv):
    root = "."
    files = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--root":
            root = argv[i + 1]; i += 2
        elif a == "--files":
            files.extend(x for x in argv[i + 1].split(",") if x.strip()); i += 2
        elif a == "--files-file":
            with open(argv[i + 1], encoding="utf-8") as fh:
                files.extend(x.strip() for x in fh if x.strip()); i += 2
        else:
            i += 1
    cfg = {}
    # minimal cfg load: project override first, then the packaged config
    for cfg_path in (Path(root) / "tools" / "upi" / "upi_config.json",
                     Path(__file__).with_name("upi_config.json"),
                     Path(root) / "upi_config.json",
                     Path(root) / "config" / "upi_config.json"):
        if cfg_path.exists():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                break
            except Exception:
                cfg = {}
    stats = refresh(root, cfg, files)
    slim = {k: v for k, v in stats.items() if k != "records"}
    if "records" in stats:
        slim["record_statuses"] = {
            rel: rec.get("status") for rel, rec in stats["records"].items()
        }
        slim["totals"] = _totals(stats["records"])
    print(json.dumps(slim, indent=2))
    return 0


def _totals(records):
    t = {"symbols": 0, "relations": 0, "endpoints": 0, "unresolved": 0}
    for rec in records.values():
        t["symbols"] += len(rec.get("symbols") or [])
        t["relations"] += len(rec.get("relations") or [])
        t["endpoints"] += len(rec.get("endpoints") or [])
        t["unresolved"] += len(rec.get("unresolved") or [])
    return t


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
