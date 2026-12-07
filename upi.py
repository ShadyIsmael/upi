#!/usr/bin/env python3
"""Universal Project Intelligence (UPI) - stdlib-first repository index and task router.

All generated knowledge stays under <repo>/docs/architecture/. The tool never edits
application source. Parsing is conservative / heuristic, NOT a compiler or Roslyn.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import importlib.util
import inspect
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import uuid
from functools import lru_cache

_flow_spec = importlib.util.spec_from_file_location(
    "upi_execution_flow", Path(__file__).with_name("execution_flow.py")
)
if _flow_spec is None or _flow_spec.loader is None:
    raise ImportError("UPI execution-flow helper is unavailable")
_flow_module = importlib.util.module_from_spec(_flow_spec)
_flow_spec.loader.exec_module(_flow_module)
discover_execution_flow = _flow_module.discover
adaptive_discover_execution_flow = _flow_module.adaptive_discover
adaptive_discover = adaptive_discover_execution_flow

# Semantic execution-graph providers are integrated by parallel work streams and
# may be absent or partially implemented. Load lazily and NEVER let a missing or
# broken module break UPI: every call site is guarded by _EXEC_GRAPH checks.
_EXEC_GRAPH = None
try:
    _eg_spec = importlib.util.spec_from_file_location(
        "upi_execution_graph", Path(__file__).with_name("execution_graph.py")
    )
    if _eg_spec is not None and _eg_spec.loader is not None:
        _eg_candidate = importlib.util.module_from_spec(_eg_spec)
        _eg_spec.loader.exec_module(_eg_candidate)
        _EXEC_GRAPH = _eg_candidate
except Exception:
    _EXEC_GRAPH = None

SCHEMA = 2
ENGINE_VERSION = "1.3.1"
GRAPH_VERSION = 5
NAME = "universal-project-intelligence"
DEFAULT_EXTS = {".cs", ".ts", ".tsx", ".js", ".jsx", ".py", ".sql", ".json"}
DEFAULT_SKIP = {".git", "node_modules", "bin", "obj", "dist", ".venv", "__pycache__", "docs", ".agents"}
SECRET_NAMES = {".env", "secrets.json", "appsettings.secrets.json", "credentials.json", "id_rsa", "id_ed25519"}
IGNORED_SUFFIXES = (".min.js", ".map", ".lock", ".g.cs", ".designer.cs", ".generated.cs", ".d.ts")
STOP = {"the","a","an","and","or","to","in","of","for","with","at","by","on","fix","update","add","modify","change","implement","issue","bug","error","file","page","api","service","module","component","test","tests","project","projects","make","from","new","not","is","does","when","into","analyze","support","feature","get","set","view","create"}


def stamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(s):
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", s)
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "other"


def words(s):
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    return [v.lower() for v in re.findall(r"[\w]+", s, re.UNICODE) if len(v) > 1]


def normalize(s):
    return "".join(words(s))


def read_json(p, default=None):
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def atomic_write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_name(p.name + ".tmp-" + uuid.uuid4().hex[:8])
    temp.write_text(value, encoding="utf-8", newline="\n")
    os.replace(temp, p)


def json_write(p, obj):
    from project_inventory import sanitized_value
    obj = sanitized_value(obj)
    atomic_write(p, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def jsonl_write(p, records):
    from project_inventory import sanitized_value
    atomic_write(p, "".join(json.dumps(sanitized_value(x), ensure_ascii=False, sort_keys=True) + "\n"
                            for x in records))


def jsonl_read(p):
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def repo_root(path):
    p = Path(path).expanduser().resolve()
    if not p.is_dir():
        raise ValueError(f"Not a directory: {p}")
    return p


def load_config(root):
    local = root / "tools" / "upi" / "upi_config.json"
    packaged = Path(__file__).with_name("upi_config.json")
    cfg = read_json(local) or read_json(packaged) or {}
    cfg.setdefault("source_extensions", sorted(DEFAULT_EXTS))
    cfg.setdefault("excluded_directories", sorted(DEFAULT_SKIP))
    cfg.setdefault("module_aliases", {})
    cfg.setdefault("module_path_rules", {})
    cfg.setdefault("typescript_aliases", {})
    cfg.setdefault("shared_path_markers", ["shared", "common", "infrastructure"])
    cfg.setdefault("max_file_bytes", 3000000)
    cfg.setdefault("tokenizer", "o200k_base")
    cfg.setdefault("critical_flows", {})
    cfg.setdefault("semantic", {
        "enabled": True,
        "csharp": {"enabled": True},
        "typescript": {"enabled": True},
        "max_semantic_edges_per_route": 20000,
    })
    return cfg


def semantic_settings(cfg):
    """Resolve semantic-provider settings; tolerate a missing execution_graph module."""
    section = cfg.get("semantic") or {}
    if not section.get("enabled", True):
        return {"enabled": False}
    if _EXEC_GRAPH is not None:
        try:
            settings = _EXEC_GRAPH.provider_settings(cfg)
            if isinstance(settings, dict):
                settings.setdefault("enabled", True)
                return settings
        except Exception:
            pass
    return dict(section)


SEMANTIC_SOURCE_EXTENSIONS = {".cs", ".ts", ".tsx", ".js", ".jsx"}
# Snapshot semantic indexes are advisory routing data; cap their read size so a
# pathological cache cannot stall every warm route. Larger files degrade to
# heuristic-only routing rather than failing.
SEMANTIC_INDEX_MAX_BYTES = 50 * 1024 * 1024


def _jsonl_read_limited(path, max_bytes=SEMANTIC_INDEX_MAX_BYTES):
    try:
        if not path.exists() or path.stat().st_size > max_bytes:
            return []
        return jsonl_read(path)
    except OSError:
        return []


# ---------------------------------------------------------------------------
# Semantic record integrity
#
# The semantic layer publishes per-file provider records under
# <root>/<cache_dir>/<sha256>.json. Their correctness has four independent
# axes that must not be conflated:
#   * structural integrity  - indexes, edge endpoints and symbols are coherent;
#   * record freshness      - a record still matches the current file bytes;
#   * provider invalidation - driver/analyzer/version or provider config changed;
#   * coverage              - how much of the eligible source actually has
#                             records, and why unresolved facts remain.
# A structurally valid index therefore never implies semantic coverage or
# execution-path completeness. Provider names, statuses and configuration keys
# below are generic; no project vocabulary is encoded.
# ---------------------------------------------------------------------------
SEMANTIC_PROVIDERS = ("csharp", "typescript")
SEMANTIC_RECORD_SCHEMA = "upi-semantic/1"
# Records with these statuses are usable (mirrors the provider drivers); other
# statuses are cached evidence but never a resolved relation source.
SEMANTIC_FRESH_STATUSES = {"ok", "partial", "skipped"}
SEMANTIC_PROVIDER_DRIVERS = {"csharp": "semantic_cs.py", "typescript": "semantic_ts.py"}
SEMANTIC_PROVIDER_ANALYZERS = {
    "csharp": ("semantic/csharp/*.cs", "semantic/csharp/*.csproj"),
    "typescript": ("semantic/typescript/analyze.mjs",),
}
SEMANTIC_CACHE_DEFAULT = {
    "csharp": "docs/architecture/semantic-cache/csharp",
    "typescript": "docs/architecture/semantic-cache/typescript",
}
SEMANTIC_PROVIDER_SUFFIXES = {
    "csharp": (".cs",),
    "typescript": (".ts", ".tsx", ".js", ".jsx"),
}
# Provider-relevant configuration. A change here invalidates that provider's
# records only; it never forces a source reparse (semantic is outside
# config_hash) and never touches the other provider's cache.
SEMANTIC_CONFIG_KEYS = {
    # Analysis-affecting settings only: provider binaries, timeouts, cache paths and
    # build-if-missing do not change record content, so they never invalidate.
    "csharp": ("project", "configuration", "project_namespaces", "batch_size"),
    "typescript": ("app_dir", "tsconfig", "include_extensions", "batch_size"),
}
SEMANTIC_UNRESOLVED_CLASSES = (
    "external-dependency",
    "dynamic-reference",
    "unsupported-syntax",
    "analyzer-limitation",
    "missing-symbol",
    "stale-data",
    "genuine-defect",
    "unclassified",
)


def _sha256_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


def _file_sha256(path):
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _semantic_provider_module(provider):
    """Return the loaded provider driver module, or None when unavailable."""
    if _EXEC_GRAPH is None:
        return _EXEC_GRAPH
    loader = getattr(_EXEC_GRAPH, "_load_provider_module", None)
    if not callable(loader):
        return None
    try:
        return loader(provider)
    except Exception:
        return None


def _provider_version(module):
    for attribute in ("provider_version", "PROVIDER_VERSION", "version", "VERSION", "__version__"):
        value = getattr(module, attribute, None)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value).strip()
    return None


def _provider_reported_status(provider, root, cfg):
    """Prefer a provider-supplied ``provider_status``; tolerate its absence.

    The contract is ``provider_status(cfg, root=None)`` (Agent 1's provenance
    API); a dict attribute and no-argument callables are also accepted. Arguments
    are bound by parameter name so a signature change cannot silently pass the
    root as configuration. Any failure or missing attribute means "no report" and
    the caller falls back to record- and edge-based evidence.
    """
    module = _semantic_provider_module(provider)
    if module is None:
        return None
    status = getattr(module, "provider_status", None)
    if status is None:
        return None
    if isinstance(status, dict):
        return dict(status)
    if not callable(status):
        return None
    try:
        parameters = inspect.signature(status).parameters
    except (TypeError, ValueError):
        return None
    accepts_var = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values())
    kwargs = {}
    if "cfg" in parameters or accepts_var:
        kwargs["cfg"] = cfg
    if "root" in parameters:
        kwargs["root"] = root
    required = [name for name, p in parameters.items()
                if p.default is inspect.Parameter.empty
                and p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                and name not in kwargs]
    if required:
        return None
    try:
        reported = status(**kwargs)
    except Exception:
        return None
    return dict(reported) if isinstance(reported, dict) else None


def _analyzer_assets(root, provider):
    """Deterministic {relative-name: sha256} for the provider's analyzer assets."""
    assets = {}
    bases = [Path(root), Path(__file__).resolve().parent]
    seen = set()
    for pattern in SEMANTIC_PROVIDER_ANALYZERS.get(provider, ()):
        for base in bases:
            for path in sorted(base.glob(pattern)):
                if not path.is_file():
                    continue
                key = path.name
                if key in seen:
                    continue
                digest = _file_sha256(path)
                if digest:
                    seen.add(key)
                    assets[key] = digest
    return assets


def semantic_provider_fingerprint(root, cfg, provider):
    """Fingerprint that invalidates exactly one provider's cached records.

    Components are content-only (no timestamps, no absolute paths) so the value
    is deterministic across identical source states and machines:
      * provider driver source        (semantic_cs.py / semantic_ts.py)
      * analyzer assets               (Roslyn sources / TypeScript analyzer)
      * provider-relevant config      (SEMANTIC_CONFIG_KEYS[provider])
      * provider-reported version     (when a driver exposes one)
    """
    root = Path(root)
    driver = Path(__file__).with_name(SEMANTIC_PROVIDER_DRIVERS.get(provider, ""))
    section = ((cfg or {}).get("semantic") or {}).get(provider) or {}
    config_subset = {key: section.get(key) for key in SEMANTIC_CONFIG_KEYS.get(provider, ())}
    module = _semantic_provider_module(provider)
    components = {
        "driver": _file_sha256(driver) if driver.is_file() else "missing",
        "analyzers": _analyzer_assets(root, provider),
        "config": config_subset,
        "provider_version": _provider_version(module),
    }
    payload = json.dumps(components, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return {"fingerprint": _sha256_bytes(payload), "components": components,
            "provider_version": components["provider_version"]}


def semantic_provider_fingerprints(root, cfg):
    """{provider: fingerprint} for every provider enabled by configuration."""
    settings = semantic_settings(cfg)
    out = {}
    for provider in SEMANTIC_PROVIDERS:
        if not _provider_enabled(settings, provider):
            continue
        out[provider] = semantic_provider_fingerprint(root, cfg, provider)["fingerprint"]
    return out


def _provider_enabled(settings, provider):
    return bool((settings or {}).get("enabled", True)) and bool(
        ((settings or {}).get(provider) or {}).get("enabled", True))


def semantic_cache_dir(root, cfg, provider):
    section = ((cfg or {}).get("semantic") or {}).get(provider) or {}
    configured = section.get("cache_dir") or SEMANTIC_CACHE_DEFAULT.get(provider)
    path = Path(str(configured))
    return path if path.is_absolute() else Path(root) / path


def _semantic_cache_files(cache_dir):
    """Record files only: provider markers/temp files start with '.', '_'."""
    try:
        if not cache_dir.is_dir():
            return []
        return [p for p in sorted(cache_dir.glob("*.json"))
                if not p.name.startswith((".", "_"))]
    except OSError:
        return []


def semantic_cache_signature(root, cfg):
    """Cheap, deterministic signature of each enabled provider's cache.

    Uses record file names (content SHA-256) and sizes only, so it changes when
    records are added, replaced or removed but never because of mtimes. This is
    the freshness signal for semantic indexes that no source edit produced.
    """
    settings = semantic_settings(cfg)
    signature = {}
    for provider in SEMANTIC_PROVIDERS:
        if not _provider_enabled(settings, provider):
            continue
        digest = hashlib.sha256()
        count = 0
        total = 0
        for record in _semantic_cache_files(semantic_cache_dir(root, cfg, provider)):
            try:
                size = record.stat().st_size
            except OSError:
                continue
            count += 1
            total += size
            digest.update(f"{record.name}:{size}\n".encode("utf-8"))
        signature[provider] = {"count": count, "bytes": total, "digest": digest.hexdigest()}
    return signature


def _read_semantic_record(path):
    try:
        record = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def _inside_root(root, path):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def _record_provider_compatible(record, expected_version):
    """Analyzer-version compatibility for one cached record.

    A record stamped with a different provider version was produced by a
    different analyzer build, so its facts are not trusted under the current
    one. Unstamped records are judged by schema and content sha instead, so an
    upgrade does not discard records it cannot prove stale.
    """
    recorded = record.get("provider_version")
    if not expected_version or not recorded:
        return True
    return str(recorded).strip() == str(expected_version).strip()


def audit_semantic_cache(root, cfg, listed, invalidate=(), *, purge=True, hashes=None):
    """Verify and clean provider record caches; never raises.

    * a record whose source file disappeared (deleted or renamed) is purged;
    * a record whose stored sha no longer matches the file bytes is purged;
    * when a provider fingerprint changed, that provider's records are purged
      as a set (the other provider is untouched);
    * a cache directory outside the repository root is reported, never purged.

    ``purge=False`` performs the same verification without deleting anything:
    it is the post-refresh measurement pass, so published record counts describe
    the cache that was actually published instead of its pre-refresh state.
    ``hashes`` lets a caller share source digests between both passes.

    Returns per-provider counts plus an internal file->status map used for
    unresolved classification. Only the slim summary is published.
    """
    root = Path(root)
    settings = semantic_settings(cfg)
    report = {"enabled": bool(settings.get("enabled", True)), "providers": {},
              "removed_total": 0, "stale_total": 0, "purged": bool(purge)}
    hashes = hashes if isinstance(hashes, dict) else {}
    invalidate = {str(p) for p in (invalidate or ())}

    def _sha(rel):
        if rel not in hashes:
            hashes[rel] = _file_sha256(root / rel)
        return hashes[rel]

    for provider in SEMANTIC_PROVIDERS:
        enabled = _provider_enabled(settings, provider)
        cache_dir = semantic_cache_dir(root, cfg, provider)
        stats = {"enabled": enabled, "cache_dir": None, "purgeable": _inside_root(root, cache_dir),
                 "records": 0, "fresh": 0, "stale": 0, "orphaned": 0, "invalidated": 0,
                 "incompatible": 0, "legacy": 0, "removed": 0, "invalid_json": 0,
                 "by_status": {}, "status_by_file": {}, "legacy_files": [], "errors": []}
        if _inside_root(root, cache_dir):
            try:
                stats["cache_dir"] = cache_dir.resolve().relative_to(root.resolve()).as_posix()
            except (ValueError, OSError):
                stats["cache_dir"] = None
        else:
            stats["errors"].append("cache directory outside repository root; records are not purged")
        report["providers"][provider] = stats
        if not enabled:
            continue
        expected_version = _provider_version(_semantic_provider_module(provider))
        forced = provider in invalidate
        for record_file in _semantic_cache_files(cache_dir):
            stats["records"] += 1
            record = _read_semantic_record(record_file)
            if record is None:
                stats["invalid_json"] += 1
                if stats["purgeable"] and purge:
                    try:
                        record_file.unlink()
                        stats["removed"] += 1
                    except OSError:
                        stats["errors"].append(f"cannot remove unreadable record {record_file.name}")
                continue
            status = str(record.get("status") or "unknown")
            stats["by_status"][status] = stats["by_status"].get(status, 0) + 1
            rel = str(record.get("file") or "").replace("\\", "/")
            stale = False
            if forced:
                stats["invalidated"] += 1
                stale = True
            elif record.get("schema") != SEMANTIC_RECORD_SCHEMA or not rel:
                stats["stale"] += 1
                stale = True
            elif not (root / rel).is_file():
                # A file that exists but is intentionally unindexed (.d.ts,
                # generated, minified) still supports its cached facts; only a
                # vanished source is an orphan.
                stats["orphaned"] += 1
                stale = True
            elif str(record.get("sha256") or "").lower() != str(_sha(rel) or "").lower():
                stats["stale"] += 1
                stale = True
            elif not _record_provider_compatible(record, expected_version):
                if record.get("provider_version"):
                    # Analyzer-version drift: the record's facts come from a
                    # different provider build, so they are not trusted here.
                    stats["incompatible"] += 1
                    stale = True
                else:
                    # Unstamped record from before version stamping: not purged,
                    # but not counted as fresh and re-requested from the provider.
                    stats["legacy"] += 1
                    stats["legacy_files"].append(rel)
                    continue
            if stale:
                if stats["purgeable"] and purge:
                    try:
                        record_file.unlink()
                        stats["removed"] += 1
                    except OSError:
                        stats["errors"].append(f"cannot remove stale record {record_file.name}")
                continue
            stats["fresh"] += 1
            stats["status_by_file"][rel] = status
        report["removed_total"] += stats["removed"]
        report["stale_total"] += (stats["stale"] + stats["orphaned"] + stats["invalidated"]
                                  + stats["incompatible"] + stats["legacy"])
    return report


def _audit_summary(audit):
    """Publishable subset of an audit (no per-file status map, no absolute paths)."""
    providers = {}
    for provider, stats in ((audit or {}).get("providers") or {}).items():
        providers[provider] = {key: stats.get(key) for key in (
            "enabled", "cache_dir", "purgeable", "records", "fresh", "stale", "orphaned",
            "invalidated", "incompatible", "legacy", "removed", "invalid_json", "by_status",
            "errors")}
    return {"enabled": bool((audit or {}).get("enabled")),
            "providers": providers,
            "removed_total": int((audit or {}).get("removed_total") or 0),
            "stale_total": int((audit or {}).get("stale_total") or 0)}


def _slim_semantic_scan(result):
    """Publish scan stats, not whole records: per-file statuses replace payloads.

    Provider ``refresh`` returns the full record per analysed file; embedding
    that in every manifest duplicates the cache and grows without bound. Paths
    and statuses are kept (sorted) so freshness is still auditable.
    """
    if not isinstance(result, dict):
        return result
    slim = {}
    for provider, stats in result.items():
        if not isinstance(stats, dict):
            slim[provider] = stats
            continue
        entry = {key: value for key, value in stats.items() if key != "records"}
        records = stats.get("records")
        if isinstance(records, dict) and records:
            entry["record_statuses"] = {
                rel: (record or {}).get("status") for rel, record in sorted(records.items())
                if isinstance(record, dict)}
        slim[provider] = entry
    return slim


_STALE_MARKERS = re.compile(
    r"stale|sha ?mismatch|record.{0,20}(older|expired)|removed|deleted|renamed|"
    r"no longer exists|file does not exist|missing record|fingerprint", re.I)
_EXTERNAL_MARKERS = re.compile(
    r"no containing|no compilable|not present in project|not part of the .{0,40}(program|compilation)|"
    r"assembly|nuget|package|node_modules|third[- ]party|not referenced|outside (the )?(root|project|program)|"
    r"cannot resolve module|external", re.I)
_DYNAMIC_MARKERS = re.compile(
    r"dynamic|reflection|reflect|eval\b|computed|expression tree|any-typed|spread|getattr|"
    r"runtime dispatch|indirect", re.I)
_SYNTAX_MARKERS = re.compile(
    r"syntax|parse error|unsupported|preprocessor|top-level statement|malformed|not supported", re.I)
_LIMITATION_MARKERS = re.compile(
    r"partial-compilation|diagnostic|ambiguous|timeout|timed out|analyzer error|analysis error|"
    r"compilation failed|skipped|could not (build|load)|overload|batch", re.I)
_MISSING_SYMBOL_MARKERS = re.compile(
    r"unresolved call target|symbol|identifier|type .{0,20}not found|cannot resolve|undefined|"
    r"unresolved name|declaration", re.I)
_GENUINE_MARKERS = re.compile(
    r"resolution-failed|dangling-edge|edge-target-missing|inconsistent-record", re.I)


def _relative_module_reference(detail):
    return bool(re.search(r"""["']\.{1,2}/|["']/""", detail or ""))


def classify_unresolved(records, status_by_file=None):
    """Classify unresolved semantic facts by root cause.

    Evidence order is deliberate: a fact that is stale, external or dynamic is
    not an engine resolution defect even when the analyzer reported it under a
    generic kind. Only explicit defect markers with a fresh record become
    ``genuine-defect``; anything the evidence cannot place stays
    ``unclassified`` rather than being blamed on the engine.
    """
    status_by_file = status_by_file or {}
    by_class = {name: 0 for name in SEMANTIC_UNRESOLVED_CLASSES}
    examples = {}
    considered = 0
    for record in records or ():
        kind = str(record.get("kind") or "")
        detail = str(record.get("detail") or "")
        text = f"{kind} {detail}".strip()
        status = status_by_file.get(str(record.get("file") or "").replace("\\", "/"))
        if _STALE_MARKERS.search(text):
            label = "stale-data"
        elif _EXTERNAL_MARKERS.search(text):
            label = "external-dependency"
        elif _DYNAMIC_MARKERS.search(text):
            label = "dynamic-reference"
        elif _SYNTAX_MARKERS.search(text):
            label = "unsupported-syntax"
        elif _LIMITATION_MARKERS.search(text):
            label = "analyzer-limitation"
        elif "cannot resolve" in text.lower() and _relative_module_reference(detail):
            # An in-repo relative module that still cannot be resolved is a
            # missing target (deleted or excluded), not an external package.
            label = "missing-symbol"
        elif _MISSING_SYMBOL_MARKERS.search(text):
            label = "missing-symbol"
        elif _GENUINE_MARKERS.search(text) and (status in SEMANTIC_FRESH_STATUSES or status is None):
            label = "genuine-defect"
        else:
            label = "unclassified"
        by_class[label] += 1
        considered += 1
        if label not in examples and len(examples.get(label, [])) < 2:
            examples.setdefault(label, []).append(
                {"file": record.get("file"), "line": record.get("line"),
                 "kind": kind, "detail": detail[:200]})
    return {"total": considered, "by_class": by_class, "examples": examples}


def _semantic_graph_stats(path):
    """Stream-count semantic-only edges by provider/confidence from a snapshot."""
    stats = {"edges": 0, "semantic_edges": 0, "by_provider": {}, "by_confidence": {}}
    path = Path(path)
    try:
        if not path.exists() or path.stat().st_size > SEMANTIC_INDEX_MAX_BYTES:
            return stats
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    edge = json.loads(line)
                except ValueError:
                    continue
                stats["edges"] += 1
                if not edge.get("semantic"):
                    continue
                stats["semantic_edges"] += 1
                provider = str(edge.get("provider") or "unknown")
                stats["by_provider"][provider] = stats["by_provider"].get(provider, 0) + 1
                tier = str(edge.get("confidence") or "unknown")
                stats["by_confidence"][tier] = stats["by_confidence"].get(tier, 0) + 1
    except OSError:
        return stats
    return stats


def _provider_coverage(files, provider, semantic_cfg):
    """Eligible indexed files for a provider, honouring its app-dir scope."""
    suffixes = SEMANTIC_PROVIDER_SUFFIXES.get(provider, ())
    app_dir = ""
    if provider == "typescript":
        app_dir = str(((semantic_cfg or {}).get(provider) or {}).get("app_dir") or "")
        app_dir = app_dir.replace("\\", "/").strip("/")
        if app_dir in {"", "."}:
            app_dir = ""
    eligible = 0
    for file in files or ():
        path = str(file.get("path") or "")
        if Path(path).suffix.lower() not in suffixes:
            continue
        if app_dir and not (path == app_dir or path.startswith(app_dir + "/")):
            continue
        eligible += 1
    return eligible


def semantic_publication(root, cfg, snapshot_dir, semantic_info, semantic_active,
                         cache_audit, fingerprints, refresh_stats, previous_semantic, files):
    """Build the published semantic capability/coverage block.

    Capability is derived from what actually loaded (records and edges) plus any
    provider-reported status, never from an empty default. A provider is
    ``operational`` only when it produced usable records or edges for this
    snapshot; ``available`` and ``installed`` are weaker, distinct claims.
    """
    settings = semantic_settings(cfg)
    semantic_cfg = (cfg or {}).get("semantic") or {}
    previous_semantic = previous_semantic or {}
    previous_providers = previous_semantic.get("providers") or {}
    refresh_stats = refresh_stats or {}
    graph_stats = _semantic_graph_stats(Path(snapshot_dir) / "indexes" / "semantic_graph.jsonl")
    unresolved_entries = (_jsonl_read_limited(Path(snapshot_dir) / "indexes" / "semantic_unresolved.jsonl")
                          if semantic_active else [])
    audit_providers = (cache_audit or {}).get("providers") or {}

    providers = {}
    for provider in SEMANTIC_PROVIDERS:
        driver = Path(__file__).with_name(SEMANTIC_PROVIDER_DRIVERS.get(provider, ""))
        module = _semantic_provider_module(provider)
        configured = _provider_enabled(settings, provider)
        installed = module is not None or driver.is_file()
        audit = audit_providers.get(provider) or {}
        refresh = refresh_stats.get(provider) if isinstance(refresh_stats, dict) else None
        refresh = refresh if isinstance(refresh, dict) else {}
        reported = _provider_reported_status(provider, root, cfg) or {}
        edges = int(graph_stats["by_provider"].get(provider, 0))
        records_fresh = int(audit.get("fresh") or 0)
        records_cached = int(audit.get("records") or 0)
        analyzed_now = int(refresh.get("analyzed") or 0)
        previous = previous_providers.get(provider) or {}
        previously_executed = bool(
            records_cached or analyzed_now
            or previous.get("previously_executed")
            or previous.get("records_cached"))
        available = None
        availability_basis = "not-probed"
        if isinstance(reported.get("installed"), bool):
            installed = bool(installed or reported["installed"])
        if isinstance(reported.get("available"), bool):
            available = reported["available"]
            availability_basis = "provider-status"
        elif isinstance(refresh.get("available"), bool):
            available = refresh["available"]
            availability_basis = "refresh-result"
        # Evidence first: a provider is operational for THIS snapshot only when it
        # supplied fresh records, semantic edges or a completed analysis run.
        # A provider-reported "operational" is published next to it, not instead.
        operational = bool(configured and (records_fresh or edges or analyzed_now))
        reported_operational = reported.get("operational")
        reported_operational = (reported_operational
                                if isinstance(reported_operational, bool) else None)
        reason = None
        if not operational:
            reason = (reported.get("reason") if reported_operational is False else None) \
                or refresh.get("reason")
        if reason is None and not configured:
            reason = "disabled-by-config"
        if reason is None and not semantic_active:
            reason = "semantic-layer-disabled"
        if reason is None and isinstance(reported.get("error"), str):
            reason = reported["error"]
        if reason is None and isinstance(refresh.get("error"), str):
            reason = refresh["error"]
        provider_version = (reported.get("version")
                            if isinstance(reported.get("version"), str) else None) \
            or _provider_version(module)
        providers[provider] = {
            "configured": configured,
            "installed": bool(installed),
            "available": available,
            "availability_basis": availability_basis,
            "operational": operational,
            "operational_reported": reported_operational,
            "previously_executed": bool(previously_executed),
            "records_cached": records_cached,
            "records_fresh": records_fresh,
            "records_stale": int(audit.get("stale") or 0),
            "records_orphaned": int(audit.get("orphaned") or 0),
            "records_invalidated": int(audit.get("invalidated") or 0),
            "records_incompatible": int(audit.get("incompatible") or 0),
            "records_legacy": int(audit.get("legacy") or 0),
            "records_removed": int(audit.get("removed") or 0),
            "edges": edges,
            "edges_by_confidence": {
                tier: count for tier, count in sorted(graph_stats["by_confidence"].items())
            } if edges else {},
            "fingerprint": fingerprints.get(provider),
            "provider_fingerprint": (reported.get("fingerprint")
                                     if isinstance(reported.get("fingerprint"), str) else None),
            "provider_version": provider_version,
            "reason": reason,
            "status": ("operational" if operational else
                       "previously-executed" if previously_executed else
                       "available" if available else
                       "installed" if installed else "absent"),
        }
        if reported.get("last_executed"):
            providers[provider]["last_executed"] = reported["last_executed"]
        refresh_summary = {key: refresh.get(key) for key in
                           ("reason", "analyzed", "dependency_closure", "removed_seeds",
                            "conservative_reanalysis", "full_reindex_reason")
                           if refresh.get(key) is not None}
        if refresh_summary:
            providers[provider]["refresh"] = refresh_summary
        if isinstance(reported.get("degradation"), dict):
            providers[provider]["degradation"] = reported["degradation"]
        if isinstance(reported.get("errors"), list):
            providers[provider]["provider_errors"] = list(reported["errors"])[:5]
        if reported_operational is not None and reported_operational != operational:
            # Keep the provider's own claim, but never let it silently override the
            # published evidence (or vice versa): state the disagreement.
            providers[provider]["status_conflict"] = (
                f"provider reports operational={reported_operational} while this snapshot "
                f"has {records_fresh} fresh record(s), {edges} semantic edge(s) and "
                f"{analyzed_now} file(s) analysed in this run")
        if audit.get("errors"):
            providers[provider]["cache_errors"] = list(audit["errors"])[:5]

    operational = sorted(p for p, data in providers.items() if data["operational"])
    configured = sorted(p for p, data in providers.items() if data["configured"])
    installed = sorted(p for p, data in providers.items() if data["installed"])
    previously = sorted(p for p, data in providers.items() if data["previously_executed"])

    coverage = {}
    indexed_paths = ({entry.get("path") for entry in files if isinstance(entry, dict)}
                     if isinstance(files, (list, tuple)) else set(files or ()))
    for provider in SEMANTIC_PROVIDERS:
        eligible = _provider_coverage(files, provider, semantic_cfg)
        # A cached record can exist for a file the index intentionally excludes
        # (generated, minified, .d.ts); coverage counts only indexed sources so
        # it can never exceed 100%. ``status_by_file`` lists fresh records only.
        fresh_map = (audit_providers.get(provider) or {}).get("status_by_file") or {}
        delivered = sum(1 for rel in fresh_map if rel in indexed_paths)
        coverage[provider] = {
            "eligible_files": eligible,
            "recorded_files": delivered,
            "coverage_percent": (round(delivered * 100.0 / eligible, 1) if eligible else None),
        }
    total_eligible = sum(item["eligible_files"] for item in coverage.values())
    total_recorded = sum(item["recorded_files"] for item in coverage.values())
    unresolved = classify_unresolved(
        unresolved_entries,
        {rel: status for provider in audit_providers.values()
         for rel, status in (provider.get("status_by_file") or {}).items()})

    stale_records = sum(int((providers[p] or {}).get("records_stale") or 0)
                        + int((providers[p] or {}).get("records_orphaned") or 0)
                        + int((providers[p] or {}).get("records_invalidated") or 0)
                        + int((providers[p] or {}).get("records_incompatible") or 0)
                        + int((providers[p] or {}).get("records_legacy") or 0)
                        for p in providers)
    coverage_limits = []
    if not semantic_active:
        coverage_limits.append(
            "Semantic layer disabled: all edges are heuristic and no provider record was consulted.")
    elif not operational:
        coverage_limits.append(
            "No semantic provider produced records or edges for this snapshot; execution intelligence "
            "is heuristic only.")
    if semantic_active and operational and graph_stats["semantic_edges"] == 0:
        coverage_limits.append(
            "Providers produced records but no semantic relations were loaded as edges.")
    if total_eligible and total_recorded < total_eligible:
        coverage_limits.append(
            f"Semantic coverage is {total_recorded}/{total_eligible} eligible source files; "
            "files without records route on heuristic evidence only.")
    if unresolved["total"]:
        top = sorted(((count, name) for name, count in unresolved["by_class"].items() if count),
                     reverse=True)[:3]
        coverage_limits.append(
            "Unresolved semantic facts remain: " + ", ".join(f"{name}={count}" for count, name in top) + ".")
    if stale_records:
        coverage_limits.append(
            f"{stale_records} cached semantic record(s) are stale, orphaned, invalidated or legacy "
            "(produced by an older analyzer); incompatible records are excluded from edges and "
            "legacy records are queued for re-analysis.")
    coverage_limits.append(
        "A structurally valid index does not prove semantic coverage, and static edges do not prove "
        "execution-path completeness or runtime dependency-injection wiring.")

    for provider in providers:
        providers[provider]["coverage"] = coverage[provider]

    return {
        "providers": providers,
        "providers_available": operational,
        "providers_operational": operational,
        "providers_configured": configured,
        "providers_installed": installed,
        "providers_previously_executed": previously,
        "provider_fingerprints": dict(sorted((fingerprints or {}).items())),
        "cache_signature": semantic_cache_signature(root, cfg) if semantic_active else {},
        "record_health": {
            "records_cached": sum(int((providers[p] or {}).get("records_cached") or 0) for p in providers),
            "records_fresh": sum(int((providers[p] or {}).get("records_fresh") or 0) for p in providers),
            "records_stale": sum(int((providers[p] or {}).get("records_stale") or 0) for p in providers),
            "records_orphaned": sum(int((providers[p] or {}).get("records_orphaned") or 0) for p in providers),
            "records_invalidated": sum(int((providers[p] or {}).get("records_invalidated") or 0) for p in providers),
            "records_incompatible": sum(int((providers[p] or {}).get("records_incompatible") or 0) for p in providers),
            "records_legacy": sum(int((providers[p] or {}).get("records_legacy") or 0) for p in providers),
            "records_removed": sum(int((providers[p] or {}).get("records_removed") or 0) for p in providers),
        },
        "coverage": {
            "providers": coverage,
            "eligible_files": total_eligible,
            "recorded_files": total_recorded,
            "coverage_percent": (round(total_recorded * 100.0 / total_eligible, 1)
                                 if total_eligible else None),
            "graph_edges": graph_stats["edges"],
            "semantic_edges": graph_stats["semantic_edges"],
            "semantic_edges_by_confidence": dict(sorted(graph_stats["by_confidence"].items())),
            "semantic_edges_by_provider": dict(sorted(graph_stats["by_provider"].items())),
        },
        "unresolved": {
            "total": unresolved["total"],
            "by_class": unresolved["by_class"],
            "examples": unresolved["examples"],
            "stale_records": stale_records,
        },
        "semantic_complete": False,
        "execution_path_complete": False,
        "completeness_note": ("Static indexing never proves semantic coverage or execution-path "
                              "completeness; unresolved facts and missing records are reported, not assumed."),
        "coverage_limits": coverage_limits,
    }


def semantic_index_lines(semantic_info):
    """Deterministic INDEX.md lines describing the semantic layer honestly."""
    info = semantic_info or {}
    providers = info.get("providers") or {}
    operational = info.get("providers_operational") or info.get("providers_available") or []
    lines = []
    if not info.get("enabled"):
        lines.append("- Semantic analysis: disabled by configuration (heuristic-only edges).")
    elif operational:
        parts = []
        for provider in operational:
            data = providers.get(provider) or {}
            edges = int(data.get("edges") or 0)
            confidence = data.get("edges_by_confidence") or {}
            detail = ", ".join(f"{count} {tier}" for tier, count in sorted(confidence.items()))
            parts.append(f"{provider} ({edges} semantic edges" + (f": {detail})" if detail else ")"))
        lines.append("- Semantic analysis: operational — " + "; ".join(parts) + ".")
    else:
        reasons = []
        for provider in sorted(providers):
            data = providers.get(provider) or {}
            reasons.append(f"{provider}: {data.get('status')}"
                           + (f" ({data['reason']})" if data.get("reason") else ""))
        lines.append("- Semantic analysis: heuristic-only — no provider produced usable records or edges"
                     + (f" ({'; '.join(reasons)})" if reasons else "") + ".")
    coverage = info.get("coverage") or {}
    if coverage:
        eligible = coverage.get("eligible_files")
        recorded = coverage.get("recorded_files")
        percent = coverage.get("coverage_percent")
        if eligible:
            lines.append(f"- Semantic coverage: {recorded}/{eligible} eligible source files "
                         f"({percent}%); {coverage.get('semantic_edges', 0)} semantic edges of "
                         f"{coverage.get('graph_edges', 0)} graph edges.")
        else:
            lines.append("- Semantic coverage: no provider-eligible source files in this index.")
    unresolved = info.get("unresolved") or {}
    if unresolved.get("total"):
        top = ", ".join(f"{name}={count}" for name, count in sorted(unresolved["by_class"].items())
                        if count)
        lines.append(f"- Unresolved semantic facts: {unresolved['total']} ({top}).")
    if unresolved.get("stale_records"):
        lines.append(f"- Stale, orphaned, invalidated or legacy semantic records: "
                     f"{unresolved['stale_records']} (excluded or queued for re-analysis).")
    lines.append("- Execution-path completeness: not proven. A structurally valid index does not "
                 "imply complete semantic coverage or execution intelligence.")
    return lines


def semantic_coverage_report(root, cfg, snapshot):
    """Semantic coverage view for validate(), separate from structural errors.

    Never raises and never turns a coverage gap into an error: structural
    validity and semantic completeness are independent claims.
    """
    manifest = (snapshot or {}).get("manifest") or {}
    published = manifest.get("semantic") if isinstance(manifest.get("semantic"), dict) else {}
    coverage = published.get("coverage") or {}
    providers = published.get("providers") or {}
    unresolved = published.get("unresolved") or {}
    semantic_active = _EXEC_GRAPH is not None and bool(semantic_settings(cfg).get("enabled"))
    warnings = []
    provider_changes = []
    if semantic_active:
        current = semantic_provider_fingerprints(root, cfg)
        recorded = published.get("provider_fingerprints") or {}
        for provider in sorted(current):
            if provider in recorded and recorded[provider] != current[provider]:
                provider_changes.append(provider)
        if provider_changes:
            warnings.append("Semantic provider changed (%s); refresh required" % ", ".join(provider_changes))
        if "cache_signature" in published:
            if (published.get("cache_signature") or {}) != semantic_cache_signature(root, cfg):
                warnings.append("Semantic cache changed; refresh required")
    operational = published.get("providers_operational") or published.get("providers_available") or []
    if not published:
        status = "unknown" if semantic_active else "disabled"
    elif not published.get("enabled"):
        status = "disabled"
    elif operational:
        status = "operational"
    elif any((providers.get(p) or {}).get("records_cached") for p in providers):
        status = "previously-executed-no-fresh-records"
    else:
        status = "heuristic-only"
    report = {
        "status": status,
        "enabled": bool(published.get("enabled")) if published else False,
        "providers": providers,
        "providers_operational": list(operational),
        "providers_configured": published.get("providers_configured") or [],
        "providers_installed": published.get("providers_installed") or [],
        "providers_previously_executed": published.get("providers_previously_executed") or [],
        "provider_fingerprint_changes": provider_changes,
        "records": published.get("record_health") or {},
        "coverage": coverage,
        "unresolved": unresolved,
        "coverage_limits": published.get("coverage_limits") or [],
        "semantic_complete": False,
        "execution_path_complete": False,
        "basis": ("Semantic coverage is reported separately from structural integrity; "
                  "it is never inferred to be complete from a valid index."),
        "warnings": warnings,
    }
    if not published and semantic_active:
        report["coverage_limits"] = [
            "This snapshot carries no semantic metadata; re-run refresh to publish provider status."]
    return report


def config_hash(cfg):
    # Routing-only configuration (for example critical flow definitions) does not
    # change per-file index metadata and must not trigger a full source reparse.
    index_keys = (
        "source_extensions", "excluded_directories", "max_file_bytes", "tokenizer",
        "module_aliases", "module_path_rules", "shared_path_markers", "typescript_aliases",
    )
    index_cfg = {key: cfg.get(key) for key in index_keys}
    return hashlib.sha256(json.dumps(index_cfg, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def git_head(root):
    try:
        p = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=3)
        return p.stdout.strip() if p.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def is_safe_file(rel, cfg):
    pp = Path(rel)
    if pp.suffix.lower() not in set(cfg["source_extensions"]):
        return False
    parts = [s.lower() for s in pp.parts]
    if any(x in set(x.lower() for x in cfg["excluded_directories"]) for x in parts[:-1]):
        return False
    name = pp.name.lower()
    if rel.lower() == "tools/upi/upi_config.json":
        return False
    import project_inventory as inventory
    if (name in SECRET_NAMES or name.startswith(".env") or inventory.sensitive(rel) or inventory.TOKEN.search(rel)):
        return False
    # Project settings and dependency locks can contain credentials or huge,
    # generated inventories; neither improves a source architecture index.
    if (name.startswith("appsettings") and name.endswith(".json")) or name in {"launchsettings.json", "package-lock.json", "npm-shrinkwrap.json"}:
        return False
    if any(pp.name.lower().endswith(s) for s in IGNORED_SUFFIXES):
        return False
    if "secret" in pp.name.lower() or "credential" in pp.name.lower() or "private-key" in pp.name.lower():
        return False
    if any(x in rel.lower() for x in ("/secrets/", "/credentials/", "/.git/")):
        return False
    return True


def list_source(root, cfg):
    excluded = set(x.lower() for x in cfg["excluded_directories"])
    found = {}
    for base, dirs, filenames in os.walk(root):
        def traversable(name):
            if name.lower() in excluded:
                return False
            try:
                meta = (Path(base) / name).lstat()
                return (not stat.S_ISLNK(meta.st_mode)
                        and not getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            except OSError:
                return False
        dirs[:] = sorted(x for x in dirs if traversable(x))
        for name in sorted(filenames):
            full = Path(base) / name
            rel = full.relative_to(root).as_posix()
            if not is_safe_file(rel, cfg):
                continue
            try:
                st = full.lstat()
                if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if st.st_size > cfg["max_file_bytes"]:
                    continue
                found[rel] = {"size_bytes": st.st_size, "mtime_ns": st.st_mtime_ns}
            except OSError:
                continue
    return found


def count_tokens(text, cfg):
    try:
        import tiktoken  # Optional only; do not require it to run.
        enc = tiktoken.get_encoding(cfg["tokenizer"])
        return len(enc.encode(text)), f"tiktoken:{cfg['tokenizer']}", False
    except (ImportError, KeyError, ValueError, TypeError):
        # Not a token count. Label as approximation in every output.
        return math.ceil(len(text) / 3.5), "estimated:chars/3.5", True


def infer_kind(rel):
    n = Path(rel).name.lower()
    p = rel.lower()
    if "test" in n or "/tests/" in p or "/__tests__/" in p or n.endswith(".spec.ts"):
        return "test"
    if "migration" in p:
        return "migration"
    if "controller" in n or "/api/" in p or "endpoint" in n:
        return "api"
    if "permission" in n or "policy" in n or "authoriz" in n:
        return "permission"
    if "localiz" in n or "/i18n/" in p or "translation" in p:
        return "localization"
    if "context" in n or "repository" in n or "/persistence/" in p:
        return "persistence"
    if "entity" in n or "/entities/" in p or "/domain/" in p:
        return "domain"
    if "service" in n or "handler" in n or "usecase" in n:
        return "service"
    if n.endswith((".tsx", ".jsx", ".vue", ".razor")) or "/components/" in p or "/pages/" in p:
        return "ui"
    if n.endswith(".sql"):
        return "sql"
    if n.endswith((".json", ".csproj")):
        return "config"
    return "source"


def discover_module(rel, cfg):
    """Return owner and a short provenance; never claim high confidence from names alone."""
    lower = rel.lower()
    for module, patterns in cfg.get("module_path_rules", {}).items():
        if any(fnmatch.fnmatch(lower, pat.lower()) for pat in patterns):
            return module, "configured-path-rule", "configured"
    pp = Path(rel)
    if infer_kind(rel) == "test":
        # Test folders contain generic API/Integration tokens that otherwise
        # tie unrelated modules. Resolve test ownership from the test filename.
        test_name = normalize(pp.stem)
        test_scores = {}
        for module, aliases in cfg.get("module_aliases", {}).items():
            for alias in aliases + [module]:
                normalized = normalize(alias)
                if normalized and (test_name == normalized or test_name.startswith(normalized)):
                    test_scores[module] = max(test_scores.get(module, (0, 0)), (2, len(normalized)))
                elif len(normalized) >= 6 and normalized in test_name:
                    test_scores[module] = max(test_scores.get(module, (0, 0)), (1, len(normalized) - 1))
        if test_scores:
            top = sorted(test_scores, key=lambda module: (-test_scores[module][0], -test_scores[module][1], module))
            if len(top) > 1 and test_scores[top[0]] == test_scores[top[1]]:
                return "shared", f"ambiguous-test-name:{','.join(top[:3])}", "uncertain"
            return top[0], "test-filename-alias", "medium"
        return "tests", "test-file-without-module-alias", "low"
    parts = pp.parts
    tokens = [normalize(x) for x in parts[:-1]]
    name = normalize(pp.stem)
    aliases = {k: {normalize(x) for x in v} | {normalize(k)} for k,v in cfg["module_aliases"].items()}
    score = {}
    why = {}
    feature_parent_names = {"modules", "features", "boundedcontexts", "areas", "domains"}
    for i, part in enumerate(tokens):
        if part in feature_parent_names and i+1 < len(tokens):
            candidate = slug(parts[i+1]); score[candidate] = score.get(candidate, 0)+9; why[candidate] = "feature-directory"
    for module, al in aliases.items():
        s = 0
        for a in al:
            if not a:
                continue
            if a in tokens:
                s = max(s, 10)
            if name == a:
                s = max(s, 9)
            if name.startswith(a) and (len(a) >= 5 or name == a):
                s = max(s, 7)
            if len(a) >= 6 and a in name:
                s = max(s, 5)
        if s:
            score[module] = score.get(module, 0) + s
            why[module] = "path-and-name-heuristic"
    # Fallback from conventional Controller/Service file naming.
    if not score:
        stem = re.sub(r"(Controller|Service|Handler|Repository|Entity|Manager|Page|View|Tests?|Spec)$", "", pp.stem, flags=re.I)
        if stem and stem != pp.stem:
            candidate = slug(stem)
            if candidate not in ("base", "common", "shared", "api", "app"):
                score[candidate] = 3; why[candidate] = "filename-heuristic"
    if score:
        top = sorted(score, key=lambda k: (-score[k], k))
        if len(top)>1 and score[top[0]] == score[top[1]]:
            return "shared", f"ambiguous:{','.join(top[:3])}", "uncertain"
        return top[0], why[top[0]], "medium" if score[top[0]] >= 7 else "low"
    shared = {normalize(x) for x in cfg["shared_path_markers"]}
    if any(x in shared for x in tokens):
        return "shared", "shared-path", "medium"
    return "unclassified", "no-evidence", "uncertain"


def brace_end(lines, start):
    """Best-effort end of brace body. Falls back to declaration line."""
    depth, seen = 0, False
    for j in range(start, min(len(lines), start+1800)):
        # approximation: braces inside strings/comments may mislead; flagged in metadata
        line = lines[j]
        opened, closed = line.count("{"), line.count("}")
        if opened:
            seen = True
        depth += opened - closed
        if seen and depth <= 0:
            return j+1
        if not seen and j > start+8:
            return start+1
    return start+1


def symbols_from_text(rel, text, cfg):
    lines = text.splitlines(keepends=True)
    suffix = Path(rel).suffix.lower()
    out = []
    if suffix == ".cs":
        pat = re.compile(r"^\s*(?:(?:public|private|protected|internal|static|sealed|abstract|partial|async|virtual|override|new|readonly)\s+)*(?:(?:class|interface|record|struct|enum)\s+(?P<type>[A-Za-z_]\w*)|(?:[\w<>,?\[\].]+\s+)+(?P<func>[A-Za-z_]\w*)\s*\([^;]*\)\s*(?:\{|;|$))")
    elif suffix in {".ts", ".tsx", ".js", ".jsx"}:
        pat = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:(?:class|interface|type|enum)\s+(?P<type>[A-Za-z_]\w*)|function\s+(?P<func>[A-Za-z_]\w*)\s*\(|(?:const|let)\s+(?P<const>[A-Za-z_]\w*)\s*(?::[^=]*)?=\s*(?:async\s*)?(?:\(|function))")
    elif suffix == ".py":
        pat = re.compile(r"^\s*(?:async\s+)?(?:(?:class)\s+(?P<type>[A-Za-z_]\w*)|def\s+(?P<func>[A-Za-z_]\w*))")
    else:
        return []
    for i, line in enumerate(lines):
        m = pat.search(line)
        if not m:
            continue
        name = next((x for x in m.groupdict().values() if x), None)
        if not name or name in {"if", "for", "while", "switch", "catch", "using", "return"}:
            continue
        k = "type" if m.groupdict().get("type") else "function"
        end = brace_end(lines, i) if suffix != ".py" else i+1
        if suffix == ".py":
            indent = len(line) - len(line.lstrip())
            for j in range(i+1, len(lines)):
                if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                    end = j; break
            else:
                end = len(lines)
        chunk = "".join(lines[i:end])
        tok, method, approx = count_tokens(chunk, cfg)
        out.append({"file": rel, "name": name, "kind": k, "start_line": i+1, "end_line": max(i+1,end), "tokens": tok, "token_method": method, "approximate": approx, "extraction": "heuristic-declaration-and-braces"})
    return out[:2000]


def parse_file(root, rel, stat, cfg):
    path = root / rel
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    tcount, tmethod, approximate = count_tokens(text, cfg)
    ns = re.search(r"^\s*namespace\s+([\w.]+)\s*[;{]", text, re.M)
    usings = re.findall(r"^\s*(?:global\s+)?using\s+(?:static\s+)?([\w.]+)\s*;", text, re.M)
    imports = re.findall(r"(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*)[\"']([^\"']+)[\"']", text)
    if Path(rel).suffix.lower() == ".py":
        imports += re.findall(r"^\s*from\s+([\w.]+)\s+import\s+", text, re.M)
        imports += re.findall(r"^\s*import\s+([\w.]+)", text, re.M)
    # only identifiers likely to reference types; do not store source content/snippets
    references = sorted(set(re.findall(r"\b[A-Z][A-Za-z0-9_]{3,}\b", text)))[:1500]
    syms = symbols_from_text(rel, text, cfg)
    # Framework clues: source-backed strings, never interpreted as proven runtime edges.
    route_attrs = re.findall(r'\[Route\(\s*[\"\']([^\"\']+)[\"\']\s*\)\]', text)
    http_attrs = re.findall(r'\[Http(?:Get|Post|Put|Patch|Delete)\s*(?:\(\s*[\"\']([^\"\']*)[\"\'])?', text)
    controller = re.sub(r'Controller$', '', Path(rel).stem, flags=re.I).lower()
    routes = []
    for prefix in route_attrs:
        prefix = prefix.replace('[controller]',controller)
        routes.append(prefix)
        for suffix in http_attrs:
            routes.append(prefix.strip('/')+'/'+suffix.strip('/'))
    api_calls = re.findall(r'[\"\'](/?api/[a-zA-Z0-9_/{}/:$.-]+)[\"\']', text)
    dbsets = re.findall(r'\bDbSet\s*<\s*([A-Za-z_]\w*)\s*>', text)
    permissions = re.findall(r'(?:Authorize\s*\(\s*Policy\s*=\s*|RequireAuthorization\s*\()\s*[\"\']([^\"\']+)', text)
    module, rationale, confidence = discover_module(rel, cfg)
    call_sites = call_sites_from_text(text, syms)
    meta = {"path": rel, "sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": stat["size_bytes"], "mtime_ns": stat["mtime_ns"],
            "tokens": tcount, "token_method": tmethod, "approximate": approximate, "lines": len(text.splitlines()),
            "kind": infer_kind(rel), "module": module, "module_basis": rationale, "module_confidence": confidence,
            "namespace": ns.group(1) if ns else None, "usings": sorted(set(usings)), "imports": sorted(set(imports)),
            "import_bindings": import_bindings_from_text(text),
            "references": references,
            "identifiers": sorted(set(re.findall(r"\b[A-Za-z_$][A-Za-z0-9_$]*\b", text)))[:5000],
            "call_sites": call_sites,
            "typed_members": typed_members_from_text(text),
            "implements": interfaces_from_text(text),
            "symbols": len(syms), "routes": sorted(set(routes)), "api_calls": sorted(set(api_calls)),
            "api_requests": api_requests_from_text(text), "endpoints": endpoints_from_text(rel, text),
            "dbsets": sorted(set(dbsets)), "permission_policies": sorted(set(permissions))}
    return meta, syms


def resolve_import(importer, name, paths, cfg):
    candidates = []
    if name.startswith("."):
        base = (Path(importer).parent / name).as_posix()
        candidates.append(os.path.normpath(base).replace("\\", "/"))
    for alias, real in cfg.get("typescript_aliases", {}).items():
        if name.startswith(alias):
            candidates.append((Path(real) / name[len(alias):]).as_posix())
    for item in candidates:
        for path in [item, *(item+ext for ext in (".ts", ".tsx", ".js", ".jsx", ".py", ".cs")), *((item+"/index"+ext) for ext in (".ts", ".tsx", ".js", ".jsx"))]:
            if path in paths:
                return path
    return None


def normalize_api_path(value):
    value = re.sub(r"\$\{[^}]+\}", "{var}", value.lower())
    value = re.sub(r"\{[^}]+\}", "{var}", value)
    value = value.split("?", 1)[0].strip("/")
    return "/" + "/".join(part for part in value.split("/") if part)


def import_bindings_from_text(text):
    bindings = []
    pattern = re.compile(r"\bimport\s+(?P<clause>[^;\n]+?)\s+from\s+[\"'](?P<source>[^\"']+)[\"']")
    for match in pattern.finditer(text):
        clause = match.group("clause").strip()
        names = []
        named = re.search(r"\{([^}]*)\}", clause)
        if named:
            for item in named.group(1).split(","):
                parts = re.split(r"\s+as\s+", item.strip())
                if parts and parts[0].strip():
                    names.append(parts[-1].strip())
        default = re.match(r"([A-Za-z_$][\w$]*)\s*(?:,|$)", clause)
        if default:
            names.append(default.group(1))
        namespace = re.search(r"\*\s+as\s+([A-Za-z_$][\w$]*)", clause)
        if namespace:
            names.append(namespace.group(1))
        bindings.append({"source": match.group("source"), "names": sorted(set(names))})
    return bindings


def call_sites_from_text(text, symbols):
    excluded = {"if", "for", "while", "switch", "catch", "using", "return", "new", "typeof", "nameof", "lock", "when"}
    pattern = re.compile(r"\b(?:(?P<receiver>[A-Za-z_$][\w$]*)\s*\.\s*)?(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^;\n()]*>)?\s*\(")
    declarations = {(item["start_line"], item["name"]) for item in symbols if item["kind"] == "function"}
    lines = text.splitlines()
    calls = []
    for match in pattern.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        name = match.group("name")
        if name in excluded or (line, name) in declarations:
            continue
        enclosing = [
            item for item in symbols
            if item["kind"] == "function" and item["start_line"] <= line <= item["end_line"]
        ]
        enclosing.sort(key=lambda item: item["end_line"] - item["start_line"])
        calls.append({
            "receiver": match.group("receiver"),
            "name": name,
            "line": line,
            "enclosing_symbol": enclosing[0]["name"] if enclosing else None,
        })
    unique = {(c["receiver"], c["name"], c["line"], c["enclosing_symbol"]): c for c in calls}
    return [unique[key] for key in sorted(unique, key=lambda item: (item[2], item[1], item[0] or ""))][:4000]


def typed_members_from_text(text):
    found = {}
    patterns = (
        re.compile(r"(?m)^\s*(?:private|public|protected|internal)\s+(?:readonly\s+)?(?P<type>[A-Z][\w.]*)\s+(?P<name>_[A-Za-z_]\w*)\s*(?:[;=])"),
        re.compile(r"\b(?P<type>[A-Z][\w.]*)\s+(?P<name>_?[a-z][A-Za-z0-9_]*)\s*(?=[,)=;])"),
    )
    for pattern in patterns:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            item = {"name": match.group("name"), "type": match.group("type"), "line": line}
            found[(item["name"], item["type"], line)] = item
    return [found[key] for key in sorted(found)]


def interfaces_from_text(text):
    matches = []
    pattern = re.compile(r"\bclass\s+(?P<class>[A-Za-z_]\w*)\s*(?:<[^>]+>)?\s*:\s*(?P<bases>[^\n{]+)")
    for match in pattern.finditer(text):
        bases = [re.sub(r"<.*", "", value.strip()) for value in match.group("bases").split(",")]
        matches.extend({"class": match.group("class"), "interface": base} for base in bases if base.startswith("I") and len(base) > 1)
    return matches


def api_requests_from_text(text):
    pattern = re.compile(r"\bapi\.(?P<method>get|post|put|patch|delete)\s*(?:<[^>\n]*>)?\s*\(\s*(?P<quote>[\"'`])(?P<path>[^\"'`\n]+)(?P=quote)", re.I)
    return [
        {"method": match.group("method").upper(), "path": match.group("path"), "normalized_path": normalize_api_path(match.group("path")), "line": text.count("\n", 0, match.start()) + 1}
        for match in pattern.finditer(text)
    ]


def endpoints_from_text(rel, text):
    prefix_match = re.search(r"\[Route\(\s*[\"']([^\"']+)[\"']\s*\)\]", text)
    if not prefix_match:
        return []
    prefix = prefix_match.group(1)
    controller = re.sub(r"Controller$", "", Path(rel).stem, flags=re.I).lower()
    prefix = prefix.replace("[controller]", controller)
    attr_pattern = re.compile(r"\[Http(?P<method>Get|Post|Put|Patch|Delete)\s*(?:\(\s*[\"'](?P<suffix>[^\"']*)[\"']\s*\))?\s*\]", re.I)
    signature_pattern = re.compile(r"\b(?:public|private|protected|internal)\s+(?:static\s+)?(?:async\s+)?(?:[\w.<>,?\[\]]+\s+)+(?P<action>[A-Za-z_]\w*)\s*\(")
    endpoints = []
    for match in attr_pattern.finditer(text):
        following = text[match.end():match.end() + 1200]
        signature = signature_pattern.search(following)
        if not signature:
            continue
        suffix = match.group("suffix") or ""
        route = "/".join(part.strip("/") for part in (prefix, suffix) if part.strip("/"))
        endpoints.append({
            "method": match.group("method").upper(),
            "path": route,
            "normalized_path": normalize_api_path(route),
            "action": signature.group("action"),
            "line": text.count("\n", 0, match.start()) + 1,
        })
    return endpoints


def graph_edges(files, symbols, cfg):
    indexed = {f["path"]: f for f in files}
    route_index = {}
    endpoint_index = {}
    for f in files:
        for r in f.get('routes', []):
            key = normalize_api_path(r)
            if key:
                route_index.setdefault(key,set()).add(f['path'])
        for endpoint in f.get("endpoints", []):
            endpoint_index.setdefault((endpoint["method"], endpoint["normalized_path"]), set()).add((f["path"], endpoint["action"]))
    ns_map = {}
    name_map = {}
    function_map = {}
    for f in files:
        if f["namespace"]:
            ns_map.setdefault(f["namespace"], []).append(f["path"])
        function_map[f["path"]] = set()
    for s in symbols:
        if s["kind"] == "function":
            function_map.setdefault(s["file"], set()).add(s["name"])
        if s["kind"] == "type":
            name_map.setdefault(s["name"], set()).add(s["file"])
    edges = {}
    def add(a,b,kind,confidence,evidence,from_symbol=None,to_symbol=None,allow_self=False):
        if (a == b and not allow_self) or a not in indexed or b not in indexed:
            return
        key = (a,b,kind,from_symbol,to_symbol)
        if key not in edges:
            item = {"from":a, "to":b, "relation":kind, "confidence":confidence, "evidence":evidence}
            if from_symbol:
                item["from_symbol"] = from_symbol
            if to_symbol:
                item["to_symbol"] = to_symbol
            edges[key] = item
    for f in files:
        a = f["path"]
        for imp in f["imports"]:
            b = resolve_import(a,imp,indexed,cfg)
            if b:
                add(a,b,"IMPORTS","verified-static-import",imp)
        for ns in f["usings"]:
            for candidate in ns_map.get(ns,[])[:60]:
                add(a,candidate,"USES_NAMESPACE","inferred-namespace",ns)
        # Explicit route strings and DbSet declarations provide useful cross-layer clues.
        for api in f.get('api_calls', []):
            if api in f.get("routes", []):
                continue  # Attribute declarations are not client requests.
            for candidate in sorted(route_index.get(normalize_api_path(api), [])):
                add(a,candidate,"CALLS_API_ROUTE","inferred-full-route",api)
        for request in f.get("api_requests", []):
            for candidate, action in sorted(endpoint_index.get((request["method"], request["normalized_path"]), set())):
                add(a,candidate,"CALLS_API_ENDPOINT","source-method-and-route-match",
                    f"{request['method']} {request['normalized_path']} -> {action}",
                    from_symbol=request["method"],to_symbol=action)
        for binding in f.get("import_bindings", []):
            target = resolve_import(a, binding["source"], indexed, cfg)
            if not target:
                continue
            called = {call["name"] for call in f.get("call_sites", [])}
            for name in binding.get("names", []):
                if name in called and name in function_map.get(target, set()):
                    add(a,target,"CALLS_IMPORTED_SYMBOL","source-import-and-call",name,from_symbol=name,to_symbol=name)
        typed_members = {member["name"]: member["type"] for member in f.get("typed_members", [])}
        for call in f.get("call_sites", []):
            receiver = call.get("receiver")
            member_type = typed_members.get(receiver) if receiver else None
            if member_type:
                for candidate in sorted(name_map.get(member_type, set())):
                    if call["name"] in function_map.get(candidate, set()):
                        add(a,candidate,"CALLS_TYPED_METHOD","source-call-and-member-type",
                            f"{receiver}:{member_type}.{call['name']} at line {call['line']}",
                            from_symbol=call.get("enclosing_symbol"),to_symbol=call["name"])
            if call["name"] in {"SaveChanges", "SaveChangesAsync"} and call.get("enclosing_symbol"):
                add(a,a,"PERSISTS_CHANGES","same-method-source-call",
                    f"{call['enclosing_symbol']} calls {call['name']} at line {call['line']}",
                    from_symbol=call["enclosing_symbol"],to_symbol=call["name"],allow_self=True)
        for implementation in f.get("implements", []):
            for candidate in sorted(name_map.get(implementation["interface"], set())):
                add(a,candidate,"IMPLEMENTS_INTERFACE","source-class-declaration",
                        f"{implementation['class']} declares {implementation['interface']}",
                        from_symbol=implementation["class"],to_symbol=implementation["interface"])
        for entity in f.get('dbsets', []):
            for candidate in sorted(name_map.get(entity,()))[:10]:
                add(a,candidate,"PERSISTS_ENTITY","inferred-dbset-name",entity)
        # Type name usage can suggest linkage; never claim verified call relation.
        for term in f["references"]:
            for candidate in sorted(name_map.get(term,()))[:12]:
                add(a,candidate,"REFERENCES_TYPE","inferred-token-match",term)
    return sorted(edges.values(), key=lambda x:(x["from"],x["to"],x["relation"]))


def summarize(files, symbols, edges):
    members = {}
    for f in files:
        members.setdefault(f["module"], []).append(f)
    outgoing = {}
    incoming = {}
    lookup = {f["path"]: f["module"] for f in files}
    for e in edges:
        a,b = lookup[e["from"]], lookup[e["to"]]
        if a != b:
            outgoing.setdefault(a,set()).add(b)
            incoming.setdefault(b,set()).add(a)
    return {m:{"name":m,"files":sorted(f["path"] for f in fs),"file_count":len(fs),"tokens":sum(f["tokens"] for f in fs),"depends_on":sorted(outgoing.get(m,[])),"depended_on_by":sorted(incoming.get(m,[])),"kinds":{k:sum(f["kind"]==k for f in fs) for k in sorted({f["kind"] for f in fs})}} for m,fs in sorted(members.items())}


def mermaid_safe(s):
    return re.sub(r"[^a-zA-Z0-9_]", "_", s)[:60]


def diagram_system(modules, files, edges):
    lines = ["flowchart LR", "  %% Automatically generated; relationships may be inferred"]
    for m in modules:
        lines.append(f'  {mermaid_safe(m)}["{m} ({modules[m]["file_count"]} files)"]')
    files_by_path = {f["path"]: f for f in files}
    related = {(files_by_path[e["from"]]["module"], files_by_path[e["to"]]["module"]) for e in edges if files_by_path[e["from"]]["module"] != files_by_path[e["to"]]["module"]}
    for a,b in sorted(related):
        lines.append(f"  {mermaid_safe(a)} --> {mermaid_safe(b)}")
    return "\n".join(lines)+"\n"


def diagram_module(module, files, edges):
    selected = {f["path"] for f in files if f["module"] == module}
    # Per-module architecture includes capped file nodes, and external dependencies as module nodes.
    chosen = sorted(selected)[:60]
    nodes = {f:p for p,f in enumerate(chosen)}
    lines = ["flowchart LR", "  %% Module file detail capped at 60 nodes for readability"]
    for file,i in nodes.items():
        label = Path(file).name.replace('"', "'")[:40]
        lines.append(f'  f{i}["{label}"]')
    module_map = {f["path"]:f["module"] for f in files}
    external = set()
    for e in edges:
        if e["from"] not in nodes:
            continue
        if e["to"] in nodes:
            lines.append(f'  f{nodes[e["from"]]} --> f{nodes[e["to"]]}')
        elif e["to"] not in selected:
            external.add((nodes[e["from"]],module_map[e["to"]]))
    for i,mod in sorted(external):
        lines.append(f'  f{i} -.-> m_{mermaid_safe(mod)}["{mod} (external)"]')
    return "\n".join(dict.fromkeys(lines))+"\n"


def kb_root(root):
    return root / "docs" / "architecture"


def current_snapshot(root):
    kb = kb_root(root)
    cur = read_json(kb / "CURRENT.json")
    if not cur:
        return None
    name = cur.get("snapshot")
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_-]+",name):
        raise ValueError("Invalid snapshot pointer")
    sp = kb / "snapshots" / name
    if not (sp / "manifest.json").exists():
        return None
    return sp


def read_snapshot(root, snapshot=None, cfg=None, with_semantic=True):
    sp = snapshot or current_snapshot(root)
    if sp is None:
        return None
    index_dir = sp / "indexes"
    # Semantic indexes are large optional data; skip parsing them entirely when
    # the caller does not need them or config disables semantic analysis.
    semantic_on = with_semantic and (cfg is None or semantic_settings(cfg).get("enabled", True))
    return {"path":sp, "manifest": read_json(sp/"manifest.json"), "files":jsonl_read(index_dir/"files.jsonl"), "symbols":jsonl_read(index_dir/"symbols.jsonl"), "edges":jsonl_read(index_dir/"dependencies.jsonl"),
            # Semantic indexes are optional: snapshots published before semantic
            # support (or with providers disabled) simply yield empty lists.
            "semantic_edges":_jsonl_read_limited(index_dir/"semantic_graph.jsonl") if semantic_on else [],
            "semantic_symbols":_jsonl_read_limited(index_dir/"semantic_symbols.jsonl") if semantic_on else [],
            "semantic_unresolved":_jsonl_read_limited(index_dir/"semantic_unresolved.jsonl") if semantic_on else []}


def publish(root, cfg, files, symbols, edges, stats, *, previous_semantic=None,
            cache_audit=None, provider_fingerprints=None):
    kb = kb_root(root)
    snap_name = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex[:7]
    sp = kb / "snapshots" / snap_name
    sp.mkdir(parents=True, exist_ok=False)
    files = sorted(files,key=lambda x:x["path"])
    symbols = sorted(symbols,key=lambda x:(x["file"],x["start_line"],x["name"]))
    edges = sorted(edges,key=lambda x:(x["from"],x["to"],x["relation"]))
    mods = summarize(files,symbols,edges)
    jsonl_write(sp/"indexes"/"files.jsonl",files)
    jsonl_write(sp/"indexes"/"symbols.jsonl",symbols)
    jsonl_write(sp/"indexes"/"dependencies.jsonl",edges)
    jsonl_write(sp/"indexes"/"tokens.jsonl",[{"path":f["path"],"tokens":f["tokens"],"method":f["token_method"],"approximate":f["approximate"]} for f in files])
    # Optional semantic layer: providers write cache records and unified
    # semantic_graph/semantic_symbols/semantic_unresolved indexes. Any provider
    # failure degrades to heuristic-only output; it must never fail publish.
    semantic_active = bool(_EXEC_GRAPH is not None and semantic_settings(cfg).get("enabled"))
    semantic_info = {}
    if semantic_active:
        try:
            result = _EXEC_GRAPH.publish_snapshot_indexes(root, sp, files, symbols, edges, cfg)
            if isinstance(result, dict):
                semantic_info = dict(result)
        except Exception as exc:
            semantic_info = {"error": f"{type(exc).__name__}: {exc}"}
    if not semantic_info:
        semantic_info = {"enabled": semantic_active}
    semantic_info.setdefault("enabled", semantic_active)
    semantic_info.setdefault("providers_available", [])
    # Capability/coverage are derived from what actually loaded (records, edges),
    # never from the empty default above. Structural validity is also separated
    # from semantic and execution-path completeness in the published metadata.
    semantic_info.update(semantic_publication(
        root, cfg, sp, semantic_info, semantic_active, cache_audit,
        provider_fingerprints or {}, stats.get("semantic"), previous_semantic or {}, files))
    for m, data in mods.items():
        json_write(sp/"modules"/(slug(m)+".json"),data)
        atomic_write(sp/"diagrams"/"modules"/(slug(m)+".mmd"), diagram_module(m,files,edges))
    atomic_write(sp/"diagrams"/"system.mmd",diagram_system(mods,files,edges))
    manifest = {"schema_version": SCHEMA, "engine_version": ENGINE_VERSION, "graph_version": GRAPH_VERSION, "config_sha256": config_hash(cfg), "created_at":stamp(), "git_head":git_head(root), "analyzer":"UPI-v1.3-semantic-heuristic", "snapshot":snap_name,
                "files":len(files), "symbols":len(symbols), "edges":len(edges), "modules":len(mods),"scan":stats, "semantic":semantic_info,
                "scope_note":"Index is advisory; current source is authoritative. Call and route edges are source-text evidence with explicit confidence; AST/compiler and runtime resolution are not supported. Where semantic providers are enabled, additional statically-resolved edges and symbol records are published under indexes/semantic_*.jsonl; absent or disabled providers degrade to heuristic-only analysis. Structural integrity never implies semantic coverage or execution-path completeness."}
    json_write(sp/"manifest.json",manifest)
    # Validate complete candidate BEFORE switching active snapshot.
    file_paths = {f["path"] for f in files}
    if len(files) != len(file_paths) or any(e["from"] not in file_paths or e["to"] not in file_paths for e in edges):
        raise RuntimeError("Snapshot validation failed; active pointer unchanged")
    json_write(kb/"CURRENT.json", {"snapshot":snap_name,"schema_version":SCHEMA,"updated_at":stamp()})
    items = ["# Universal Project Intelligence — Architecture Index", "", f"Generated: {manifest['created_at']}", f"Active snapshot: `snapshots/{snap_name}/`", "", "**Start here after reading applicable AGENTS.md rules.** All architecture links below refer to the active snapshot. The live source code is authoritative.", "", "## Module registry", "", "| Module | Files | Indexed tokens | Dependencies |", "|---|---:|---:|---|"]
    for m, d in mods.items():
        items.append(f"| [{m}](snapshots/{snap_name}/modules/{slug(m)}.json) | {d['file_count']} | {d['tokens']:,} | {', '.join(d['depends_on']) or '—'} |")
    items += ["", "## Maps and lookup", "", f"- [System architecture](snapshots/{snap_name}/diagrams/system.mmd)", f"- [Files index](snapshots/{snap_name}/indexes/files.jsonl)", f"- [Symbols index](snapshots/{snap_name}/indexes/symbols.jsonl)", f"- [Dependency graph](snapshots/{snap_name}/indexes/dependencies.jsonl)", f"- [Token index](snapshots/{snap_name}/indexes/tokens.jsonl)", "", "## Advisory navigation", "", "```powershell", "python tools/upi/upi.py lookup --root . --query \"describe the task\"", "```", "", "Start from a query or any indexed ID with lookup or relations. Suggestions are optional: verify them against source, follow related IDs, or search conventionally in any module allowed by project policy. Lookup does not refresh the index. Strict audit is opt-in.", "", "## Integrity", "", f"- Indexed files: {len(files)}", f"- Indexed symbols (heuristic): {len(symbols)}", f"- Dependency edges (verified or inferred): {len(edges)}", *semantic_index_lines(semantic_info), f"- Changed files parsed this run: {stats.get('parsed',0)}", "- Token counts marked `estimated:chars/3.5` are approximations if tiktoken is unavailable.", "- Optional watcher: `python tools/upi/upi.py watch --root . --interval 5` (only runs while this command is active).", ""]
    atomic_write(kb/"INDEX.md","\n".join(items))
    return manifest


def scan(root, cfg, force=False, *, previous=None):
    old = None if force else previous if previous is not None else read_snapshot(root, cfg=cfg, with_semantic=False)
    oldfiles = {f["path"]:f for f in old["files"]} if old else {}
    listed = list_source(root,cfg)
    changed = {rel for rel, st in listed.items() if rel not in oldfiles or oldfiles[rel]["size_bytes"] != st["size_bytes"] or oldfiles[rel]["mtime_ns"] != st["mtime_ns"]}
    removed = oldfiles.keys() - listed.keys()
    graph_changed=bool(old and old["manifest"].get("graph_version") != GRAPH_VERSION)
    semantic_active = bool(_EXEC_GRAPH is not None and semantic_settings(cfg).get("enabled"))
    semantic_cfg = semantic_settings(cfg)
    previous_semantic = (old["manifest"].get("semantic") or {}) if old else {}
    # Provider-specific invalidation: a driver/analyzer/version or provider-config
    # change invalidates that provider's records only. Semantic freshness is a
    # separate gate from structural freshness and never forces a source reparse.
    fingerprints = semantic_provider_fingerprints(root, cfg) if semantic_active else {}
    recorded_fingerprints = previous_semantic.get("provider_fingerprints") or {}
    invalidated = sorted(p for p, value in fingerprints.items()
                         if p in recorded_fingerprints and recorded_fingerprints.get(p) != value)
    cache_signature = semantic_cache_signature(root, cfg) if semantic_active else {}
    previous_signature = previous_semantic.get("cache_signature") or {}
    cache_changed_providers = {p for p, value in cache_signature.items()
                               if previous_signature.get(p) != value}
    cache_changed = bool(semantic_active and old and cache_changed_providers)
    will_publish = not (old and not changed and not removed and not graph_changed
                        and not invalidated and not cache_changed)
    semantic_scan = None
    cache_audit = None
    source_hashes = {}
    if semantic_active and will_publish:
        # Purge deleted/renamed/stale/invalidated records before any provider runs
        # so no stale relationship can be derived from them.
        cache_audit = audit_semantic_cache(root, cfg, listed, invalidate=invalidated,
                                           hashes=source_hashes)
        semantic_paths = set(p for p in changed if Path(p).suffix.lower() in SEMANTIC_SOURCE_EXTENSIONS)
        # Removed/renamed semantic sources are still inputs: the providers must
        # reanalyse their previous consumers and drop their records.
        semantic_paths.update(p for p in removed
                              if Path(p).suffix.lower() in SEMANTIC_SOURCE_EXTENSIONS)
        # Per-provider backfill: snapshots published before semantic support (or
        # with an unavailable provider) have no coverage marker, an invalidated
        # provider has no records at all, and an externally changed cache may be
        # missing records, so feed every eligible file for that provider once.
        # Provider caches make repeat passes cheap; steady state stays partial.
        for provider in SEMANTIC_PROVIDERS:
            if not _provider_enabled(semantic_cfg, provider):
                continue
            eligible = sum(1 for p in listed
                           if Path(p).suffix.lower() in SEMANTIC_PROVIDER_SUFFIXES[provider])
            if not eligible:
                continue
            provider_audit = (cache_audit.get("providers") or {}).get(provider) or {}
            delivered = int(provider_audit.get("fresh") or 0)
            legacy_files = [p for p in (provider_audit.get("legacy_files") or []) if p in listed]
            if legacy_files:
                semantic_paths.update(legacy_files)
            needs_backfill = (
                provider in invalidated
                or provider in cache_changed_providers
                or not previous_semantic.get("coverage")
                or delivered < max(1, int(eligible * 0.8)))
            if needs_backfill:
                semantic_paths.update(p for p in listed
                                      if Path(p).suffix.lower() in SEMANTIC_PROVIDER_SUFFIXES[provider])
        try:
            semantic_scan = _slim_semantic_scan(
                _EXEC_GRAPH.refresh_semantic(root, cfg, sorted(semantic_paths)))
        except Exception as exc:
            semantic_scan = {"error": f"{type(exc).__name__}: {exc}"}
        if cache_audit is not None:
            # Re-measure the cache after the providers ran: the pre-refresh audit
            # describes what was available to reuse, not what was published.
            # Records written now belong to the new fingerprint, so nothing is
            # invalidated in this pass.
            try:
                measured = audit_semantic_cache(root, cfg, listed, purge=False,
                                                hashes=source_hashes)
            except Exception:
                measured = None
            if measured is not None:
                for provider, stats in (measured.get("providers") or {}).items():
                    stats["removed"] = int(((cache_audit.get("providers") or {}).get(provider)
                                            or {}).get("removed") or 0)
                measured["removed_total"] = int(cache_audit.get("removed_total") or 0)
                cache_audit = measured
    if old and not changed and not removed and not graph_changed and not invalidated and not cache_changed:
        stat={"parsed":0,"unchanged":len(listed),"deleted":0,"new":0,"changed_existing":0,"mode":"refresh"}
        if semantic_scan is not None:
            stat["semantic"]=semantic_scan
        return old["manifest"],stat,False
    oldsyms = {}
    if old:
        for s in old["symbols"]:
            oldsyms.setdefault(s["file"],[]).append(s)
    files, symbols, errors = [],[],[]
    for rel,st in sorted(listed.items()):
        if rel in changed:
            try:
                file, syms = parse_file(root,rel,st,cfg)
            except (OSError, UnicodeError) as e:
                errors.append(f"{rel}: {e}")
                continue
        else:
            file,syms = oldfiles[rel],oldsyms.get(rel,[])
        files.append(file)
        symbols.extend(syms)
    if errors:
        raise RuntimeError("Cannot publish partial index: " + "; ".join(errors[:10]))
    edges = graph_edges(files,symbols,cfg)
    semantic_only_change = bool((invalidated or cache_changed) and not changed and not removed)
    mode="init" if force or old is None else "graph-refresh" if (graph_changed or semantic_only_change) and not changed and not removed else "refresh"
    stat = {"parsed":len(changed),"unchanged":len(listed)-len(changed),"deleted":len(removed),"new":len(set(changed)-set(oldfiles)),"changed_existing":len(set(changed)&set(oldfiles)),"mode":mode}
    if semantic_scan is not None:
        stat["semantic"]=semantic_scan
    if cache_audit is not None:
        stat["semantic_cache"]=_audit_summary(cache_audit)
    if invalidated:
        stat["semantic_provider_invalidated"]=invalidated
    return publish(root,cfg,files,symbols,edges,stat,
                   previous_semantic=previous_semantic,
                   cache_audit=cache_audit,
                   provider_fingerprints=fingerprints),stat,True


def fresh(root, cfg, *, include_snapshot=False):
    path = current_snapshot(root)
    metadata = read_json(path / "manifest.json") if path else {}
    compatible = (
        metadata.get("schema_version") == SCHEMA
        and metadata.get("config_sha256") == config_hash(cfg)
        and metadata.get("engine_version") == ENGINE_VERSION
    )
    previous = read_snapshot(root, path, cfg=cfg) if compatible else None
    manifest, stats, updated = scan(root, cfg, force=not compatible, previous=previous)
    if not include_snapshot:
        return manifest, stats, updated
    snapshot = read_snapshot(root, kb_root(root) / "snapshots" / manifest["snapshot"], cfg=cfg) if updated else previous
    return snapshot, stats, updated


def route_terms(value):
    # Split case and identifier boundaries before matching. Singularize regular
    # plurals so a collection name still matches its entity in a task.
    return tuple(
        term[:-3] + "y" if term.endswith("ies") and len(term) > 4
        else term[:-2] if term.endswith(("sses", "ches", "shes", "xes"))
        else term[:-1] if len(term) > 3 and term.endswith("s") and not term.endswith(("ss", "us", "is"))
        else term
        for term in words(re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", value.replace("_", " ")))
    )


def explicit_symbol_mentions(value):
    """Return normalized, explicit Pascal/camel-case identifiers in a task.

    This is intentionally narrower than route_terms(): a single token such as
    ``header`` should not seed every symbol that happens to contain it, while
    exact names like ``ProjectHeader`` and ``ChangePhaseSettings`` are strong
    user-provided routing anchors.
    """
    mentions = set()
    for token in re.findall(r"(?<![\w$])[A-Za-z_$][A-Za-z0-9_$]*", value or ""):
        normalized = normalize(token)
        if len(normalized) >= 8 and any(char.isupper() for char in token[1:]):
            mentions.add(normalized)
    return mentions


# ---------------------------------------------------------------------------
# Agent 1 — Task Intent & Seed Discovery
#
# Repository-wide symbol discovery before primary-module selection, exact
# class/method/operation matching, natural-language task-intent interpretation,
# operation-aware lexical matching, compound-task support, alternative seed
# discovery, and implementation-versus-reference distinction.
# ---------------------------------------------------------------------------

def _task_intent_terms(task):
    """Split a task into intent terms: actions, entities and operations.

    Returns (action_terms, entity_terms, operation_terms, raw_terms).
    Action terms are verbs/verbal nouns (create, change, approve). Entity terms
    are the domain nouns the task acts on. Operation terms name technical
    operations (endpoint, hook, migration, sync, import).
    """
    raw = route_terms(task)
    query = set(raw) - STOP
    action_groups = (
        {"create", "creation", "add", "new"}, {"update", "updating", "change", "changing", "edit", "modify"},
        {"delete", "remove", "cancel"}, {"approve", "approving", "approval"}, {"restore", "restoring"},
        {"import", "importing", "upload", "uploading"}, {"sync", "synchroniz", "synchronization"},
        {"publish", "publishing"}, {"retrieve", "read", "inspect", "view"},
    )
    action_terms = set().union(*(g for g in action_groups if query & g))
    operation_terms = {
        "endpoint", "endpoints", "api", "route", "controller", "handler", "service",
        "hook", "store", "client", "component", "migration", "schema", "persistence",
        "repository", "permission", "role", "version", "document", "file",
    } & query
    entity_terms = query - action_terms - operation_terms - STOP
    return action_terms, entity_terms, operation_terms, query


def _symbol_relevance(symbol_name, action_terms, entity_terms, operation_terms, query):
    """Score one symbol against task intent terms.

    Exact class/method/operation identifier matches dominate; partial lexical
    overlap on entity/operation terms is weaker evidence. Returns (score, reasons).
    """
    name_terms = set(route_terms(symbol_name))
    if not name_terms:
        return 0.0, []
    score = 0.0
    reasons = []
    # Exact whole-name match on a task symbol mention is the strongest anchor.
    exact_entity = name_terms & entity_terms
    exact_op = name_terms & operation_terms
    exact_action = name_terms & action_terms
    if exact_entity:
        score += 30.0 * len(exact_entity)
        reasons.append(f"exact-entity:{sorted(exact_entity)[0]}")
    if exact_op:
        score += 20.0 * len(exact_op)
        reasons.append(f"exact-operation:{sorted(exact_op)[0]}")
    if exact_action:
        score += 10.0 * len(exact_action)
        reasons.append(f"exact-action:{sorted(exact_action)[0]}")
    # Partial lexical overlap (entity substring) supports but never dominates.
    overlap = name_terms & query
    partial = overlap - exact_entity - exact_op - exact_action
    if partial:
        score += 3.0 * len(partial)
        reasons.append(f"partial:{sorted(partial)[0]}")
    return score, reasons


def _is_generated_artefact(rel):
    n = Path(rel).name.lower()
    p = rel.lower()
    generated_markers = (
        ".g.cs", ".designer.cs", ".generated.cs", ".d.ts", ".min.js", ".map",
        "openapi", "swagger", "protobuf", "grammar", "lexer", "parser",
    )
    if any(n.endswith(m) for m in generated_markers):
        return True
    if any(m in p for m in ("/generated/", "/gen/", "/openapi/", "/swagger/")):
        return True
    return False


def _is_test_or_doc(rel, kind):
    if kind in {"test", "migration"}:
        return True
    n = Path(rel).name.lower()
    p = rel.lower()
    if n.endswith((".spec.ts", ".test.ts", ".test.tsx", ".test.js")):
        return True
    if "/tests/" in p or "/__tests__/" in p:
        return True
    return False


def _classify_symbol_source(file_meta, symbol_name, cfg):
    """Classify a symbol as implementation, reference, test, doc or generated.

    Returns one of: implementation, reference, test, documentation, generated,
    shared-dependency.
    """
    rel = file_meta["path"]
    kind = file_meta.get("kind", "source")
    if _is_generated_artefact(rel):
        return "generated"
    if _is_test_or_doc(rel, kind):
        return "test"
    rel_lower = rel.lower()
    shared = {normalize(x) for x in cfg.get("shared_path_markers", [])}
    parts = [normalize(x) for x in Path(rel).parts[:-1]]
    if shared & set(parts):
        return "shared-dependency"
    if kind in {"api", "service", "domain", "persistence", "ui", "controller"}:
        return "implementation"
    return "implementation"


def discover_symbols(task, files, symbols, cfg):
    """Repository-wide symbol discovery before primary-module selection.

    Returns a dict {path: [(symbol_name, score, reasons, source_class)]} for
    symbols that carry task-relevant evidence, ranked by score. Exact
    class/method/operation identifier matches dominate; partial lexical overlap
    is supporting evidence only. Generated artefacts, tests and documentation
    are classified but never promoted above implementation symbols on name match
    alone.
    """
    action_terms, entity_terms, operation_terms, query = _task_intent_terms(task)
    mentions = explicit_symbol_mentions(task)
    results = {}
    for file in files:
        path = file["path"]
        file_symbols = symbols.get(path, [])
        if not file_symbols:
            continue
        hits = []
        for symbol in file_symbols:
            name = symbol.get("name") or ""
            norm = normalize(name)
            score, reasons = _symbol_relevance(
                name, action_terms, entity_terms, operation_terms, query)
            source_class = _classify_symbol_source(file, name, cfg)
            # Exact task-symbol mentions are strong anchors regardless of class.
            if norm in mentions or name in mentions:
                score = max(score, 28.0)
                reasons.append("explicit-symbol-mention")
            if score <= 0:
                continue
            hits.append((name, score, reasons, source_class))
        if hits:
            hits.sort(key=lambda h: (-h[1], h[0]))
            results[path] = hits[:10]
    return results


def interpret_task_intent(task, files, symbols, cfg):
    """Interpret a natural-language task into intent evidence.

    Returns a dict with action_terms, entity_terms, operation_terms, query,
    symbol_mentions and a ranked symbol-discovery map. This is the Agent 1
    input to ranking: repository-wide symbol discovery before module selection.
    """
    action_terms, entity_terms, operation_terms, query = _task_intent_terms(task)
    symbol_map = discover_symbols(task, files, symbols, cfg)
    return {
        "action_terms": sorted(action_terms),
        "entity_terms": sorted(entity_terms),
        "operation_terms": sorted(operation_terms),
        "query": sorted(query),
        "symbol_mentions": sorted(explicit_symbol_mentions(task)),
        "symbol_discovery": symbol_map,
        "discovered_file_count": len(symbol_map),
    }


def operation_aware_lexical_match(task, files, cfg):
    """Operation-aware lexical matching over file names, paths and symbols.

    Scores each file by how strongly its name/path/symbol vocabulary aligns
    with the task's operation terms (endpoint, hook, migration, sync, etc.)
    rather than relying on filenames or directory names alone.
    """
    _action, _entities, operations, query = _task_intent_terms(task)
    if not operations and not query:
        return []
    scored = []
    for file in files:
        path = file["path"]
        stem_terms = set(route_terms(Path(path).stem))
        path_terms = set(route_terms(path))
        name_terms = set(route_terms(file.get("name", "")))
        kind = file.get("kind", "source")
        score = 0.0
        reasons = []
        op_hit = stem_terms & operations
        if op_hit:
            score += 12.0 * len(op_hit)
            reasons.append(f"operation:{sorted(op_hit)[0]}")
        entity_hit = stem_terms & set(route_terms(task)) - STOP
        if entity_hit:
            score += 6.0 * len(entity_hit)
            reasons.append(f"entity:{sorted(entity_hit)[0]}")
        if path_terms & operations:
            score += 4.0
            reasons.append("operation-path")
        # Kind-role alignment: an "import" task leans on persistence/api kinds.
        if "import" in query and kind in {"persistence", "api"}:
            score += 5.0
            reasons.append("kind-role")
        if "sync" in query and kind in {"service", "api"}:
            score += 5.0
            reasons.append("kind-role")
        if score > 0:
            if _is_generated_artefact(path):
                score *= 0.5
                reasons.append("generated-discount")
            scored.append((round(score, 2), path, reasons, kind))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return scored


def compound_task_modules(task, files, cfg):
    """Detect compound tasks involving multiple modules.

    Returns (modules, reasons) where modules is the list of modules named by
    distinct entity/operation terms, or a single best module when the task is
    not compound. Used to relax the single primary-module gate for cross-module
    tasks (FLOW-02).
    """
    _action, entities, operations, query = _task_intent_terms(task)
    eligible = {f["module"] for f in files if f["module"] not in {"unclassified", "shared", "tests"}}
    aliases = {k: {normalize(x) for x in v} | {normalize(k)}
               for k, v in cfg.get("module_aliases", {}).items()}
    named = set()
    for term in entities | operations | query:
        norm = normalize(term)
        if not norm:
            continue
        for module, al in aliases.items():
            if module not in eligible:
                continue
            if norm in al or (len(norm) >= 6 and norm in normalize(module)):
                named.add(module)
    if len(named) >= 2:
        return sorted(named), [f"compound-module:{m}" for m in sorted(named)]
    if named:
        return sorted(named), [f"single-module:{sorted(named)[0]}"]
    return [], []


def alternative_seed_discovery(task, files, symbols, edges, lookup, cfg, primary_paths):
    """Alternative seed discovery when initial evidence is weak.

    Expands from files that carry task-relevant semantic symbols or that sit on
    production-reachable paths adjacent to the primary set, without requiring a
    filename or directory name match. Returns additional (path, score, reasons)
    candidates ranked by evidence.
    """
    _action, entities, operations, query = _task_intent_terms(task)
    terms = query | entities | operations
    primary = set(primary_paths)
    candidates = {}
    edge_by_target = {}
    for e in edges:
        edge_by_target.setdefault(e["to"], []).append(e)
    for file in files:
        path = file["path"]
        if path in primary:
            continue
        score = 0.0
        reasons = []
        sym_hits = []
        for symbol in symbols.get(path, []):
            name = symbol.get("name") or ""
            nterms = set(route_terms(name))
            hit = nterms & terms
            if hit:
                sym_hits.append((name, hit))
        if sym_hits:
            score += 8.0 * len(sym_hits)
            reasons.append("symbol-overlap:" + ",".join(n for n, _ in sym_hits[:3]))
        # Production-reachable adjacency: a file imported by a primary file.
        for e in edge_by_target.get(path, []):
            if e["from"] in primary and e.get("relation") in {
                    "IMPORTS", "CALLS_IMPORTED_SYMBOL", "CALLS_TYPED_METHOD",
                    "CALLS_API_ENDPOINT", "RENDERS_COMPONENT"}:
                score += 6.0
                reasons.append(f"reachable-from:{e['from']}")
                break
        if score > 0:
            candidates[path] = (round(score, 2), lookup[path], reasons)
    ordered = sorted(candidates.values(), key=lambda x: (-x[0], x[1]["path"]))
    return ordered[: cfg.get("discovery", {}).get("max_expansion_files", 12)]


# ---------------------------------------------------------------------------
# End Agent 1
# ---------------------------------------------------------------------------


def task_matches(text, phrase):
    query = route_terms(text)
    target = route_terms(phrase)
    return bool(target) and any(
        query[i:i + len(target)] == target for i in range(len(query) - len(target) + 1)
    )


def determine_module(task, files, cfg):
    _, _, module, reason = rank_route_files(task, files, {}, cfg)
    return module, reason


def rank_route_files(task, files, symbols, cfg, reachability_payload=None,
                     semantic_edges=None, module_paths=None):
    """Evidence-based file ranking for Agent 2.

    Combines lexical filename/symbol matching with engineering evidence:
    exact symbol matches, semantic/compiler/statically-extracted/inferred
    relations, production reachability (active > inactive), module ownership,
    dependency distance, shared infrastructure relevance, generated-artefact
    and test-file penalties, and cross-module gate relaxation (FLOW-02).

    Returns (ranked, anchors, module, reason). ranked is a list of
    (score, file, reasons). ``module_paths`` optionally overrides the computed
    owning module per path (used for cross-module compound tasks).
    """
    rk = cfg.get("ranking", {}) if isinstance(cfg.get("ranking"), dict) else {}
    rk_enabled = bool(rk.get("enabled", True))
    task_terms = route_terms(task)
    query = set(task_terms) - STOP
    action_groups = (
        {"create", "creation"}, {"update", "updating", "change", "changing"},
        {"restore", "restoring", "restoration"}, {"approve", "approving", "approval"},
    )
    action_terms = set().union(*(group for group in action_groups if set(task_terms) & group))
    subject_terms = set(task_terms[:next(
        (index for index, term in enumerate(task_terms) if term in {"with", "using", "through", "after", "within"}),
        len(task_terms),
    )]) - (STOP - {"project"}) - action_terms
    migration_task = bool(query & {"migration", "schema", "backfill", "snapshot"})
    document_frequency = {}
    index = {}
    for file in files:
        path = file["path"]
        stem = set(route_terms(Path(path).stem))
        names = [(symbol, set(route_terms(symbol["name"]))) for symbol in symbols.get(path, [])]
        available_terms = stem.union(*(terms for _, terms in names))
        for term in available_terms & query:
            document_frequency[term] = document_frequency.get(term, 0) + 1
        index[path] = stem, names
    weights = {
        term: 1 + math.log((1 + len(files)) / (1 + count))
        for term, count in document_frequency.items()
    }
    eligible_modules = {f["module"] for f in files}
    aliases = {
        module: max((len(route_terms(alias)) * 8 + len(alias) / 5
                     for alias in cfg["module_aliases"].get(module, []) + [module]
                     if task_matches(task, alias)), default=0)
        for module in eligible_modules - {"unclassified", "shared", "tests"}
    }
    # --- Reachability index (Agent 2: production reachability before selection) ---
    reach = {}
    if reachability_payload and isinstance(reachability_payload, dict):
        for bucket in ("active_components", "inactive_candidates", "rendered_exports"):
            for item in reachability_payload.get(bucket, []) or []:
                p = item.get("path")
                if p:
                    reach[p] = item
    # Semantic edge index keyed by target file for relation-weight scoring.
    sem_by_target = {}
    if semantic_edges:
        for e in semantic_edges:
            sem_by_target.setdefault(e.get("to"), []).append(e)
    # Module ownership override for compound tasks.
    owner_override = dict(module_paths or {})
    ranked = []
    anchors = {}
    for file in files:
        path = file["path"]
        stem, names = index[path]
        filename_terms = stem & query
        action_weight = 4 if aliases.get(file["module"]) or filename_terms else 0
        symbol_scores = sorted(
            ((sum(weights[term] for term in query & terms) + action_weight * bool(action_terms & terms), symbol)
             for symbol, terms in names),
            key=lambda pair: (-pair[0], pair[1]["kind"] != "function", pair[1]["start_line"]),
        )
        matched = [symbol for score, symbol in symbol_scores[:5] if score]
        score = sum(weights[term] * 3 for term in filename_terms)
        if symbol_scores:
            score += symbol_scores[0][0] * 2
        if subject_terms and subject_terms <= stem and (action_terms & stem or any(
            action_terms & terms for _, terms in names
        )):
            score += 28
        if not score:
            if not (stem & action_terms and aliases.get(file["module"])):
                continue
        reasons = [f"filename-match:{term}" for term in sorted(filename_terms)]
        reasons += [f"symbol-match:{symbol['name']}" for symbol in matched[:2]]
        if stem & action_terms:
            score += 10
            reasons.append(f"filename-action:{sorted(stem & action_terms)[0]}")
        if aliases.get(file["module"]):
            score += min(12, aliases[file["module"]] / 2)
            reasons.append("module-phrase-match")
        if file["kind"] == "migration" and not migration_task:
            score *= .5
        if file["kind"] == "test":
            score *= .66

        # -------- Agent 2 evidence layer --------
        if rk_enabled:
            item = reach.get(path)
            if item:
                reason = str(item.get("reason", ""))
                status = str(item.get("implementation_status", ""))
                if status == "rendered" or "rendered-by-active" in reason:
                    score += float(rk.get("reachability_active_bonus", 20.0))
                    reasons.append("reachability:active-rendered")
                elif status == "dependency-only":
                    score += float(rk.get("reachability_active_bonus", 20.0)) * 0.5
                    reasons.append("reachability:active-dependency")
                if item.get("conditional"):
                    reasons.append("reachability:conditional-guard")
                # Inactive candidates are penalised but not excluded (do not
                # categorically exclude inactive files when relevant).
            else:
                # Not in reachability evidence at all -> small neutrality, not a penalty.
                pass
            # Semantic relation weight by confidence tier (SEM-07 cap respected upstream).
            sem_edges = sem_by_target.get(path, [])
            if sem_edges:
                tier_sum = 0.0
                for e in sem_edges:
                    conf = str(e.get("confidence", "")).lower()
                    if "compiler" in conf:
                        tier_sum += float(rk.get("compiler_confirmed_weight", 18.0))
                    elif conf.startswith(("static", "verified", "source")):
                        tier_sum += float(rk.get("statically_extracted_weight", 14.0))
                    else:
                        tier_sum += float(rk.get("inferred_weight", 9.0))
                score += min(tier_sum, float(rk.get("semantic_relation_weight", 24.0)))
                reasons.append(f"semantic-relations:{len(sem_edges)}")
            # Module ownership bonus (configured path rules / top-level directory).
            owner = owner_override.get(path) or file["module"]
            if owner in aliases and aliases[owner]:
                score += float(rk.get("module_ownership_bonus", 12.0))
                reasons.append(f"module-ownership:{owner}")
            # Generated artefact penalty (RANK-01): never let generated outrank source.
            if _is_generated_artefact(path):
                score -= float(rk.get("generated_artefact_penalty", 14.0))
                reasons.append("generated-artefact-discount")
            # Test file penalty (tests ranked separately, never primary context).
            if file["kind"] == "test":
                score -= float(rk.get("test_file_penalty", 8.0))
                reasons.append("test-file-discount")
            # Shared infrastructure relevance bonus.
            shared = {normalize(x) for x in cfg.get("shared_path_markers", [])}
            parts = [normalize(x) for x in Path(path).parts[:-1]]
            if shared & set(parts):
                score += float(rk.get("shared_infrastructure_bonus", 7.0))
                reasons.append("shared-infrastructure")
        # -------- end Agent 2 evidence layer --------

        ranked.append((round(score, 2), file, reasons))
        anchors[path] = matched
    ranked.sort(key=lambda item: (-item[0], item[1]["path"]))
    by_module = {}
    for score, file, _ in ranked:
        if file["kind"] != "test":
            by_module.setdefault(file["module"], []).append(score)
    # Compound-task gate relaxation (FLOW-02): when the task names multiple
    # modules, do not discard foreign-module files; widen the module set.
    compound_modules, compound_reasons = compound_task_modules(task, files, cfg)
    if compound_modules:
        eligible_modules = set(compound_modules) | {"shared"}
        reasons_note = "; ".join(compound_reasons)
    else:
        eligible_modules = set(eligible_modules)
        reasons_note = ""
    modules = sorted(eligible_modules, key=lambda module: (
        -(sum(by_module.get(module, [])[:2]) + aliases.get(module, 0)), module
    ))
    module = modules[0] if modules and (ranked or any(aliases.values())) else "unclassified"
    reason = "indexed-identifier-and-module-evidence" if ranked else "module-phrase-only"
    if reasons_note:
        reason = reason + ";" + reasons_note
    return ranked, anchors, module, reason


ROUTE_RELATION_WEIGHT = {
    "RENDERS_COMPONENT": 14,
    "CALLS_API_ENDPOINT": 13,
    "CALLS_IMPORTED_SYMBOL": 12,
    "CALLS_TYPED_METHOD": 12,
    "IMPLEMENTS_INTERFACE": 10,
    "PERSISTS_ENTITY": 6,
}


def expand_route_paths(task, ranked, anchors, edges, lookup, maximum, weights=None):
    if not ranked:
        return [], {}, []
    relation_weights = weights or ROUTE_RELATION_WEIGHT
    ranks = {item[1]["path"]: item for item in ranked}
    query = set(route_terms(task)) - STOP
    neighbors = {}
    for edge in edges:
        relation = edge["relation"]
        if relation not in relation_weights:
            continue
        left, right = edge["from"], edge["to"]
        neighbors.setdefault(left, []).append((right, edge, False))
        if relation != "CALLS_TYPED_METHOD":
            neighbors.setdefault(right, []).append((left, edge, True))
    leaders = [item for item in ranked if item[1]["kind"] != "test"]
    if not leaders:
        leaders = ranked
    strongest = leaders[0][0]
    seeds = [item for item in leaders[:8] if item[0] >= strongest * .48]
    selected = {item[1]["path"]: item for item in seeds}
    dependency_symbols = {}
    frontier = [item[1]["path"] for item in seeds]
    for depth in range(4):
        following = []
        for path in frontier:
            hits = []
            selected_names = {symbol["name"] for symbol in anchors.get(path, [])}
            selected_names.update(dependency_symbols.get(path, ()))
            for other, edge, reverse in neighbors.get(path, []):
                # Verification files are ranked and reported separately; they
                # are never executable dependencies of a production seed.
                if lookup[other].get("kind") == "test":
                    continue
                relation = edge["relation"]
                source_symbol = edge.get("to_symbol" if reverse else "from_symbol")
                target_symbol = edge.get("from_symbol" if reverse else "to_symbol")
                field_terms = set(route_terms(edge["evidence"])) & query
                direct_rank = ranks.get(other, (0, None, []))[0]
                if source_symbol not in selected_names and not field_terms and direct_rank < strongest * .45:
                    continue
                relation_weight = relation_weights[relation]
                if reverse and relation == "RENDERS_COMPONENT":
                    relation_weight = max(1, relation_weight - 2)
                score = selected[path][0] * .53 + relation_weight + direct_rank * .4 - depth * 3
                if score < strongest * .43:
                    continue
                hits.append((round(score, 2), other, edge, target_symbol))
            for score, other, edge, target_symbol in sorted(hits, key=lambda hit: (-hit[0], hit[1], hit[2]["evidence"]))[:4]:
                if target_symbol and edge["relation"] != "RENDERS_COMPONENT":
                    dependency_symbols.setdefault(other, set()).add(target_symbol)
                existing = selected.get(other)
                if existing and existing[0] >= score:
                    continue
                file = lookup[other]
                why = ranks.get(other, (0, None, []))[2]
                selected[other] = (score, file, why + [f"dependency:{edge['relation']} via {path} ({edge['evidence']})"])
                following.append(other)
        frontier = list(dict.fromkeys(following))
    tests = [item for item in ranked if item[1]["kind"] == "test" and item[0] >= strongest * .46][:3]
    for item in tests:
        selected.setdefault(item[1]["path"], item)
    ordered = sorted(selected.values(), key=lambda item: (-item[0], item[1]["path"]))
    return ordered[:maximum], dependency_symbols, [item[1]["path"] for item in tests]


def classify_critical_flow(task, cfg):
    query = normalize(task)
    actions = {normalize(item) for item in words(task)}
    flows = sorted(cfg.get("critical_flows", {}).items(), key=lambda item: (-item[1].get("priority", 0), item[0]))
    for flow_id, flow in flows:
        includes = any(normalize(alias) in query for alias in flow.get("match_any", []))
        excludes = any(normalize(alias) in query for alias in flow.get("exclude_any", []))
        action_match = any(normalize(action) in actions or normalize(action) in query for action in flow.get("action_any", []))
        if includes and not excludes and action_match:
            return flow_id, flow
    return None, None


def _normalized_set(values):
    return {normalize(item) for item in values}


def critical_step_matches(file, symbols, step):
    missing = []
    calls = file.get("call_sites", [])
    call_names = {call["name"] for call in calls}
    identifiers = set(file.get("identifiers", []))
    symbol_names = {symbol["name"] for symbol in symbols}
    for required in step.get("required_calls", []):
        if required not in call_names:
            missing.append("call:" + required)
    for required in step.get("required_identifiers", []):
        if required not in identifiers:
            missing.append("identifier:" + required)
    for required in step.get("required_symbols", []):
        if required not in symbol_names:
            missing.append("symbol:" + required)
    for request in step.get("required_api_requests", []):
        path = normalize_api_path(request["path"])
        if not any(item["method"] == request["method"].upper() and item["normalized_path"] == path for item in file.get("api_requests", [])):
            missing.append("api-request:" + request["method"].upper() + " " + path)
    for endpoint in step.get("required_endpoints", []):
        path = normalize_api_path(endpoint["path"])
        if not any(item["method"] == endpoint["method"].upper() and item["normalized_path"] == path and item["action"] == endpoint["action"] for item in file.get("endpoints", [])):
            missing.append("endpoint:" + endpoint["method"].upper() + " " + path + " " + endpoint["action"])
    for required in step.get("required_interfaces", []):
        if not any(item["interface"] == required for item in file.get("implements", [])):
            missing.append("implements:" + required)
    for required in step.get("required_method_calls", []):
        if not any(call.get("enclosing_symbol") == required["enclosing"] and call["name"] == required["method"] for call in calls):
            missing.append("method-call:" + required["enclosing"] + "->" + required["method"])
    for required in step.get("required_member_calls", []):
        has_member = any(item["name"] == required["receiver"] and item["type"] == required["type"] for item in file.get("typed_members", []))
        has_call = any(call.get("receiver") == required["receiver"] and call["name"] == required["method"] for call in calls)
        if not (has_member and has_call):
            missing.append("member-call:" + required["receiver"] + ":" + required["type"] + "." + required["method"])
    return not missing, missing


def evaluate_critical_flow(flow_id, flow, files, symbols_by_path, edges):
    lookup = {item["path"]: item for item in files}
    steps = []
    candidates_by_step = {}
    for step in flow.get("steps", []):
        flow_module = flow.get("module")
        candidates = [
            file for file in files
            if (flow_module is None or file["module"] == flow_module)
            and any(fnmatch.fnmatch(file["path"], pattern) for pattern in step.get("paths", []))
        ]
        matches = []
        failures = []
        for file in candidates:
            ok, missing = critical_step_matches(file, symbols_by_path.get(file["path"], []), step)
            if ok:
                matches.append(file)
            else:
                failures.extend(missing)
        chosen = matches or candidates
        candidates_by_step[step["id"]] = [file["path"] for file in chosen]
        steps.append({
            "id": step["id"],
            "required": True,
            "status": "covered" if matches else "missing",
            "matched_files": [file["path"] for file in matches],
            "candidate_files": [file["path"] for file in candidates],
            "missing_evidence": sorted(set(failures)) if not matches else [],
        })
    by_step = {item["id"]: item for item in steps}
    relationships = []
    for rule in flow.get("relations", []):
        from_files = candidates_by_step.get(rule["from"], [])
        to_files = candidates_by_step.get(rule["to"], [])
        found = [
            edge for edge in edges
            if edge["relation"] == rule["relation"]
            and edge["from"] in from_files
            and edge["to"] in to_files
            and (not rule.get("match_evidence") or rule["match_evidence"] in edge["evidence"])
            and (not rule.get("from_symbol") or rule["from_symbol"] == edge.get("from_symbol"))
            and (not rule.get("to_symbol") or rule["to_symbol"] == edge.get("to_symbol"))
        ]
        fallback_uncertainty = None
        if not found and rule["relation"] == "CALLS_IMPORTED_SYMBOL" and rule.get("match_evidence"):
            expected_call = rule["match_evidence"]
            for source_path in from_files:
                for target_path in to_files:
                    has_import = any(edge["relation"] == "IMPORTS" and edge["from"] == source_path and edge["to"] == target_path for edge in edges)
                    has_call = any(call["name"] == expected_call for call in lookup[source_path].get("call_sites", []))
                    exports_symbol = any(symbol["name"] == expected_call and symbol["kind"] == "function" for symbol in symbols_by_path.get(target_path, []))
                    if has_import and has_call and exports_symbol:
                        found.append({
                            "from": source_path,
                            "to": target_path,
                            "relation": rule["relation"],
                            "confidence": "inferred-import-call-symbol-match",
                            "evidence": f"Resolved import plus {expected_call} call and matching target function symbol",
                        })
                        fallback_uncertainty = "The import path, call name, and target function align, but the imported binding name was not indexed from this source file."
                        break
                if found:
                    break
        confidence = sorted({edge["confidence"] for edge in found})
        uncertainty = rule.get("uncertain_note") or fallback_uncertainty
        if not uncertainty and any(value.startswith("inferred") for value in confidence):
            uncertainty = "This relationship is inferred from indexed source text and was not compiler-resolved."
        relationships.append({
            "id": rule["id"],
            "from_step": rule["from"],
            "to_step": rule["to"],
            "relation": rule["relation"],
            "required": bool(rule.get("required", True)),
            "status": "covered" if found else "missing",
            "evidence": [edge["evidence"] for edge in found[:5]],
            "confidence": confidence,
            "uncertain": bool(found and uncertainty),
            "uncertainty": uncertainty if found else None,
        })
    covered_steps = sum(item["status"] == "covered" for item in steps)
    required_steps = sum(item.get("required", True) for item in steps)
    missing_relationships = [item["id"] for item in relationships if item["required"] and item["status"] != "covered"]
    missing_steps = [item["id"] for item in steps if item["required"] and item["status"] != "covered"]
    unconfirmed = [item["id"] for item in relationships if item["uncertain"]]
    complete = not missing_steps and not missing_relationships
    return {
        "active": True,
        "flow_id": flow_id,
        "title": flow.get("title", flow_id),
        "module": flow.get("module"),
        "complete": complete,
        "coverage_percent": round(covered_steps * 100 / required_steps) if required_steps else 100,
        "covered_steps": covered_steps,
        "required_steps": required_steps,
        "steps": steps,
        "relationships": relationships,
        "unconfirmed_relationships": unconfirmed,
        "missing_steps": missing_steps,
        "missing_relationships": missing_relationships,
        "gate": {
            "passed": complete,
            "blocks_completion": not complete,
            "reason": "All critical steps and required source relationships are indexed." if complete else "Critical path evidence is missing; scope must not be declared complete.",
        },
        "_candidate_paths_by_step": candidates_by_step,
    }


def critical_ranges_for_file(root, file, flow, symbols_by_path):
    path = file["path"]
    ranges = []
    reasons = []
    for step in flow.get("steps", []):
        if not any(fnmatch.fnmatch(path, pattern) for pattern in step.get("paths", [])):
            continue
        syms = symbols_by_path.get(path, [])
        wanted = set(step.get("read_symbols", []))
        for symbol in syms:
            if symbol["name"] in wanted:
                ranges.append([symbol["start_line"], symbol["end_line"]])
        wanted_calls = set(step.get("read_calls", []))
        if wanted_calls:
            try:
                lines = (root / path).read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                lines = []
            context = int(step.get("context_lines", 8))
            anchor_names = set(step.get("read_anchor_calls", []))
            anchors = [call["line"] for call in file.get("call_sites", []) if call["name"] in anchor_names]
            anchor_distance = int(step.get("read_anchor_distance", 200))
            for call in file.get("call_sites", []):
                expected_enclosing = step.get("read_call_enclosing")
                if call["name"] in wanted_calls and (not expected_enclosing or call.get("enclosing_symbol") == expected_enclosing):
                    if anchors and min(abs(call["line"] - anchor) for anchor in anchors) > anchor_distance:
                        continue
                    ranges.append([max(1, call["line"] - context), min(len(lines) or file["lines"], call["line"] + context)])
        if wanted or wanted_calls:
            reasons.append("critical-path-step:" + step["id"])
    if not ranges:
        return [[1, file["lines"]]], reasons
    ranges.sort()
    merged = []
    for start, end in ranges:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged, reasons


def token_cost_for_ranges(root, file, ranges, cfg):
    if ranges == [[1, file["lines"]]]:
        return file["tokens"], file["token_method"], file["approximate"]
    try:
        lines = (root / file["path"]).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    except OSError:
        return file["tokens"], file["token_method"], file["approximate"]
    chunks = ["".join(lines[max(0, start - 1):min(len(lines), end)]) for start, end in ranges]
    return count_tokens("\n".join(chunks), cfg)


HANDOFF_ASSIGNMENTS = ("coordinator", "frontend", "backend", "persistence", "verification")
# Extension-based role conventions only; no product, framework vendor or repository layout.
HANDOFF_UI_SUFFIXES = {".tsx", ".jsx", ".vue", ".razor"}
HANDOFF_STACK_LABELS = {
    ".cs": "C#/.NET", ".ts": "TypeScript", ".tsx": "TypeScript UI",
    ".js": "JavaScript", ".jsx": "JavaScript UI", ".vue": "Vue", ".razor": "Razor",
    ".py": "Python", ".sql": "SQL", ".json": "configuration",
}
# Task vocabulary that implies a persistence impact review, independent of stack.
HANDOFF_DATABASE_TERMS = {
    "migration", "migrations", "schema", "database", "databases",
    "persistence", "sql", "orm", "db",
}
HANDOFF_EDGE_TYPES = {
    "CALLS_API_ENDPOINT", "CALLS_TYPED_METHOD", "CALLS_IMPORTED_SYMBOL",
    "IMPLEMENTS_INTERFACE", "PERSISTS_CHANGES", "RENDERS_COMPONENT",
}


def execution_completeness(task, selected, awareness, dependencies, coverage, execution_flow=None):
    """Describe generic execution layers supported by selected source evidence."""
    terms = set(route_terms(task))
    write_intent = bool(terms & {
        "create", "update", "save", "submit", "delete", "remove", "persist",
        "change", "assign", "approve", "cancel",
    })
    paths = [item["path"].lower() for item in selected]
    paths.extend(item["path"].lower() for item in awareness)
    discoveries = execution_flow or []
    paths.extend(item["path"].lower() for item in discoveries)
    relations = {item["relation"] for item in dependencies}
    layers = {
        "frontend_entry": any("/features/" in path and path.endswith((".tsx", ".jsx")) for path in paths),
        "api_client": any("/api/" in path and path.endswith((".ts", ".tsx", ".js")) for path in paths),
        "http_endpoint": any("controller" in path for path in paths) or "CALLS_API_ENDPOINT" in relations,
        "service_operation": any("service" in path or "workflow" in path for path in paths),
        "persistence": any("/persistence/" in path or "/migrations/" in path for path in paths)
            or bool(relations & {"PERSISTS_CHANGES", "PERSISTS_ENTITY"}),
    }
    expected = ["http_endpoint", "service_operation", "persistence"] if write_intent else []
    if write_intent and layers["frontend_entry"]:
        expected.insert(0, "api_client")
    missing = [layer for layer in expected if not layers[layer]]
    configured_gate_passed = coverage is not None and coverage["gate"]["passed"]
    if missing or (coverage is not None and not configured_gate_passed):
        state = "provisional"
    elif coverage is not None:
        state = "verified-static-flow"
    elif expected:
        state = "provisional"
    else:
        state = "unassessed"
    return {
        "status": state,
        "write_intent_detected": write_intent,
        "required_layers": expected,
        "observed_layers": [name for name, found in layers.items() if found],
        "missing_layers": missing,
        "selected_file_count": len(selected),
        "discovery_expansion_count": len(discoveries),
        "confirmed_dependency_count": len(dependencies),
        "evidence_scope": "selected and dependency-awareness paths",
        "limitation": "Layer presence is a heuristic and does not prove method-level execution or runtime dependency injection.",
        "implementation_ready": state == "verified-static-flow",
    }


def configured_module_owner(rel, cfg):
    """Owning module for a path: configured module_path_rules, else its top-level directory.

    Returns (module, basis); module is None when the file sits at the repository root
    and no configured rule matches.
    """
    lower = rel.lower()
    best = None
    for module, patterns in (cfg.get("module_path_rules") or {}).items():
        for pattern in patterns or []:
            pattern = str(pattern).lower()
            if not pattern or not fnmatch.fnmatch(lower, pattern):
                continue
            # Prefer the most specific matching pattern when rules overlap.
            specificity = (len(pattern.replace("*", "").replace("?", "")), -len(pattern))
            if best is None or specificity > best[0]:
                best = (specificity, module)
    if best is not None:
        return best[1], "configured-path-rule"
    parts = Path(rel).parts
    if len(parts) > 1:
        return parts[0], "top-level-directory"
    return None, "repository-root"


def handoff_stack_labels(selected, limit=4):
    """Ordered stack labels derived from selected file extensions."""
    labels = []
    for file in selected:
        label = HANDOFF_STACK_LABELS.get(Path(file["path"]).suffix.lower())
        if label and label not in labels:
            labels.append(label)
    return labels[:limit]


def handoff_file_owner(file, cfg=None):
    path = file["path"]
    if file["role"] == "verification":
        return "verification"
    if file["kind"] in {"migration", "persistence"}:
        return "persistence"
    if Path(path).suffix.lower() in HANDOFF_UI_SUFFIXES:
        return "frontend"
    if file["kind"] == "api":
        return "backend"
    module, _basis = configured_module_owner(path, cfg or {})
    if module:
        return "module-" + slug(module)
    return "coordinator"


def build_handoff(task, selected, symbols_by_path, edges, awareness, tests, coverage, execution_flow=None, cfg=None):
    assignments = {}

    def assignment_for(name):
        return assignments.setdefault(
            name, {"agent": name, "owned_files": [], "read_only_files": []}
        )

    for name in HANDOFF_ASSIGNMENTS:
        assignment_for(name)
    owners = {}
    selected_by_path = {file["path"]: file for file in selected}
    steps = coverage["steps"] if coverage else []
    matched_critical_paths = {path for step in steps for path in step["matched_files"]}
    task_terms = set(words(task)) - STOP
    evidence_terms = set()
    corroborating_files = 0
    for item in selected:
        path = item["path"]
        critical = any(reason.startswith("critical-path-step:") for reason in item["reasons"])
        direct = [reason for reason in item["reasons"] if reason.startswith(("filename-match:", "symbol-match:", "exact-"))]
        dependency = any(reason.startswith(("dependency:", "dependency-")) for reason in item["reasons"])
        if item["kind"] == "test":
            item["role"] = "verification"
        elif (critical or any(reason.startswith(("explicit-symbol-match:", "explicit-symbol-seed:"))
                              for reason in item["reasons"])
              or (direct and not dependency)):
            item["role"] = "primary"
        else:
            item["role"] = "supporting"
        item["confidence"] = "source-evidence" if path in matched_critical_paths or dependency else "lexical" if direct else "low"
        ranges = item["line_ranges"]
        overlapping = [
            symbol for symbol in symbols_by_path.get(path, [])
            if any(start <= symbol["start_line"] <= end for start, end in ranges)
        ]
        overlapping.sort(key=lambda symbol: (-len(set(words(symbol["name"])) & task_terms), symbol["start_line"], symbol["name"]))
        item["symbols"] = [
            {"name": symbol["name"], "line": symbol["start_line"]}
            for symbol in overlapping[:6]
        ]
        item["owner"] = handoff_file_owner(item, cfg)
        bucket = "read_only_files" if item["role"] in {"verification", "supporting"} else "owned_files"
        assignment_for(item["owner"])[bucket].append(path)
        owners[path] = item["owner"]
        if not direct:
            continue
        file_terms = set(words(Path(path).stem)) & task_terms
        for symbol in item["symbols"]:
            file_terms.update(set(words(symbol["name"])) & task_terms)
        if file_terms and "module-phrase-match" in item["reasons"]:
            corroborating_files += 1
        evidence_terms.update(file_terms)

    dependencies = []
    seen = set()
    for edge in edges:
        source, target = edge["from"], edge["to"]
        key = (source, target, edge["relation"])
        if (edge["relation"] not in HANDOFF_EDGE_TYPES or key in seen or
                source not in owners or target not in owners or source == target):
            continue
        evidence_line = re.search(r" at line (\d+)\b", edge["evidence"])
        if evidence_line and not any(start <= int(evidence_line[1]) <= end
                                     for start, end in selected_by_path[source]["line_ranges"]):
            continue
        seen.add(key)
        dependencies.append({"from": source, "to": target, "relation": edge["relation"],
                             "evidence": edge["evidence"], "confidence": edge["confidence"]})
        if owners[source] != owners[target] and target not in assignment_for(owners[source])["read_only_files"]:
            assignment_for(owners[source])["read_only_files"].append(target)
        if len(dependencies) == 20:
            break

    incomplete = coverage is not None and not coverage["gate"]["passed"]
    uncertain = coverage is not None and bool(coverage["unconfirmed_relationships"])
    has_primary = any(item["role"] == "primary" for item in selected)
    if incomplete:
        confidence = {"level": "low", "basis": ["Required execution-path evidence is missing."]}
    elif coverage:
        confidence = {"level": "medium" if uncertain else "high",
                      "basis": ["Configured steps and required relationships passed static checks."]}
        if uncertain:
            confidence["basis"].append("Some relationships require source or runtime confirmation.")
    elif has_primary and (len(evidence_terms) >= 2 or corroborating_files >= 2 or dependencies):
        confidence = {"level": "medium", "basis": ["Selected files have operation-specific terms or source relationships."]}
    else:
        confidence = {"level": "low", "basis": ["The route lacks enough evidence to establish the implementation path."]}

    requires_discovery = confidence["level"] == "low"
    candidates = []
    security_paths = [
        file["path"] for file in selected
        if file["kind"] == "permission" or set(words(Path(file["path"]).stem)) & {"authorization", "permission", "permissions", "policy", "policies"}
    ]
    database_paths = [
        file["path"] for file in selected
        if file["owner"] == "persistence" or "critical-path-step:persistence" in file["reasons"]
    ]
    selected_tests = [file["path"] for file in selected if file["role"] == "verification"]
    candidate_tests = selected_tests if coverage and selected_tests else list(dict.fromkeys(selected_tests + tests))[:5]
    discovery_action = (
        "Verify the missing step or trace the exact call, symbol or HTTP method and route from the selected ranges. Confirm the target in current source."
        if selected else
        "Use the architecture index to find one exact entry-point symbol, API operation or source path. Reroute using that anchor and verify the result in current source."
    )
    completeness = execution_completeness(task, selected, awareness, dependencies, coverage, execution_flow)
    requires_discovery = requires_discovery or completeness["status"] == "provisional"
    if requires_discovery:
        missing_path_candidates = [path for step in steps if step["status"] == "missing" for path in step["candidate_files"]]
        linked_candidates = [item["path"] for item in awareness if item["relation"] in HANDOFF_EDGE_TYPES]
        candidates = list(dict.fromkeys(missing_path_candidates + linked_candidates))[:8]
    stacks = handoff_stack_labels(selected)
    return confidence, {
        "objective": task,
        "applicable_rules": [
            "Carry forward the active request restrictions and applicable AGENTS.md instructions.",
            "Confirm feature rules in selected source and applicable architecture decisions before editing.",
            "Verify " + (", ".join(stacks) + " " if stacks else "selected ")
            + "behavior against its authoritative source, contract or configuration in the repository.",
        ],
        "security": {
            "evidence_paths": security_paths,
            "checks": ["For features and user actions, verify canonical permissions and matching backend and frontend checks.",
                       "Verify effective resource scope and access boundaries against the authorization source the repository applies."],
        },
        "database": {
            "impact": "review-required" if database_paths or task_terms & HANDOFF_DATABASE_TERMS else "undetermined",
            "evidence_paths": database_paths,
            "checks": ["For persistence changes, follow the repository's database and migration guidance: identify the data context or schema owner, the migration location, the runtime configuration and the target database.",
                       "Follow repository and active request requirements for any database operation."],
        },
        "assignments": [
            assignments[name] for name in
            list(HANDOFF_ASSIGNMENTS) + sorted(name for name in assignments if name not in HANDOFF_ASSIGNMENTS)
            if name in assignments and (assignments[name]["owned_files"] or assignments[name]["read_only_files"])
        ],
        "integration_dependencies": dependencies,
        "execution_completeness": completeness,
        "execution_order": [
            "Coordinator confirms applicable rules, verifies route evidence and grants exclusive write ownership.",
            "Agents trace assigned ranges in parallel and agree on shared contract changes before dependent edits.",
            "Owners implement contract changes before integrating consumers. Coordinator reconciles the edits.",
            "Run the authorized focused verification against the integrated change.",
        ],
        "targeted_discovery": {
            "required": requires_discovery,
            "missing_steps": coverage["missing_steps"] if incomplete else [],
            "missing_relationships": coverage["missing_relationships"] if incomplete else [],
            "candidate_paths": candidates,
            "action": discovery_action,
        },
        "scope_expansion": {
            "record": ["source path and symbol", "missing relationship or requirement", "candidate target and evidence", "proposed owner"],
            "action": "Reroute using the verified identifier or HTTP method and route, then have the coordinator add its justified ranges to the assignment and revise ownership.",
            "discovered_candidates": [
                {
                    "path": item["path"],
                    "layer": item.get("layer", "unknown"),
                    "symbols": item.get("symbols", []),
                    "provenance": item.get("provenance"),
                }
                for item in (execution_flow or [])
            ],
        },
        "verification": {
            "selected_files": selected_tests,
            "candidate_files": candidate_tests,
            "acceptance_criteria": [
                "Trace the task's execution path through the relevant consumers, contracts and implementations.",
                "Confirm the outcome requested by the task with focused checks allowed by the active request.",
                "Report unverified requirements, evidence for any scope expansion and focused check results.",
            ],
        },
    }


def handoff_markdown(handoff):
    discovery = handoff["targeted_discovery"]
    lines = ["", "## Agent handoff", "", *("- " + rule for rule in handoff["applicable_rules"])]
    for title in ("security", "database"):
        section = handoff[title]
        lines += ["", "### " + title.capitalize(), "", *("- " + rule for rule in section["checks"])]
        if section["evidence_paths"]:
            lines.append("- Indexed evidence in " + ", ".join(f"`{path}`" for path in section["evidence_paths"]))
    lines += ["", "### Exclusive ownership and integration", ""]
    for assignment in handoff["assignments"]:
        owned = ", ".join(f"`{path}`" for path in assignment["owned_files"]) or "none"
        shared = ", ".join(f"`{path}`" for path in assignment["read_only_files"]) or "none"
        lines.append(f"- **{assignment['agent']}** owns {owned}. Read-only handoff includes {shared}.")
    lines.append("")
    lines.extend(f"{i}. {step}" for i, step in enumerate(handoff["execution_order"], 1))
    lines.append("")
    for dependency in handoff["integration_dependencies"]:
        lines.append(f"- `{dependency['from']}` → `{dependency['to']}` via {dependency['relation']}")
    lines += ["", "### Targeted discovery and scope expansion", "",
              f"Discovery is **{'required before implementation' if discovery['required'] else 'optional'}**. {discovery['action']}"]
    if discovery["missing_steps"]:
        lines += ["", "Missing evidence for " + ", ".join(f"`{step}`" for step in discovery["missing_steps"]) + "."]
    if discovery["missing_relationships"]:
        lines += ["", "Unresolved relationships include " + ", ".join(f"`{edge}`" for edge in discovery["missing_relationships"]) + "."]
    if discovery["candidate_paths"]:
        lines += ["", "Inspect specific relationships in " + ", ".join(f"`{path}`" for path in discovery["candidate_paths"]) + "."]
    expansion = handoff["scope_expansion"]
    lines += ["", expansion["action"], "", "Record the " + ", ".join(expansion["record"]) + ".", "",
              "### Verification and acceptance", "", *("- " + criterion for criterion in handoff["verification"]["acceptance_criteria"])]
    lines.extend(f"- Focused verification candidate `{path}`" for path in handoff["verification"]["candidate_files"])
    return lines


def _normalise_line_ranges(ranges, line_count=None):
    """Return sorted, clamped, non-overlapping line ranges."""
    normalized = []
    for item in ranges or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            start, end = int(item[0]), int(item[1])
        except (TypeError, ValueError):
            continue
        start = max(1, start)
        end = min(int(line_count), end) if line_count is not None else end
        if end >= start:
            normalized.append([start, end])
    merged = []
    for start, end in sorted(normalized):
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def fit_ranges_to_budget(root, file, ranges, budget_tokens, cfg):
    """Shrink line ranges so estimated reading cost fits budget_tokens.

    Returns (ranges, cost, token_method, approximate, truncated) or None when even
    a minimal prefix cannot fit. Token counts are re-measured on the clipped text,
    so the estimate loop converges on the real counter rather than per-line math.
    """
    if budget_tokens <= 0:
        return None
    ranges = _normalise_line_ranges(ranges, file.get("lines"))
    if not ranges:
        return None
    cost, token_method, approximate = token_cost_for_ranges(root, file, ranges, cfg)
    if cost <= budget_tokens:
        return ranges, cost, token_method, approximate, False
    total_lines = sum(max(0, end - start + 1) for start, end in ranges)
    if total_lines <= 0:
        return None
    allowed = max(1, int(total_lines * budget_tokens / max(1, cost)))
    for _ in range(10):
        clipped = []
        remaining = allowed
        for start, end in ranges:
            if remaining <= 0:
                break
            span = end - start + 1
            clipped.append([start, min(end, start + remaining - 1)])
            remaining -= min(span, remaining)
        if not clipped:
            return None
        cost, token_method, approximate = token_cost_for_ranges(root, file, clipped, cfg)
        if cost <= budget_tokens:
            return clipped, cost, token_method, approximate, True
        # Estimate was optimistic; shrink proportionally and retry.
        allowed = max(1, int(allowed * budget_tokens / max(1, cost) * 0.9))
        if allowed <= 1 and cost > budget_tokens:
            # Last resort: first line only.
            clipped = [[ranges[0][0], ranges[0][0]]]
            cost, token_method, approximate = token_cost_for_ranges(root, file, clipped, cfg)
            if cost <= budget_tokens:
                return clipped, cost, token_method, approximate, True
            return None
    return None


def task_focused_ranges(root, file, spans, query_terms, budget_tokens, cfg):
    """Select task-relevant excerpts inside an explicitly named large symbol.

    Exact user-named symbols must remain routable under the hard source budget.
    Rank small line windows by task-term rarity within the symbol, then keep as
    many high-signal excerpts as fit. The symbol declaration is always retained.
    """
    if budget_tokens <= 0 or not spans:
        return None
    try:
        lines = (root / file["path"]).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, UnicodeError):
        return None
    spans = _normalise_line_ranges(spans, len(lines))
    if not spans:
        return None
    normalized_terms = {normalize(term) for term in query_terms if len(normalize(term)) >= 4}
    covered = set()
    for start, end in spans:
        covered.update(range(max(1, start), min(len(lines), end) + 1))
    term_lines = {}
    line_terms = {}
    for number in covered:
        line_words = {normalize(term) for term in words(lines[number - 1])}
        hits = normalized_terms.intersection(line_words)
        if hits:
            line_terms[number] = hits
            for term in hits:
                term_lines.setdefault(term, 0)
                term_lines[term] += 1
    if not normalized_terms or not line_terms:
        # Keep the explicitly matched symbol declarations even when no task
        # term occurs in their bodies. This is preferable to falling back to
        # the whole file or silently dropping an exact symbol under the cap.
        declarations = [[start, min(end, start + 7)] for start, end in spans]
        declarations = _normalise_line_ranges(declarations, len(lines))
        cost, method, approximate = token_cost_for_ranges(root, file, declarations, cfg)
        if cost <= budget_tokens:
            return declarations, cost, method, approximate, True
        fitted = fit_ranges_to_budget(root, file, declarations, budget_tokens, cfg)
        return (fitted[0], fitted[1], fitted[2], fitted[3], True) if fitted else None
    ranked = []
    for number, hits in line_terms.items():
        score = sum(1.0 / (1.0 + term_lines[term]) for term in hits)
        ranked.append((score, number))
    ranked.sort(key=lambda item: (-item[0], item[1]))

    def merge(ranges):
        result = []
        for start, end in sorted(ranges):
            if result and start <= result[-1][1] + 1:
                result[-1][1] = max(result[-1][1], end)
            else:
                result.append([start, end])
        return result

    # Preserve a concise declaration/prop window and add high-signal excerpts.
    declaration = _normalise_line_ranges(
        [[max(1, start), min(end, start + 7)] for start, end in spans], len(lines))
    selected = declaration
    cost, method, approximate = token_cost_for_ranges(root, file, selected, cfg)
    if cost > budget_tokens:
        fitted = fit_ranges_to_budget(root, file, declaration, budget_tokens, cfg)
        return (fitted[0], fitted[1], fitted[2], fitted[3], True) if fitted else None
    for _, number in ranked:
        candidate = merge(selected + [[max(1, number - 3), min(len(lines), number + 3)]])
        # Keep excerpts inside the explicitly named symbol span.
        candidate = merge([[max(start, left), min(end, right)]
                           for left, right in candidate for start, end in spans
                           if max(start, left) <= min(end, right)])
        cost, method, approximate = token_cost_for_ranges(root, file, candidate, cfg)
        if cost <= budget_tokens:
            selected = candidate
    cost, method, approximate = token_cost_for_ranges(root, file, selected, cfg)
    return selected, cost, method, approximate, True


# ---------------------------------------------------------------------------
# Agent 4 — Intelligent Context Budget Completion
#
# Layer-aware budget allocation, cross-file critical-symbol prioritization,
# declaration/contract preservation, range deduplication, deferred-evidence
# identification, and bounded continuation when the hard source budget is
# exhausted.
# ---------------------------------------------------------------------------

LAYER_ORDER = ("frontend_entry", "api_client", "http_endpoint", "service_operation", "persistence")


def _file_layer(file, edges_by_target):
    """Classify one selected file into a single architectural layer.

    Layer assignment is heuristic and deterministic; it is used only to
    apportion the source-reading budget so one layer cannot displace
    critical evidence from another.
    """
    path = file["path"].lower()
    name = Path(file["path"]).name.lower()
    if file.get("kind") == "test":
        return "verification"
    if name.endswith((".tsx", ".jsx", ".vue", ".razor")) or "/features/" in path:
        return "frontend_entry"
    if "/api/" in path and name.endswith((".ts", ".tsx", ".js")):
        return "api_client"
    if "controller" in name or name.endswith("controller.cs"):
        return "http_endpoint"
    if file.get("kind") in {"service", "api"} or any(
        m in name for m in ("service", "handler", "workflow", "processor")
    ):
        return "service_operation"
    if file.get("kind") == "persistence" or "/persistence/" in path or "/migrations/" in path:
        return "persistence"
    if name.startswith("i") and name.endswith(".cs"):
        return "contract"
    return "support"


def _applicable_layers(task, coverage, execution_flow_files):
    """Determine which architectural layers the task requires.

    Write-intent tasks require http_endpoint, service_operation and persistence;
    a frontend entry point adds api_client. Declared critical-flow steps add
    whatever layers their matched files occupy. Returns an ordered set.
    """
    terms = set(route_terms(task))
    write_intent = bool(terms & {
        "create", "update", "save", "submit", "delete", "remove", "persist",
        "change", "assign", "approve", "cancel",
    })
    required = []
    if write_intent:
        required += ["http_endpoint", "service_operation", "persistence"]
    if coverage:
        for step in coverage.get("steps", []):
            for path in (step.get("matched_files") or []) + (step.get("candidate_files") or []):
                layer = _file_layer({"path": path, "kind": ""}, {})
                if layer not in required and layer != "verification":
                    required.append(layer)
    if execution_flow_files:
        for item in execution_flow_files:
            layer = item.get("layer")
            if layer and layer not in required and layer != "verification":
                required.append(layer)
    return required


def _layer_budget_plan(applicable_layers, source_cap):
    """Apportion the source-reading cap across applicable layers.

    Every applicable layer receives a minimum reserve so a high-scoring layer
    cannot starve a critical execution-path layer. Remaining budget is split
    proportionally by layer priority (persistence/service/controller first).
    Returns {layer: reserve_tokens}.
    """
    if source_cap <= 0:
        return {layer: 0 for layer in applicable_layers}
    n = len(applicable_layers)
    if n == 0:
        return {}
    # Minimum per-layer reserve, but never exceeding total cap.
    min_reserve = min(400, source_cap // n)
    reserve = min_reserve
    plan = {layer: reserve for layer in applicable_layers}
    remaining = source_cap - sum(plan.values())
    if remaining <= 0:
        # Pro-rata shrink so every layer keeps at least one token when
        # possible, otherwise zero.
        total = sum(plan.values()) or 1
        plan = {layer: max(0, int(source_cap * v / total)) for layer, v in plan.items()}
        return plan
    # Priority weighting: persistence > service > controller > api-client > frontend.
    weight = {"persistence": 5, "service_operation": 4, "http_endpoint": 3,
              "api_client": 2, "frontend_entry": 1, "contract": 3, "support": 1}
    total_w = sum(weight.get(l, 1) for l in applicable_layers)
    for layer in applicable_layers:
        plan[layer] += int(remaining * weight.get(layer, 1) / total_w)
    # Ensure sum doesn't exceed cap due to rounding.
    while sum(plan.values()) > source_cap:
        # Remove one token from the layer with the largest share.
        max_layer = max(plan, key=lambda l: plan[l])
        if plan[max_layer] <= 0:
            break
        plan[max_layer] -= 1
    return plan


def _critical_symbol_paths(task_symbol_mentions, sym_by_path, anchors):
    """Return file paths whose symbols are explicitly named in the task or are
    exact-symbol anchors, prioritized for early admission under the budget."""
    named = set()
    for path, symbols in sym_by_path.items():
        for symbol in symbols:
            name = symbol.get("name") or ""
            if normalize(name) in task_symbol_mentions:
                named.add(path)
                break
    for path, matched in anchors.items():
        for symbol in matched:
            if normalize(symbol.get("name") or "") in task_symbol_mentions:
                named.add(path)
                break
    return named


def _prioritize_primary(primary, critical_symbol_paths, critical_paths):
    """Reorder primary so critical-path and critical-symbol files lead.

    Stable sort: critical-path files first, then critical-symbol files, then the
    rest in original score order. Deterministic given the same inputs.
    """
    def rank_key(item):
        score, file, _ = item
        path = file["path"]
        crit_path = path in critical_paths
        crit_sym = path in critical_symbol_paths
        return (not crit_path, not crit_sym, -score, path)
    return sorted(primary, key=rank_key)


def _declaration_preserve_ranges(file, ranges):
    """Ensure interface/contract declarations and import lines at the top of a
    file are retained inside the selected ranges so truncated excerpts keep
    required declarations and contracts visible."""
    lines = file.get("lines", 0)
    if lines <= 0:
        return []
    head = [[1, min(12, lines)]]
    return _normalise_line_ranges(head + list(ranges or []), lines)


def _continuation_plan(deferred_critical, deferred_symbols, source_cap, source_est):
    """Build a bounded continuation block when the hard budget is exhausted.

    Tells the caller exactly what evidence was deferred, the estimated tokens
    still needed, and how to recover (larger --budget, narrower task, or
    targeted re-route from deferred symbols).
    """
    needed = 0
    for entry in deferred_symbols:
        needed += 800 * min(6, len(entry.get("symbols", [])))
    needed += 1500 * len(deferred_critical)
    return {
        "bounded": True,
        "max_continuations": 1,
        "budget_exhausted": True,
        "available_source_budget": source_cap,
        "source_reading_tokens": source_est,
        "estimated_remaining_tokens": needed,
        "deferred_critical_files": list(deferred_critical),
        "deferred_symbols": list(deferred_symbols),
        "recovery": [
            "Re-route with a larger --budget to admit deferred critical files.",
            "Narrow the task to a single exact entry-point symbol and re-route.",
            "Read deferred symbols independently; they remain indexed and routable.",
        ],
    }


# ---------------------------------------------------------------------------
# End Agent 4
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Agent 5 — Confidence & Readiness Completion
#
# Four distinct readiness dimensions: retrieval confidence, execution-path
# completeness, implementation readiness and verification readiness. Each is
# scored 0-1 with explainable reasons and missing evidence. An incomplete
# execution path can never be implementation-ready.
# ---------------------------------------------------------------------------

def _provider_evidence_score(semantic_intelligence):
    """Score semantic/provider evidence quality (0-1).

    Weights operational providers, fresh records, edge confidence tiers and
    the absence of unresolved external dependencies on selected paths.
    """
    si = semantic_intelligence or {}
    score = 0.0
    reasons = []
    operational = si.get("providers_operational") or []
    configured = si.get("providers_configured") or []
    if operational:
        score += 0.35
        reasons.append(f"providers-operational:{','.join(operational)}")
    elif configured:
        score += 0.10
        reasons.append("providers-configured-not-operational")
    edges_used = si.get("semantic_edges_used", 0) or 0
    edges_indexed = si.get("semantic_edges_indexed", 0) or 0
    if edges_used:
        score += min(0.25, 0.05 * edges_used)
        reasons.append(f"semantic-edges:{edges_used}")
    coverage = si.get("coverage") or {}
    cov_pct = coverage.get("coverage_percent", 0) or 0
    if cov_pct >= 80:
        score += 0.15
        reasons.append(f"coverage-high:{cov_pct}%")
    elif cov_pct > 0:
        score += 0.05
        reasons.append(f"coverage-partial:{cov_pct}%")
    unresolved = si.get("unresolved_classification") or {}
    unresolved_total = unresolved.get("total", 0) or 0
    if unresolved_total == 0:
        score += 0.10
        reasons.append("no-unresolved-dependencies")
    else:
        reasons.append(f"unresolved:{unresolved_total}")
    return round(min(1.0, score), 3), reasons


def _execution_path_score(execution_completeness_result, reachability, deferred_critical,
                         deferred_symbols, semantic_intelligence=None):
    """Score execution-path completeness (0-1).

    Based on layer coverage, missing layers, confirmed dependency count,
    production reachability of active components, and budget exclusions.
    """
    ec = execution_completeness_result or {}
    score = 0.0
    reasons = []
    status = ec.get("status", "unassessed")
    if status == "verified-static-flow":
        score += 0.35
        reasons.append("execution-flow:verified-static")
    elif status == "provisional":
        score += 0.15
        reasons.append("execution-flow:provisional")
    elif status == "unassessed":
        reasons.append("execution-flow:unassessed")
    required = sorted(set(ec.get("required_layers") or []))
    observed = set(ec.get("observed_layers") or [])
    missing = sorted(
        set(ec.get("missing_layers") or [])
        | (set(required) - observed)
        | set(ec.get("semantic_missing_layers") or [])
    )
    if required:
        layer_ratio = len(set(required) & observed) / max(1, len(required))
        score += 0.25 * layer_ratio
        reasons.append(f"layer-coverage:{int(layer_ratio*100)}%")
        if missing:
            reasons.append(f"missing-layers:{','.join(missing)}")
    confirmed = ec.get("confirmed_dependency_count", 0) or 0
    if confirmed >= 3:
        score += 0.15
        reasons.append(f"dependency-hops:{confirmed}")
    elif confirmed > 0:
        score += 0.08
        reasons.append(f"dependency-hops:{confirmed}")
    # Reachability: active components present strengthens the path hypothesis.
    sel_ev = (reachability or {}).get("selected_evidence") or {}
    active = sel_ev.get("active_components", []) or []
    inactive = sel_ev.get("inactive_candidates", []) or []
    if active:
        score += 0.10
        reasons.append(f"reachability-active:{len(active)}")
    if inactive:
        reasons.append(f"reachability-inactive:{len(inactive)}")
    # Budget exclusions reduce completeness.
    if deferred_critical:
        score -= 0.15 * min(1.0, len(deferred_critical) / 3.0)
        reasons.append(f"deferred-critical:{len(deferred_critical)}")
    if deferred_symbols:
        score -= 0.05 * min(1.0, len(deferred_symbols) / 10.0)
        reasons.append(f"deferred-symbols:{len(deferred_symbols)}")
    si = semantic_intelligence or {}
    unresolved = si.get("unresolved_dependencies") or []
    unresolved_total = len(unresolved) if isinstance(unresolved, list) else 0
    if unresolved_total == 0:
        classification = si.get("unresolved_classification") or {}
        unresolved_total = int(classification.get("total", 0) or 0)
    if unresolved_total:
        score -= min(0.20, 0.04 * unresolved_total)
        reasons.append(f"unresolved-dependencies:{unresolved_total}")
    return round(max(0.0, min(1.0, score)), 3), reasons


def _calibrate_readiness(task, coverage, execution_completeness_result, reachability,
                         semantic_intelligence, deferred_critical, deferred_symbols,
                         selected, route_confidence):
    """Compute four readiness dimensions with reasons and missing evidence.

    Returns a dict with retrieval, execution_path, implementation, verification
    scores (0-1), reasons, missing evidence, readiness coverage and a flag for
    whether any false-confidence condition is present.
    """
    selected = selected or []
    si = semantic_intelligence or {}
    ec = execution_completeness_result or {}
    retrieval_score, retrieval_reasons = _provider_evidence_score(si)
    exact_hit_paths = {
        item.get("path") for item in selected
        if any(reason.startswith(("explicit-symbol-match:", "explicit-symbol-seed:"))
               for reason in item.get("reasons", []))
    }
    exact_hits = len(exact_hit_paths)
    if exact_hits:
        retrieval_score = min(1.0, retrieval_score + 0.10 * exact_hits)
        retrieval_reasons.append(f"exact-symbol-anchor-files:{exact_hits}")
    confidence_level = (route_confidence or {}).get("level")
    confidence_boost = {"high": 0.10, "medium": 0.05}.get(confidence_level, 0.0)
    if confidence_boost:
        retrieval_score = min(1.0, retrieval_score + confidence_boost)
        retrieval_reasons.append(f"route-confidence:{confidence_level}")
    retrieval_score = round(retrieval_score, 3)

    exec_score, exec_reasons = _execution_path_score(
        ec, reachability, deferred_critical or [], deferred_symbols or [], si)

    required_layers = set(ec.get("required_layers") or [])
    observed_layers = set(ec.get("observed_layers") or [])
    missing_layers = sorted(
        set(ec.get("missing_layers") or [])
        | (required_layers - observed_layers)
        | set(ec.get("semantic_missing_layers") or [])
    )
    gate = coverage.get("gate") if isinstance(coverage, dict) else None
    gate_failed = isinstance(gate, dict) and not gate.get("passed", False)
    path_status = ec.get("status", "unassessed")
    incomplete_reasons = []
    if path_status in {"provisional", "unassessed"}:
        incomplete_reasons.append(f"execution-path-status:{path_status}")
    if missing_layers:
        incomplete_reasons.append(f"missing-execution-layers:{','.join(missing_layers)}")
    if deferred_critical:
        incomplete_reasons.append(f"deferred-critical-files:{len(deferred_critical)}")
    if deferred_symbols:
        incomplete_reasons.append(f"deferred-symbols:{len(deferred_symbols)}")
    if not selected:
        incomplete_reasons.append("no-source-files-selected")
    incomplete = bool(incomplete_reasons)

    # Implementation readiness requires a usable retrieval set and an assessed,
    # complete execution path. A passing gate or a high numeric score cannot
    # override missing layers or budget-excluded required evidence.
    blocked = gate_failed or incomplete
    impl_score = 0.0 if blocked else round(min(1.0, retrieval_score * exec_score), 3)
    impl_reasons = list(retrieval_reasons) + list(exec_reasons)
    if gate_failed:
        impl_reasons.append("critical-path-gate-failed")
    impl_reasons.extend(incomplete_reasons)
    if incomplete:
        impl_reasons.append("execution-path-incomplete")
    if impl_score == 0.0 and not blocked:
        impl_reasons.append("insufficient-evidence-for-implementation")

    verification_files = [item for item in selected if item.get("role") == "verification"]
    verif_score = 0.0
    verif_reasons = []
    if verification_files:
        verif_score += 0.40
        verif_reasons.append(f"verification-files:{len(verification_files)}")
    if path_status == "verified-static-flow":
        verif_score += 0.30
        verif_reasons.append("execution-flow-verified-static")
    if confidence_level in {"medium", "high"}:
        verif_score += 0.20
        verif_reasons.append(f"route-confidence:{confidence_level}")
    if exec_score >= 0.6:
        verif_score += 0.10
        verif_reasons.append("execution-path-substantial")
    verif_score = round(min(1.0, verif_score), 3)

    unresolved_records = si.get("unresolved_dependencies") or []
    unresolved_count = (len(unresolved_records) if isinstance(unresolved_records, list)
                        else int((si.get("unresolved_classification") or {}).get("total", 0) or 0))
    retrieval_missing = []
    if not (si.get("providers_operational") or []):
        retrieval_missing.append("No operational semantic provider")
    if exact_hits == 0:
        retrieval_missing.append("No exact task-symbol anchor file selected")
    if not selected:
        retrieval_missing.append("No source files selected")
    if unresolved_count:
        retrieval_missing.append(f"Unresolved semantic dependencies: {unresolved_count}")

    execution_missing = list(missing_layers)
    if path_status == "unassessed":
        execution_missing.append("Execution path not assessed")
    if deferred_critical:
        execution_missing.append(f"Deferred critical files: {', '.join(deferred_critical)}")
    if deferred_symbols:
        execution_missing.append(f"Deferred symbols: {len(deferred_symbols)}")
    if unresolved_count:
        execution_missing.append(f"Unresolved dependencies: {unresolved_count}")

    implementation_missing = list(incomplete_reasons)
    if gate_failed:
        implementation_missing.append("Critical-path gate not passed")
    if impl_score < 0.75 and not implementation_missing:
        implementation_missing.append("Combined retrieval and execution evidence is below threshold")
    verification_missing = [] if verification_files else ["No verification/test files selected"]

    reach_evidence = (reachability or {}).get("selected_evidence") or {}
    has_reach_evidence = any(reach_evidence.get(key) for key in (
        "active_components", "inactive_candidates", "shared_dependencies"))
    retrieval_assessed = bool(selected) or bool(
        si.get("providers_operational") or si.get("providers_configured")
        or si.get("semantic_edges_used") or exact_hits
    ) or confidence_level in {"low", "medium", "high"}
    execution_assessed = (
        path_status != "unassessed" or bool(required_layers or observed_layers)
        or has_reach_evidence or bool(ec.get("confirmed_dependency_count"))
        or unresolved_count > 0
    )
    assessment = {
        "retrieval": retrieval_assessed,
        "execution_path": execution_assessed,
        "implementation": retrieval_assessed and execution_assessed,
        "verification": bool(verification_files),
    }
    readiness_coverage = round(sum(assessment.values()) / len(assessment), 3)

    implementation_ready = impl_score >= 0.75 and not blocked
    false_positive = implementation_ready and (
        retrieval_score < 0.5 or exec_score < 0.5 or gate_failed or incomplete
    )
    false_negative = (
        not implementation_ready and retrieval_score >= 0.8 and exec_score >= 0.8
        and not gate_failed and not incomplete
    )

    return {
        "retrieval": {"score": retrieval_score, "reasons": retrieval_reasons,
                      "missing": retrieval_missing, "assessed": retrieval_assessed},
        "execution_path": {"score": exec_score, "reasons": exec_reasons,
                           "missing": sorted(set(execution_missing)),
                           "assessed": execution_assessed},
        "implementation": {"score": impl_score, "reasons": impl_reasons,
                            "missing": sorted(set(implementation_missing)),
                            "assessed": assessment["implementation"]},
        "verification": {"score": verif_score, "reasons": verif_reasons,
                         "missing": verification_missing,
                         "assessed": assessment["verification"]},
        "readiness_coverage": readiness_coverage,
        "readiness_coverage_dimensions": assessment,
        "false_positive_readiness": false_positive,
        "false_negative_readiness": false_negative,
        "false_confidence": bool(false_positive or false_negative),
        "implementation_ready": implementation_ready,
    }


# ---------------------------------------------------------------------------
# End Agent 5
# ---------------------------------------------------------------------------


def _semantic_symbol_span(record):
    """Tolerantly extract (name, fqname, start_line, end_line) from a semantic
    symbol record whose exact schema is owned by the provider contract."""
    name = record.get("name") or record.get("symbol") or ""
    fqname = record.get("fqname") or record.get("qualified_name") or record.get("full_name") or ""
    if not name and fqname:
        name = re.split(r"[.:]", fqname)[-1]
    if not name:
        return None
    start = record.get("start_line", record.get("line_start", record.get("start")))
    end = record.get("end_line", record.get("line_end", record.get("end", start)))
    try:
        start, end = int(start), int(end)
    except (TypeError, ValueError):
        return None
    if end < start:
        start, end = end, start
    return name, fqname or name, start, end


def _semantic_symbol_matches(path, records, query_terms, wanted_names, file_meta):
    """Return pseudo-symbol dicts for semantic records matching task terms or
    dependency/anchor symbol names. Ranges are clamped to the file."""
    hits = []
    total_lines = max(1, int(file_meta.get("lines") or 0))
    for record in records[:200]:
        span = _semantic_symbol_span(record)
        if span is None:
            continue
        name, fqname, start, end = span
        start, end = max(1, start), min(total_lines, end)
        if end < start:
            continue
        record_terms = set(route_terms(name)) | set(route_terms(fqname))
        if name not in wanted_names and not (record_terms & query_terms):
            continue
        estimated = max(1, round(file_meta["tokens"] * (end - start + 1) / max(1, file_meta["lines"])))
        hits.append({"name": name, "kind": "function", "start_line": start,
                     "end_line": end, "tokens": estimated, "semantic": True})
        if len(hits) == 6:
            break
    return hits


REACHABILITY_BUCKETS = ("entry_points", "route_registrations", "active_components",
                        "inactive_candidates", "lazy_loaded", "test_only",
                        "retired_or_duplicate", "shared_dependencies")


def _reachability_payload(root, files, edges, cfg):
    """Static production-reachability evidence; never raises and never writes."""
    if _flow_module is None:
        return None
    fn = getattr(_flow_module, "production_reachability", None)
    if fn is None:
        return None
    try:
        return fn(root, files, edges, cfg)
    except Exception:
        return None


def task_reachability(payload, focus_paths, limit=20):
    """Project repo-wide reachability evidence onto the routed scope.

    The full analysis is repository-wide; a task manifest only carries the
    summary plus entries touching the selected/awareness files. Records remain
    static hypotheses: ``runtime_proven`` is always false.
    """
    if not isinstance(payload, dict):
        return {"available": False, "reason": "production reachability unavailable"}
    focus = {str(p) for p in focus_paths if p}

    def relevant(items):
        picked = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("path") or "") in focus or str(item.get("target") or "") in focus:
                picked.append(item)
            if len(picked) >= limit:
                break
        return picked

    return {
        "schema": payload.get("schema"),
        "evidence_tier": payload.get("evidence_tier", "statically-extracted"),
        "runtime_proven": False,
        "summary": {key: len(payload.get(key) or []) for key in REACHABILITY_BUCKETS},
        "selected_evidence": {key: relevant(payload.get(key)) for key in REACHABILITY_BUCKETS},
        "limitations": payload.get("limitations") or [],
    }


def route(root,cfg,task,budget=16000,write=True,max_files=30):
    snap,stat,updated=fresh(root,cfg,include_snapshot=True)
    manifest=snap["manifest"]
    files=snap["files"]
    lookup={f["path"]:f for f in files}
    task_symbol_mentions=explicit_symbol_mentions(task)
    sem_edges_indexed = snap.get("semantic_edges") or []
    semantic_confidence_route = {"compiler-confirmed", "statically-extracted", "inferred"}
    rendered_in_tests=set()
    rendered_in_production=set()
    for edge in sem_edges_indexed:
        if edge.get("relation") != "RENDERS_COMPONENT" or str(edge.get("confidence", "")).lower() not in semantic_confidence_route:
            continue
        target_symbol=normalize(edge.get("to_symbol") or "")
        source=lookup.get(edge.get("from"), {})
        if not target_symbol:
            continue
        if source.get("kind") == "test":
            rendered_in_tests.add(target_symbol)
        else:
            rendered_in_production.add(target_symbol)
    test_only_render_symbols=rendered_in_tests-rendered_in_production
    routing_task=task
    for edge in sem_edges_indexed:
        symbol=edge.get("to_symbol") or ""
        if normalize(symbol) in task_symbol_mentions & test_only_render_symbols:
            routing_task=re.sub(r"(?<![\w$])"+re.escape(symbol)+r"(?![\w$])", " ", routing_task, flags=re.IGNORECASE)
    sym_by_path={}
    for s in snap["symbols"]:
        sym_by_path.setdefault(s["file"],[]).append(s)
    # Agent 2: compute production-reachability evidence BEFORE ranking so
    # active > inactive ordering influences primary-module/file selection.
    reachability_payload = _reachability_payload(root, files, snap["edges"], cfg)
    scored, anchors, module, reason = rank_route_files(
        routing_task, files, sym_by_path, cfg,
        reachability_payload=reachability_payload, semantic_edges=sem_edges_indexed)
    flow_id,flow=classify_critical_flow(routing_task,cfg)
    if flow and (flow.get("module") is None or any(file["module"] == flow.get("module") for file in files)):
        if flow.get("module") is not None:
            module, reason = flow["module"], "configured-critical-flow"
        else:
            reason = "configured-critical-flow"
    else:
        flow_id, flow = None, None
    # --- Semantic intelligence (optional; degrades to empty when absent) ---
    semantic_cfg = semantic_settings(cfg)
    semantic_module_available = _EXEC_GRAPH is not None
    semantic_enabled = bool(semantic_module_available and semantic_cfg.get("enabled"))
    route_query_terms = set(route_terms(routing_task)) - STOP
    sem_symbols_indexed = snap.get("semantic_symbols") or []
    sem_unresolved_indexed = snap.get("semantic_unresolved") or []
    # Confidence tiers from the semantic contract. "unresolved" (and any
    # unknown confidence) never participates in routing expansion.
    SEMANTIC_CONFIDENCE_ROUTE = {"compiler-confirmed": 13, "statically-extracted": 12, "inferred": 8}
    usable_sem_edges = []
    if semantic_enabled:
        for edge in sem_edges_indexed:
            confidence = str(edge.get("confidence", "")).lower()
            if confidence not in SEMANTIC_CONFIDENCE_ROUTE:
                continue
            source, target = edge.get("from"), edge.get("to")
            if not source or not target or source == target or source not in lookup or target not in lookup:
                continue
            usable_sem_edges.append(edge)
    # Merge semantic edges into the routing edge set, deduplicated against the
    # heuristic graph FIRST so duplicates cannot consume the per-route cap.
    # Per-relation weights take the maximum confidence tier so
    # compiler-confirmed/static evidence routes at least like CALLS_TYPED_METHOD.
    seen_edge_keys = {(e["from"], e["to"], e["relation"], e.get("from_symbol"), e.get("to_symbol")) for e in snap["edges"]}
    semantic_new_edges = []
    for edge in usable_sem_edges:
        key = (edge["from"], edge["to"], edge["relation"], edge.get("from_symbol"), edge.get("to_symbol"))
        if key in seen_edge_keys:
            continue
        seen_edge_keys.add(key)
        semantic_new_edges.append(edge)
    max_sem_edges = int(semantic_cfg.get("max_semantic_edges_per_route") or 20000)
    if len(semantic_new_edges) > max_sem_edges:
        # The cap must not silently keep an arbitrary alphabetical prefix:
        # rank candidate edges by endpoint relevance to this task first so the
        # surviving subset is the one expansion can actually reach.
        rank_by_path = {item[1]["path"]: item[0] for item in scored}
        strongest_rank = max((s for s, _, _ in scored), default=1.0) or 1.0

        def _sem_edge_rank(edge):
            endpoint_rank = max(rank_by_path.get(edge["from"], 0.0),
                                rank_by_path.get(edge["to"], 0.0))
            tier = SEMANTIC_CONFIDENCE_ROUTE.get(str(edge.get("confidence", "")).lower(), 0)
            symbol_bonus = 1 if (edge.get("from_symbol") or edge.get("to_symbol")) else 0
            exact_symbol_bonus = int(
                normalize(edge.get("from_symbol") or "") in task_symbol_mentions
                or normalize(edge.get("to_symbol") or "") in task_symbol_mentions
            )
            return (exact_symbol_bonus, endpoint_rank / strongest_rank, tier, symbol_bonus)

        semantic_new_edges.sort(key=lambda e: tuple(-v for v in _sem_edge_rank(e)) + (e["from"], e["to"]))
        semantic_new_edges = semantic_new_edges[:max_sem_edges]
    routing_edges = list(snap["edges"]) + semantic_new_edges
    # Edges that participate in routing weights/layer evidence are the merged
    # semantic additions (deduplicated, capped).
    usable_sem_edges = semantic_new_edges
    route_weights = dict(ROUTE_RELATION_WEIGHT)
    flow_weights = dict(_flow_module.FLOW_RELATIONS)
    # Highest confidence tier seen per semantic relation drives its weight.
    semantic_relation_tier = {}
    for edge in usable_sem_edges:
        confidence = str(edge.get("confidence", "")).lower()
        relation = edge.get("relation")
        if relation and SEMANTIC_CONFIDENCE_ROUTE[confidence] > semantic_relation_tier.get(relation, 0):
            semantic_relation_tier[relation] = SEMANTIC_CONFIDENCE_ROUTE[confidence]
    for relation, tier in semantic_relation_tier.items():
        route_weights[relation] = max(route_weights.get(relation, 0), tier)
        flow_weights[relation] = max(flow_weights.get(relation, 0), tier + 2)
    # Semantic symbol records grouped by file for symbol-level range selection.
    sem_syms_by_path = {}
    if semantic_enabled:
        for record in sem_symbols_indexed:
            target_path = record.get("file") or record.get("path")
            if target_path in lookup:
                bucket = sem_syms_by_path.setdefault(target_path, [])
                if len(bucket) < 200:
                    bucket.append(record)
    explicit_semantic_hits = {}
    for path, symbols in sym_by_path.items():
        for symbol in symbols:
            name = symbol.get("name") or ""
            if normalize(name) in task_symbol_mentions and normalize(name) not in test_only_render_symbols:
                explicit_semantic_hits.setdefault(path, set()).add(name)
    # Semantic seed boost: files whose compiler-resolved symbols (fqnames,
    # hooks, endpoint actions) match task terms become reachable expansion
    # seeds even when heuristic filename/symbol ranking missed them. Files
    # absent from `scored` entirely can still enter via a strong semantic match.
    semantic_file_hits = {}
    if semantic_enabled and sem_syms_by_path:
        scored_paths = {item[1]["path"] for item in scored}
        for path, records in sem_syms_by_path.items():
            if path not in lookup:
                continue
            best_overlap = 0
            best_name = None
            matched_names = set()
            for record in records[:200]:
                span = _semantic_symbol_span(record)
                if span is None:
                    continue
                name, fqname = span[0], span[1]
                fqname_tail = re.split(r"[.:]", fqname)[-1]
                normalized_name = normalize(name)
                if (normalized_name in task_symbol_mentions
                        or normalize(fqname_tail) in task_symbol_mentions):
                    if normalized_name not in test_only_render_symbols:
                        explicit_semantic_hits.setdefault(path, set()).add(name)
                record_terms = set(route_terms(name)) | set(route_terms(fqname))
                overlap = len(record_terms & route_query_terms)
                if overlap:
                    matched_names.add(name)
                    if overlap > best_overlap:
                        best_overlap, best_name = overlap, name
            if best_name is not None:
                semantic_file_hits[path] = (best_overlap, best_name, matched_names)
        boosted = []
        strongest_rank = max((score for score, _, _ in scored), default=1.0) or 1.0
        exact_anchor_score = max(24.0, strongest_rank * 1.05)
        for score, file, reasons in scored:
            hit = semantic_file_hits.get(file["path"])
            if hit:
                overlap, name, matched_names = hit
                bonus = min(18.0, 4.0 * min(4, len(matched_names)) + 2.0 * overlap)
                reasons = list(reasons) + [f"semantic-symbol-match:{name}"]
                score = score + bonus
            exact_hits = explicit_semantic_hits.get(file["path"])
            if exact_hits:
                reasons = list(reasons) + ["explicit-symbol-match:" + ",".join(sorted(exact_hits))]
                score = max(score, exact_anchor_score)
            boosted.append((score, file, reasons))
        # Inject semantic-only seeds: require at least two distinct query-term
        # hits or one hit on a longer (more specific) symbol name to avoid
        # flooding the seed set with generic matches.
        for path, (overlap, name, matched_names) in semantic_file_hits.items():
            if path in scored_paths:
                continue
            specificity = max((len(t) for t in route_terms(name)), default=0)
            if len(matched_names) >= 2 or (overlap >= 2 and specificity >= 6):
                bonus = min(14.0, 3.0 * min(4, len(matched_names)) + 1.5 * overlap)
                boosted.append((bonus, lookup[path],
                                [f"semantic-symbol-seed:{name}"]))
        for path, names in explicit_semantic_hits.items():
            if path not in scored_paths:
                boosted.append((exact_anchor_score, lookup[path],
                                ["explicit-symbol-seed:" + ",".join(sorted(names))]))
        boosted.sort(key=lambda item: (-item[0], item[1]["path"]))
        scored = boosted
    if not semantic_enabled and explicit_semantic_hits:
        strongest_rank = max((score for score, _, _ in scored), default=1.0) or 1.0
        exact_anchor_score = max(24.0, strongest_rank * 1.05)
        scored_paths = {item[1]["path"] for item in scored}
        scored = [
            (max(score, exact_anchor_score), file,
             list(reasons) + ["explicit-symbol-match:" + ",".join(sorted(explicit_semantic_hits[file["path"]]))]
             if file["path"] in explicit_semantic_hits else reasons)
            for score, file, reasons in scored
        ]
        for path, names in explicit_semantic_hits.items():
            if path not in scored_paths:
                scored.append((exact_anchor_score, lookup[path],
                               ["explicit-symbol-seed:" + ",".join(sorted(names))]))
        scored.sort(key=lambda item: (-item[0], item[1]["path"]))
    coverage=evaluate_critical_flow(flow_id,flow,files,sym_by_path,routing_edges) if flow else None
    critical_by_path={}
    critical_order=[]
    if coverage:
        for step in coverage["steps"]:
            candidates=step["matched_files"] or step["candidate_files"]
            for path in candidates:
                critical_by_path.setdefault(path,[]).append(step["id"])
                if path not in critical_order:
                    critical_order.append(path)
    dependency_symbols = {}
    routed_tests = []
    execution_flow = None
    if coverage:
        primary = [
            (1000, lookup[path], ["critical-path-step:" + step for step in critical_by_path[path]])
            for path in critical_order if path in lookup
        ]
    else:
        primary, dependency_symbols, routed_tests = expand_route_paths(
            routing_task, scored, anchors, routing_edges, lookup, max_files, weights=route_weights
        )
        execution_flow = adaptive_discover_execution_flow(
            routing_task, scored, anchors, files, sym_by_path, routing_edges,
            reachability_payload=reachability_payload, cfg=cfg,
            max_files=max_files, max_depth=5, weights=flow_weights
        )
        existing_paths = {item[1]["path"] for item in primary}
        for candidate in execution_flow["files"]:
            path = candidate["path"]
            if path in existing_paths or path not in lookup:
                continue
            reasons = [
                "execution-flow-layer:" + candidate["layer"],
                "execution-flow-evidence:" + str(candidate["provenance"]),
            ]
            primary.append((candidate["score"], lookup[path], reasons))
            existing_paths.add(path)
            if candidate["symbols"]:
                dependency_symbols[path] = {item["name"] for item in candidate["symbols"]}
        primary.sort(key=lambda item: (-item[0], item[1]["path"]))
        if not primary:
            primary = [(0, file, ["low-confidence-module-fallback"])
                       for file in files if file["module"] == module][:min(3, max_files)]
    if not coverage:
        primary.sort(key=lambda item: (
            0 if explicit_semantic_hits.get(item[1]["path"]) else 1,
            -item[0], item[1]["path"],
        ))
    render_context_lines = {}
    render_frontier = {
        edge.get("to") for edge in routing_edges
        if edge.get("relation") == "RENDERS_COMPONENT"
        and normalize(edge.get("to_symbol") or "") in task_symbol_mentions
        and edge.get("to") in lookup
        and edge.get("from") in lookup
        and lookup[edge["from"]].get("kind") != "test"
    }
    for _ in range(2):
        next_frontier = set()
        for edge in routing_edges:
            if (edge.get("relation") != "RENDERS_COMPONENT"
                    or edge.get("to") not in render_frontier
                    or edge.get("from") not in lookup
                    or lookup[edge["from"]].get("kind") == "test"):
                continue
            line = edge.get("line")
            if isinstance(line, int) and line > 0:
                render_context_lines.setdefault(edge["from"], set()).add(line)
            next_frontier.add(edge["from"])
        render_frontier = next_frontier
    selected=[]
    deferred_critical=[]
    deferred_symbols=[]
    source_est=0
    # Hard reading budget: reserve 40% for instructions, tools, reasoning and
    # follow-up. The cap applies to EVERY selected file, including critical-path
    # coverage; overflow is resolved by truncating ranges or deferring the file,
    # never by silently exceeding the budget.
    source_cap=round(budget*.60)
    # Agent 4: layer-aware budget allocation so one architectural layer cannot
    # displace critical execution-path evidence from another layer.
    applicable_layers = _applicable_layers(routing_task, coverage,
                                           execution_flow["files"] if execution_flow else None)
    layer_plan = _layer_budget_plan(applicable_layers, source_cap)
    layer_spent = {layer: 0 for layer in layer_plan}
    # Agent 4: critical-symbol prioritization — files carrying symbols explicitly
    # named in the task (or exact-symbol anchors) are admitted first so the hard
    # budget cannot starve them for same-layer neighbours.
    critical_paths = set(critical_by_path) if coverage else set()
    critical_symbol_paths = _critical_symbol_paths(task_symbol_mentions, sym_by_path, anchors)
    primary = _prioritize_primary(primary, critical_symbol_paths, critical_paths)
    # Edge index for file-layer classification.
    edges_by_target = {}
    for e in routing_edges:
        edges_by_target.setdefault(e.get("to"), []).append(e)
    for pts,f,why in primary:
        path = f["path"]
        layer = _file_layer(f, edges_by_target)
        is_critical=bool(coverage) and path in critical_by_path
        # Agent 4: per-layer cap enforcement. A non-critical file whose layer is
        # already at its reserve cannot displace critical evidence from another
        # layer; it is deferred instead of silently dropped.
        layer_cap = layer_plan.get(layer)
        if layer_cap is not None and not is_critical and layer_spent.get(layer, 0) >= layer_cap:
            continue
        remaining=source_cap-source_est
        if remaining<=0:
            if is_critical:
                deferred_critical.append(path)
            continue
        truncated_for_budget=False
        semantic_hits=[]
        if is_critical:
            ranges,_=critical_ranges_for_file(root,f,flow,sym_by_path)
            cost,token_method,approximate=token_cost_for_ranges(root,f,ranges,cfg)
            granularity="critical-path"
        elif f["path"] in render_context_lines:
            ranges = sorted({(max(1, line - 6), min(f["lines"], line + 6))
                             for line in render_context_lines[f["path"]]})
            cost,token_method,approximate=token_cost_for_ranges(root,f,ranges,cfg)
            granularity="semantic-render-context"
        else:
            path = f["path"]
            names = dependency_symbols.get(path, ())
            matches = [s for s in sym_by_path.get(path, []) if s["name"] in names]
            matches.extend(anchors.get(path, []))
            # Semantic symbol records (fqname-aware) add precise ranges for
            # symbols matching task terms or routed dependency symbols.
            semantic_hits = []
            if semantic_enabled and sem_syms_by_path.get(path):
                wanted = set(names) | {s["name"] for s in anchors.get(path, [])}
                wanted.update(explicit_semantic_hits.get(path, set()))
                semantic_hits = _semantic_symbol_matches(
                    path, sem_syms_by_path[path], route_query_terms, wanted, f)
                semantic_hits = [hit for hit in semantic_hits
                                 if normalize(hit["name"]) not in test_only_render_symbols]
                known = {s["name"] for s in matches}
                matches.extend(h for h in semantic_hits if h["name"] not in known)
            matches = [symbol for symbol in matches
                       if normalize(symbol.get("name") or "") not in test_only_render_symbols]
            # Prefer action-level symbols and select non-overlapping spans.
            chunks = []
            exact_names = {normalize(name) for name in explicit_semantic_hits.get(f["path"], set())}
            for symbol in sorted(matches, key=lambda s: (
                    normalize(s.get("name") or "") not in exact_names,
                    s["kind"] != "function")):
                if any(s["start_line"] <= symbol["end_line"] and s["end_line"] >= symbol["start_line"] for s in chunks):
                    continue
                chunks.append(symbol)
                if len(chunks) == 5:
                    break
            semantic_chunk_used = any(s.get("semantic") for s in chunks)
            if chunks and f["tokens"] > sum(s["tokens"] for s in chunks) * 1.3:
                cost = sum(s["tokens"] for s in chunks)
                granularity = "semantic-symbols" if semantic_chunk_used else "symbols"
                ranges = sorted([s["start_line"], s["end_line"]] for s in chunks)
            else:
                cost=f["tokens"];granularity="full-file";ranges=[[1,f["lines"]]]
                semantic_chunk_used = False
            token_method=f["token_method"];approximate=f["approximate"]
            if (explicit_semantic_hits.get(path) or semantic_hits) and chunks:
                excerpt_share = 0.40 if explicit_semantic_hits.get(path) else 0.15
                excerpt_budget = min(remaining, max(800, int(source_cap * excerpt_share)))
            else:
                excerpt_budget = 0
            if excerpt_budget and cost > excerpt_budget:
                explicit_spans = [[s["start_line"], s["end_line"]] for s in chunks]
                focused = task_focused_ranges(
                    root, f, explicit_spans, route_query_terms,
                    excerpt_budget, cfg,
                )
                if focused:
                    ranges,cost,token_method,approximate,truncated_for_budget=focused
                    granularity="semantic-symbol-task-excerpts"
        if source_est+cost > source_cap:
            if not is_critical:
                # Mark overflow; don't silently omit all huge files.
                if semantic_hits and len(deferred_symbols) < 50:
                    deferred_symbols.append({"path": f["path"],
                                             "symbols": [h["name"] for h in semantic_hits[:6]],
                                             "reason": "source-budget-exceeded"})
                continue
            pre_fit_ranges = ranges
            fitted=fit_ranges_to_budget(root,f,ranges,remaining,cfg)
            if fitted is None:
                deferred_critical.append(f["path"])
                continue
            ranges,cost,token_method,approximate,truncated_for_budget=fitted
            granularity+="-budget-truncated" if truncated_for_budget else ""
            if truncated_for_budget and is_critical:
                # Critical symbols whose ranges fell outside the fitted budget
                # are deferred evidence, distinct from whole deferred files.
                def _inside(sym):
                    return any(start <= sym["start_line"] and sym["end_line"] <= end
                               for start, end in ranges)
                wanted_covered = [s for s in sym_by_path.get(f["path"], [])
                                  if any(start <= s["start_line"] and s["end_line"] <= end
                                         for start, end in pre_fit_ranges)]
                dropped = [s["name"] for s in wanted_covered if not _inside(s)]
                if dropped and len(deferred_symbols) < 50:
                    deferred_symbols.append({"path": f["path"], "symbols": dropped[:10],
                                             "reason": "critical-range-budget-truncated"})
        # Agent 4: preserve interface/contract declarations at the head of the
        # file so truncated excerpts keep required declarations visible.
        ranges = _declaration_preserve_ranges(f, ranges)
        cost, token_method, approximate = token_cost_for_ranges(root, f, ranges, cfg)
        if source_est + cost > source_cap:
            if not is_critical:
                if semantic_hits and len(deferred_symbols) < 50:
                    deferred_symbols.append({"path": f["path"],
                                             "symbols": [h["name"] for h in semantic_hits[:6]],
                                             "reason": "source-budget-exceeded"})
                continue
            fitted = fit_ranges_to_budget(root, f, ranges, source_cap - source_est, cfg)
            if fitted is None:
                deferred_critical.append(f["path"])
                continue
            ranges, cost, token_method, approximate, truncated_for_budget = fitted
            granularity += "-budget-truncated" if truncated_for_budget else ""
        # Agent 4: track per-layer spending for cap enforcement on later files.
        if layer_cap is not None:
            layer_spent[layer] = layer_spent.get(layer, 0) + cost
        selected.append({"path":f["path"],"kind":f["kind"],"module":f["module"],"score":pts,"reasons":why,"read_mode":granularity,"line_ranges":ranges,"reading_tokens":cost,"token_method":token_method,"approximate":approximate,"budget_truncated":truncated_for_budget,"layer":layer})
        source_est+=cost
    selected_paths={x["path"] for x in selected}
    reverse=[];cross=[]
    for e in routing_edges:
        if route_weights.get(e["relation"], 0) <= 0:
            continue
        if e["to"] in selected_paths and e["from"] not in selected_paths:
            reverse.append(e)
        if e["from"] in selected_paths and e["to"] not in selected_paths:
            cross.append(e)
    # Do not automatically open dependent modules: present relevant edges for awareness.
    awareness=[]
    for e in cross[:30]+reverse[:30]:
        other=e["to"] if e["from"] in selected_paths else e["from"]
        if other not in selected_paths:
            awareness.append({"path":other,"module":lookup[other]["module"],"relation":e["relation"],"confidence":e["confidence"],"evidence":e["evidence"]})
    awareness=list({x["path"]+x["relation"]:x for x in awareness}.values())[:30]
    render_test_paths = [
        edge["from"] for edge in routing_edges
        if edge.get("relation") == "RENDERS_COMPONENT"
        and (edge.get("to") in selected_paths
             or normalize(edge.get("to_symbol") or "") in task_symbol_mentions & test_only_render_symbols)
        and edge.get("from") in lookup
        and lookup[edge["from"]].get("kind") == "test"
    ]
    tests=list(dict.fromkeys(routed_tests + render_test_paths))
    if coverage:
        critical_tests=[]
        for step in coverage["steps"]:
            if "test" in step["id"]:
                critical_tests.extend(step["matched_files"] or step["candidate_files"])
        tests=list(dict.fromkeys(critical_tests+[path for _,file,_ in sorted(scored,key=lambda item:(-item[0],item[1]["path"])) for path in [file["path"]] if file["kind"]=="test" and file["module"]==module]+render_test_paths))
    tests=tests[:30]
    excluded=sorted({f["module"] for f in files if f["module"] not in (module,"shared")})
    symbol_count=sum(1 for symbol in snap["symbols"] if symbol["file"] in selected_paths and any(symbol["start_line"] <= end and symbol["end_line"] >= start for item in selected if item["path"]==symbol["file"] for start,end in item["line_ranges"]))
    if coverage:
        coverage.pop("_candidate_paths_by_step",None)
        coverage["selected_critical_files"]=[item["path"] for item in selected if item["path"] in critical_by_path]
        coverage["selected_critical_file_count"]=len(coverage["selected_critical_files"])
        coverage["selected_symbol_count"]=symbol_count
        coverage["selected_reading_tokens"]=sum(item["reading_tokens"] for item in selected if item["path"] in critical_by_path)
    confidence, handoff = build_handoff(
        task, selected, sym_by_path, routing_edges, awareness, tests, coverage,
        execution_flow["files"] if execution_flow else None, cfg,
    )
    # Semantic layer evidence: observe layer_from/layer_to on semantic edges
    # touching selected files and report canonical execution layers that are
    # absent (e.g. a frontend→persistence jump with no service/controller hop).
    semantic_layers_observed = set()
    semantic_layer_pairs = set()
    if semantic_enabled:
        for edge in usable_sem_edges:
            if edge["from"] not in selected_paths and edge["to"] not in selected_paths:
                continue
            layer_from = edge.get("layer_from") or edge.get("from_layer")
            layer_to = edge.get("layer_to") or edge.get("to_layer")
            if layer_from:
                semantic_layers_observed.add(str(layer_from))
            if layer_to:
                semantic_layers_observed.add(str(layer_to))
            if layer_from and layer_to:
                semantic_layer_pairs.add((str(layer_from), str(layer_to)))

    def _canon_semantic_layer(value):
        layer = str(value).lower().replace("_", "-")
        return {
            "frontend": "frontend", "ui": "frontend",
            "api-client": "api-client", "apiclient": "api-client", "client": "api-client",
            "http-endpoint": "controller", "endpoint": "controller", "controller": "controller",
            "service": "service", "application": "service", "domain": "service",
            "persistence": "persistence", "repository": "persistence", "data": "persistence",
            "contract": "contract", "interface": "contract",
            "verification": "verification", "test": "verification",
        }.get(layer, layer)

    canonical_observed = {_canon_semantic_layer(v) for v in semantic_layers_observed}
    heuristic_to_semantic = {
        "frontend_entry": "frontend", "api_client": "api-client",
        "http_endpoint": "controller", "service_operation": "service",
        "persistence": "persistence",
    }
    completeness = handoff["execution_completeness"]
    semantic_missing = set()
    if canonical_observed:
        # Only report missing layers when semantic evidence exists to compare
        # against; with no semantic edges the heuristic fields stand alone.
        in_scope_layers = {
            heuristic_to_semantic.get(layer, layer)
            for layer in (completeness.get("required_layers", []) + completeness.get("observed_layers", []))
        } & {"frontend", "api-client", "controller", "service", "persistence"}
        semantic_missing = {layer for layer in in_scope_layers if layer not in canonical_observed}
        # Chain-gap rule: a confirmed frontend→persistence semantic path with no
        # intermediate execution layer observed is a missing-layer signal.
        if {"frontend", "persistence"} <= canonical_observed:
            semantic_missing.update({"api-client", "controller", "service"} - canonical_observed)
    completeness["semantic_layers_observed"] = sorted(semantic_layers_observed)
    completeness["semantic_missing_layers"] = sorted(semantic_missing)
    completeness["semantic_layer_pairs"] = [
        {"from": a, "to": b} for a, b in sorted(semantic_layer_pairs)
    ][:40]
    if coverage and not coverage["gate"]["passed"]:
        planning_state="critical-path-incomplete"
    elif deferred_critical:
        planning_state="critical-path-budget-limited"
    elif coverage and coverage["unconfirmed_relationships"]:
        planning_state="focused-with-uncertainty"
    elif handoff["execution_completeness"]["status"] == "provisional":
        planning_state = "needs-targeted-discovery"
    else:
        planning_state="needs-targeted-discovery" if handoff["targeted_discovery"]["required"] else "focused"
    # Semantic intelligence summary for the manifest.
    sem_unresolved_relevant = []
    if semantic_enabled and sem_unresolved_indexed:
        for record in sem_unresolved_indexed:
            if any(record.get(key) in selected_paths
                   for key in ("from", "to", "file", "path", "source", "target")):
                sem_unresolved_relevant.append(record)
            if len(sem_unresolved_relevant) >= 20:
                break
    semantic_providers = [
        name for name in SEMANTIC_PROVIDERS
        if (semantic_cfg.get(name) or {}).get("enabled", True)
    ] if semantic_enabled else []
    manifest_semantic = manifest.get("semantic") if isinstance(manifest.get("semantic"), dict) else {}
    published_providers = manifest_semantic.get("providers") or {}
    # Operational providers are the ones that actually produced records or edges;
    # configuration alone is not evidence of a working provider.
    operational_providers = [name for name, data in sorted(published_providers.items())
                             if isinstance(data, dict) and data.get("operational")]
    reported_providers = manifest_semantic.get("providers_available") if published_providers else None
    if reported_providers:
        semantic_providers = sorted(set(semantic_providers) | {p for p in reported_providers if isinstance(p, str)})
    unresolved_classification = classify_unresolved(sem_unresolved_relevant)
    semantic_intelligence = {
        "enabled": semantic_enabled,
        "module_available": semantic_module_available,
        "providers_available": sorted(set(operational_providers)) if published_providers else semantic_providers,
        "providers_operational": operational_providers,
        "providers_configured": manifest_semantic.get("providers_configured") or sorted(semantic_providers),
        "providers_installed": manifest_semantic.get("providers_installed") or [],
        "providers_previously_executed": manifest_semantic.get("providers_previously_executed") or [],
        "provider_status": {
            name: {key: data.get(key) for key in (
                "configured", "installed", "available", "operational", "previously_executed",
                "records_fresh", "edges", "status", "reason")}
            for name, data in sorted(published_providers.items()) if isinstance(data, dict)
        },
        "semantic_edges_indexed": len(sem_edges_indexed),
        "semantic_edges_used": len(usable_sem_edges),
        "semantic_symbols_indexed": len(sem_symbols_indexed),
        "coverage": manifest_semantic.get("coverage") or {},
        "coverage_limits": manifest_semantic.get("coverage_limits") or [],
        "unresolved_classification": {
            "total": unresolved_classification["total"],
            "by_class": unresolved_classification["by_class"],
        },
        "unresolved_dependencies": sem_unresolved_relevant,
        "deferred_symbols": deferred_symbols[:50],
        # Structural routing success is never semantic or execution completeness.
        "semantic_complete": False,
        "execution_path_complete": False,
    }
    reachability_focus = set(selected_paths)
    reachability_focus.update(x.get("path") for x in awareness if isinstance(x, dict))
    reachability_focus.update(x.get("path") for x in tests if isinstance(x, dict))
    reachability = task_reachability(
        _reachability_payload(root, files, routing_edges, cfg), reachability_focus)
    # Agent 5: four-dimensional readiness calibration with explainable reasons
    # and missing evidence. Implementation readiness is zero when the execution
    # path is incomplete or the critical-path gate failed.
    readiness = _calibrate_readiness(
        routing_task, coverage, handoff["execution_completeness"], reachability,
        semantic_intelligence, deferred_critical, deferred_symbols[:50], selected,
        confidence)
    out={"task":task,"created_at":stamp(),"snapshot":snap["manifest"]["snapshot"],"primary_module":module,"module_selection_basis":reason,
         "selected_files":selected,"dependency_awareness_only":awareness,"related_tests_candidates":tests,"nonprimary_modules_not_read_by_router":excluded,
         "critical_path_coverage":coverage,
         "selection_summary":{"files":len(selected),"symbols":symbol_count,"tokens":source_est,"critical_path_coverage_percent":coverage["coverage_percent"] if coverage else None},
         "deferred_critical_files":deferred_critical,
         "deferred_symbols":deferred_symbols[:50],
         "continuation":_continuation_plan(deferred_critical, deferred_symbols, source_cap, source_est) if (deferred_critical or deferred_symbols) else None,
         "readiness":readiness,
         "semantic_intelligence":semantic_intelligence,
         "reachability":reachability,
         "token_plan":{"source_reading_tokens":source_est,"reserved_non_source_budget":budget-source_cap,"available_source_budget":source_cap,"requested_total_budget":budget,
                       "hard_budget_enforced":True,
                       "estimation_order":"Critical-path coverage is evaluated before reading-cost calculation and optional file ranking. Selected source reading never exceeds available_source_budget; critical files are range-truncated or deferred when they do not fit.",
                       "warning":"An estimate of selected source reading, NOT full task execution or model hidden reasoning. Some counts may be approximate."},
         "planning_state":planning_state,"route_confidence":confidence,"handoff":handoff,
         "limits":["Router never prevents an agent from manually opening other files; enforce via agent instructions and audit.","Semantic provider edges are compiler- or syntax-resolved where labeled; runtime dependency-injection resolution is not proven.","Semantic coverage is reported separately: a structurally valid index and a successful route do not imply complete semantic or execution-path coverage.","Unknown/unclassified files may require manual targeted inspection.","Index sources excluded secrets and build outputs."],
         "refresh":stat,"index_updated":updated}
    if write:
        target=kb_root(root)/"task-scopes"/(dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+slug(task)[:50]+"-"+uuid.uuid4().hex[:5])
        out["report_path"]=target.with_suffix(".md").relative_to(root).as_posix()
        lines=["# UPI Task Context Manifest", "",f"Task: **{task}**",f"Primary module: **{module}** ({reason})",f"Architecture snapshot: `{out['snapshot']}`",
               f"Routing confidence is **{confidence['level']}**. {' '.join(confidence['basis'])}",
               "", "## Selected source reading", "", "| File | Role | Range(s) | Tokens | Why |", "|---|---|---|---:|---|"]
        for x in selected:
            symbols = ', '.join(s["name"] for s in x["symbols"])
            ranges = ', '.join(f'{a}-{b}' for a,b in x['line_ranges'])
            lines.append(f"| `{x['path']}` | {x['role']} | {ranges} | {x['reading_tokens']} | {', '.join(x['reasons'])}{' · ' + symbols if symbols else ''} |")
        lines.extend(handoff_markdown(handoff))
        lines += ["", "## Dependency awareness (not automatically read)", ""]
        for x in awareness:
            lines.append(f"- `{x['path']}` — {x['relation']} ({x['confidence']}; {x['evidence']})")
        lines += ["", "## Critical path coverage", ""]
        if coverage:
            lines.append(f"- Gate: **{'PASS' if coverage['gate']['passed'] else 'BLOCKED'}**; {coverage['covered_steps']}/{coverage['required_steps']} steps ({coverage['coverage_percent']}%)")
            for step in coverage["steps"]:
                lines.append(f"- `{step['id']}`: {step['status']}; {', '.join(step['matched_files'] or step['candidate_files']) or 'no indexed file'}")
            for relationship in coverage["relationships"]:
                suffix = " — UNCERTAIN: " + relationship["uncertainty"] if relationship.get("uncertainty") else ""
                lines.append(f"- Relationship `{relationship['id']}`: {relationship['status']} ({', '.join(relationship['confidence']) or 'no source evidence'}){suffix}")
        else:
            lines.append("- Not applicable to this task.")
        lines += ["", "## Production reachability (static evidence)", ""]
        if reachability.get("available") is False:
            lines.append(f"- Unavailable: {reachability.get('reason')}")
        else:
            summary = reachability.get("summary") or {}
            lines.append("- Static hypothesis only; runtime execution is not proven. Repository counts: "
                         + ", ".join(f"{key}={value}" for key, value in summary.items()) + ".")
            for item in (reachability.get("selected_evidence") or {}).get("active_components", [])[:5]:
                lines.append(f"- Active: `{item.get('path')}` — {item.get('reason')}")
            for item in (reachability.get("selected_evidence") or {}).get("inactive_candidates", [])[:5]:
                lines.append(f"- Inactive: `{item.get('path')}` — {item.get('reason')}")
        lines += ["", "## Budget", "", f"- Initial selected source: **{source_est}** tokens (method varies per file)",f"- Requested planning budget: **{budget}** tokens",f"- Other-context allowance: **{budget-source_cap}** tokens", "", "The source-reading cap is enforced: selected files never exceed it. Critical-path files that do not fit are range-truncated (`budget_truncated`) or deferred (`deferred_critical_files`). The predicted number is NOT total actual task token consumption; expand scope with documented reasons only.", ""]
        atomic_write(target.with_suffix(".md"),"\n".join(lines))
        json_write(target.with_suffix(".json"),out)
    return out


def validate(root,cfg,check_freshness=True):
    snap=read_snapshot(root, cfg=cfg, with_semantic=False)
    if snap is None:
        return {"ok":False,"errors":["No index found; run init"],"warnings":[],
                "structural_integrity":{"ok":False,"errors":["No index found; run init"],"warnings":[]},
                "semantic_coverage":{"status":"unknown","semantic_complete":False,
                                     "execution_path_complete":False,
                                     "coverage_limits":["No index exists; semantic coverage is unknown."]}}
    errors=[]; warnings=[]
    lookup={x["path"]:x for x in snap["files"]}
    if len(lookup) != len(snap["files"]):
        errors.append("Duplicate file paths")
    if snap["manifest"].get("schema_version")!=SCHEMA:
        errors.append("Invalid schema version")
    if snap["manifest"].get("config_sha256") != config_hash(cfg):
        warnings.append("Configuration has changed; refresh required")
    if snap["manifest"].get("engine_version") != ENGINE_VERSION:
        warnings.append("Analyzer version changed; refresh required")
    if snap["manifest"].get("graph_version") != GRAPH_VERSION:
        warnings.append("Dependency graph version changed; refresh required")
    for e in snap["edges"]:
        if e["from"] not in lookup or e["to"] not in lookup:
            errors.append("Dangling graph edge")
            break
    for s in snap["symbols"]:
        if s["file"] not in lookup:
            errors.append("Orphaned symbol")
            break
    if check_freshness:
        listed=list_source(root,cfg)
        for path,f in lookup.items():
            if path not in listed:
                warnings.append("Stale (deleted): "+path)
            elif listed[path]["mtime_ns"]!=f["mtime_ns"] or listed[path]["size_bytes"]!=f["size_bytes"]:
                warnings.append("Stale (modified): "+path)
        for path in set(listed)-set(lookup):
            warnings.append("Stale (new): "+path)
    # Semantic coverage is reported next to, never inside, structural integrity:
    # missing records, unresolved facts and stale provider caches are coverage
    # conditions. Only a structural defect may make the index invalid.
    semantic = semantic_coverage_report(root, cfg, snap)
    for message in semantic.get("warnings") or []:
        if message not in warnings:
            warnings.append(message)
    structural = {"ok": not errors, "errors": list(errors), "warnings": list(warnings)}
    return {"ok":not errors,"errors":errors,"warnings":warnings[:100],"files":len(lookup),"symbols":len(snap["symbols"]),"edges":len(snap["edges"]),"snapshot":snap["manifest"]["snapshot"],
            "structural_integrity": {"ok": structural["ok"], "errors": structural["errors"],
                                     "warnings": structural["warnings"][:100],
                                     "checks":["manifest-schema","config-hash","engine-version","graph-version",
                                               "edge-endpoints","symbol-owners","source-freshness"]},
            "semantic_coverage": semantic,
            "completeness_note": ("ok=true means the index is structurally coherent. It does not mean semantic "
                                  "coverage is complete or that execution paths are proven.")}


_KNOWLEDGE = None
_WORKFLOW = None


def knowledge_module():
    """Lazy-load the optional K1 knowledge dictionary module."""
    global _KNOWLEDGE
    if _KNOWLEDGE is None:
        spec = importlib.util.spec_from_file_location(
            "upi_knowledge", Path(__file__).with_name("knowledge.py"))
        if spec is None or spec.loader is None:
            raise RuntimeError("Knowledge dictionary module is unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _KNOWLEDGE = module
    return _KNOWLEDGE


def workflow_module():
    """Lazy-load the optional K5 workflow lifecycle module."""
    global _WORKFLOW
    if _WORKFLOW is None:
        spec = importlib.util.spec_from_file_location(
            "upi_workflow", Path(__file__).with_name("workflow.py"))
        if spec is None or spec.loader is None:
            raise RuntimeError("Workflow module is unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _WORKFLOW = module
    return _WORKFLOW


def _workflow_knowledge_state(root, updated):
    """Build the K5 freshness/knowledge baseline and refresh once if needed."""
    knowledge = knowledge_module()
    dictionary = knowledge.load(root)
    refreshed = False
    if dictionary is None:
        dictionary = knowledge.build(root)
        refreshed = True
    elif updated:
        knowledge.refresh(root)
        dictionary = knowledge.load(root)
        refreshed = True
    revision = int((dictionary or {}).get("revision") or 0)
    snapshot = current_snapshot(root)
    return {
        "freshness": {"snapshot": snapshot.name if snapshot else "unknown",
                      "updated": bool(updated), "validated": True},
        "knowledge_baseline": {"revision": revision, "available": dictionary is not None,
                               "refreshed": refreshed},
    }


def _workflow_lookup(root, record_id):
    knowledge = knowledge_module()
    try:
        record = knowledge.get_record(root, record_id)
    except ValueError:
        record = None
    if not record:
        return {"exists": False, "created_revision": 0, "updated_revision": 0}
    return {"exists": True,
            "created_revision": int(record.get("created_revision") or 0),
            "updated_revision": int(record.get("updated_revision") or 0)}


def main(argv=None):
    p=argparse.ArgumentParser(prog="upi",description="Universal Project Intelligence — persistent architecture index and token-aware task router")
    p.add_argument("command",choices=["index","lookup","relations","init","refresh","route","validate","status","watch","explain","knowledge","workflow"])
    p.add_argument("--root",default=".",help="Repository root")
    p.add_argument("--task",help="Natural-language task for ROUTE")
    p.add_argument("--module",help="Module for EXPLAIN or DIAGRAM")
    p.add_argument("--budget",type=int,default=16000,help="Illustrative total context token budget")
    p.add_argument("--max-files",type=int,default=30)
    p.add_argument("--interval",type=float,default=5.0,help="Watcher polling interval seconds")
    p.add_argument("--once",action="store_true",help="Watcher: one pass then exit")
    p.add_argument("--no-write",action="store_true",help="Router: do not save task report")
    p.add_argument("--action",help="Knowledge action (build, refresh, finalize, validate, quality, search, get, children, parents, relationships, docs, location, diagram, traverse, impact, path, http, context, record-report, record-decision, record, create, update, replace, merge, supersede, verify, stats)")
    p.add_argument("--query",help="Knowledge search text")
    p.add_argument("--id",dest="record_id",help="Canonical record ID")
    p.add_argument("--related-id",action="append",default=[],help="Additional record ID for relations (repeatable)")
    p.add_argument("--report-only",action="store_true",help="Refresh knowledge only when repository source is unchanged")
    p.add_argument("--type",dest="record_type",help="Knowledge record type filter")
    p.add_argument("--relation",help="Knowledge relationship type filter")
    p.add_argument("--direction",choices=["in","out","both"],help="Relationship direction (default: both; traversal and diagram default: out)")
    p.add_argument("--topic",help="Canonical topic slug or decision slug")
    p.add_argument("--title",help="Knowledge record title")
    p.add_argument("--path",help="Canonical report path")
    p.add_argument("--summary",help="Knowledge record summary")
    p.add_argument("--link",dest="links",action="append",default=[],help="Link a report or record to a file, symbol or record ID (repeatable)")
    p.add_argument("--decision",help="Decision record ID to link to a report topic")
    p.add_argument("--status",help="Decision status: proposed, approved, rejected, superseded; knowledge status: outcome, issue, solution, blocker, bug, business_rule, workflow, verification")
    p.add_argument("--reason",help="Reason recorded by replace, merge or supersede")
    p.add_argument("--root-cause",dest="root_cause",help="Root cause for issue, bug or outcome records")
    p.add_argument("--verification",help="Recorded verification state: compiler-confirmed, statically-extracted, inferred, unverified, needs-verification")
    p.add_argument("--supersedes",help="Decision record superseded by this decision")
    p.add_argument("--content",help="Report markdown content written in place under docs/")
    p.add_argument("--out",help="Diagram output path")
    p.add_argument("--limit",type=int,help="Knowledge result limit")
    p.add_argument("--offset",type=int,default=0,help="Knowledge result offset for pagination")
    p.add_argument("--depth",type=int,help="Knowledge traversal or diagram depth")
    p.add_argument("--kind",choices=["class","module","objects","flow","impact"],help="Knowledge diagram kind")
    p.add_argument("--category",help="Knowledge relationship category filter")
    p.add_argument("--raw-relation",dest="raw_relation",help="Knowledge raw source relation filter")
    p.add_argument("--categories",help="Comma-separated relationship categories for traversal")
    p.add_argument("--fields",help="Comma-separated fields for concise search output")
    p.add_argument("--ids-only",dest="ids_only",action="store_true",help="Search: return record IDs only")
    p.add_argument("--include-structure",dest="include_structure",action="store_true",help="Traversal: include containment and documentation edges")
    p.add_argument("--all",dest="include_deleted",action="store_true",help="Include deleted records in search")
    p.add_argument("--level",type=int,help="Context level 1-4 (1 metadata, 2 location/knowledge, 3 relationships, 4 source ranges)")
    p.add_argument("--max-bytes",dest="max_bytes",type=int,help="Knowledge search/context: maximum returned payload bytes")
    p.add_argument("--max-tokens",dest="max_tokens",type=int,help="Knowledge search/context: estimated token cap")
    p.add_argument("--delta",action="store_true",help="Context: return only information new at this level")
    p.add_argument("--source-ranges",dest="source_ranges",help="Context level 4: explicit line ranges, e.g. 10-40,60-80")
    p.add_argument("--to",dest="path_target",help="Knowledge path: target record ID")
    p.add_argument("--task-id",dest="workflow_task",help="Workflow task ID")
    p.add_argument("--agent",help="Workflow: participating agent identifier")
    p.add_argument("--mode",choices=["implementation","report-only","no-change"],help="Workflow: task mode (default implementation)")
    p.add_argument("--step",help="Workflow: lifecycle step to record")
    p.add_argument("--owns",dest="owns",action="append",default=[],help="Workflow: exclusive scope glob owned by the agent (repeatable)")
    p.add_argument("--manifest",help="Workflow: legacy route manifest used as justified fallback evidence")
    p.add_argument("--fallback-reason",dest="fallback_reason",help="Workflow: reason the legacy router fallback was required")
    p.add_argument("--knowledge-op",dest="knowledge_op",help="Workflow: knowledge operation (create, update, replace, merge, supersede, record, report, outcome)")
    p.add_argument("--no-change",dest="no_change",help="Workflow: justified no-change reason")
    p.add_argument("--changed-file",dest="changed_files",action="append",default=[],help="Workflow: file changed by the task (repeatable)")
    p.add_argument("--file",dest="files",action="append",default=[],help="Workflow: file or file:ranges read for the task (repeatable)")
    p.add_argument("--justification",help="Workflow: justification for source reads")
    p.add_argument("--command",dest="verify_command",help="Workflow: verification command")
    p.add_argument("--exit-code",dest="exit_code",type=int,help="Workflow: verification exit code")
    p.add_argument("--evidence",dest="evidence_json",help="Workflow: extra JSON evidence object")
    args=p.parse_args(argv)
    try:
        root=repo_root(args.root)
        cfg=load_config(root)
        if args.command=="index":
            from project_inventory import writer
            with writer(root):
                manifest, stats, updated = scan(root, cfg, force=True)
                k = knowledge_module()
                payload, code = k._summary(k.build(root, universal=True)), 0
            print(json.dumps({"updated":updated,"scan":stats,"knowledge":payload},ensure_ascii=True))
            return code
        elif args.command=="refresh":
            import navigation
            payload, code = navigation.refresh(knowledge_module(), root, lambda: fresh(root,cfg),
                 topic=args.topic, title=args.title, summary=args.summary, links=args.links,
                 status=args.status, verification=args.verification, report_only=args.report_only)
            print(json.dumps(payload,ensure_ascii=True,separators=(",",":")))
            return code
        elif args.command=="init":
            manifest,stats,updated=scan(root,cfg,force=True)
            print(json.dumps({"updated":updated,"manifest":manifest,"scan":stats},indent=2))
        elif args.command in ("lookup", "relations"):
            import navigation
            k = knowledge_module()
            limit = min(100, max(1, args.limit or (5 if args.command == "lookup" else 10)))
            cap = min(65536, max(128, args.max_bytes or 2048))
            if args.command == "lookup":
                payload, code = navigation.lookup(k, root, query=args.query or args.task,
                                                  record_id=args.record_id, module=args.module,
                                                  kind=args.record_type, count=limit, offset=max(0, args.offset),
                                                  max_bytes=cap)
            else:
                ids = ([args.record_id] if args.record_id else []) + args.related_id
                if not ids:
                    p.error("--id or --related-id is required for relations")
                payload, code = navigation.relations(k, root, list(dict.fromkeys(ids))[:20],
                                                     direction=args.direction or "both", relation=args.relation,
                                                     depth=min(4, max(1, args.depth or 1)), count=limit,
                                                     offset=max(0, args.offset), max_bytes=cap,
                                                     kind=args.kind, module=args.module)
            print(json.dumps(payload,ensure_ascii=True,separators=(",",":")))
            return code
        elif args.command=="route":
            if not args.task:
                p.error("--task is required for route")
            if args.budget < 100:
                p.error("--budget must be >=100")
            # JSON stdout must remain encodable in Windows legacy code pages;
            # task manifests themselves are written as UTF-8.
            print(json.dumps(route(root,cfg,args.task,args.budget,write=not args.no_write,max_files=args.max_files),ensure_ascii=True,indent=2))
        elif args.command=="validate":
            result=validate(root,cfg)
            print(json.dumps(result,indent=2))
            if not result["ok"]:
                return 2
            if result["warnings"]:
                return 3
        elif args.command=="status":
            result=validate(root,cfg)
            print(json.dumps(result,indent=2))
        elif args.command=="explain":
            _,_,_=fresh(root,cfg)
            snap=current_snapshot(root)
            if not args.module:
                p.error("--module is required for explain")
            f=snap/"modules"/(slug(args.module)+".json")
            if not f.exists():
                raise ValueError(f"Unknown module: {args.module}")
            print(f.read_text(encoding="utf-8"))
            print("Diagram:",snap/"diagrams"/"modules"/(slug(args.module)+".mmd"))
        elif args.command=="watch":
            print(f"Watching {root} every {args.interval}s; Ctrl+C to stop. No background daemon is installed.",flush=True)
            while True:
                m,stat,updated=fresh(root,cfg)
                if updated:
                    print(json.dumps({"time":stamp(),"updated":True,"scan":stat}),flush=True)
                if args.once:
                    break
                time.sleep(max(.5,args.interval))
        elif args.command=="knowledge":
            if not args.action:
                p.error("--action is required for knowledge")
            knowledge = knowledge_module()
            # Index-affecting actions start from a fresh snapshot so the
            # dictionary never describes a stale source tree.
            if args.action in ("build","refresh","finalize"):
                fresh(root,cfg)
            payload, code = knowledge.run(
                root, args.action, query=args.query, record_id=args.record_id,
                record_type=args.record_type, relation=args.relation,
                direction=args.direction, topic=args.topic, title=args.title,
                path=args.path, summary=args.summary, links=args.links,
                decision=args.decision, status=args.status,
                supersedes=args.supersedes, content=args.content, out=args.out,
                reason=args.reason, root_cause=args.root_cause,
                verification=args.verification,
                limit=args.limit, include_deleted=args.include_deleted,
                module=args.module, offset=args.offset, depth=args.depth,
                kind=args.kind, category=args.category,
                raw_relation=args.raw_relation, categories=args.categories,
                fields=args.fields, ids_only=args.ids_only,
                include_structure=args.include_structure,
                level=args.level, max_bytes=args.max_bytes,
                max_tokens=args.max_tokens, delta=args.delta,
                source_ranges=args.source_ranges, to=args.path_target)
            print(json.dumps(payload,ensure_ascii=True,indent=2))
            return code
        elif args.command=="workflow":
            if not args.action:
                p.error("--action is required for workflow")
            wf=workflow_module()
            action=args.action
            if action=="contract":
                print(json.dumps(wf.contract(),ensure_ascii=True,indent=2))
                return 0
            if action=="list":
                print(json.dumps(wf.list_tasks(root),ensure_ascii=True,indent=2))
                return 0
            if action=="recover":
                payload=wf.recover(root,args.workflow_task)
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return 0 if payload.get("ok") else 3
            if action=="status":
                if not args.workflow_task:
                    raise ValueError("workflow status requires --task-id")
                print(json.dumps(wf.status(root,args.workflow_task),ensure_ascii=True,indent=2))
                return 0
            if action=="begin":
                if not args.task or not args.agent:
                    raise ValueError("workflow begin requires --task and --agent")
                _,_,updated=fresh(root,cfg)
                state=_workflow_knowledge_state(root,updated)
                payload=wf.begin(
                    root,task=args.task,agent=args.agent,
                    mode=args.mode or "implementation",owns=args.owns,
                    manifest=args.manifest,fallback_reason=args.fallback_reason,
                    freshness=state["freshness"],
                    knowledge_baseline=state["knowledge_baseline"])
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return 0
            if action=="join":
                if not args.workflow_task or not args.agent:
                    raise ValueError("workflow join requires --task-id and --agent")
                payload=wf.join(root,task_id=args.workflow_task,agent=args.agent,
                                owns=args.owns)
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return 0
            if action=="step":
                if not args.workflow_task or not args.step or not args.agent:
                    raise ValueError("workflow step requires --task-id, --step and --agent")
                evidence={}
                if args.query: evidence["query"]=args.query
                if args.record_id: evidence["knowledge_ids"]=[args.record_id]
                if args.files: evidence["files"]=args.files
                if args.justification: evidence["justification"]=args.justification
                if args.changed_files: evidence["changed_files"]=args.changed_files
                if args.verify_command: evidence["command"]=args.verify_command
                if args.exit_code is not None: evidence["exit_code"]=args.exit_code
                if args.no_change: evidence["no_change"]=args.no_change
                if args.knowledge_op: evidence["knowledge_op"]=args.knowledge_op
                if args.step=="knowledge_update" and args.record_id:
                    evidence["knowledge_id"]=args.record_id
                    evidence["knowledge_exists"]=_workflow_lookup(root,args.record_id)["exists"]
                if args.evidence_json:
                    extra=json.loads(args.evidence_json)
                    if not isinstance(extra,dict):
                        raise ValueError("--evidence must be a JSON object")
                    evidence.update(extra)
                payload=wf.record_step(root,task_id=args.workflow_task,step=args.step,
                                       agent=args.agent,evidence=evidence)
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return 0
            if action=="expand":
                if not args.workflow_task or not args.agent or not args.reason:
                    raise ValueError("workflow expand requires --task-id, --agent and --reason")
                payload=wf.expand(root,task_id=args.workflow_task,agent=args.agent,
                                  reason=args.reason,
                                  files=args.files or args.changed_files,
                                  manifest=args.manifest,
                                  fallback_reason=args.fallback_reason)
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return 0
            if action=="abandon":
                if not args.workflow_task or not args.reason:
                    raise ValueError("workflow abandon requires --task-id and --reason")
                payload=wf.abandon(root,task_id=args.workflow_task,reason=args.reason,
                                   agent=args.agent)
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return 0
            if action=="close":
                if not args.workflow_task:
                    raise ValueError("workflow close requires --task-id")
                snapshot=wf.status(root,args.workflow_task)
                _,_,updated=fresh(root,cfg)
                finalize_result=None
                finalize_code=0
                required=(snapshot.get("mode")!="no-change"
                          or bool(snapshot.get("knowledge_evidence")))
                if required and not snapshot.get("missing_steps"):
                    knowledge=knowledge_module()
                    finalize_result,finalize_code=knowledge.run(
                        root,"finalize",topic=args.topic,title=args.title,
                        summary=args.summary,status=args.status,links=args.links,
                        root_cause=args.root_cause,verification=args.verification)
                referenced={entry.get("id") for entry in snapshot.get("knowledge_evidence") or []}
                for step in ("memory","dictionary","relationships"):
                    for record in (snapshot.get("steps") or {}).get(step,[]):
                        referenced.update(record.get("knowledge_ids") or [])
                lookup={record_id:_workflow_lookup(root,record_id)
                        for record_id in sorted(referenced) if record_id}
                current=current_snapshot(root)
                freshness={"snapshot":current.name if current else "unknown",
                           "updated":updated,"validated":True}
                payload,code=wf.close(
                    root,task_id=args.workflow_task,agent=args.agent,
                    finalize_result=finalize_result,finalize_code=finalize_code,
                    knowledge_lookup=lookup,freshness=freshness)
                print(json.dumps(payload,ensure_ascii=True,indent=2))
                return code
            raise ValueError(
                f"Unknown workflow action: {action}; expected contract, begin, join, step, "
                "expand, status, list, recover, abandon or close")
    except KeyboardInterrupt:
        return 0
    except (RuntimeError,ValueError,OSError, json.JSONDecodeError) as e:
        print("UPI error:",str(e),file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
