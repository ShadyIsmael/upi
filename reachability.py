"""Static production-reachability evidence for UPI.

Scope
-----
A dependency graph conflates several different things. This module separates
them using source-level evidence only:

* **application entry points** -- bootstrap modules, route registries,
  file-route and attribute-route handlers, and (clearly labelled as a fallback)
  import-graph roots;
* files that are actually *rendered* on a production path versus files that are
  merely *imported* for shared helpers, hooks, types or API clients;
* evidence classes that make an implementation inactive: unreachable, rendered
  only from tests, exported component never rendered in production, or a
  near-duplicate sibling of a live implementation;
* lazy/dynamic loading, conditional rendering and test-only references.

Everything here is a static hypothesis over indexed source text. Reachability
is never runtime execution: guards, feature flags, dynamic registries,
string-keyed component maps and failing code-splits are not evaluated. Analysis
is read-only, semantic-provider-free and never raises: unusable input yields an
empty structure plus a limitation that states why.

Framework assumptions are generic conventions, never product vocabulary:
JavaScript/TypeScript import+JSX, re-export barrels, ``React.lazy``/``dynamic``/
``defineAsyncComponent`` loaders, JSX/object route tables, ``pages/`` file
routing, Python URL patterns and ASP.NET attribute routes.
"""
from __future__ import annotations

import bisect
import re
from pathlib import Path, PurePosixPath

SCHEMA = "upi-reachability/1"
EVIDENCE_TIER = "statically-extracted"
RUNTIME_PROVEN = False

SOURCE_SUFFIXES = frozenset({
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".razor", ".py", ".cs",
})
UI_SUFFIXES = frozenset({".tsx", ".jsx", ".vue", ".razor"})
_SOURCE_EXT_CANDIDATES = (
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".vue", ".py", ".cs", ".razor",
)

#: Relations that can carry a production execution path. Anything else is
#: reported but never used to seed or extend reachability.
PRODUCTION_RELATIONS = frozenset({
    "IMPORTS", "IMPORTS_SYMBOL", "RE_EXPORTS", "RENDERS_COMPONENT",
    "CALLS_IMPORTED_SYMBOL", "CALLS_FUNCTION", "CALLS_HOOK", "CALLS_METHOD",
    "CALLS_TYPED_METHOD", "COMPONENT_TO_HOOK", "HOOK_TO_API_CLIENT",
    "IMPLEMENTS_INTERFACE", "IMPLEMENTS", "INHERITS", "INJECTS_INTO",
    "DI_REGISTERS", "DECLARES_ENDPOINT", "FETCHES_ENDPOINT",
    "CALLS_API_ENDPOINT", "CALLS_API_ROUTE", "REQUIRES_PERMISSION",
})

#: Name/token relations. They never establish reachability on their own; a file
#: referenced only this way is reported as ``inferred-reference-only``.
REFERENCE_ONLY_RELATIONS = frozenset({"REFERENCES_TYPE", "USES_NAMESPACE"})

#: Relations that describe a component being *mounted*, not merely imported.
RENDER_RELATIONS = frozenset({"RENDERS_COMPONENT"})

DEFAULTS = {
    "enabled": True,
    "scan_tests": True,
    "max_scan_files": 900,
    "max_scan_bytes": 400_000,
    "shared_min_importers": 2,
    "max_active_components": 400,
    "max_inactive_candidates": 250,
    "max_shared_dependencies": 120,
    "max_lazy": 250,
    "max_route_registrations": 400,
    "max_retired": 150,
    "duplicate_similarity": 0.6,
    "test_path_markers": ["tests", "test", "__tests__", "specs", "e2e"],
    "entry_stems": [
        "main", "index", "app", "bootstrap", "program", "startup",
        "server", "entry", "root", "host", "worker", "client",
    ],
    # Generic UI container vocabulary only; no product or framework vocabulary.
    "duplicate_suffixes": [
        "sheet", "dialog", "panel", "modal", "drawer", "popup", "popover",
        "wrapper", "container",
    ],
}

_RE_CAMEL = (
    (re.compile(r"([a-z0-9])([A-Z])"), r"\1 \2"),
    (re.compile(r"([A-Z])([A-Z][a-z])"), r"\1 \2"),
)
_RE_WORD = re.compile(r"[A-Za-z0-9]+")

_RE_JSX_TAG = re.compile(r"<\s*([A-Z][\w$]*)")
_RE_HTML_TAG = re.compile(r"<[a-z][a-z0-9-]*(?:[\s/>])")
#: Identifiers used as a call target or member/namespace access.
_RE_CALL_TARGET = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*[.(]")

_RE_EXPORT_DECL = re.compile(
    r"\bexport\s+(?:default\s+)?(?:async\s+)?"
    r"(?:function|class|const|let|var)\s+([A-Za-z_$][\w$]*)"
)
_RE_EXPORT_DEFAULT_NAMED = re.compile(r"\bexport\s+default\s+([A-Za-z_$][\w$]*)\s*;")
_RE_EXPORT_LIST = re.compile(r"\bexport\s*\{([^}]*)\}\s*(?:from\s*[\"']([^\"']+)[\"'])?", re.S)
_RE_EXPORT_STAR = re.compile(
    r"\bexport\s*\*\s*(?:as\s+([A-Za-z_$][\w$]*)\s*)?from\s*[\"']([^\"']+)[\"']"
)
_RE_REEXPORT_SPECIFIER = re.compile(
    r"\bexport\s*(?:\*\s*(?:as\s+[A-Za-z_$][\w$]*\s*)?|\{[^}]*\}\s*)from\s*[\"']([^\"']+)[\"']",
    re.S,
)
_RE_PY_EXPORT = re.compile(r"^(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w*)", re.M)
_RE_CS_EXPORT = re.compile(
    r"\bpublic\s+(?:sealed\s+|abstract\s+|static\s+|partial\s+)*"
    r"(?:class|interface|record|struct|enum)\s+([A-Za-z_]\w*)"
)

#: ``import`` keyword and ``from "..."`` anchors; a clause is the text between the
#: nearest preceding ``import`` and the specifier.
_RE_IMPORT_KEYWORD = re.compile(r"\bimport\b")
_RE_FROM_SPEC = re.compile(r"\bfrom\s*[\"']([^\"'\n]+)[\"']")
_RE_IMPORT_SIDE_EFFECT = re.compile(r"(?<![\w$.])import\s*[\"'](?P<source>[^\"']+)[\"']")

_RE_LAZY = re.compile(
    r"(?:(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*)?"
    r"((?:(?:React|Vue|angular)\s*\.\s*)?(?:lazy|defineAsyncComponent|dynamic|loadable))\s*\(\s*"
    r"(?:\(\s*\)\s*=>\s*)?import\s*\(\s*[\"']([^\"']+)[\"']"
)
_RE_LAZY_EXPORT = re.compile(r"default\s*:\s*(?:[A-Za-z_$][\w$]*\s*\.\s*)?([A-Za-z_$][\w$]*)")
_RE_DYNAMIC_IMPORT = re.compile(r"(?<![\w$.])import\s*\(\s*[\"']([^\"']+)[\"']\s*\)")

_RE_ROUTE_TAG = re.compile(r"<\s*Route\b")
_RE_ROUTE_PATH_ATTR = re.compile(r"\bpath\s*=\s*[\"']([^\"']*)[\"']")
_RE_ROUTE_OBJ_PATH = re.compile(r"\bpath\s*:\s*[\"']([^\"']*)[\"']")
_RE_ROUTE_COMPONENT_ATTR = re.compile(r"\b(?:component|Component)\s*=\s*\{?\s*([A-Z][\w$.]*)")
_RE_PY_ROUTE = re.compile(r"\b(?:path|re_path|url)\s*\(\s*r?[\"']([^\"']+)[\"']\s*,\s*([\w.]+)")
_RE_OBJECT_ROUTE = re.compile(
    r"\{\s*(?:path|pathname)\s*:\s*[\"']([^\"']+)[\"'][^{}]{0,320}\}", re.S
)

_BOOTSTRAP_EVIDENCE = (
    ("react-dom", re.compile(r"\bcreateRoot\s*\(|\bhydrateRoot\s*\(|\bReactDOM\.render\s*\(")),
    ("vue", re.compile(r"\bcreateApp\s*\(|\b\.mount\s*\(")),
    ("angular", re.compile(r"\bplatformBrowserDynamic\s*\(|\bbootstrapApplication\s*\(")),
    ("dotnet-host", re.compile(
        r"\bWebApplication\.CreateBuilder|\bHostBuilder\b|"
        r"\bApplicationConfiguration\.Initialize|"
        r"\bstatic\s+(?:async\s+)?(?:void|Task)\s+Main\s*\(")),
    ("python-main", re.compile(
        r"if\s+__name__\s*==\s*[\"']__main__[\"']|^\s*def\s+main\s*\(", re.M)),
)

_ROUTER_HINTS = (
    ("react-router-dom", "react-router"),
    ("react-router", "react-router"),
    ("@tanstack/react-router", "tanstack-router"),
    ("@angular/router", "angular-router"),
    ("vue-router", "vue-router"),
    ("next/navigation", "next"),
    ("next/router", "next"),
    ("expo-router", "expo-router"),
    ("wouter", "wouter"),
)

_FILE_ROUTE_DIR = re.compile(r"(?:^|/)pages/(?:.*/)?[^/]+\.(?:tsx|jsx|ts|js|vue)$")


# ---------------------------------------------------------------------------
# utilities
# ---------------------------------------------------------------------------
def _posix(value):
    return re.sub(r"^(?:\./)+", "", str(value or "").replace("\\", "/"))


def _suffix(path):
    return PurePosixPath(path).suffix.lower()


def _dirname(path):
    text = _posix(path)
    return text.rsplit("/", 1)[0] if "/" in text else ""


def _terms(value):
    text = str(value or "")
    for pattern, replacement in _RE_CAMEL:
        text = pattern.sub(replacement, text)
    return {word.lower() for word in _RE_WORD.findall(text) if len(word) > 2}


def _component_like(name):
    """Exported-identifier convention: PascalCase, not a SCREAMING_CONSTANT."""
    return (bool(name) and len(name) > 1 and name[0].isupper()
            and "_" not in name and any(char.islower() for char in name))


def _line_text(text, line_starts, line_no):
    if line_no < 1 or line_no > len(line_starts):
        return ""
    start = line_starts[line_no - 1]
    end = text.find("\n", start)
    return text[start:end if end >= 0 else len(text)]


def _settings(cfg):
    out = dict(DEFAULTS)
    raw = {}
    if isinstance(cfg, dict) and isinstance(cfg.get("reachability"), dict):
        raw = cfg["reachability"]
    if raw.get("enabled") is False:
        out["enabled"] = False
    if raw.get("scan_tests") is False:
        out["scan_tests"] = False
    for key in ("max_scan_files", "max_scan_bytes", "shared_min_importers",
                "max_active_components", "max_inactive_candidates",
                "max_shared_dependencies", "max_lazy", "max_route_registrations",
                "max_retired"):
        value = raw.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            out[key] = value
    for key in ("test_path_markers", "entry_stems", "duplicate_suffixes"):
        value = raw.get(key)
        if isinstance(value, (list, tuple)) and value and all(isinstance(v, str) for v in value):
            out[key] = [str(v).lower() for v in value]
    value = raw.get("duplicate_similarity")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < float(value) <= 1:
        out["duplicate_similarity"] = float(value)
    return out


def _empty(limitation, extra_limitations=()):
    limitations = [str(limitation)] if limitation else []
    limitations.extend(str(item) for item in extra_limitations if item)
    return {
        "schema": SCHEMA,
        "evidence_tier": EVIDENCE_TIER,
        "runtime_proven": RUNTIME_PROVEN,
        "entry_points": [],
        "route_registrations": [],
        "active_components": [],
        "inactive_candidates": [],
        "lazy_loaded": [],
        "test_only": [],
        "retired_or_duplicate": [],
        "shared_dependencies": [],
        "summary": {"files": 0, "scanned": 0, "reachable": 0},
        "limitations": limitations,
    }


def _is_test_path(path, meta, settings):
    if isinstance(meta, dict) and str(meta.get("kind") or "") == "test":
        return True
    lower = _posix(path).lower()
    markers = set(settings.get("test_path_markers") or ())
    parts = lower.split("/")
    if markers & set(parts[:-1]):
        return True
    name = parts[-1]
    stem = PurePosixPath(name).stem
    if re.search(r"(?:^|[._-])(?:test|spec)(?:[._-]|$)", name, re.I):
        return True
    return bool(re.search(r"\.(?:test|spec)\.[a-z0-9]+$", stem))


def _bindings_from_text(text):
    """Parse ``import`` clauses, including multi-line named imports.

    Anchoring on ``from "..."`` and looking back for the nearest ``import`` is
    linear, whereas a lazy clause quantifier backtracks badly on large files.
    """
    if "import" not in text:
        return []
    bindings = []
    for match in _RE_FROM_SPEC.finditer(text):
        window = text[max(0, match.start() - 640):match.start()]
        heads = list(_RE_IMPORT_KEYWORD.finditer(window))
        if not heads:
            continue
        clause = window[heads[-1].end():]
        if ";" in clause or "export" in clause or "require" in clause:
            continue
        if '"' in clause or "'" in clause or "`" in clause:
            continue
        clause = " ".join(clause.split())
        type_only_clause = bool(re.match(r"type\b", clause))
        pairs = []
        named = re.search(r"\{([^}]*)\}", clause)
        if named:
            for item in named.group(1).split(","):
                item = item.strip()
                if not item:
                    continue
                item_type_only = type_only_clause or item.startswith("type ")
                if item.startswith("type "):
                    item = item[5:].strip()
                parts = re.split(r"\s+as\s+", item)
                exported = parts[0].strip()
                local = parts[-1].strip()
                if not exported or not local:
                    continue
                pairs.append({"exported": exported, "local": local, "type_only": item_type_only})
        default = re.match(r"([A-Za-z_$][\w$]*)\s*(?:,|$)", clause)
        if default and not type_only_clause:
            pairs.append({"exported": "default", "local": default.group(1), "type_only": False})
        namespace = re.search(r"\*\s+as\s+([A-Za-z_$][\w$]*)", clause)
        if namespace:
            pairs.append({"exported": "*", "local": namespace.group(1), "type_only": type_only_clause})
        if pairs:
            bindings.append({"source": match.group(1), "pairs": pairs})
    for match in _RE_IMPORT_SIDE_EFFECT.finditer(text):
        bindings.append({"source": match.group("source"),
                         "pairs": [{"exported": "*", "local": "", "type_only": False}]})
    return bindings


# ---------------------------------------------------------------------------
# source scanning
# ---------------------------------------------------------------------------
def _condition_before(text, line_starts, line_no, line, col):
    """Best-effort static guard text for a JSX site on ``line``."""
    pre = line[:col]
    brace = pre.rfind("{")
    if brace >= 0:
        segment = pre[brace + 1:]
        for operator, kind in (("?", "ternary"), ("&&", "logical-and"), ("||", "logical-or")):
            index = segment.rfind(operator)
            if index > 0 and segment[:index].strip():
                condition = segment[:index].strip().strip("(").strip()
                if condition:
                    return True, condition, kind
    inline_if = re.search(r"\bif\s*\(([^()]*)\)[^{;]*\breturn\s*$", pre)
    if inline_if:
        return True, inline_if.group(1).strip(), "inline-if"
    trimmed = pre.strip()
    for operator in ("&&", "&& ("):
        if trimmed.endswith(operator):
            return True, trimmed[: -len(operator)].strip().strip("(").strip(), "same-line-and"
    for back in range(1, 4):
        previous = _line_text(text, line_starts, line_no - back)
        if not previous.strip():
            continue
        stripped = previous.strip()
        for operator in ("&&", "&& ("):
            if stripped.endswith(operator):
                return (True, stripped[: -len(operator)].strip().strip("(").strip(),
                        "previous-line-and")
        guard = re.search(r"\bif\s*\((.+)\)\s*\{?\s*$", stripped)
        if guard:
            return True, guard.group(1).strip(), "previous-line-if"
        break
    return False, "", "none"


def _route_tags(text, line_starts):
    routes = []
    for match in _RE_ROUTE_TAG.finditer(text):
        start = match.start()
        depth = 0
        index = match.end()
        end = None
        limit = min(len(text), start + 2000)
        while index < limit:
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth = max(0, depth - 1)
            elif char == ">" and depth == 0:
                end = index
                break
            index += 1
        if end is None:
            continue
        body = text[start:end + 1]
        path_match = _RE_ROUTE_PATH_ATTR.search(body) or _RE_ROUTE_OBJ_PATH.search(body)
        components = [name for name in re.findall(r"<\s*([A-Z][\w$]*)", body)
                      if name not in {"Route", "Fragment"}]
        component = components[-1] if components else None
        explicit = _RE_ROUTE_COMPONENT_ATTR.search(body)
        if explicit:
            component = explicit.group(1).split(".")[-1]
        routes.append({
            "route": path_match.group(1) if path_match else "",
            "component": component,
            "line": bisect.bisect_right(line_starts, start),
            "framework_hint": "jsx-route",
            "snippet": body[:160],
        })
        if len(routes) >= 200:
            break
    return routes


def _object_routes(text, line_starts):
    if "path:" not in text and "pathname:" not in text:
        return []
    routes = []
    for match in _RE_OBJECT_ROUTE.finditer(text):
        body = match.group(0)
        components = re.findall(r"<\s*([A-Z][\w$]*)", body)
        if not components:
            components = re.findall(
                r"\b(?:element|Component|component)\s*:\s*([A-Z][\w$]*)", body)
        routes.append({
            "route": match.group(1),
            "component": components[-1] if components else None,
            "line": bisect.bisect_right(line_starts, match.start()),
            "framework_hint": "object-route-map",
            "snippet": body[:160],
        })
        if len(routes) >= 100:
            break
    return routes


def _scan_source(text, tests_only=False):
    """Extract exports, JSX render positions, lazy loaders, re-exports and routes.

    ``tests_only`` skips everything a verification file cannot contribute to
    production reachability (exports, routes, bootstrap, lazy loaders): only the
    imports and JSX render sites matter for test-only classification.
    """
    info = {
        "exports": [],
        "default_export": None,
        "render_positions": {},
        "lazy": [],
        "reexports": [],
        "reexport_map": [],
        "routes": [],
        "bootstrap": [],
        "has_jsx": False,
        "line_starts": [0] + [match.end() for match in re.finditer(r"\n", text)],
    }
    line_starts = info["line_starts"]

    def line_of(position):
        return bisect.bisect_right(line_starts, position)

    if not tests_only:
        exports = []

        def add_export(name):
            if name and name not in exports:
                exports.append(name)

        if "export" in text:
            for match in _RE_EXPORT_DECL.finditer(text):
                add_export(match.group(1))
            default_named = _RE_EXPORT_DEFAULT_NAMED.search(text)
            if default_named:
                info["default_export"] = default_named.group(1)
                add_export(default_named.group(1))
            if "default" in text and re.search(r"\bexport\s+default\s+(?:function|class)\b", text):
                info["default_export"] = info["default_export"] or "default"
            for match in _RE_EXPORT_LIST.finditer(text):
                source = match.group(2)
                for item in match.group(1).split(","):
                    name = re.sub(r"^\s*type\s+", "", item.strip())
                    if not name:
                        continue
                    parts = [part.strip() for part in re.split(r"\s+as\s+", name)]
                    original = parts[0]
                    name = parts[-1]
                    if name and name != "default":
                        add_export(name)
                    if source and name:
                        # ``export { X } from "./Y"`` / ``export { X as Z } from "./Y"``
                        info["reexport_map"].append(
                            {"exported": name, "imported": original, "source": source})
                if source and source not in info["reexports"]:
                    info["reexports"].append(source)
            if "from" in text:
                for match in _RE_EXPORT_STAR.finditer(text):
                    if match.group(1):
                        add_export(match.group(1))
                    info["reexport_map"].append({
                        "exported": match.group(1) or "*", "imported": "*",
                        "source": match.group(2)})
                    if match.group(2) not in info["reexports"]:
                        info["reexports"].append(match.group(2))
                for match in _RE_REEXPORT_SPECIFIER.finditer(text):
                    if match.group(1) not in info["reexports"]:
                        info["reexports"].append(match.group(1))
        for match in _RE_PY_EXPORT.finditer(text):
            add_export(match.group(1))
        for match in _RE_CS_EXPORT.finditer(text):
            add_export(match.group(1))
        info["exports"] = exports

    if "<" in text:
        sites = 0
        for match in _RE_JSX_TAG.finditer(text):
            position = match.start()
            if position and (text[position - 1].isalnum() or text[position - 1] in "_$)]"):
                # Generic/type argument (``Foo<Bar>``) or a closing tag.
                continue
            tag = match.group(1)
            bucket = info["render_positions"].get(tag)
            if bucket is not None and len(bucket) >= 3:
                continue
            info["render_positions"].setdefault(tag, []).append(position)
            sites += 1
            if sites >= 900:
                break
        info["has_jsx"] = any(_component_like(tag) for tag in info["render_positions"]) or bool(
            _RE_HTML_TAG.search(text))

    if not tests_only and ("lazy(" in text or "import(" in text or "dynamic(" in text
                           or "defineAsyncComponent(" in text or "loadable(" in text):
        lazy_spans = []
        for match in _RE_LAZY.finditer(text):
            exported = None
            tail = text[match.end():match.end() + 320]
            export_match = _RE_LAZY_EXPORT.search(tail)
            if export_match:
                exported = export_match.group(1)
            info["lazy"].append({
                "loader": re.sub(r"\s+", "", match.group(2)),
                "specifier": match.group(3),
                "local": match.group(1),
                "exported": exported,
                "line": line_of(match.start()),
            })
            lazy_spans.append((match.start(), match.end() + 320))
        for match in _RE_DYNAMIC_IMPORT.finditer(text):
            if any(start <= match.start() <= end for start, end in lazy_spans):
                continue
            info["lazy"].append({
                "loader": "dynamic-import",
                "specifier": match.group(1),
                "local": None,
                "exported": None,
                "line": line_of(match.start()),
            })

    if not tests_only:
        if "<Route" in text:
            info["routes"].extend(_route_tags(text, line_starts))
        if "path:" in text or "pathname:" in text:
            info["routes"].extend(_object_routes(text, line_starts))
        if "path(" in text or "re_path(" in text or "url(" in text:
            for match in _RE_PY_ROUTE.finditer(text):
                info["routes"].append({
                    "route": match.group(1),
                    "component": match.group(2).split(".")[-1],
                    "line": line_of(match.start()),
                    "framework_hint": "python-url-pattern",
                    "snippet": match.group(0)[:160],
                })
        bootstrap_markers = ("createRoot", "hydrateRoot", "ReactDOM.render", "createApp",
                             ".mount(", "platformBrowserDynamic", "bootstrapApplication",
                             "CreateBuilder", "HostBuilder", "ApplicationConfiguration",
                             "__main__", "def main(")
        if any(marker in text for marker in bootstrap_markers):
            for framework, pattern in _BOOTSTRAP_EVIDENCE:
                match = pattern.search(text)
                if match:
                    info["bootstrap"].append({
                        "framework": framework,
                        "line": line_of(match.start()),
                        "evidence": match.group(0).strip()[:120],
                    })
    return info


def _read_text(root, rel, max_bytes):
    try:
        with open(root / rel, "rb") as handle:
            raw = handle.read(max_bytes + 1)
    except (OSError, ValueError):
        return None, False
    truncated = len(raw) > max_bytes
    return raw[:max_bytes].decode("utf-8", errors="replace"), truncated


# ---------------------------------------------------------------------------
# main entry point
# ---------------------------------------------------------------------------
def production_reachability(root, files, edges, cfg=None):
    """Return static production-reachability evidence for an indexed repository.

    Parameters
    ----------
    root : str | os.PathLike | None
        Project root used to read source text. ``None`` or a missing directory
        degrades to index-only analysis and records a limitation.
    files : iterable[dict]
        Indexed file records (``path``, ``kind``, ``imports``,
        ``import_bindings``, ``routes``, ``endpoints`` ...).
    edges : iterable[dict]
        Graph edges (``from``, ``to``, ``relation``, ``confidence``,
        ``evidence`` ...). Heuristic and semantic edges are both accepted.
    cfg : dict | None
        Engine configuration. ``cfg["reachability"]`` may override
        :data:`DEFAULTS`; ``cfg["typescript_aliases"]`` drives specifier
        resolution.

    Returns
    -------
    dict
        ``schema`` is ``upi-reachability/1``; every list is deterministically
        ordered. Buckets:

        ``entry_points``         ``{path, symbol, kind, evidence}``
        ``route_registrations``  ``{path, line, route, component, target, framework, evidence}``
        ``active_components``    ``{path, reason, via, rendered_by, conditional, lazy, ...}``
        ``inactive_candidates``  ``{scope, path, symbol?, reason, effect, evidence}``
        ``lazy_loaded``          ``{path, target, specifier, loader, line}``
        ``test_only``            ``{scope, path, symbol?, test_files, evidence}``
        ``retired_or_duplicate`` ``{scope, path, symbol?, reason, evidence, ...}``
        ``shared_dependencies``  ``{path, importers, importer_count, reason, ...}``

        ``runtime_proven`` is always ``False``; ``limitations`` says why.
    """
    settings = _settings(cfg)
    try:
        if not settings.get("enabled", True):
            return _empty("reachability analysis disabled by configuration "
                          "(reachability.enabled=false)")
        return _analyse(root, files, edges, cfg, settings)
    except Exception as exc:  # never break a route
        return _empty(f"reachability analysis failed: {type(exc).__name__}: {exc}")


def _analyse(root, files, edges, cfg, settings):
    limitations = []
    root_path = None
    if root is not None:
        try:
            candidate = root if hasattr(root, "joinpath") else Path(root)
            if candidate.is_dir():
                root_path = candidate
        except (OSError, ValueError, TypeError):
            root_path = None
    if root_path is None:
        limitations.append(
            "source content unavailable: entry-point, render, conditional and "
            "lazy evidence is limited to index metadata"
        )

    metas = {}
    for item in files or []:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        if isinstance(path, str) and path.strip():
            metas[_posix(path)] = item
    if not metas:
        return _empty("no indexed files supplied; production reachability needs an index")

    indexed = set(metas)
    aliases = {}
    if isinstance(cfg, dict) and isinstance(cfg.get("typescript_aliases"), dict):
        aliases = {str(key): str(value) for key, value in cfg["typescript_aliases"].items()
                   if key and value}
    tests = {path for path, meta in metas.items() if _is_test_path(path, meta, settings)}

    # ---------------------------------------------------------------- scan
    scan_candidates = []
    for path in metas:
        suffix = _suffix(path)
        if suffix not in SOURCE_SUFFIXES:
            continue
        is_test = path in tests
        if is_test and not settings.get("scan_tests", True):
            continue
        stem = PurePosixPath(path).stem.lower()
        if is_test:
            priority = 4
        elif stem in set(settings["entry_stems"]):
            priority = 0
        elif re.search(r"(?:^|[/._-])(?:route|routes|router|routing|nav|navigation)", path.lower()):
            priority = 1
        elif suffix in UI_SUFFIXES:
            priority = 2
        else:
            priority = 3
        scan_candidates.append((priority, len(path), path))
    scan_candidates.sort()

    infos = {}
    texts = {}
    truncated = []
    skipped_for_cap = 0
    for index, (_priority, _length, path) in enumerate(scan_candidates):
        if index >= settings["max_scan_files"]:
            skipped_for_cap += 1
            continue
        if root_path is None:
            break
        text, was_truncated = _read_text(root_path, path, settings["max_scan_bytes"])
        if text is None:
            continue
        if was_truncated:
            truncated.append(path)
        texts[path] = text
        infos[path] = _scan_source(text, tests_only=path in tests)
    if skipped_for_cap:
        limitations.append(
            f"source scan capped at {settings['max_scan_files']} files; "
            f"{skipped_for_cap} file(s) were not scanned and are classified from "
            "index edges only")
    if truncated:
        limitations.append(
            f"{len(truncated)} file(s) exceeded the per-file scan cap "
            f"({settings['max_scan_bytes']} bytes); evidence after the cap is absent")
    if root_path is not None and not infos:
        limitations.append("no source file could be read; analysis fell back to index edges")

    def info_for(path):
        return infos.get(path) or {}

    # Specifier resolution is cached per (importer, specifier); it is called for
    # every binding, lazy loader and re-export.
    resolve_cache = {}

    def resolve(specifier, importer):
        key = (importer, str(specifier or ""))
        if key in resolve_cache:
            return resolve_cache[key]
        resolve_cache[key] = _resolve_spec(specifier, importer, indexed, aliases)
        return resolve_cache[key]

    def bindings_for(path):
        text = texts.get(path)
        if text is not None:
            return _bindings_from_text(text)
        meta = metas.get(path) or {}
        raw = meta.get("import_bindings")
        converted = []
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, dict) or not isinstance(item.get("source"), str):
                    continue
                pairs = []
                for name in item.get("names") or []:
                    name = str(name).strip()
                    type_only = name.lower().startswith("type ")
                    if type_only:
                        name = name[5:].strip()
                    if name:
                        pairs.append({"exported": name, "local": name, "type_only": type_only})
                if pairs:
                    converted.append({"source": item["source"], "pairs": pairs})
        return converted

    def exported_name(path, exported):
        if exported in {"default", "*"}:
            default = info_for(path).get("default_export")
            return default if default and default != "default" else exported
        return exported

    def usages(path):
        """Resolved import usages: one record per (target, local, usage)."""
        info = info_for(path)
        render_positions = info.get("render_positions", {})
        text = texts.get(path)
        call_targets = None

        def called(local):
            """Is an imported local used as a call/member target in this file?"""
            nonlocal call_targets
            if not local or text is None:
                return False
            if call_targets is None:
                call_targets = {match.group(1) for match in _RE_CALL_TARGET.finditer(text)}
            return local in call_targets

        found = {}

        def add(target, local, exported, usage, source, type_only=False):
            key = (target, local, usage)
            found[key] = {
                "target": target,
                "local": local,
                "exported": exported_name(target, exported),
                "usage": usage,
                "type_only": bool(type_only),
                "source": source,
            }

        for binding in bindings_for(path):
            target = resolve(binding["source"], path)
            if not target or target == path:
                continue
            for pair in binding["pairs"]:
                local = pair.get("local") or pair.get("exported") or ""
                exported = pair.get("exported") or local
                if pair.get("type_only"):
                    add(target, local, exported, "type", binding["source"], True)
                elif exported == "*" and local and local in render_positions:
                    add(target, local, exported, "render", binding["source"])
                elif local and local in render_positions:
                    add(target, local, exported, "render", binding["source"])
                elif local and called(local):
                    add(target, local, exported, "call", binding["source"])
                else:
                    add(target, local, exported, "import", binding["source"])
        for lazy in info.get("lazy", []):
            target = resolve(lazy["specifier"], path)
            if not target or target == path:
                continue
            local = lazy.get("local") or ""
            exported = lazy.get("exported") or ("default" if lazy.get("loader") != "dynamic-import"
                                                else "")
            lookup = local or exported
            if not lookup:
                continue
            if lookup in render_positions:
                usage = "render"
            elif called(lookup):
                usage = "call"
            else:
                usage = "lazy"
            add(target, lookup, exported or lookup, usage, lazy["specifier"], False)
        for specifier in info.get("reexports", []):
            target = resolve(specifier, path)
            if target and target != path:
                add(target, "*", "*", "reexport", specifier)
        return [found[key] for key in sorted(found, key=lambda k: (k[0], k[1], k[2]))]

    usage_cache = {path: usages(path) for path in sorted(infos)}

    # Barrel propagation: ``export { X } from "./Y"`` hides the defining module
    # from the render site, so a render of a re-exported symbol is attributed to
    # the module that declares it as well.
    barrel_records = []
    for path in sorted(usage_cache):
        for item in usage_cache[path]:
            if item["usage"] != "render" or item["type_only"]:
                continue
            mapping = info_for(item["target"]).get("reexport_map") or []
            wanted = item["exported"]
            for entry in mapping:
                if entry.get("exported") not in {wanted, "*"}:
                    continue
                defined = resolve(entry.get("source"), item["target"])
                if not defined or defined == item["target"]:
                    continue
                local = entry.get("imported") or item["local"]
                barrel_records.append((path, {
                    "target": defined,
                    "local": local if local and local != "*" else item["local"],
                    "exported": local if local and local != "*" else item["exported"],
                    "usage": "render",
                    "type_only": False,
                    "source": f"{item['target']} (re-export)",
                }))
    for path, record in barrel_records:
        bucket = usage_cache.setdefault(path, [])
        if not any(item["target"] == record["target"]
                   and item["local"] == record["local"]
                   and item["usage"] == "render" for item in bucket):
            bucket.append(record)

    # Render sites are computed lazily: only imported identifiers that are also
    # rendered need guard analysis.
    site_cache = {}

    def render_site(path, tag):
        key = (path, tag)
        if key in site_cache:
            return site_cache[key]
        info = info_for(path)
        text = texts.get(path)
        positions = (info.get("render_positions") or {}).get(tag) or []
        if not positions or text is None:
            result = {"line": None, "conditional": False, "condition": "",
                      "condition_kind": "unknown"}
        else:
            starts = info["line_starts"]
            position = positions[0]
            line_no = bisect.bisect_right(starts, position)
            line = _line_text(text, starts, line_no)
            col = position - starts[line_no - 1]
            conditional, condition, kind = _condition_before(text, starts, line_no, line, col)
            result = {"line": line_no, "conditional": conditional,
                      "condition": condition[:120], "condition_kind": kind}
        site_cache[key] = result
        return result

    # ------------------------------------------------------------- entries
    entry_points = []
    entry_paths = set()

    def add_entry(path, symbol, kind, evidence, extra=None):
        if not path or path in tests:
            return
        key = (path, kind, symbol or "")
        for existing in entry_points:
            if (existing["path"], existing["kind"], existing["symbol"] or "") == key:
                return
        record = {"path": path, "symbol": symbol or "", "kind": kind,
                  "evidence": evidence, "evidence_tier": EVIDENCE_TIER}
        if extra:
            record.update(extra)
        entry_points.append(record)
        entry_paths.add(path)

    for path in sorted(infos):
        info = infos[path]
        meta = metas.get(path) or {}
        stem = PurePosixPath(path).stem.lower()
        bootstrap = info.get("bootstrap") or []
        if bootstrap:
            add_entry(path, stem, "bootstrap",
                      f"{bootstrap[0]['framework']}: {bootstrap[0]['evidence']} "
                      f"(line {bootstrap[0]['line']})")
        if info.get("routes"):
            add_entry(path, None, "route-registry",
                      f"{len(info['routes'])} route registration(s) matched source patterns")
        endpoints = meta.get("endpoints")
        if isinstance(endpoints, list) and endpoints:
            methods = sorted({str(item.get("method") or "") for item in endpoints
                              if isinstance(item, dict)})
            add_entry(path, None, "http-entry",
                      "attribute-route declaration(s) "
                      f"({', '.join(m for m in methods if m) or 'route'})")
        if root_path is None and stem in set(settings["entry_stems"]):
            add_entry(path, stem, "bootstrap",
                      "entry-point file name (content unavailable; unconfirmed)")
        if _FILE_ROUTE_DIR.search(path.lower()) and _suffix(path) in UI_SUFFIXES:
            add_entry(path, PurePosixPath(path).stem, "file-route",
                      "file-based routing directory (pages/)")

    # ------------------------------------------------------- route records
    route_registrations = []
    for path in sorted(infos):
        if path in tests:
            # Test-local route tables describe fixtures, never production routes.
            continue
        info = infos[path]
        if not info.get("routes"):
            continue
        meta = metas.get(path) or {}
        imports = meta.get("imports") if isinstance(meta.get("imports"), list) else []
        framework = "generic"
        for prefix, label in _ROUTER_HINTS:
            if any(str(item).startswith(prefix) for item in imports):
                framework = label
                break
        if any(route.get("framework_hint") == "python-url-pattern" for route in info["routes"]):
            framework = "python-url-pattern"
        by_local = {}
        for binding in bindings_for(path):
            target = resolve(binding["source"], path)
            if not target:
                continue
            for pair in binding["pairs"]:
                for name in (pair.get("local"), pair.get("exported")):
                    if name and name not in {"*", "default"}:
                        by_local.setdefault(name, target)
        # A route element may be a lazily loaded local rather than an import.
        for lazy in info.get("lazy", []):
            local = lazy.get("local") or ""
            target = resolve(lazy["specifier"], path)
            if local and target:
                by_local.setdefault(local, target)
        for route in info["routes"]:
            component = route.get("component")
            target = by_local.get(component) if component else None
            route_registrations.append({
                "path": path,
                "line": route.get("line"),
                "route": route.get("route") or "",
                "component": component or "",
                "target": target or "",
                "framework": (route.get("framework_hint") if route.get("framework_hint")
                              in {"python-url-pattern", "object-route-map"} else framework),
                "evidence": (route.get("snippet") or "").strip(),
                "evidence_tier": EVIDENCE_TIER,
            })
            if target:
                add_entry(target, component, "route-target",
                          f"{path}:{route.get('line')} route '{route.get('route')}' "
                          f"renders {component}", {"registry": path})
    route_registrations.sort(key=lambda item: (item["path"], item["line"] or 0, item["route"]))
    route_registrations = route_registrations[: settings["max_route_registrations"]]

    # --------------------------------------------------- reachability graph
    clean_edges = []
    for edge in edges or []:
        if not isinstance(edge, dict):
            continue
        source, target, relation = edge.get("from"), edge.get("to"), edge.get("relation")
        if not isinstance(source, str) or not isinstance(target, str) or not isinstance(relation, str):
            continue
        source, target = _posix(source), _posix(target)
        if source == target or source not in indexed or target not in indexed:
            continue
        clean_edges.append({
            "from": source, "to": target, "relation": relation,
            "confidence": str(edge.get("confidence") or ""),
            "evidence": str(edge.get("evidence") or ""),
        })
    clean_edges.sort(key=lambda item: (item["from"], item["to"], item["relation"], item["evidence"]))

    adjacency = {}

    def link(source, target, relation, evidence, confidence="statically-extracted"):
        if target in tests or source == target:
            return
        adjacency.setdefault(source, []).append({
            "from": source, "to": target, "relation": relation,
            "evidence": evidence, "confidence": confidence,
        })

    # A file imported only through ``import type`` has no runtime dependency.
    value_targets = {(path, item["target"]) for path in usage_cache for item in usage_cache[path]
                     if not item["type_only"]}

    for edge in clean_edges:
        if edge["relation"] not in PRODUCTION_RELATIONS or edge["to"] in tests:
            continue
        if edge["relation"] == "IMPORTS" and edge["from"] in infos:
            same_target = [item for item in usage_cache.get(edge["from"], [])
                           if item["target"] == edge["to"]]
            if same_target and (edge["from"], edge["to"]) not in value_targets:
                continue
        link(edge["from"], edge["to"], edge["relation"],
             edge["evidence"], edge["confidence"] or "statically-extracted")

    for path in sorted(usage_cache):
        if path in tests:
            continue
        for item in usage_cache[path]:
            if item["type_only"]:
                continue
            relation = {"render": "RENDERS_COMPONENT", "reexport": "RE_EXPORTS"}.get(
                item["usage"], "IMPORTS")
            if item["usage"] == "render":
                evidence = f"jsx render <{item['local']}>"
            elif item["usage"] == "reexport":
                evidence = "re-export " + item["source"]
            else:
                evidence = "import " + item["source"]
            link(path, item["target"], relation, evidence, "source-binding")

    for path in sorted(infos):
        if path in tests:
            continue
        for lazy in infos[path].get("lazy", []):
            target = resolve(lazy["specifier"], path)
            if target:
                link(path, target, "LAZY_IMPORT",
                     f"{lazy['loader']} import('{lazy['specifier']}') line {lazy['line']}",
                     "source-binding")

    for source in adjacency:
        adjacency[source].sort(key=lambda item: (item["relation"], item["to"], item["evidence"]))

    # Fallback entry points: import-graph roots when no bootstrap/registry exists.
    explicit_entries = {item["path"] for item in entry_points
                        if item["kind"] in {"bootstrap", "route-registry", "file-route", "http-entry"}}
    if not explicit_entries:
        incoming_paths = {edge["to"] for edge in clean_edges
                          if edge["relation"] in PRODUCTION_RELATIONS and edge["from"] not in tests}
        roots = [path for path in sorted(metas)
                 if path not in tests and path not in incoming_paths
                 and path in infos and adjacency.get(path)]
        for path in roots[:20]:
            add_entry(path, PurePosixPath(path).stem, "import-root",
                      "no bootstrap or route registry detected; treated as an import-graph root")
        limitations.append(
            "no bootstrap module or route registry was detected; entry points were "
            "inferred from import-graph roots and are unconfirmed")

    entry_points.sort(key=lambda item: (item["kind"], item["path"], item["symbol"]))
    if not entry_points:
        limitations.append("no entry point could be identified; active/inactive "
                           "classification is unavailable for this index")

    # BFS over production adjacency.
    chains = {}
    depth = {}
    queue = []
    for entry in entry_points:
        path = entry["path"]
        if path in chains:
            continue
        chains[path] = [{
            "from": None, "to": path, "relation": "ENTRY_POINT",
            "evidence": entry["kind"], "confidence": EVIDENCE_TIER,
        }]
        depth[path] = 0
        queue.append(path)
    head = 0
    while head < len(queue):
        current = queue[head]
        head += 1
        if depth.get(current, 0) >= 24:
            continue
        for step in adjacency.get(current, []):
            target = step["to"]
            if target in chains:
                continue
            chain = chains[current][-8:] + [step]
            chains[target] = chain
            depth[target] = depth[current] + 1
            queue.append(target)
    reachable = {path for path in chains if path not in tests}

    # --------------------------------------------------- render/import maps
    importer_usage = {}
    render_parents = {}
    for path in sorted(usage_cache):
        for item in usage_cache[path]:
            importer_usage.setdefault(item["target"], {}).setdefault(path, []).append(item)
            if item["usage"] != "render" or path in tests:
                continue
            site = render_site(path, item["local"])
            render_parents.setdefault(item["target"], []).append({
                "path": path,
                "symbol": item["local"],
                "exported": item["exported"],
                "line": site.get("line"),
                "conditional": bool(site.get("conditional")),
                "condition": site.get("condition") or "",
                "condition_kind": site.get("condition_kind") or "none",
                "lazy": item["usage"] == "lazy" or any(
                    lazy.get("local") == item["local"] and
                    resolve(lazy["specifier"], path) == item["target"]
                    for lazy in info_for(path).get("lazy", [])),
            })
    for entry in entry_points:
        if entry["kind"] != "route-target":
            continue
        render_parents.setdefault(entry["path"], []).append({
            "path": entry.get("registry") or "",
            "symbol": entry["symbol"],
            "exported": entry["symbol"],
            "line": None,
            "conditional": False,
            "condition": "",
            "condition_kind": "route-element",
            "lazy": False,
        })
    for target in render_parents:
        render_parents[target].sort(key=lambda item: (item["path"], item["line"] or 0, item["symbol"]))

    namespace_render = set()
    for path in sorted(usage_cache):
        if path in tests:
            continue
        for item in usage_cache[path]:
            if item["usage"] == "render" and item["exported"] in {"*", ""}:
                namespace_render.add(item["target"])

    exports_of = {path: info_for(path).get("exports", []) for path in infos}

    def ui_like(path):
        if _suffix(path) in UI_SUFFIXES:
            return True
        if str((metas.get(path) or {}).get("kind") or "") == "ui":
            return True
        # TypeScript forbids JSX in ``.ts``; only plain-JavaScript extensions are
        # allowed to look like a component module without a UI suffix.
        if _suffix(path) in {".js", ".mjs", ".cjs"}:
            return bool(info_for(path).get("has_jsx"))
        return False

    def rendered_exports(path):
        names = set()
        for importer, items in importer_usage.get(path, {}).items():
            if importer in tests or importer not in reachable:
                continue
            names.update(item["exported"] for item in items if item["usage"] == "render")
        if path in namespace_render:
            names.update(name for name in exports_of.get(path, []) if _component_like(name))
        names.discard("default")
        return sorted(names)

    def unrendered_component_exports(path):
        if not ui_like(path):
            return []
        rendered = set(rendered_exports(path))
        own_tags = set(info_for(path).get("render_positions") or {})
        return sorted(name for name in exports_of.get(path, [])
                      if _component_like(name) and name not in rendered
                      and name not in own_tags)

    rendered_cache = {}

    def rendered_exports_cached(path):
        if path not in rendered_cache:
            rendered_cache[path] = rendered_exports(path)
        return rendered_cache[path]

    # --------------------------------------------------- active components
    active_components = []
    active_paths = set()
    entry_kind_by_path = {item["path"]: item["kind"] for item in entry_points}

    candidates = set(render_parents) | entry_paths
    for path in sorted(candidates):
        if path in tests or path not in indexed:
            continue
        parents = [item for item in render_parents.get(path, []) if item["path"] not in tests]
        is_entry = path in entry_paths
        if not parents and not is_entry:
            continue
        if parents and path not in reachable:
            continue
        if is_entry and path not in reachable:
            reachable.add(path)
            chains.setdefault(path, [{"from": None, "to": path, "relation": "ENTRY_POINT",
                                      "evidence": entry_kind_by_path.get(path, ""),
                                      "confidence": EVIDENCE_TIER}])
        exported = exports_of.get(path, [])
        if not parents and not ui_like(path):
            continue
        conditions = sorted({item["condition"] for item in parents if item["condition"]})
        lazy = any(item["lazy"] for item in parents)
        conditional = any(item["conditional"] for item in parents)
        reason = "entry-point" if not parents else "rendered-by-active-file"
        if conditional:
            reason += "-conditionally"
        chain = list(chains.get(path) or [])
        if (parents and chain and chain[-1].get("relation") not in RENDER_RELATIONS
                and chain[-1].get("to") == parents[0]["path"]):
            parent = parents[0]
            chain.append({
                "from": parent["path"], "to": path, "relation": "RENDERS_COMPONENT",
                "evidence": f"jsx <{parent['symbol']}>" + (
                    f" guarded by {parent['condition']}" if parent["condition"] else ""),
                "confidence": EVIDENCE_TIER,
            })
        active_components.append({
            "path": path,
            "reason": reason,
            "via": chain,
            "hops": depth.get(path, 0),
            "rendered_by": parents,
            "conditional": conditional,
            "conditions": conditions[:6],
            "lazy": lazy,
            "implementation_status": (
                "rendered" if parents or entry_kind_by_path.get(path) == "route-target"
                else "dependency-only"),
            "exports_rendered": rendered_exports_cached(path),
            "exports_not_rendered": unrendered_component_exports(path),
            "entry_kind": entry_kind_by_path.get(path, ""),
            "evidence_tier": EVIDENCE_TIER,
            "runtime_proven": RUNTIME_PROVEN,
        })
        active_paths.add(path)
    active_components.sort(key=lambda item: (item["hops"], item["path"]))
    active_components = active_components[: settings["max_active_components"]]

    # ------------------------------------------------------------- lazy
    lazy_loaded = []
    lazy_external = 0
    for path in sorted(infos):
        if path in tests:
            continue
        for lazy in infos[path].get("lazy", []):
            target = resolve(lazy["specifier"], path)
            if target is None and not str(lazy["specifier"]).startswith("."):
                # Bare package specifier (``import("chart-lib")``): a third-party
                # dependency, not an application module to classify.
                lazy_external += 1
                continue
            lazy_loaded.append({
                "path": path,
                "target": target or "",
                "specifier": lazy["specifier"],
                "local": lazy.get("local") or "",
                "exported": lazy.get("exported") or "",
                "loader": lazy["loader"],
                "line": lazy["line"],
                "reachable": (target in reachable) if target else None,
                "evidence": f"{lazy['loader']}() import('{lazy['specifier']}')",
                "evidence_tier": EVIDENCE_TIER,
            })
    lazy_loaded.sort(key=lambda item: (item["path"], item["line"] or 0, item["specifier"]))
    lazy_loaded = lazy_loaded[: settings["max_lazy"]]

    # ---------------------------------------------------------- test only
    test_only = []
    test_usage = {}
    for path in sorted(infos):
        if path not in tests:
            continue
        for item in usage_cache.get(path, []):
            test_usage.setdefault(item["target"], {}).setdefault(path, []).append(item)
    for target in sorted(test_usage):
        production_parents = [importer for importer in importer_usage.get(target, {})
                              if importer not in tests]
        if production_parents:
            continue
        files = sorted(test_usage[target])
        test_only.append({
            "scope": "file",
            "path": target,
            "symbol": "",
            "test_files": files,
            "evidence": "; ".join(
                f"{item['usage']} {item['local']} from {path}"
                for path in files[:3] for item in test_usage[target][path]
            )[:400],
            "evidence_tier": EVIDENCE_TIER,
        })
    for target in sorted(indexed - tests):
        test_renderers = sorted({
            path for path, items in test_usage.get(target, {}).items()
            if any(item["usage"] == "render" for item in items)
        })
        if not test_renderers or not ui_like(target):
            continue
        rendered_in_production = set(rendered_exports_cached(target))
        own_tags = set(info_for(target).get("render_positions") or {})
        for name in exports_of.get(target, []):
            if not _component_like(name) or name in rendered_in_production:
                continue
            if name in own_tags:
                # The file renders the component itself; whether that render is
                # reachable is a file-level question, not a test-only one.
                continue
            test_only.append({
                "scope": "symbol",
                "path": target,
                "symbol": name,
                "test_files": test_renderers,
                "evidence": f"{name} is rendered only from test files: "
                            + ", ".join(test_renderers[:4]),
                "evidence_tier": EVIDENCE_TIER,
            })
    test_only.sort(key=lambda item: (item["scope"], item["path"], item["symbol"]))
    test_only = test_only[: settings["max_inactive_candidates"]]

    # ------------------------------------------------------- inactive files
    incoming_by_target = {}
    for edge in clean_edges:
        incoming_by_target.setdefault(edge["to"], []).append(edge)
    inactive_candidates = []
    for path in sorted(metas):
        if path in tests or path in reachable:
            continue
        if _suffix(path) not in SOURCE_SUFFIXES and path not in infos:
            continue
        incoming = incoming_by_target.get(path, [])
        production_incoming = [edge for edge in incoming if edge["from"] not in tests]
        type_only_incoming = [
            edge for edge in production_incoming
            if edge["relation"] == "IMPORTS" and edge["from"] in infos
            and (edge["from"], path) not in value_targets]
        compile_only = [
            edge for edge in production_incoming
            if edge["relation"] in REFERENCE_ONLY_RELATIONS or edge in type_only_incoming]
        value_incoming = [edge for edge in production_incoming if edge not in compile_only]
        if not incoming:
            reason, effect = "no-production-importer", "unreferenced"
        elif not production_incoming:
            reason, effect = "test-only-reference", "verification-only"
        elif len(compile_only) == len(production_incoming):
            if type_only_incoming:
                reason, effect = "type-only-reference", "compile-time-only"
            else:
                reason, effect = "inferred-reference-only", "name-only-evidence"
        elif value_incoming and all(edge["from"] not in reachable for edge in value_incoming):
            reason, effect = "imported-only-by-unreachable-files", "unreachable"
        else:
            reason, effect = "unreachable-from-entry", "unreachable"
        inactive_candidates.append({
            "scope": "file",
            "path": path,
            "symbol": "",
            "reason": reason,
            "effect": effect,
            "evidence": "; ".join(
                f"{edge['from']} --{edge['relation']}--> {path} ({edge['evidence']})"
                for edge in (production_incoming or incoming)[:5]
            ) or "no incoming dependency edge",
            "evidence_tier": EVIDENCE_TIER,
        })

    # -------------------------------------------------- retired / duplicate
    retired = []
    for path in sorted(reachable):
        if path in tests:
            continue
        unrendered = unrendered_component_exports(path)
        if not unrendered:
            continue
        production_parents = sorted(importer for importer in importer_usage.get(path, {})
                                    if importer not in tests)
        if path in entry_paths and not production_parents:
            continue
        for name in unrendered:
            test_sites = sorted({
                importer for importer in importer_usage.get(path, {}) if importer in tests
                for item in importer_usage[path][importer]
                if item["usage"] == "render" and item["exported"] == name
            })
            helper_imports = []
            for importer in production_parents:
                items = importer_usage[path][importer]
                used = sorted({item["local"] for item in items if not item["type_only"]})
                if used and not any(item["usage"] == "render" and item["exported"] == name
                                    for item in items):
                    helper_imports.append({"path": importer, "symbols": used})
            name_terms = _terms(name)
            directory = _dirname(path)
            best = None
            for importer in production_parents:
                for other_target in sorted(render_parents):
                    if other_target == path or other_target in tests:
                        continue
                    if not any(parent["path"] == importer
                               for parent in render_parents[other_target]):
                        continue
                    other_directory = _dirname(other_target)
                    shared_dir = len(set(directory.split("/")) & set(other_directory.split("/")))
                    for rendered_name in rendered_exports_cached(other_target):
                        shared = name_terms & _terms(rendered_name)
                        key = (-len(shared), -shared_dir, other_target, rendered_name)
                        if best is None or key < best[0]:
                            best = (key, other_target, rendered_name, importer, sorted(shared))
            replacement = None
            if best is not None:
                _key, other_target, rendered_name, importer, shared = best
                replacement = {
                    "rendered_path": other_target,
                    "rendered_symbol": rendered_name,
                    "shared_importer": importer,
                    "shared_terms": shared,
                    "basis": "same-importer-renders-another-component",
                    "confidence": "inferred",
                }
            retired.append({
                "scope": "symbol",
                "path": path,
                "symbol": name,
                "reason": "unrendered-component-export",
                "effect": "dependency-only",
                "evidence": (
                    (f"no production render site for {name}; " if not test_sites
                     else f"{name} is rendered only from test files: "
                          f"{', '.join(test_sites[:3])}; ")
                    + ("module imported by "
                       + ", ".join(item["path"] for item in helper_imports[:3])
                       if helper_imports else "module has no production importer")
                )[:500],
                "test_render_sites": test_sites[:6],
                "shared_helper_imports": helper_imports[:6],
                "possible_replacement": replacement,
                "note": "static evidence only; retirement or replacement intent is not provable",
                "evidence_tier": EVIDENCE_TIER,
            })

    # Near-duplicate siblings: similar stem tokens in one directory where at
    # least one side is not reachable/rendered.
    ui_paths = [path for path in sorted(metas) if path not in tests and ui_like(path)]
    duplicate_suffixes = set(settings["duplicate_suffixes"])
    by_directory = {}
    for path in ui_paths:
        by_directory.setdefault(_dirname(path), []).append(path)
    threshold = float(settings.get("duplicate_similarity") or 0.6)
    for directory in sorted(by_directory):
        paths = by_directory[directory]
        for left_index, left in enumerate(paths):
            for right in paths[left_index + 1:]:
                if _suffix(left) not in UI_SUFFIXES or _suffix(right) not in UI_SUFFIXES:
                    # Only compare like-for-like component modules; a ``.ts`` helper
                    # sharing a stem with a ``.tsx`` component is not a duplicate
                    # implementation.
                    continue
                left_terms = _terms(PurePosixPath(left).stem) - duplicate_suffixes
                right_terms = _terms(PurePosixPath(right).stem) - duplicate_suffixes
                if not left_terms or not right_terms:
                    continue
                shared = left_terms & right_terms
                similarity = len(shared) / len(left_terms | right_terms)
                if similarity < threshold or len(shared) < 2:
                    continue
                left_live = left in active_paths
                right_live = right in active_paths
                if left_live and right_live:
                    continue
                retired.append({
                    "scope": "pair",
                    "path": left,
                    "symbol": "",
                    "paths": [left, right],
                    "reason": "near-duplicate-name",
                    "effect": "review-possible-duplicate",
                    "evidence": f"stems share {sorted(shared)} (similarity {similarity:.2f}); "
                                f"active side: {left if left_live else right if right_live else 'none'}",
                    "note": "duplication is a static hypothesis, not proof",
                    "evidence_tier": EVIDENCE_TIER,
                })
    retired.sort(key=lambda item: (item["scope"], item["path"], item.get("symbol") or ""))
    retired = retired[: settings["max_retired"]]

    # -------------------------------------------------- shared dependencies
    shared_dependencies = []
    flagged = []
    for path in sorted(reachable):
        if path in tests:
            continue
        parents = sorted(importer for importer in importer_usage.get(path, {})
                         if importer not in tests and importer in reachable)
        if not parents:
            continue
        importers = []
        for importer in parents:
            items = importer_usage[path][importer]
            importers.append({
                "path": importer,
                "symbols": sorted({item["local"] for item in items if not item["type_only"]}),
                "usage": sorted({item["usage"] for item in items}),
            })
        unrendered = unrendered_component_exports(path)
        helper_only = bool(unrendered) and all(
            set(item["usage"]) <= {"call", "import", "reexport", "type", "lazy"}
            for item in importers)
        record = {
            "path": path,
            "importer_count": len(parents),
            "importers": importers[:12],
            "reason": ("imported-for-shared-helpers-not-rendered" if helper_only
                       else "imported-by-multiple-active-files"),
            "component": ui_like(path),
            "rendered_in_production": path in render_parents,
            "unrendered_component_exports": unrendered[:8],
            "evidence_tier": EVIDENCE_TIER,
        }
        if helper_only:
            flagged.append(record)
        elif len(parents) >= settings["shared_min_importers"]:
            shared_dependencies.append(record)
    shared_dependencies.sort(key=lambda item: (-item["importer_count"], item["path"]))
    shared_dependencies = (flagged + shared_dependencies)[: settings["max_shared_dependencies"]]

    # --------------------------------------------------------- limitations
    limitations.extend([
        "static reachability follows source import/render/route evidence only; it is not "
        "runtime execution and does not prove that a route is visited or a guard passes",
        "conditional render sites are reported with their guard text but guards are not "
        "evaluated; a conditionally rendered component may never mount at runtime",
        "test files are excluded from production reachability and reported under test_only",
        "type-only imports and name/token references (REFERENCES_TYPE, USES_NAMESPACE) do "
        "not establish reachability",
        "dynamic lookups (string-keyed component maps, require(variable), container "
        "resolution, framework magic) are not resolvable statically",
        "component detection uses the exported-identifier convention plus JSX/file suffix; "
        "namespace imports and anonymous default exports may be under-attributed",
        "lazy_loaded contains application modules only; unresolved bare-package dynamic "
        "imports are counted in summary.lazy_external_specifiers instead",
    ])
    if any(path.endswith(".cs") for path in metas):
        limitations.append(
            "C# reachability follows using/namespace and call edges; dependency-injection "
            "registration is not proof of runtime resolution")
    if any(path.endswith(".py") for path in metas):
        limitations.append(
            "Python reachability uses module-level imports and URL-pattern routes only")

    summary = {
        "files": len(metas),
        "scanned": len(infos),
        "test_files": len(tests),
        "reachable": len(reachable),
        "entry_points": len(entry_points),
        "route_registrations": len(route_registrations),
        "active_components": len(active_components),
        "inactive_candidates": len(inactive_candidates),
        "lazy_loaded": len(lazy_loaded),
        "lazy_external_specifiers": lazy_external,
        "test_only": len(test_only),
        "retired_or_duplicate": len(retired),
        "shared_dependencies": len(shared_dependencies),
    }

    return {
        "schema": SCHEMA,
        "evidence_tier": EVIDENCE_TIER,
        "runtime_proven": RUNTIME_PROVEN,
        "entry_points": entry_points,
        "route_registrations": route_registrations,
        "active_components": active_components,
        "inactive_candidates": inactive_candidates[: settings["max_inactive_candidates"]],
        "lazy_loaded": lazy_loaded,
        "test_only": test_only,
        "retired_or_duplicate": retired,
        "shared_dependencies": shared_dependencies,
        "summary": summary,
        "limitations": limitations,
    }


def _resolve_spec(specifier, importer, indexed, aliases):
    """Resolve an import specifier the way the engine does, without importing it."""
    spec = str(specifier or "").strip().strip("\"'")
    if not spec:
        return None
    spec = spec.split("?", 1)[0].split("#", 1)[0]
    importer = _posix(importer)
    bases = []
    if spec.startswith("."):
        bases.append((importer.rsplit("/", 1)[0] if "/" in importer else "") + "/" + spec)
    else:
        for alias, real in sorted((aliases or {}).items(), key=lambda item: -len(item[0])):
            if alias and spec.startswith(alias):
                bases.append(str(real).replace("\\", "/") + "/" + spec[len(alias):].lstrip("/"))
                break
    suffixes = ["", *_SOURCE_EXT_CANDIDATES,
                *[f"/index{ext}" for ext in _SOURCE_EXT_CANDIDATES], "/__init__.py"]
    for base in bases:
        parts = []
        for part in _posix(base).split("/"):
            if part == "..":
                if parts:
                    parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        stem = "/".join(parts)
        for suffix in suffixes:
            candidate = stem + suffix
            if candidate in indexed:
                return candidate
    return None
