"""UPI Phase 3 - C# semantic records orchestrator (project-agnostic).

Drives the Roslyn-based analyzer under semantic/csharp and manages the on-disk
cache at docs/architecture/semantic-cache/csharp/<sha256>.json.

Public interface (loaded via importlib like execution_flow.py):
    refresh(root, cfg, changed_files) -> dict
    load_records(root, paths=None) -> dict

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
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

SCHEMA = "upi-semantic/1"
DEFAULT_CACHE_DIR = "docs/architecture/semantic-cache/csharp"
DEFAULT_PROJECT = "semantic/csharp"
LEGACY_PROJECT = "tools/upi/semantic/csharp"
DEFAULT_CONFIG = "Release"
EXCLUDED_PARTS = {
    ".git", ".svn", ".hg", "node_modules", "bin", "obj", "dist", "build",
    "coverage", ".next", ".nuxt", "__pycache__", ".venv", "venv", ".idea",
    ".vs", ".turbo", ".cache", ".tmp", ".verification", ".api-current",
    ".playwright-mcp", ".codex", ".devin", ".vscode", "testresults",
    "artifacts", "db_backups", "packages", ".nuget", "docs", "documentation",
}
FRESH_STATUSES = {"ok", "partial", "skipped"}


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


def _fresh(rec_path, rel, sha):
    rec = _read_record(rec_path)
    return (
        rec is not None
        and rec.get("schema") == SCHEMA
        and rec.get("sha256") == sha
        and rec.get("file") == rel
        and rec.get("status") in FRESH_STATUSES
    )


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


def _run_analyzer(root, c, cache_dir, rel_paths):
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
    try:
        cmd = [
            dotnet, str(dll),
            "--root", str(root),
            "--cache", str(cache_dir),
            "--files-file", list_file,
        ]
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
                "reason": f"analyzer exited {proc.returncode}: {(proc.stderr or '')[-400:]}",
            }
        return {"available": True, "summary": summary or {}}
    except subprocess.TimeoutExpired:
        return {"available": False, "reason": f"analyzer timed out after {c['timeout_seconds']}s"}
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"analyzer invocation failed: {exc}"}
    finally:
        try:
            os.unlink(list_file)
        except OSError:
            pass


def refresh(root, cfg, changed_files):
    """Analyze changed .cs files and update the semantic cache.

    Returns a dict; never raises. On analyzer unavailability returns
    {"available": False, "reason": ...}.
    """
    c = _csharp_cfg(cfg)
    if not c["enabled"]:
        return {"available": False, "reason": "semantic.csharp.enabled is false"}

    root_p = Path(root)
    if not root_p.is_dir():
        return {"available": False, "reason": f"root not found: {root}"}

    # Collect existing .cs files needing (re)analysis.
    todo = []  # (rel, sha)
    already = 0
    cache_dir = _cache_dir(root_p, c)
    for raw in changed_files or []:
        rel = str(raw).replace("\\", "/").lstrip("/")
        if not _is_cs_source(rel):
            continue
        abs_path = root_p / rel
        try:
            if not abs_path.is_file():
                continue
        except OSError:
            continue
        try:
            sha = _sha256_file(abs_path)
        except OSError:
            continue
        if _fresh(_record_path(cache_dir, sha), rel, sha):
            already += 1
            continue
        todo.append((rel, sha))

    stats = {"available": True, "analyzed": 0, "cached": already,
             "requested": len(changed_files or []), "records": {}}
    if not todo:
        return stats

    # dotnet availability check up-front for a clean degradation.
    dotnet = c["dotnet"]
    if shutil.which(dotnet) is None and not Path(dotnet).exists():
        return {"available": False, "reason": f"dotnet executable not found: {dotnet}"}

    batch_size = max(1, c["batch_size"])
    analyzed_paths = []
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        rels = [rel for rel, _ in batch]
        result = _run_analyzer(root_p, c, cache_dir, rels)
        if not result.get("available"):
            return {"available": False, "reason": result.get("reason", "analyzer failed")}
        analyzed_paths.extend(rels)
        stats["analyzed"] += len(batch)

    # Load back the fresh records for the analyzed files.
    records = {}
    for rel, sha in todo:
        rec = _read_record(_record_path(cache_dir, sha))
        if rec is not None and rec.get("file") == rel:
            records[rel] = rec
    stats["records"] = records
    return stats


def load_records(root, paths=None):
    """Return {repo_rel_path: record} for cached semantic records.

    paths: iterable of repo-relative .cs paths, or None for all cached records.
    Stale records (sha mismatch with current file bytes) are skipped when the
    source file still exists; records for deleted files are skipped too.
    """
    root_p = Path(root)
    out = {}
    if paths is not None:
        for raw in paths:
            rel = str(raw).replace("\\", "/").lstrip("/")
            abs_path = root_p / rel
            try:
                if not abs_path.is_file():
                    continue
                sha = _sha256_file(abs_path)
            except OSError:
                continue
            rec = _read_record(_record_path(_cache_dir(root_p, _csharp_cfg({})), sha))
            if rec is not None and rec.get("file") == rel and rec.get("sha256") == sha:
                out[rel] = rec
        return out

    cache_dir = _cache_dir(root_p, _csharp_cfg({}))
    if not cache_dir.is_dir():
        return out
    for jf in cache_dir.glob("*.json"):
        rec = _read_record(jf)
        if rec is None or rec.get("schema") != SCHEMA:
            continue
        rel = rec.get("file")
        if not rel:
            continue
        abs_path = root_p / str(rel)
        try:
            if not abs_path.is_file():
                continue
            if _sha256_file(abs_path) != rec.get("sha256"):
                continue  # stale
        except OSError:
            continue
        out[str(rel)] = rec
    return out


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
