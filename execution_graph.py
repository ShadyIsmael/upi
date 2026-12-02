#!/usr/bin/env python3
"""UPI cross-layer execution graph.

Merges UPI's heuristic dependency edges (indexes/dependencies.jsonl) with
per-file semantic analyzer cache records (docs/architecture/semantic-cache/
<provider>/<sha256>.json, schema "upi-semantic/1") into a typed, directional
execution graph with explicit confidence tiers and execution-path layering.

This module is additive: it never modifies existing indexes. ``upi.py`` calls
:func:`refresh_semantic` during scans and :func:`publish_snapshot_indexes` at
publish time. All functions degrade gracefully when semantic providers or
cache records are absent.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from collections import Counter

SCHEMA = "upi-semantic/1"
CACHE_PROVIDERS = ("csharp", "typescript")
TS_SUFFIXES = {".ts", ".tsx", ".js", ".jsx"}

# Confidence tiers emitted by build_graph_edges. Exactly these four values.
TIER_COMPILER = "compiler-confirmed"
TIER_STATIC = "statically-extracted"
TIER_INFERRED = "inferred"
TIER_ORDER = {TIER_COMPILER: 3, TIER_STATIC: 2, TIER_INFERRED: 1}

DEFAULT_SETTINGS = {
    "enabled": True,
    "csharp": {"enabled": True},
    "typescript": {"enabled": True},
}

# Relations that represent actual usage (not mere name/token proximity). Used
# when synthesizing cross-layer execution edges.
USAGE_RELATIONS = {
    "CALLS_FUNCTION", "CALLS_METHOD", "CALLS_IMPORTED_SYMBOL", "CALLS_TYPED_METHOD",
    "CALLS_API_ENDPOINT", "CALLS_API_ROUTE", "FETCHES_ENDPOINT", "INJECTS_INTO",
    "DI_REGISTERS", "PERSISTS_ENTITY", "PERSISTS_CHANGES", "READS_ENTITY",
    "WRITES_ENTITY", "CONFIGURES_ENTITY", "IMPLEMENTS", "IMPLEMENTS_INTERFACE",
    "EXECUTES", "DISPATCHES",
}

# Map semantic relation names (any casing) onto stable graph relation names.
SEMANTIC_RELATION_MAP = {
    "CALL": "CALLS_FUNCTION",
    "CALLS": "CALLS_FUNCTION",
    "CALLS_FUNCTION": "CALLS_FUNCTION",
    "CALLS_METHOD": "CALLS_METHOD",
    "INVOKES": "CALLS_FUNCTION",
    "INVOKES_METHOD": "CALLS_METHOD",
    "IMPLEMENTS": "IMPLEMENTS",
    "IMPLEMENTS_INTERFACE": "IMPLEMENTS_INTERFACE",
    "IMPLEMENTSINTERFACE": "IMPLEMENTS_INTERFACE",
    "INHERITS": "INHERITS",
    "EXTENDS": "INHERITS",
    "DERIVES_FROM": "INHERITS",
    "REFERENCES": "REFERENCES_TYPE",
    "REFERENCES_TYPE": "REFERENCES_TYPE",
    "REFERENCETYPE": "REFERENCES_TYPE",
    "IMPORTS": "IMPORTS",
    "USES": "USES",
    "RESOLVES": "RESOLVES",
    "INJECTS": "INJECTS_INTO",
    "INJECTS_INTO": "INJECTS_INTO",
    "INJECTED_INTO": "INJECTS_INTO",
    "INJECTEDINTO": "INJECTS_INTO",
    "DI_REGISTERS": "DI_REGISTERS",
    "DIRESOLVES": "DI_REGISTERS",
    "REGISTERS": "DI_REGISTERS",
    "SERVICE_REGISTRATION": "DI_REGISTERS",
    "FETCHES_ENDPOINT": "FETCHES_ENDPOINT",
    "CALLS_ENDPOINT": "CALLS_API_ENDPOINT",
    "CALLS_API_ENDPOINT": "CALLS_API_ENDPOINT",
    "CALLSAPIENDPOINT": "CALLS_API_ENDPOINT",
    "API_REQUEST": "FETCHES_ENDPOINT",
    "HTTP_CALL": "FETCHES_ENDPOINT",
    "DECLARES_ENDPOINT": "DECLARES_ENDPOINT",
    "ENDPOINT": "DECLARES_ENDPOINT",
    "READS_ENTITY": "READS_ENTITY",
    "WRITES_ENTITY": "WRITES_ENTITY",
    "PERSISTS_ENTITY": "PERSISTS_ENTITY",
    "CONFIGURES_ENTITY": "CONFIGURES_ENTITY",
    "MAPS_ENTITY": "CONFIGURES_ENTITY",
    "REQUIRES_PERMISSION": "REQUIRES_PERMISSION",
    "AUTHORIZES": "REQUIRES_PERMISSION",
    "OVERRIDES": "OVERRIDES",
    "DECLARES": "DECLARES",
}


def kb_root(root):
    return Path(root) / "docs" / "architecture"


def cache_root(root, provider):
    return kb_root(root) / "semantic-cache" / provider


# --------------------------------------------------------------------------
# Small local copies (avoids importing upi.py to prevent cycles).
# --------------------------------------------------------------------------

def normalize_api_path(value):
    """Normalize an HTTP path template to a comparable key.

    Matches upi.py:normalize_api_path for the common cases and additionally
    collapses empty ``{}`` placeholders (emitted by template-literal path
    resolution) as well as ``{name}`` / ``{name:constraint}`` / ``${expr}``.
    Query strings and fragments are dropped and duplicate slashes collapsed.
    The result always starts with ``/``.
    """
    value = str(value or "").lower()
    value = re.sub(r"\$\{[^}]*\}", "{var}", value)
    value = re.sub(r"\{[^}]*\}", "{var}", value)
    value = value.split("#", 1)[0].split("?", 1)[0].strip("/")
    return "/" + "/".join(part for part in value.split("/") if part)


HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


def _path_segments(normalized_path):
    return [part for part in str(normalized_path or "").split("/") if part]


def _has_literal_segment(segments):
    """True when at least one segment is not a placeholder."""
    return any(seg != "{var}" for seg in segments)


def _endpoint_matches(endpoint_index, method, normalized_path):
    """Resolve a client path to declared endpoints for one HTTP method.

    Three evidence kinds, strongest first:
      * ``exact`` — identical method and normalized path;
      * (suffix) the request path is a suffix of a declared route, i.e. the
        client omitted a server-side prefix (a base URL such as ``/api`` or a
        version segment). Accepted only when the client path has at least two
        segments, begins with a literal segment (a placeholder-rooted path has
        lost its base and cannot be placed), keeps a literal segment, and
        resolves to exactly one declared endpoint file, so an ambiguous
        ``/{var}/deactivate`` style path is not bridged.

    Returns a list of ``(entry, kind)`` in deterministic order.
    """
    exact = endpoint_index.get((method, normalized_path))
    if exact:
        return [(entry, "exact") for entry in exact]
    request = _path_segments(normalized_path)
    if len(request) < 2 or not _has_literal_segment(request):
        return []
    if request[0] == "{var}":
        return []
    matches = []
    for (candidate_method, candidate_path) in sorted(endpoint_index):
        if candidate_method != method:
            continue
        candidate = _path_segments(candidate_path)
        if len(candidate) <= len(request):
            continue
        if candidate[-len(request):] != request:
            continue
        prefix = candidate[:-len(request)]
        if not prefix or not _has_literal_segment(prefix):
            continue
        matches.append((candidate_path, endpoint_index[(candidate_method, candidate_path)]))
    files = {entry.get("file") for _, entries in matches for entry in entries}
    if len(files) != 1:
        return []  # ambiguous when several modules declare the same tail
    return [(entry, "request-is-suffix")
            for _, entries in matches for entry in entries]


def resolve_import(importer, name, paths, cfg):
    """Best-effort local import resolution mirroring upi.py:resolve_import."""
    candidates = []
    if name.startswith("."):
        base = (Path(importer).parent / name).as_posix()
        candidates.append(os.path.normpath(base).replace("\\", "/"))
    for alias, real in (cfg or {}).get("typescript_aliases", {}).items():
        if name.startswith(alias):
            candidates.append((Path(real) / name[len(alias):]).as_posix())
    for item in candidates:
        for path in [item, *(item + ext for ext in (".ts", ".tsx", ".js", ".jsx", ".py", ".cs")),
                     *((item + "/index" + ext) for ext in (".ts", ".tsx", ".js", ".jsx"))]:
            if path in paths:
                return path
    return None


# --------------------------------------------------------------------------
# Settings / provider refresh
# --------------------------------------------------------------------------

def provider_settings(cfg):
    """Return merged semantic provider settings.

    Defaults: enabled True; csharp and typescript providers each enabled.
    """
    raw = (cfg or {}).get("semantic", {}) or {}
    settings = {"enabled": raw.get("enabled", DEFAULT_SETTINGS["enabled"]),
                "csharp": dict(DEFAULT_SETTINGS["csharp"]),
                "typescript": dict(DEFAULT_SETTINGS["typescript"])}
    for provider in CACHE_PROVIDERS:
        sub = raw.get(provider)
        if isinstance(sub, dict):
            settings[provider].update(sub)
    return settings


def _provider_enabled(settings, provider):
    return bool(settings.get("enabled", True)) and bool(
        settings.get(provider, {}).get("enabled", True))


def _load_provider_module(provider):
    """Lazily importlib-load semantic_<provider>.py next to this module (same
    pattern as upi.py uses for execution_flow.py). Returns module or None."""
    filename = {"csharp": "semantic_cs.py", "typescript": "semantic_ts.py"}.get(provider)
    if filename is None:
        return None
    path = Path(__file__).with_name(filename)
    if not path.exists():
        return None
    key = f"_semantic_module_{provider}"
    cached = globals().get(key)
    if cached is not None:
        return cached or None
    try:
        spec = importlib.util.spec_from_file_location(f"upi_semantic_{provider}", path)
        if spec is None or spec.loader is None:
            globals()[key] = False
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        globals()[key] = module
        return module
    except Exception:
        globals()[key] = False
        return None


def _language_subset(provider, changed_paths, cfg=None):
    """Provider-relevant subset of changed paths, by file extension only.

    The TypeScript subset is optionally narrowed to the configured
    semantic.typescript.app_dir (default "." = whole repository).
    """
    if changed_paths is None:
        return None
    paths = [p.replace("\\", "/") for p in changed_paths]
    if provider == "csharp":
        return [p for p in paths if p.lower().endswith(".cs")]
    subset = [p for p in paths if PurePosixPath(p).suffix.lower() in TS_SUFFIXES]
    ts_cfg = ((cfg or {}).get("semantic") or {}).get("typescript") or {}
    app_dir = str(ts_cfg.get("app_dir") or ".").replace("\\", "/").strip("/")
    if app_dir and app_dir != ".":
        subset = [p for p in subset if p == app_dir or p.startswith(app_dir + "/")]
    return subset


def refresh_semantic(root, cfg, changed_paths):
    """Run enabled semantic providers on the relevant subset of changed paths.

    Never raises. Returns {"csharp": stats, "typescript": stats}; each value is
    the provider's refresh() result or an availability/error descriptor.
    """
    root = Path(root)
    settings = provider_settings(cfg)
    results = {}
    for provider in CACHE_PROVIDERS:
        if not _provider_enabled(settings, provider):
            results[provider] = {"available": False, "enabled": False,
                                 "reason": "disabled-by-config"}
            continue
        module = _load_provider_module(provider)
        if module is None or not hasattr(module, "refresh"):
            results[provider] = {"available": False, "enabled": True,
                                 "reason": "module-missing-or-no-refresh"}
            continue
        try:
            subset = _language_subset(provider, changed_paths, cfg)
            stats = module.refresh(root, cfg, subset)
            if not isinstance(stats, dict):
                stats = {"result": stats}
            stats.setdefault("available", True)
            stats.setdefault("enabled", True)
            results[provider] = stats
        except Exception as exc:  # providers must never break indexing
            results[provider] = {"available": True, "enabled": True,
                                 "error": f"{type(exc).__name__}: {exc}"}
    return results


# --------------------------------------------------------------------------
# Semantic cache loading (stale-checked, in-process parsed-record cache)
# --------------------------------------------------------------------------

_RECORD_CACHE = {}


def _record_cache_key(full_path, st):
    return (str(full_path), st.st_mtime_ns, st.st_size)


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_cache_files(root):
    for provider in CACHE_PROVIDERS:
        directory = cache_root(root, provider)
        if not directory.is_dir():
            continue
        try:
            files = sorted(directory.glob("*.json"))
        except OSError:
            continue
        for candidate in files:
            yield provider, candidate


def load_semantic_records(root, paths=None):
    """Load upi-semantic/1 cache records, verifying each record's sha256 against
    the CURRENT file bytes. Stale or missing files are skipped.

    Parsed records are cached in-process keyed by (path, mtime_ns, size).
    ``paths`` optionally filters to a set of repo-relative posix paths.
    """
    root = Path(root)
    wanted = None
    if paths is not None:
        wanted = {p.replace("\\", "/") for p in paths}
    records = []
    for provider, candidate in _iter_cache_files(root):
        try:
            st = candidate.stat()
        except OSError:
            continue
        key = _record_cache_key(candidate, st)
        cached = _RECORD_CACHE.get(key)
        if cached is not None:
            record = cached
        else:
            try:
                record = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict) or record.get("schema") != SCHEMA:
                continue
            _RECORD_CACHE[key] = record
        rel = str(record.get("file") or "").replace("\\", "/")
        if not rel:
            continue
        if wanted is not None and rel not in wanted:
            continue
        source = root / rel
        try:
            src_stat = source.stat()
            if not source.is_file():
                continue
            digest = _file_sha256(source)
        except OSError:
            continue
        expected = str(record.get("sha256") or "").lower()
        if expected and expected != digest.lower():
            continue  # stale record: file changed since analysis
        record = dict(record)
        record["_provider"] = provider
        records.append(record)
    return records


# --------------------------------------------------------------------------
# Execution-path layering
# --------------------------------------------------------------------------

LAYERS = {"frontend", "api-client", "controller", "service", "domain", "contract",
          "persistence", "worker", "auth", "infrastructure", "verification", "support"}

# Built-in, generic path-pattern layer rules (ordered: first match wins). They
# carry no project-specific path, module or namespace vocabulary. A repository
# can add or override rules with config
#   execution_graph.layer_rules: [{"pattern": "<regex or literal>", "layer": "<layer>"}]
# which are evaluated before these built-ins (config order first).
_BUILTIN_LAYER_RULES = (
    # Frontend UI surfaces: JSX-style extensions and UI folders.
    (r"\.(tsx|jsx|vue|svelte|razor)$", "frontend"),
    (r"(^|/)(components|pages|views|routes|hooks|layouts|screens|widgets|ui)/", "frontend"),
    # Typed API client layer: frontend/JS-TS modules under an api/ or client/
    # folder, conventional client/endpoints modules, and a root-level api
    # module (e.g. "src/api.ts"). C# is never a client.
    (r"(^|/)(api|clients?)/.*\.(ts|tsx|js|jsx|mjs|cjs|mts|cts)$", "api-client"),
    (r"(^|/)(client|endpoints)\.[cm]?[jt]sx?$", "api-client"),
    (r"(^|/)api\.[cm]?[jt]sx?$", "api-client"),
    # Client-side state containers (stores / state / contexts) are UI layer.
    (r"(^|/)(stores?|state|contexts?)/.*\.[cm]?[jt]sx?$", "frontend"),
    # Feature folders are UI unless they sit under an api/ segment (api-client
    # above wins there, matching the historical precedence).
    (r"(^|/)features(/|$)", "frontend"),
    # Background worker hosts, jobs and consumers.
    (r"(^|/)(workers?|jobs|consumers|background)(/|$|\.)", "worker"),
    (r"(^|/)[^/]*\.workers?(/|$|\.)", "worker"),
    (r"(^|/)worker[^/]*\.(cs|[cm]?[jt]sx?)$", "worker"),
    # API surface: controllers and endpoint folders.
    (r"(^|/)(controllers?|endpoints?)/", "controller"),
    (r"controller\.cs$", "controller"),
    # EF persistence: DbContext, configurations, repositories, migrations.
    (r"(^|/)(persistence|repositories|migrations|configurations?|dataaccess)/", "persistence"),
    (r"dbcontext|repository|configuration\.cs$", "persistence"),
    # Domain entities and aggregate model.
    (r"(^|/)(domain|entities)/", "domain"),
    # Contracts: C# interfaces (I*.cs), abstractions and declaration files.
    (r"(^|/)i[^/]*\.cs$", "contract"),
    (r"(^|/)(contracts?|abstractions|interfaces)/", "contract"),
    (r"\.d\.ts$|(^|/)types\.ts$", "contract"),
    # Identity / authorization / security cross-cutting layer.
    (r"(^|/)(auth|authentication|authorization|identity|security|permissions?|policies|guards?)/", "auth"),
    (r"authorization", "auth"),
    (r"(^|/)(auth|permission|policy)[^/]*\.(cs|[cm]?[jt]sx?)$", "auth"),
    # Application services / handlers / workflows / processors.
    (r"(^|/)(application|services?|use_?cases?|handlers?|workflows?|processors?|commands|queries)/", "service"),
    (r"(service|handler|workflow|processor|manager)[^/]*\.(cs|[cm]?[jt]sx?)$", "service"),
    # Shared kernel / infrastructure plumbing.
    (r"(^|/)(infrastructure|shared|common|platform|kernel)/", "infrastructure"),
    (r"sharedkernel", "infrastructure"),
)

_LAYER_RX_CACHE = {}
_TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|specs?|e2e|playwright|cypress)/|\.(test|spec)\.[cm]?[jt]sx?$",
    re.IGNORECASE)


def _compile_layer_rules(rules):
    """Compile layer rules into [(layer, compiled_regex)].

    Accepts {"pattern","layer"} dicts (config form) or (pattern, layer) pairs.
    Invalid regexes degrade to case-insensitive literal substring matching;
    unknown layers and empty patterns are ignored rather than raising.
    """
    compiled = []
    for rule in rules or ():
        if isinstance(rule, dict):
            pattern, layer = rule.get("pattern"), rule.get("layer")
        elif isinstance(rule, (list, tuple)) and len(rule) == 2:
            pattern, layer = rule
        else:
            continue
        pattern = str(pattern or "").strip()
        layer = str(layer or "").strip().lower()
        if not pattern or layer not in LAYERS:
            continue
        rx = _LAYER_RX_CACHE.get(pattern)
        if rx is None:
            try:
                rx = re.compile(pattern, re.IGNORECASE)
            except re.error:
                rx = re.compile(re.escape(pattern), re.IGNORECASE)
            _LAYER_RX_CACHE[pattern] = rx
        compiled.append((layer, rx))
    return compiled


_BUILTIN_COMPILED = _compile_layer_rules(_BUILTIN_LAYER_RULES)


def layer_rules(cfg):
    """Configured execution_graph.layer_rules (compiled); empty list when absent."""
    rules = ((cfg or {}).get("execution_graph") or {}).get("layer_rules") or []
    return _compile_layer_rules(rules)


def flow_layer(path, file=None, rules=None, cfg=None):
    """Assign an execution-path layer from generic evidence.

    Precedence: (1) test evidence -> verification, (2) configured
    execution_graph.layer_rules in order, (3) indexed endpoints -> controller,
    (4) built-in generic path rules (frontend/api-client/worker/controller/
    persistence/domain/contract/auth/service/infrastructure), (5) indexed
    persistence/domain file kind, else "support".
    """
    p = str(path).lower().replace("\\", "/")
    file = file or {}
    kind = file.get("kind")

    if kind == "test" or _TEST_PATH_RE.search(p):
        return "verification"

    for layer, rx in (rules if rules is not None else layer_rules(cfg)):
        if rx.search(p):
            return layer

    # Indexed endpoints are direct evidence of an API surface.
    if file.get("endpoints"):
        return "controller"

    for layer, rx in _BUILTIN_COMPILED:
        if rx.search(p):
            return layer

    # File-kind hints from the index are weaker than path/extension evidence
    # (e.g. a *.tsx page stays frontend even when classified as domain content).
    if kind == "persistence":
        return "persistence"
    if kind == "domain":
        return "domain"

    return "support"


# --------------------------------------------------------------------------
# Edge helpers
# --------------------------------------------------------------------------

def _confidence_tier(confidence):
    c = str(confidence or "").lower()
    if "compiler" in c or c == "compiler-resolved":
        return TIER_COMPILER
    if c.startswith("inferred") or c in {"", "unknown", "unresolved"}:
        return TIER_INFERRED
    if c.startswith(("verified", "source", "static", "same-method")) or "confirmed" in c:
        return TIER_STATIC
    return TIER_INFERRED


def _semantic_confidence_tier(confidence):
    c = str(confidence or "").lower()
    if c == "compiler-resolved" or "compiler" in c:
        return TIER_COMPILER
    if c == "static" or c.startswith("static") or "verified" in c:
        return TIER_STATIC
    return TIER_INFERRED


def _semantic_relation_name(raw):
    name = re.sub(r"[^A-Za-z0-9]+", "_", str(raw or "").strip()).strip("_").upper()
    if not name:
        return "RELATES_TO"
    return SEMANTIC_RELATION_MAP.get(name, SEMANTIC_RELATION_MAP.get(name.replace("_", ""), name))


def _edge_key(edge):
    return (edge.get("from"), edge.get("to"), edge.get("relation"),
            edge.get("from_symbol"), edge.get("to_symbol"))


def _merge_edge(store, edge):
    """Dedupe by (from,to,relation,from_symbol,to_symbol); keep highest
    confidence tier. On ties prefer the semantic record (richer evidence)."""
    key = _edge_key(edge)
    existing = store.get(key)
    if existing is None:
        store[key] = edge
        return
    new_rank = TIER_ORDER.get(edge.get("confidence"), 0)
    old_rank = TIER_ORDER.get(existing.get("confidence"), 0)
    if new_rank > old_rank or (new_rank == old_rank and edge.get("semantic")
                               and not existing.get("semantic")):
        store[key] = edge


def _normalize_heuristic_edge(edge):
    out = {
        "from": edge.get("from"),
        "to": edge.get("to"),
        "relation": edge.get("relation") or "RELATES_TO",
        "confidence": _confidence_tier(edge.get("confidence")),
        "evidence": edge.get("evidence") or "",
    }
    for key in ("from_symbol", "to_symbol"):
        if edge.get(key):
            out[key] = edge[key]
    return out


def _build_endpoint_index(files, records):
    """(method, normalized_path) -> [{file, action, line, source, provider?}].

    ``source`` distinguishes declarations parsed from the file index
    (attribute routes) from semantic record endpoints. A TypeScript provider
    records *client call sites* under ``endpoints``, never server
    declarations, so those entries are tagged and are not treated as declared
    routes by the bridge synthesis.
    """
    index = {}

    def add(method, path, rel_file, action=None, line=None, source="index",
            provider=None):
        method = str(method or "").strip().upper()
        norm = normalize_api_path(str(path or ""))
        if not method or not norm or norm == "/":
            return
        entry = {"file": rel_file, "action": action, "line": line, "source": source}
        if provider:
            entry["provider"] = provider
        bucket = index.setdefault((method, norm), [])
        if entry not in bucket:
            bucket.append(entry)

    for f in files:
        for ep in f.get("endpoints") or []:
            add(ep.get("method"), ep.get("path") or ep.get("normalized_path"),
                f["path"], ep.get("action"), ep.get("line"))
    for record in records:
        rel = str(record.get("file") or "").replace("\\", "/")
        provider = record.get("_provider") or record.get("provider")
        for ep in record.get("endpoints") or []:
            add(ep.get("method"), ep.get("path"), rel,
                ep.get("action") or ep.get("symbol"), ep.get("line"),
                source="semantic", provider=provider)
    return index


_AUTH_EVIDENCE = re.compile(r"claim|permission|authoriz|policy|token|role|scope", re.I)


def _entity_type_names(entity_file, type_names=None):
    """Candidate entity type names for a domain file: indexed type symbols plus
    filename-stem variants (Entity/Dto/Model suffixes stripped)."""
    names = set(type_names or ())
    stem = PurePosixPath(entity_file["path"]).stem
    base = re.sub(r"(Entity|Dto|Model|Configuration)$", "", stem, flags=re.I)
    for candidate in {stem, base}:
        if candidate and len(candidate) > 2:
            names.add(candidate)
    return {n for n in names if n and len(n) > 2}


def _synthesize_cross_layer(files, layers, endpoint_index, base_store, cfg, symbols=None,
                            client_records=None):
    """Synthesize typed cross-layer execution edges from index evidence.

    Only emits an edge when both endpoint files exist in the index. Inferred
    edges carry confidence "inferred"; edges backed by source-method-and-route
    or semantic static/compiler evidence keep the stronger tier.
    """
    indexed = {f["path"]: f for f in files}
    out = []

    def add(frm, to, relation, confidence, evidence, from_symbol=None,
            to_symbol=None, allow_self=False, extra=None):
        if frm not in indexed or to not in indexed:
            return
        if frm == to and not allow_self:
            return
        edge = {"from": frm, "to": to, "relation": relation,
                "confidence": confidence, "evidence": evidence,
                "layer_from": layers.get(frm), "layer_to": layers.get(to)}
        if from_symbol:
            edge["from_symbol"] = from_symbol
        if to_symbol:
            edge["to_symbol"] = to_symbol
        if allow_self:
            edge["self"] = True
        if extra:
            edge.update(extra)
        out.append(edge)

    # Pairs already covered by API-call edges; avoids duplicate synthesis.
    covered_api = {(e.get("from"), e.get("to")) for e in base_store.values()
                   if e.get("relation") in {"CALLS_API_ENDPOINT", "CALLS_API_ROUTE",
                                            "FETCHES_ENDPOINT", "API_CLIENT_TO_ENDPOINT"}}

    # Symbols used to name the caller of a request (UI component / hook /
    # data-access function). Purely additive evidence; never invents a name.
    symbols_by_file = {}
    for sym in symbols or []:
        name = sym.get("name")
        start = sym.get("start_line")
        if not name or start is None:
            continue
        symbols_by_file.setdefault(sym.get("file"), []).append(
            (int(start), int(sym.get("end_line") or start), str(name)))

    def enclosing_symbol(path, line):
        try:
            line = int(line)
        except (TypeError, ValueError):
            return None
        best = None
        for start, end, name in symbols_by_file.get(path, ()):
            if start <= line <= end and (best is None or (end - start) < best[0]):
                best = (end - start, name)
        return best[1] if best else None

    # --- Import/usage-based component -> hook / hook -> api-client edges ---
    hook_name_rx = re.compile(r"^use[A-Z0-9]")
    hook_usage_relations = {"CALLS_HOOK", "CALLS_FUNCTION", "IMPORTS_SYMBOL", "IMPORTS",
                            "CALLS_IMPORTED_SYMBOL"}
    for f in files:
        a = f["path"]
        la = layers.get(a)
        for imp in f.get("imports") or []:
            b = resolve_import(a, imp, indexed, cfg)
            if not b or b == a:
                continue
            lb = layers.get(b)
            if la == "frontend" and "/hooks/" in b.replace("\\", "/"):
                add(a, b, "COMPONENT_TO_HOOK", TIER_INFERRED,
                    f"frontend file imports hook module '{imp}'")
            if "/hooks/" in a.replace("\\", "/") and lb == "api-client":
                add(a, b, "HOOK_TO_API_CLIENT", TIER_INFERRED,
                    f"hook file imports api client '{imp}'")

    # Compiler/static usage evidence: a frontend file that calls an exported
    # hook ("useX") or a module under a hooks/ directory is a component -> hook
    # hop. A module that is itself a hook (hooks/ path or useX.ts file) and
    # depends on the api client is a hook -> api-client hop.
    #
    # The caller *path* decides hook-vs-component: a call-site ``from_symbol``
    # may resolve to the callee symbol rather than the enclosing function, so
    # it is used as evidence text, never as the edge's caller name.
    for edge in list(base_store.values()):
        rel = edge.get("relation")
        if rel not in hook_usage_relations:
            continue
        frm, to = edge.get("from"), edge.get("to")
        lf, lt = layers.get(frm), layers.get(to)
        if lf not in {"frontend", "api-client"} or frm == to:
            continue
        target_symbol = str(edge.get("to_symbol") or "")
        target_path = str(to).replace("\\", "/")
        is_hook_target = bool(hook_name_rx.match(target_symbol)) or "/hooks/" in target_path
        if not is_hook_target:
            continue
        caller_path = str(frm).replace("\\", "/")
        caller_is_hook = ("/hooks/" in caller_path
                          or PurePosixPath(caller_path).stem.lower().startswith("use"))
        evidence = (f"{rel} {edge.get('from_symbol') or frm} -> "
                    f"{target_symbol or to} ({edge.get('confidence')})")
        if caller_is_hook:
            if lt == "api-client":
                add(frm, to, "HOOK_TO_API_CLIENT",
                    edge.get("confidence", TIER_INFERRED), evidence,
                    to_symbol=target_symbol or None)
        elif lf == "frontend" and lt in {"frontend", "api-client"}:
            add(frm, to, "COMPONENT_TO_HOOK",
                edge.get("confidence", TIER_INFERRED), evidence,
                to_symbol=target_symbol or None)

    # --- HTTP request -> declared controller endpoint -----------------------
    # A request is any api-client style call recorded for a file. TypeScript
    # semantic records emit request paths under "endpoints"; C# records emit
    # *declarations*, so only their relations/endpoints are server evidence.
    for f in files:
        a = f["path"]
        if layers.get(a) == "verification" or (f.get("kind") or "") == "test":
            continue  # test call sites are not production execution hops
        own_endpoints = {
            (str(ep.get("method") or "").strip().upper(),
             normalize_api_path(ep.get("path") or ep.get("normalized_path") or ""))
            for ep in f.get("endpoints") or []
        }
        requests = list(f.get("api_requests") or [])
        for rec in (client_records or {}).get(a, ()):
            provider = rec.get("_provider") or rec.get("provider")
            if str(provider or "").lower() not in {"typescript", ""}:
                continue  # server-side declarations are not client requests
            for ep in rec.get("endpoints") or []:
                path = str(ep.get("path") or "")
                if not path.startswith("/") or "<" in path:
                    continue
                requests.append({"method": ep.get("method"), "path": path,
                                 "line": ep.get("line"), "symbol": ep.get("symbol")})
        for req in requests:
            method = str(req.get("method") or "").strip().upper()
            if method not in HTTP_METHODS:
                continue
            norm = normalize_api_path(req.get("path") or req.get("normalized_path") or "")
            if not norm or norm == "/":
                continue
            if (method, norm) in own_endpoints:
                continue
            from_symbol = req.get("symbol") or enclosing_symbol(a, req.get("line"))
            for candidate, match_kind in _endpoint_matches(endpoint_index, method, norm):
                if candidate.get("source") == "semantic" and \
                        str(candidate.get("provider") or "").lower() == "typescript":
                    continue  # a client call site is not a declared route
                b = candidate["file"]
                if b not in indexed or b == a or layers.get(b) != "controller":
                    continue
                if (a, b) in covered_api:
                    continue
                action = candidate.get("action") or "endpoint"
                confidence = TIER_STATIC
                note = f"{method} {norm} -> {action}"
                if match_kind != "exact":
                    confidence = TIER_INFERRED
                    note = (f"{method} {norm} -> {action} "
                            f"(client path is a suffix of the declared route)")
                add(a, b, "API_CLIENT_TO_ENDPOINT", confidence, note,
                    from_symbol=from_symbol, to_symbol=candidate.get("action"))

    # --- Controller endpoint -> action (same-file self edge) ---------------
    for f in files:
        a = f["path"]
        if layers.get(a) != "controller":
            continue
        for ep in f.get("endpoints") or []:
            action = ep.get("action")
            if not action:
                continue
            method = str(ep.get("method") or "").strip().upper()
            norm = normalize_api_path(ep.get("path") or ep.get("normalized_path") or "")
            add(a, a, "ENDPOINT_TO_ACTION", TIER_STATIC,
                f"{method} {norm} handled by {action} at line {ep.get('line')}",
                from_symbol=action, to_symbol=action, allow_self=True,
                extra={"endpoint_method": method, "endpoint_path": norm,
                       "endpoint_line": ep.get("line")})

    # --- Layer-pair synthesis driven by existing usage edges ---------------
    layer_pairs = [
        # (from_layers, to_layers, relation, extra-evidence-note)
        ({"controller"}, {"service", "contract"}, "ACTION_TO_SERVICE", "controller action dispatches to service/contract"),
        ({"service"}, {"persistence"}, "SERVICE_TO_REPOSITORY", "service uses persistence/repository"),
        ({"persistence"}, {"domain"}, "REPOSITORY_TO_DBSET", "persistence maps entity/dbset"),
        ({"worker"}, {"service", "domain", "persistence"}, "WORKER_TO_PROCESSOR", "worker dispatches to processor/service"),
        ({"auth"}, {"service", "contract", "domain", "infrastructure"}, "AUTH_TO_CLAIMS", "auth code issues/reads claims"),
        ({"controller", "service"}, {"auth"}, "CLAIMS_TO_AUTHORIZATION", "request claims checked by authorization"),
    ]
    entity_relations = {"PERSISTS_ENTITY", "READS_ENTITY", "WRITES_ENTITY",
                        "CONFIGURES_ENTITY", "MAPS_ENTITY"}
    for edge in list(base_store.values()):
        frm, to = edge.get("from"), edge.get("to")
        if frm not in indexed or to not in indexed:
            continue
        lf, lt = layers.get(frm), layers.get(to)
        rel = edge.get("relation")
        conf = edge.get("confidence", TIER_INFERRED)
        evidence = edge.get("evidence") or ""
        for from_layers, to_layers, synth, note in layer_pairs:
            if lf in from_layers and lt in to_layers and (
                    rel in USAGE_RELATIONS or rel in entity_relations):
                if synth in {"AUTH_TO_CLAIMS", "CLAIMS_TO_AUTHORIZATION"} \
                        and not _AUTH_EVIDENCE.search(
                            f"{evidence} {edge.get('from_symbol') or ''} {edge.get('to_symbol') or ''}"):
                    continue
                add(frm, to, synth, conf,
                    f"{note}: {rel} — {evidence}",
                    from_symbol=edge.get("from_symbol"),
                    to_symbol=edge.get("to_symbol"))
        # REPOSITORY_TO_DBSET specifically for entity-ish relations.
        if lf == "persistence" and lt == "domain" and rel in entity_relations | {"REFERENCES_TYPE"}:
            pass  # covered by layer_pairs entry above

    # --- Type-level layer hops ---------------------------------------------
    # A source file that names a type declared by another layer's file is
    # dependency evidence even when no invocation could be resolved (for
    # example multi-line method signatures or primary-constructor injection
    # that the heuristic parser cannot bind to a callee). Restricted to a
    # file whose stem *is* the referenced type, so the reference is bound to
    # the declaring module instead of any token that merely appears nearby.
    # These edges are inferred and say nothing about invocation.
    type_reference_pairs = (
        ({"controller"}, {"service", "contract"}, "ACTION_TO_SERVICE",
         "controller references service/contract type"),
        ({"service"}, {"persistence"}, "SERVICE_TO_REPOSITORY",
         "service references persistence type"),
    )
    linked = {(e.get("from"), e.get("to"), e.get("relation")) for e in base_store.values()}
    for edge in list(base_store.values()):
        if edge.get("relation") != "REFERENCES_TYPE":
            continue
        frm, to = edge.get("from"), edge.get("to")
        if frm not in indexed or to not in indexed:
            continue
        referenced = str(edge.get("evidence") or "").strip()
        if len(referenced) <= 3:
            continue
        if PurePosixPath(to).stem.lower() != referenced.lower():
            continue
        lf, lt = layers.get(frm), layers.get(to)
        for from_layers, to_layers, synth, note in type_reference_pairs:
            if lf not in from_layers or lt not in to_layers:
                continue
            if (frm, to, synth) in linked:
                continue
            add(frm, to, synth, TIER_INFERRED,
                f"{note} {referenced} declared here (type-level dependency; "
                f"invocation not resolved)",
                to_symbol=referenced)
            linked.add((frm, to, synth))

    # --- EF entity <-> configuration <-> migration synthesis ---------------
    configs = [f for f in files if layers.get(f["path"]) == "persistence"
               and (PurePosixPath(f["path"]).name.lower().endswith("configuration.cs")
                    or "/configurations/" in f["path"].lower())]
    entities = [f for f in files if layers.get(f["path"]) == "domain"]
    type_names_by_file = {}
    for sym in symbols or []:
        if sym.get("kind") == "type" and sym.get("name"):
            type_names_by_file.setdefault(sym.get("file"), set()).add(sym["name"])

    migrations = [f for f in files
                  if "migration" in (f.get("kind") or "")
                  or "migrations" in [part.lower() for part in f["path"].split("/")]]
    # *.Designer.cs migration files embed the entire model snapshot and would
    # match every configured type; exclude them from config linkage.
    linkable_migrations = [f for f in migrations
                           if not PurePosixPath(f["path"]).name.lower().endswith(".designer.cs")]
    snapshots = {f["path"] for f in linkable_migrations
                 if "snapshot" in PurePosixPath(f["path"]).name.lower()}
    migration_refs = {}
    for mig in linkable_migrations:
        # "references" holds PascalCase type-like tokens — far more precise than
        # the generic 5000-entry "identifiers" bag for entity linkage.
        migration_refs[mig["path"]] = set(mig.get("references") or [])

    def entity_names(entity_file):
        return _entity_type_names(entity_file, type_names_by_file.get(entity_file["path"]))

    for cfg_file in configs:
        cfg_path = cfg_file["path"]
        cfg_stem = re.sub(r"Configuration$", "", PurePosixPath(cfg_path).stem, flags=re.I)
        # Types this configuration plausibly maps: entity names referenced by
        # the config file plus the configuration's own stem.
        cfg_refs = set(cfg_file.get("references") or [])
        for ent in entities:
            names = entity_names(ent)
            matched = names & cfg_refs or ({cfg_stem} & names)
            if matched:
                add(ent["path"], cfg_path, "ENTITY_TO_CONFIG", TIER_INFERRED,
                    f"EF configuration {PurePosixPath(cfg_path).name} targets entity "
                    f"{sorted(matched)[0]}",
                    to_symbol=sorted(matched)[0])
        # CONFIG_TO_MIGRATION / CONFIG_TO_SNAPSHOT: require the configured
        # entity stem itself (the specific type) in the migration's type
        # references — generic shared names like "Project" would match nearly
        # every migration and constitute noise, not evidence.
        for mig in linkable_migrations:
            hit = ({cfg_stem} if len(cfg_stem) > 3 else set()) & migration_refs[mig["path"]]
            hit = {h for h in hit if len(h) > 3}
            if hit:
                relation = ("CONFIG_TO_SNAPSHOT" if mig["path"] in snapshots
                            else "CONFIG_TO_MIGRATION")
                add(cfg_path, mig["path"], relation, TIER_INFERRED,
                    f"migration file references configured type {sorted(hit)[0]}")

    return out


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def build_graph_edges(root, files, symbols, heuristic_edges, cfg):
    """Merge heuristic edges + semantic relations into a typed execution graph.

    Returns (edges, stats). Edge schema:
      {from,to,relation,confidence,evidence,from_symbol?,to_symbol?,
       layer_from?,layer_to?,semantic?,provider?,self?}
    Confidence is exactly one of compiler-confirmed / statically-extracted /
    inferred. Semantic "unresolved" records are NOT edges; see
    unresolved_dependencies().
    """
    root = Path(root)
    files = list(files or [])
    symbols = list(symbols or [])
    heuristic_edges = list(heuristic_edges or [])
    indexed = {f["path"]: f for f in files}
    cfg = cfg or {}

    records = load_semantic_records(root)
    record_by_file = {}
    for record in records:
        record_by_file.setdefault(str(record.get("file") or "").replace("\\", "/"), []).append(record)

    layers = {f["path"]: flow_layer(f["path"], f, layer_rules(cfg)) for f in files}

    store = {}
    stats = Counter()

    # 1) Heuristic edges, re-tiered.
    for edge in heuristic_edges:
        norm = _normalize_heuristic_edge(edge)
        if norm.get("from") not in indexed or norm.get("to") not in indexed:
            continue
        norm["layer_from"] = layers.get(norm["from"])
        norm["layer_to"] = layers.get(norm["to"])
        _merge_edge(store, norm)
        stats[f"heuristic:{norm['relation']}"] += 1

    # 2) Semantic relations -> typed edges.
    for record in records:
        rel_file = str(record.get("file") or "").replace("\\", "/")
        provider = record.get("provider") or record.get("_provider")
        for rel in record.get("relations") or []:
            frm = str(rel.get("from_file") or rel_file).replace("\\", "/")
            to = str(rel.get("to_file") or "").replace("\\", "/")
            if frm not in indexed or to not in indexed:
                continue
            edge = {
                "from": frm,
                "to": to,
                "relation": _semantic_relation_name(rel.get("relation")),
                "confidence": _semantic_confidence_tier(rel.get("confidence")),
                "evidence": str(rel.get("evidence") or ""),
                "layer_from": layers.get(frm),
                "layer_to": layers.get(to),
                "semantic": True,
            }
            if provider:
                edge["provider"] = provider
            if rel.get("from_symbol"):
                edge["from_symbol"] = rel["from_symbol"]
            if rel.get("to_symbol"):
                edge["to_symbol"] = rel["to_symbol"]
            if rel.get("line"):
                edge["line"] = rel["line"]
            _merge_edge(store, edge)
            stats[f"semantic:{edge['relation']}"] += 1

    base_edges = list(store.values())

    # 3) Cross-layer synthesis on top of merged base edges.
    endpoint_index = _build_endpoint_index(files, records)
    cross = _synthesize_cross_layer(files, layers, endpoint_index, store, cfg, symbols,
                                    client_records=record_by_file)
    for edge in cross:
        _merge_edge(store, edge)
        stats[f"cross-layer:{edge['relation']}"] += 1

    edges = sorted(store.values(),
                   key=lambda e: (e.get("from") or "", e.get("to") or "",
                                  e.get("relation") or ""))

    by_confidence = Counter(e["confidence"] for e in edges)
    by_relation = Counter(e["relation"] for e in edges)
    by_provider = Counter(e.get("provider") for e in edges if e.get("provider"))
    summary = {
        "records_loaded": len(records),
        "records_by_file": len(record_by_file),
        "semantic_relations_seen": sum(stats[k] for k in stats if k.startswith("semantic:")),
        "cross_layer_edges": sum(stats[k] for k in stats if k.startswith("cross-layer:")),
        "by_confidence": dict(by_confidence),
        "by_relation": dict(by_relation.most_common(50)),
        "by_provider": dict(by_provider),
        "layers": dict(Counter(layers.values())),
    }
    return edges, summary


def unresolved_dependencies(root, files, cfg):
    """Collect semantic 'unresolved' records relevant to indexed files.

    Returns [{"file","line","kind","detail"}] capped at 200 entries.
    """
    settings = provider_settings(cfg)
    if not settings.get("enabled", True):
        return []
    indexed = {f["path"] for f in (files or [])}
    out = []
    for record in load_semantic_records(root, paths=indexed):
        provider = record.get("provider") or record.get("_provider")
        if provider and not _provider_enabled(settings, provider):
            continue
        rel = str(record.get("file") or "").replace("\\", "/")
        for item in record.get("unresolved") or []:
            out.append({
                "file": rel,
                "line": item.get("line"),
                "kind": item.get("kind"),
                "detail": item.get("detail"),
            })
            if len(out) >= 200:
                return out
    return out


def semantic_symbols(root, paths=None):
    """Flatten semantic symbols into snapshot-symbol-compatible records.

    Shape loosely matches symbols.jsonl (file,name,kind,start_line,end_line,
    tokens,token_method,approximate,extraction) plus fqname/provider extras.
    """
    out = []
    wanted = None
    if paths is not None:
        wanted = {p.replace("\\", "/") for p in paths}
    for record in load_semantic_records(root):
        rel = str(record.get("file") or "").replace("\\", "/")
        if wanted is not None and rel not in wanted:
            continue
        provider = record.get("provider") or record.get("_provider")
        for sym in record.get("symbols") or []:
            item = {
                "file": rel,
                "name": sym.get("name"),
                "kind": sym.get("kind") or "symbol",
                "start_line": sym.get("start_line") or sym.get("startLine") or 0,
                "end_line": sym.get("end_line") or sym.get("endLine") or sym.get("start_line") or 0,
                "tokens": 0,
                "token_method": "semantic",
                "approximate": False,
                "extraction": "semantic",
                "provider": provider,
                "semantic": True,
            }
            for key in ("fqname", "containing", "signature"):
                if sym.get(key):
                    item[key] = sym[key]
            out.append(item)
    return out


# --------------------------------------------------------------------------
# Snapshot publishing helpers (same atomic-write convention as upi.py)
# --------------------------------------------------------------------------

def _atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + os.urandom(4).hex())
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


def _jsonl_write(path, records):
    _atomic_write(path, "".join(
        json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in records))


def publish_snapshot_indexes(root, snapshot_dir, files, symbols, heuristic_edges, cfg):
    """Publish semantic graph artifacts into a snapshot's indexes/ directory.

    Writes semantic_graph.jsonl (unified typed edges), semantic_symbols.jsonl
    and semantic_unresolved.jsonl. Returns combined stats.
    """
    root = Path(root)
    snapshot_dir = Path(snapshot_dir)
    indexes = snapshot_dir / "indexes"

    edges, edge_stats = build_graph_edges(root, files, symbols, heuristic_edges, cfg)
    sem_symbols = semantic_symbols(root)
    unresolved = unresolved_dependencies(root, files, cfg)

    _jsonl_write(indexes / "semantic_graph.jsonl", edges)
    _jsonl_write(indexes / "semantic_symbols.jsonl", sem_symbols)
    _jsonl_write(indexes / "semantic_unresolved.jsonl", unresolved)

    return {
        "edges": len(edges),
        "semantic_symbols": len(sem_symbols),
        "unresolved": len(unresolved),
        "edge_stats": edge_stats,
        "files": [
            "indexes/semantic_graph.jsonl",
            "indexes/semantic_symbols.jsonl",
            "indexes/semantic_unresolved.jsonl",
        ],
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _load_cfg(root):
    # Project override first, then the configuration packaged beside the engine.
    for candidate in (Path(root) / "tools" / "upi" / "upi_config.json",
                      Path(__file__).with_name("upi_config.json"),
                      Path(root) / "upi_config.json",
                      Path(root) / "config" / "upi_config.json"):
        if candidate.exists():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except ValueError:
                continue
    return {}


def _resolve_snapshot(root, snapshot_arg):
    if snapshot_arg:
        return Path(snapshot_arg)
    current = kb_root(root) / "CURRENT.json"
    if current.exists():
        try:
            name = json.loads(current.read_text(encoding="utf-8")).get("snapshot")
            if name:
                return kb_root(root) / "snapshots" / name
        except ValueError:
            pass
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="execution_graph",
        description="UPI cross-layer execution graph: merges heuristic edges "
                    "with semantic analyzer cache records.")
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--snapshot", default=None,
                        help="snapshot directory (default: CURRENT.json pointer)")
    parser.add_argument("--stats", action="store_true",
                        help="print edge statistics as JSON")
    parser.add_argument("--refresh", nargs="*", default=None, metavar="PATH",
                        help="repo-relative changed paths to feed semantic providers")
    parser.add_argument("--write", default=None, metavar="SNAPSHOT_DIR",
                        help="publish semantic_graph/symbols/unresolved jsonl into "
                             "SNAPSHOT_DIR/indexes (default snapshot when omitted value?)")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    cfg = _load_cfg(root)

    refresh_stats = None
    if args.refresh is not None:
        refresh_stats = refresh_semantic(root, cfg, args.refresh)

    snapshot = _resolve_snapshot(root, args.snapshot)
    if snapshot is None or not (snapshot / "indexes").is_dir():
        print(json.dumps({"error": "no snapshot indexes found",
                          "root": str(root)}, indent=2))
        return 2

    files = _read_jsonl(snapshot / "indexes" / "files.jsonl")
    symbols = _read_jsonl(snapshot / "indexes" / "symbols.jsonl")
    edges = _read_jsonl(snapshot / "indexes" / "dependencies.jsonl")

    graph_edges, stats = build_graph_edges(root, files, symbols, edges, cfg)

    write_target = Path(args.write) if args.write else None
    publish_stats = None
    if write_target is not None:
        publish_stats = publish_snapshot_indexes(root, write_target, files, symbols, edges, cfg)

    if args.stats or write_target is not None:
        print(json.dumps({
            "snapshot": str(snapshot),
            "refresh": refresh_stats,
            "graph": stats,
            "published": publish_stats,
        }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
