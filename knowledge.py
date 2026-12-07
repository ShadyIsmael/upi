#!/usr/bin/env python3
"""UPI knowledge dictionary (K1) — canonical, queryable, evidence-based records.

Knowledge-validation contract
-----------------------------
* Every record has a stable ID derived from record type plus a deterministic key
  (path, qualified symbol name or topic slug). Line numbers are never part of an
  ID, so an unchanged element keeps its identity across refreshes.
* Every relationship references two existing record IDs and carries evidence,
  verification state and the dictionary revision it was observed at. Dangling or
  duplicate relationships are rejected by ``validate``.
* Source fingerprints are content hashes. A knowledge link whose target source
  fingerprint changed is marked ``needs-verification`` and is never silently
  re-verified.
* Historical, archived and superseded records are retained. Only source-derived
  records may leave the active set; knowledge records are marked deleted.
* Current source is authoritative for implementation, approved decisions for
  intended behaviour, and reports guide discovery without overriding source.

The dictionary is generated data under ``docs/architecture/knowledge/``. Edit the
engine or the records through the CLI, never by hand.
"""
from __future__ import annotations

import datetime as dt
import bisect
import functools
import hashlib
import json
import mmap
import os
import re
import sys
from collections import Counter
from pathlib import Path
import project_inventory as inventory
from urllib.parse import quote

KNOWLEDGE_SCHEMA = "upi-knowledge/3"
LEGACY_SCHEMAS = ("upi-knowledge/2", "upi-knowledge/1")
KNOWLEDGE_DIR = Path("docs") / "architecture" / "knowledge"
DICTIONARY_NAME = "DICTIONARY.json"
INDEX_NAME = "INDEX.json"
SEARCH_NAME = "SEARCH.jsonl"
SEARCH_META_NAME = "SEARCH.json"
JOURNAL_NAME = "UPDATE.json"
SEARCH_INDEX_NAME = "SEARCH.idx.json"
SEARCH_INDEX_SCHEMA = "upi-knowledge-search-index/3"
ADJACENCY_NAME = "ADJACENCY.json"
ADJACENCY_SCHEMA = "upi-knowledge-adjacency/1"
INDEX_SCHEMA = "upi-knowledge-index/2"

RECORD_TYPES = (
    "repository", "module", "folder", "file", "namespace", "class", "interface",
    "struct", "enum", "component", "function", "method", "property", "field",
    "parameter", "object", "document", "task", "decision", "business_rule",
    "bug", "workflow", "verification", "outcome", "issue", "solution", "blocker",
)
RELATION_TYPES = (
    "contains", "imports", "references", "calls", "implements", "inherits",
    "instantiates", "depends-on", "reads", "writes", "persists", "registers",
    "documents", "modifies", "verifies", "resolves", "supersedes",
)
RELATION_CATEGORIES = {
    "contains": "structure",
    "documents": "knowledge", "verifies": "knowledge", "resolves": "knowledge",
    "supersedes": "knowledge",
    "calls": "call", "imports": "import", "references": "reference",
    "implements": "inheritance", "inherits": "inheritance",
    "instantiates": "instantiation", "depends-on": "dependency",
    "reads": "data", "writes": "data", "persists": "data", "modifies": "data",
    "registers": "registration",
}
RELATION_CATEGORY_VALUES = tuple(sorted(set(RELATION_CATEGORIES.values()) | {"http"}))
HTTP_RELATIONS = {"CALLS_API_ENDPOINT", "CALLS_API_ROUTE", "ENDPOINT_TO_ACTION",
                  "HOOK_TO_ENDPOINT", "API_CLIENT_TO_ENDPOINT"}
DEPENDENCY_CATEGORIES = ("call", "http", "import", "reference", "dependency",
                         "instantiation", "inheritance", "registration", "data")
VERIFICATION_STATES = (
    "compiler-confirmed", "statically-extracted", "inferred", "unverified",
    "needs-verification",
)
LIFECYCLE_STATES = ("active", "archived", "superseded", "deleted")
# Statuses that make a record historical even while its lifecycle stays active.
NONCURRENT_STATUSES = frozenset({
    "rejected", "superseded", "retired", "deprecated", "abandoned", "reverted",
    "wontfix", "failed",
})
TYPE_RECORD_TYPES = ("class", "interface", "struct", "enum", "component")
SYMBOL_TYPES = ("class", "interface", "struct", "enum", "component", "function",
                "method", "property", "field", "parameter", "object")
KNOWLEDGE_RECORD_TYPES = ("document", "task", "decision", "business_rule", "bug",
                          "workflow", "verification", "outcome", "issue",
                          "solution", "blocker")
PERSISTENT_KNOWLEDGE = ("document", "task", "decision", "business_rule", "bug",
                        "workflow", "outcome", "issue", "solution", "blocker")
KNOWLEDGE_RELATION_TYPES = ("documents", "verifies", "resolves", "supersedes")

TYPE_ORDER = {name: index for index, name in enumerate(RECORD_TYPES)}
DESC_CAP = {
    "repository": 30, "module": 30, "folder": 30, "file": 30, "namespace": 25,
    "class": 25, "interface": 25, "struct": 25, "enum": 25, "component": 25,
    "function": 20, "method": 20, "property": 20, "field": 20, "parameter": 20,
    "object": 20, "document": 30, "task": 300, "decision": 300,
    "business_rule": 300, "bug": 300, "workflow": 300, "verification": 30,
    "outcome": 300, "issue": 300, "solution": 300, "blocker": 300,
}
REL_DESC_CAP = 15
DEFAULT_DOCUMENTATION_LIMITS = {
    "progress_update": 50,
    "final_task_summary": 100,
    "canonical_topic_report": 300,
    "file_description": 30,
    "class_description": 25,
    "method_description": 20,
    "relationship_description": 15,
}
LIMIT_KEY_BY_TYPE = {
    "file": "file_description",
    "class": "class_description", "interface": "class_description",
    "struct": "class_description", "enum": "class_description",
    "component": "class_description",
    "function": "method_description", "method": "method_description",
    "property": "method_description", "field": "method_description",
    "parameter": "method_description", "object": "method_description",
    "namespace": "method_description",
}
for _knowledge_type in KNOWLEDGE_RECORD_TYPES:
    LIMIT_KEY_BY_TYPE.setdefault(_knowledge_type, "canonical_topic_report")
STATUS_VALUES = {
    "outcome": ("completed", "in-progress", "partial", "blocked", "abandoned"),
    "issue": ("open", "mitigated", "resolved", "accepted"),
    "solution": ("proposed", "implemented", "verified", "reverted"),
    "blocker": ("open", "resolved", "accepted"),
    "bug": ("open", "fixed", "wontfix", "resolved"),
    "business_rule": ("active", "retired"),
    "workflow": ("active", "deprecated"),
    "verification": ("passed", "failed", "partial"),
}
CLAIM_STATUSES = {"implemented", "completed", "fixed", "resolved", "verified",
                  "passed"}
CONFIRMED_VERIFICATION = ("compiler-confirmed", "statically-extracted")
VERIFICATION_RANK = {
    "compiler-confirmed": 4, "statically-extracted": 3, "inferred": 2,
    "unverified": 1, "needs-verification": 0,
}
CONFIDENCE_TO_STATE = {
    "compiler-confirmed": "compiler-confirmed",
    "compiler-resolved": "compiler-confirmed",
    "statically-extracted": "statically-extracted",
    "inferred": "inferred",
}
EDGE_RELATION_MAP = {
    "CALLS_METHOD": "calls", "CALLS_TYPED_METHOD": "calls",
    "CALLS_IMPORTED_SYMBOL": "calls", "SERVICE_TO_REPOSITORY": "calls",
    "ACTION_TO_SERVICE": "calls", "CALLS_FUNCTION": "calls",
    "IMPORTS_SYMBOL": "imports", "CALLS_API_ROUTE": "calls",
    "CALLS_API_ENDPOINT": "calls", "ENDPOINT_TO_ACTION": "calls",
    "API_CLIENT_TO_ENDPOINT": "calls",
    "COMPONENT_TO_HOOK": "calls", "HOOK_TO_ENDPOINT": "calls",
    "IMPORTS": "imports", "IMPLEMENTS_INTERFACE": "implements",
    "INHERITS": "inherits", "EXTENDS": "inherits",
    "USES_NAMESPACE": "depends-on", "REFERENCES_TYPE": "references",
    "INJECTS_INTO": "depends-on", "PERSISTS_CHANGES": "persists",
    "PERSISTS_ENTITY": "persists", "READS": "reads", "WRITES": "writes",
    "REGISTERS": "registers", "MODIFIES": "modifies", "VERIFIES": "verifies",
    "RESOLVES": "resolves", "SUPERSEDES": "supersedes",
    "DOCUMENTS": "documents", "INSTANTIATES": "instantiates",
}
DEFAULT_EXCLUDED = {
    ".git", "node_modules", "bin", "obj", "dist", ".venv", "__pycache__",
    "docs", ".agents", ".cache", ".vs", ".idea", "build", "coverage", "artifacts",
    "temp", "tmp", "vendor", "venv", "TestResults",
}
STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "with", "on", "by",
    "is", "are", "was", "be", "this", "that", "it", "as", "at", "from", "into",
}


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _stamp():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _word_cap(text, cap):
    words = str(text or "").split()
    if len(words) <= cap:
        return " ".join(words)
    return " ".join(words[:cap]).rstrip(" ,;:") + "…"


def _slug(value):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", str(value))
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "topic"


_KEY_CACHE = {}
_KEY_SAFE = re.compile(r"[A-Za-z0-9/._#~:@-]+")


def _key(value):
    text = str(value)
    cached = _KEY_CACHE.get(text)
    if cached is None:
        if _KEY_SAFE.fullmatch(text):
            cached = text
        else:
            cached = quote(text.replace("\\", "/").strip(), safe="/._#~:@")
        if len(_KEY_CACHE) < 300000:
            _KEY_CACHE[text] = cached
    return cached


_BASENAME_CACHE = {}


def _basename(path):
    """Basename cache: pathlib parsing dominated large builds."""
    name = _BASENAME_CACHE.get(path)
    if name is None:
        name = Path(path).name
        if len(_BASENAME_CACHE) < 200000:
            _BASENAME_CACHE[path] = name
    return name


def rid(record_type, key):
    return f"{record_type}:{_key(key)}"


def _best_verification(*values):
    best = "unverified"
    for value in values:
        if VERIFICATION_RANK.get(value, -1) > VERIFICATION_RANK.get(best, -1):
            best = value
    return best


def _source(path=None, start=1, end=1):
    if not path:
        return None
    return {"path": path, "start_line": int(start), "end_line": max(int(start), int(end))}


def _record(record_type, record_id, name, qualified_name, description, parent_id,
            source, module, fingerprint, source_fingerprint, evidence,
            verification, lifecycle="active", **extra):
    record = {
        "id": record_id,
        "type": record_type,
        "name": name,
        "qualified_name": qualified_name or name,
        "description": _word_cap(description, DESC_CAP.get(record_type, 30)),
        "parent_id": parent_id,
        "source": source,
        "module": module,
        "fingerprint": fingerprint or "",
        "source_fingerprint": source_fingerprint or "",
        "evidence": list(evidence or []),
        "verification_status": verification,
        "lifecycle_status": lifecycle,
        "updated_revision": 0,
        "created_revision": 0,
        "aliases": [],
    }
    record.update(extra)
    return _normalise_record(record)


def _evidence(kind, detail, confidence):
    return {"kind": kind, "detail": _word_cap(detail, 20),
            "confidence": confidence}


def _record_fingerprint(file_sha, record_type, name, source, content=None):
    """Identity fingerprint based on type, name and element content.

    Source line numbers are deliberately excluded: a moved or reindented
    element keeps its identity while a changed body changes the fingerprint.
    """
    if content:
        payload = f"{record_type}:{name}:{content}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
    if not file_sha:
        return ""
    return hashlib.sha256(f"{file_sha}:{record_type}:{name}".encode("utf-8")).hexdigest()


def _content_fingerprint(text, start, end, lines=None):
    """Whitespace-normalised hash of an element's source body (no line numbers)."""
    if not text:
        return ""
    lines = lines if lines is not None else text.splitlines()
    start = max(1, int(start or 1))
    end = max(start, int(end or start))
    chunk = "\n".join(lines[start - 1:end])
    normalized = re.sub(r"\s+", " ", chunk).strip()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()


_NAME_PATTERNS = {}


def _name_pattern(name):
    pattern = _NAME_PATTERNS.get(name)
    if pattern is None:
        pattern = re.compile(rf"(?<![\w$]){re.escape(str(name))}(?![\w$])")
        if len(_NAME_PATTERNS) < 100000:
            _NAME_PATTERNS[name] = pattern
    return pattern


def _name_free_fingerprint(text, start, end, name, lines=None):
    """Body hash with the element's own identifier masked out.

    A rename keeps this fingerprint stable, so identity can be reconciled from
    content instead of from source line positions.
    """
    if not text or not name:
        return ""
    lines = lines if lines is not None else text.splitlines()
    start = max(1, int(start or 1))
    end = max(start, int(end or start))
    chunk = "\n".join(lines[start - 1:end])
    normalized = re.sub(r"\s+", " ", chunk).strip()
    normalized = _name_pattern(name).sub("NAME", normalized)
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()


def _signature_params(signature):
    """Normalised parameter-type key from a compiler signature, e.g. ``(Guid,Guid)``."""
    match = re.search(r"\(([^)]*)\)", signature or "")
    if not match:
        return ""
    types = []
    for part in _split_top(match.group(1)):
        cleaned = re.sub(r"\b(ref|out|in|params|this)\b", " ", part).strip()
        cleaned = re.sub(r"=.*$", "", cleaned).strip()
        pieces = cleaned.split()
        if len(pieces) >= 2:
            types.append("".join(pieces[:-1]).replace(" ", ""))
        elif pieces:
            types.append(pieces[0])
    return ",".join(types)


def _relation_category(relation, raw=None):
    if raw and str(raw).upper() in HTTP_RELATIONS:
        return "http"
    return RELATION_CATEGORIES.get(relation, "other")


def _compact_record(record):
    """Drop absent optional fields; the reader restores documented defaults."""
    optional_empty = ("aliases", "stale_links")
    optional_none = ("signature", "kind_raw", "provider", "topic", "canonical_path",
                     "namespace", "superseded_by", "renamed_from", "relocated_from",
                     "current_fingerprint", "instance_kind", "type_name", "status",
                     "rename_fingerprint", "merged_into", "root_cause",
                     "merge_history", "replace_history", "superseded_reason")
    compact = {}
    for key, value in record.items():
        if key in optional_empty and not value:
            continue
        if key in optional_none and value in (None, ""):
            continue
        if key == "identity_ambiguous" and not value:
            continue
        compact[key] = value
    return compact


OPTIONAL_RECORD_FIELDS = (
    "signature", "kind_raw", "provider", "fqname", "overload_key", "topic",
    "canonical_path", "instance_kind", "type_name", "status", "superseded_by",
    "namespace", "rename_fingerprint", "current_fingerprint",
    "content_fingerprint", "merged_into", "root_cause", "merge_history",
    "replace_history", "superseded_reason",
)


def _normalise_record(record):
    """Give every record the same optional-field shape.

    The wire form drops absent optional fields; restoring the same defaults on
    both sides keeps an unchanged record byte-comparable across revisions.
    """
    record.setdefault("aliases", [])
    record.setdefault("evidence", [])
    for key in OPTIONAL_RECORD_FIELDS:
        record.setdefault(key, None)
    record.setdefault("identity_ambiguous", False)
    return record


def _normalise_dictionary(dictionary):
    if not isinstance(dictionary, dict):
        return dictionary
    for record in dictionary.get("records", []) or []:
        _normalise_record(record)
    return dictionary


# ---------------------------------------------------------------------------
# project inputs
# ---------------------------------------------------------------------------
def _repo_root(path):
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Not a directory: {root}")
    return root


def _project_config(root):
    local = root / "tools" / "upi" / "upi_config.json"
    packaged = Path(__file__).with_name("upi_config.json")
    cfg = _read_json(local) or _read_json(packaged) or {}
    cfg.setdefault("excluded_directories", sorted(DEFAULT_EXCLUDED))
    cfg.setdefault("max_file_bytes", 3000000)
    return cfg


def _documentation_limits(root):
    """Configurable word caps; unknown or non-positive values fall back."""
    limits = dict(DEFAULT_DOCUMENTATION_LIMITS)
    configured = (_project_config(root).get("knowledge") or {}).get(
        "documentation_limits") or {}
    if isinstance(configured, dict):
        for key, value in configured.items():
            if key in limits and isinstance(value, int) and value > 0:
                limits[key] = value
    return limits


def _desc_cap(root, record_type):
    limits = _documentation_limits(root)
    key = LIMIT_KEY_BY_TYPE.get(record_type)
    if key:
        return limits[key]
    return DESC_CAP.get(record_type, 30)


def _rel_cap(root):
    return _documentation_limits(root)["relationship_description"]


def _check_status(record_type, status):
    allowed = STATUS_VALUES.get(record_type)
    if status is None or allowed is None:
        return None
    value = str(status).strip().lower()
    if value not in allowed:
        raise ValueError(f"status must be one of {', '.join(allowed)} for {record_type}")
    return value


def _current_snapshot(root):
    pointer = _read_json(root / "docs" / "architecture" / "CURRENT.json")
    name = (pointer or {}).get("snapshot")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        return None
    snapshot = root / "docs" / "architecture" / "snapshots" / name
    return snapshot if (snapshot / "manifest.json").exists() else None


def _read_jsonl(path, limit=None):
    rows = []
    if not Path(path).exists():
        return rows
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
            if limit and len(rows) >= limit:
                break
    return rows


def _load_snapshot(root):
    snapshot = _current_snapshot(root)
    if snapshot is None:
        raise ValueError("No active UPI index; run 'upi.py init --root .' first")
    indexes = snapshot / "indexes"
    manifest = _read_json(snapshot / "manifest.json") or {}
    return {
        "path": snapshot,
        "manifest": manifest,
        "files": _read_jsonl(indexes / "files.jsonl"),
        "symbols": _read_jsonl(indexes / "symbols.jsonl"),
        "edges": _read_jsonl(indexes / "dependencies.jsonl"),
        "semantic_symbols": _read_jsonl(indexes / "semantic_symbols.jsonl"),
        "semantic_edges": _read_jsonl(indexes / "semantic_graph.jsonl"),
    }


def dictionary_path(root):
    return Path(root) / KNOWLEDGE_DIR / DICTIONARY_NAME


def index_path(root):
    return Path(root) / KNOWLEDGE_DIR / INDEX_NAME


def search_path(root):
    return Path(root) / KNOWLEDGE_DIR / SEARCH_NAME


def journal_path(root):
    return Path(root) / KNOWLEDGE_DIR / JOURNAL_NAME


def search_index_path(root):
    return Path(root) / KNOWLEDGE_DIR / SEARCH_INDEX_NAME


def adjacency_path(root):
    return Path(root) / KNOWLEDGE_DIR / ADJACENCY_NAME


def load(root):
    """Load the dictionary, expanding the schema-3 wire form when present."""
    raw = _read_json(dictionary_path(root))
    if not isinstance(raw, dict):
        return raw
    records_raw = raw.get("records") or []
    wire = (raw.get("schema") == KNOWLEDGE_SCHEMA
            or (records_raw and isinstance(records_raw[0], dict)
                and isinstance(records_raw[0].get("id"), int)))
    if wire:
        strings = raw.get("strings") or []
        evidence = raw.get("evidence") or []
        raw["records"] = [_expand_record(row, strings, evidence)
                          for row in records_raw]
        raw["relationships"] = [_expand_relationship(row, strings, evidence)
                                for row in raw.get("relationships", [])]
        raw.pop("strings", None)
        raw.pop("evidence", None)
        return raw
    return _normalise_dictionary(raw)


def _relationship_id(from_id, rel_type, to_id):
    return f"rel:{_key(from_id)}|{rel_type}|{_key(to_id)}"


def _evidence_key(item):
    if isinstance(item, dict) and len(item) == 3:
        return (item.get("kind"), item.get("detail"), item.get("confidence"))
    return json.dumps(item, sort_keys=True, separators=(",", ":"))


class _Interner:
    """Append-only string/evidence tables with stable references.

    Stability matters: unchanged records and relationships keep their wire
    bytes across revisions, so an incremental save can copy them verbatim.
    """

    def __init__(self, strings=None, evidence=None):
        self.strings = list(strings or [])
        self.evidence = list(evidence or [])
        self._smap = {value: index for index, value in enumerate(self.strings)}
        self._emap = {_evidence_key(item): index
                      for index, item in enumerate(self.evidence)}

    def ref(self, value):
        value = str(value)
        ref = self._smap.get(value)
        if ref is None:
            ref = len(self.strings)
            self.strings.append(value)
            self._smap[value] = ref
        return ref

    def ev(self, item):
        key = _evidence_key(item)
        ref = self._emap.get(key)
        if ref is None:
            ref = len(self.evidence)
            self.evidence.append(item)
            self._emap[key] = ref
        return ref


def _wire_record(record, intern):
    row = {}
    for key, value in _compact_record(record).items():
        if key == "id":
            row["id"] = intern.ref(value)
        elif key == "parent_id" and value:
            row["parent_id"] = intern.ref(value)
        elif key == "source" and value:
            row["source"] = [intern.ref(value.get("path") or ""),
                             int(value.get("start_line") or 1),
                             int(value.get("end_line") or 1)]
        elif key == "evidence" and value:
            row["evidence"] = [intern.ev(item) for item in value]
        else:
            row[key] = value
    return row


def _wire_relationship(rel, intern):
    row = {"f": intern.ref(rel["from"]), "r": rel["type"],
           "t": intern.ref(rel["to"])}
    verification = rel.get("verification")
    if verification:
        row["v"] = verification
    if rel.get("category"):
        row["c"] = rel["category"]
    if rel.get("description"):
        row["d"] = rel["description"]
    if rel.get("evidence"):
        row["e"] = [intern.ev(item) for item in rel["evidence"]]
    if rel.get("source_revision"):
        row["s"] = rel["source_revision"]
    if rel.get("relation_raw"):
        row["rr"] = rel["relation_raw"]
    if rel.get("verified_fingerprint"):
        row["vf"] = rel["verified_fingerprint"]
    if rel.get("current_fingerprint"):
        row["cf"] = rel["current_fingerprint"]
    return row


def _expand_record(row, strings, evidence):
    if not isinstance(row, dict):
        return row
    record = dict(row)
    record_id = row.get("id")
    if isinstance(record_id, int):
        record["id"] = strings[record_id]
    parent = row.get("parent_id")
    if isinstance(parent, int):
        record["parent_id"] = strings[parent]
    source = row.get("source")
    if isinstance(source, list) and len(source) == 3:
        record["source"] = {"path": strings[source[0]],
                            "start_line": source[1], "end_line": source[2]}
    refs = row.get("evidence")
    if isinstance(refs, list) and all(isinstance(item, int) for item in refs):
        record["evidence"] = [evidence[item] for item in refs]
    return _normalise_record(record)


def _expand_relationship(row, strings, evidence):
    if not isinstance(row, dict) or "f" not in row:
        return row
    from_id = strings[row["f"]] if isinstance(row["f"], int) else row["f"]
    to_id = strings[row["t"]] if isinstance(row["t"], int) else row["t"]
    rel = {"id": _relationship_id(from_id, row.get("r"), to_id),
           "from": from_id, "type": row.get("r"), "to": to_id,
           "category": row.get("c") or _relation_category(row.get("r")),
           "description": row.get("d") or "",
           "evidence": [evidence[item] for item in row.get("e") or []],
           "verification": row.get("v") or "unverified",
           "source_revision": row.get("s") or 0}
    if row.get("rr"):
        rel["relation_raw"] = row["rr"]
    if row.get("vf"):
        rel["verified_fingerprint"] = row["vf"]
    if row.get("cf"):
        rel["current_fingerprint"] = row["cf"]
    return rel


def _serialize_dictionary(dictionary, previous=None, dirty_records=None,
                          dirty_relationships=None):
    """Serialise the schema-3 wire form with one record/relationship per line.

    Strings and evidence objects are interned into shared tables and
    relationship IDs are derived from their endpoints. When a trustworthy
    previous index is supplied, bodies of unchanged records and relationships
    are copied byte-for-byte instead of being re-serialised.
    """
    records = dictionary.get("records", []) or []
    if any(records[index - 1]["id"] > records[index]["id"]
           for index in range(1, len(records))):
        records = sorted(records, key=lambda row: row["id"])
    relationships = dictionary.get("relationships", []) or []
    if any((relationships[index - 1]["from"], relationships[index - 1]["type"],
            relationships[index - 1]["to"])
           > (relationships[index]["from"], relationships[index]["type"],
              relationships[index]["to"])
           for index in range(1, len(relationships))):
        relationships = sorted(relationships,
                               key=lambda rel: (rel["from"], rel["type"], rel["to"]))
    rest = {key: value for key, value in dictionary.items()
            if key not in ("records", "relationships", "strings", "evidence")}
    previous = previous or {}
    previous_index = previous.get("index") or {}
    reader = previous.get("reader")
    record_offsets_old = previous_index.get("record_offsets") or {}
    rel_offsets_old = previous_index.get("relationship_offsets") or []
    previous_relationships = previous.get("relationships") or []
    old_rel_spans = {}
    if reader is not None and len(rel_offsets_old) == len(previous_relationships):
        for rel, span in zip(previous_relationships, rel_offsets_old):
            if isinstance(span, list) and len(span) == 2:
                old_rel_spans[(rel["from"], rel["type"], rel["to"])] = span
    # One read of the previous file beats 200k individual seeks: at PMO scale
    # per-span open/seek/read dominated the update.
    previous_bytes = None
    if reader is not None:
        try:
            previous_bytes = reader.read_all()
        except OSError:
            previous_bytes = None
    dirty_records = dirty_records or set()
    dirty_relationships = dirty_relationships or set()
    intern = _Interner(previous_index.get("strings"),
                       previous_index.get("evidence"))
    chunks = []
    cursor = [0]
    offsets = {}
    relationship_offsets = []
    bounds = {}

    def add(data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        chunks.append(data)
        cursor[0] += len(data)

    def body_for(rows, key, row_index, span):
        if span is not None and previous_bytes is not None:
            start, size = span
            chunk = previous_bytes[start:start + size]
            if len(chunk) == size:
                return chunk
        if key == "records":
            payload = _wire_record(rows[row_index], intern)
        else:
            payload = _wire_relationship(rows[row_index], intern)
        return json.dumps(payload, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")

    # Materialise every body before rendering the tables: interning continues
    # while bodies are produced, so the tables are only complete afterwards.
    record_bodies = []
    for row in records:
        row_id = row["id"]
        reuse = None if row_id in dirty_records else record_offsets_old.get(row_id)
        record_bodies.append(body_for(records, "records", len(record_bodies), reuse))
    rel_bodies = []
    for row in relationships:
        rel_key = (row["from"], row["type"], row["to"])
        reuse = None if rel_key in dirty_relationships else old_rel_spans.get(rel_key)
        rel_bodies.append(body_for(relationships, "relationships",
                                   len(rel_bodies), reuse))

    add("{\n")
    keys = sorted(set(rest) | {"records", "relationships", "strings", "evidence"})
    for position, key in enumerate(keys):
        tail = "," if position + 1 < len(keys) else ""
        if key == "strings":
            value = json.dumps(intern.strings, ensure_ascii=False,
                               separators=(",", ":"))
            add(f'  "{key}": {value}{tail}\n')
            continue
        if key == "evidence":
            value = json.dumps(intern.evidence, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"))
            add(f'  "{key}": {value}{tail}\n')
            continue
        if key in ("records", "relationships"):
            rows = records if key == "records" else relationships
            bodies = record_bodies if key == "records" else rel_bodies
            add(f'  "{key}": ')
            start = cursor[0]
            add("[\n")
            position = cursor[0]
            lines = []
            last = len(rows) - 1
            for row_index, row in enumerate(rows):
                body = bodies[row_index]
                if key == "records":
                    offsets[row["id"]] = [position + 4, len(body)]
                else:
                    relationship_offsets.append([position + 4, len(body)])
                if row_index == last:
                    lines.append(b"    " + body)
                    position += 4 + len(body)
                else:
                    lines.append(b"    " + body + b",")
                    position += 6 + len(body)
            add(b"\n".join(lines))
            add("\n  ]")
            bounds[key] = [start, cursor[0]]
            add(tail + "\n")
            continue
        value = json.dumps(rest[key], sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
        add(f'  "{key}": {value}{tail}\n')
    add("}\n")
    extras = {"strings": intern.strings, "evidence": intern.evidence,
              "relationship_offsets": relationship_offsets}
    return b"".join(chunks), offsets, bounds, extras


def _children_index(records):
    children_map = {}
    for record in records:
        parent = record.get("parent_id")
        if parent:
            children_map.setdefault(parent, []).append(record["id"])
    for value in children_map.values():
        value.sort()
    return children_map


def _search_line(record):
    source = record.get("source") or {}
    fields = (
        record["id"], record["type"], record["name"],
        record.get("qualified_name") or "",
        record.get("description") or "",
        " ".join(record.get("aliases") or []),
        record["lifecycle_status"], record["verification_status"],
        record.get("module") or "", record.get("namespace") or "",
        source.get("path") or "", str(source.get("start_line") or ""),
        str(source.get("end_line") or ""), record.get("status") or "",
        record.get("signature") or "",
    )
    return "\x1f".join(str(field).replace("\x1f", " ").replace("\n", " ")
                       .replace("\r", " ") for field in fields)


def _search_view(record):
    source = record.get("source") or {}
    return {
        "id": record.get("id") or "",
        "type": record.get("type") or "",
        "name": record.get("name") or "",
        "qualified_name": record.get("qualified_name") or "",
        "description": record.get("description") or "",
        "aliases": list(record.get("aliases") or []),
        "signature": record.get("signature") or "",
        "lifecycle": record.get("lifecycle_status") or "active",
        "verification": record.get("verification_status") or "unverified",
        "module": record.get("module") or "",
        "namespace": record.get("namespace") or "",
        "status": record.get("status") or "",
        "source": {"path": source.get("path") or "",
                   "start_line": int(source.get("start_line") or 1),
                   "end_line": int(source.get("end_line") or 1)},
    }


def _view_from_parts(parts):
    source = {"path": parts[10],
              "start_line": int(parts[11]) if parts[11] else 1,
              "end_line": int(parts[12]) if parts[12] else 1}
    return {"id": parts[0], "type": parts[1], "name": parts[2],
            "qualified_name": parts[3], "description": parts[4],
            "aliases": parts[5].split(" ") if parts[5] else [],
            "signature": parts[14] if len(parts) > 14 else "",
            "lifecycle": parts[6], "verification": parts[7],
            "module": parts[8], "namespace": parts[9],
            "status": parts[13] if len(parts) > 13 else "", "source": source}


def _search_tokens(value):
    return _terms(value)


def _search_tier(view):
    """Currentness tier: 0 current knowledge, 1 current source, 2 historical."""
    current = (view["lifecycle"] == "active"
               and view["verification"] != "needs-verification"
               and view["status"] not in NONCURRENT_STATUSES)
    if not current:
        return 2, False
    return (0 if view["type"] in KNOWLEDGE_RECORD_TYPES else 1), True


def _score_view(view, needle, terms):
    """Deterministic field-weighted score over identifier segments and exact keys.

    Identifiers tokenise into camelCase, acronym and underscore segments, so a
    compound name is found by any of its words. Matching is exact-segment or
    segment-prefix; remaining mid-token substrings are indexed neither here nor
    by the inverted index, so the fast and exhaustive paths agree by
    construction.
    """
    name = view["name"].lower()
    qname = view["qualified_name"].lower()
    description = view["description"].lower()
    aliases = [str(alias).lower() for alias in view["aliases"]]
    signature = view["signature"].lower()
    module = view["module"].lower()
    namespace = view["namespace"].lower()
    name_tokens = set(_search_tokens(view["name"]))
    qname_tokens = set(_search_tokens(view["qualified_name"]))
    alias_tokens = set(token for alias in aliases for token in _search_tokens(alias))
    signature_tokens = set(_search_tokens(view["signature"]))
    description_tokens = set(_search_tokens(view["description"]))
    place_tokens = set(_search_tokens(view["module"])) | set(
        _search_tokens(view["namespace"]))
    score = 0
    id_hit = False
    if needle:
        record_id = view["id"].lower()
        if record_id == needle:
            score += 70
            id_hit = True
        elif record_id.startswith(needle):
            score += 18
            id_hit = True
    term_score = 0
    for term in terms:
        if term in name_tokens:
            term_score += 22
        elif any(token.startswith(term) for token in name_tokens):
            term_score += 14
        elif term in qname_tokens:
            term_score += 12
        elif any(token.startswith(term) for token in qname_tokens):
            term_score += 8
        elif term in alias_tokens:
            term_score += 10
        elif any(token.startswith(term) for token in alias_tokens):
            term_score += 6
        elif term in signature_tokens:
            term_score += 8
        elif any(token.startswith(term) for token in signature_tokens):
            term_score += 4
        elif term in description_tokens:
            term_score += 4
        elif any(token.startswith(term) for token in description_tokens):
            term_score += 2
        elif term in place_tokens:
            term_score += 2
        elif any(token.startswith(term) for token in place_tokens):
            term_score += 1
    if terms and term_score <= 0 and not id_hit:
        return 0
    score += term_score
    if needle and score > 0:
        if needle == name:
            score += 40
        elif name.startswith(needle):
            score += 10
        if needle == qname:
            score += 36
        if any(needle == alias for alias in aliases):
            score += 24
        if needle in description:
            score += 6
    return score


def _search_sort_key(view, score):
    tier, _current = _search_tier(view)
    return (-score, tier, TYPE_ORDER.get(view["type"], 99),
            view["name"].lower(), view["id"])


def _search_result_item(view, score):
    tier, current = _search_tier(view)
    return {
        "id": view["id"], "type": view["type"], "name": view["name"],
        "qualified_name": view["qualified_name"],
        "description": view["description"], "score": score,
        "verification": view["verification"], "lifecycle": view["lifecycle"],
        "historical": not current, "current": current,
        "status": view["status"] or None,
        "stale": view["verification"] == "needs-verification",
        "source": view["source"], "module": view["module"],
        "namespace": view["namespace"],
    }


def _index_tokens(view):
    tokens = set(_search_tokens(view["name"]))
    tokens |= set(_search_tokens(view["qualified_name"]))
    for alias in view["aliases"]:
        tokens |= set(_search_tokens(alias))
    tokens |= set(_search_tokens(view["signature"]))
    tokens |= set(_search_tokens(view["description"]))
    tokens |= set(_search_tokens(view["module"]))
    tokens |= set(_search_tokens(view["namespace"]))
    return tokens


def _index_view(index, ordinal, view):
    """Add one record's searchable entries to an in-memory index."""
    for token in _index_tokens(view):
        index["vocab"].setdefault(token, []).append(ordinal)
    if view["name"]:
        index["names"].setdefault(view["name"].lower(), []).append(ordinal)
    if view["qualified_name"]:
        index["qnames"].setdefault(view["qualified_name"].lower(),
                                   []).append(ordinal)
    for alias in view["aliases"]:
        index["aliases"].setdefault(alias.lower(), []).append(ordinal)
    index["types"].setdefault(view["type"], []).append(ordinal)
    if view["module"]:
        index["modules"].setdefault(view["module"].lower(), []).append(ordinal)


def _unindex_view(index, ordinal, view):
    keys = {
        "names": [view["name"].lower()],
        "qnames": [view["qualified_name"].lower()],
        "aliases": [alias.lower() for alias in view["aliases"]],
        "types": [view["type"]],
        "modules": [view["module"].lower()],
        "vocab": sorted(_index_tokens(view)),
    }
    for field, values in keys.items():
        for key in values:
            if not key or key not in index[field]:
                continue
            remaining = [item for item in index[field][key] if item != ordinal]
            if remaining:
                index[field][key] = remaining
            else:
                del index[field][key]


def _new_search_index():
    return {"schema": SEARCH_INDEX_SCHEMA, "ordinals": {}, "next_ordinal": 0,
            "span_by_ordinal": [], "ids": [], "names": {}, "qnames": {},
            "aliases": {}, "vocab": {}, "types": {}, "modules": {}}


def _assign_ordinals(ids, previous):
    """Reuse the previous ordinal per ID; new IDs take fresh ascending slots."""
    old = (previous or {}).get("ordinals") or {}
    previous_next = int((previous or {}).get("next_ordinal") or 0)
    limit = max([value for value in old.values() if isinstance(value, int)] or [-1])
    next_ordinal = max(previous_next, limit + 1)
    ordinals = {}
    for record_id in sorted(ids):
        ordinal = old.get(record_id)
        if not isinstance(ordinal, int):
            ordinal = next_ordinal
            next_ordinal += 1
        ordinals[record_id] = ordinal
    return ordinals, next_ordinal


def _build_search_index(views, ordinals):
    index = _new_search_index()
    for view in views:
        _index_view(index, ordinals[view["id"]], view)
    index["ids"] = sorted(view["id"] for view in views)
    index["ordinals"] = {key: ordinals[key] for key in sorted(ordinals)}
    index["next_ordinal"] = max(ordinals.values()) + 1 if ordinals else 0
    return index


def _copy_search_index(previous, ordinals, next_ordinal):
    index = _new_search_index()
    for field in ("names", "qnames", "aliases", "vocab", "types", "modules"):
        index[field] = {key: list(value) for key, value in
                        (previous.get(field) or {}).items()}
    index["ordinals"] = dict(ordinals)
    index["next_ordinal"] = next_ordinal
    index["span_by_ordinal"] = [None] * next_ordinal
    index["ids"] = sorted(ordinals)
    return index


def _sorted_search_index(index):
    for field in ("names", "qnames", "aliases", "vocab", "types", "modules"):
        index[field] = {key: sorted(value) for key, value in
                        sorted(index[field].items()) if value}
    index["ids"] = sorted(index.get("ids") or [])
    index["ordinals"] = {key: index["ordinals"][key]
                         for key in sorted(index.get("ordinals") or {})}
    return index


def _search_signature(root, search_stat, count):
    dictionary_stat = dictionary_path(root).stat()
    return {"dictionary_size": dictionary_stat.st_size,
            "dictionary_mtime_ns": dictionary_stat.st_mtime_ns,
            "search_size": search_stat.st_size,
            "search_mtime_ns": search_stat.st_mtime_ns,
            "count": count}


def _write_search_artifacts(root, dictionary, previous=None, dirty_records=None):
    """Publish the line projection and the inverted index, reusing clean bytes.

    ``previous`` carries the old index and a reader over the old projection.
    Only dirty/added/removed records are re-tokenised; clean records copy their
    previous line bytes verbatim and keep their stable ordinal. Returns
    ``(meta, index)``.
    """
    records = sorted(dictionary.get("records", []) or [], key=lambda row: row["id"])
    ids = [record["id"] for record in records]
    previous = previous or {}
    previous_index = previous.get("search_index")
    previous_reader = previous.get("search_reader")
    previous_bytes = None
    dirty = None
    if previous_index is not None and previous_reader is not None:
        try:
            previous_bytes = previous_reader.read_all()
            dirty = set(dirty_records or ())
        except OSError:
            previous_index = None
    old_ordinals = (previous_index or {}).get("ordinals") or {}
    old_rows = (previous_index or {}).get("span_by_ordinal") or []
    ordinals, next_ordinal = _assign_ordinals(ids, previous_index)
    chunks = []
    span_by_ordinal = [None] * next_ordinal
    cursor = 0
    views = {}
    for record in records:
        record_id = record["id"]
        ordinal = ordinals[record_id]
        body = None
        previous_ordinal = old_ordinals.get(record_id)
        if (previous_index is not None and record_id not in dirty
                and isinstance(previous_ordinal, int)
                and previous_ordinal < len(old_rows)
                and isinstance(old_rows[previous_ordinal], list)):
            start, size = old_rows[previous_ordinal]
            chunk = previous_bytes[start:start + size]
            if len(chunk) == size:
                body = chunk
        if body is None:
            body = (_search_line(record) + "\n").encode("utf-8")
            views[record_id] = _search_view(record)
        span_by_ordinal[ordinal] = [cursor, len(body)]
        chunks.append(body)
        cursor += len(body)
    data = b"".join(chunks)
    path = search_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    stat = path.stat()
    meta = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            "sha256": hashlib.sha256(data).hexdigest(), "count": len(records)}
    dictionary_stat = dictionary_path(root).stat()
    meta["dictionary_size"] = dictionary_stat.st_size
    meta["dictionary_mtime_ns"] = dictionary_stat.st_mtime_ns
    sidecar = path.with_name(SEARCH_META_NAME)
    sidecar.write_text(json.dumps(meta, sort_keys=True) + "\n", encoding="utf-8")
    if previous_index is None:
        index = _build_search_index(views.values(), ordinals)
    else:
        index = _copy_search_index(previous_index, ordinals, next_ordinal)
        removed = set(old_ordinals) - set(ordinals)
        for record_id in sorted(set(views) | removed):
            old_ordinal = old_ordinals.get(record_id)
            if (isinstance(old_ordinal, int) and old_ordinal < len(old_rows)
                    and isinstance(old_rows[old_ordinal], list)
                    and previous_bytes is not None):
                start, size = old_rows[old_ordinal]
                old_line = previous_bytes[start:start + size].decode("utf-8")
                parts = old_line.rstrip("\n").split("\x1f")
                if len(parts) >= 13:
                    _unindex_view(index, old_ordinal, _view_from_parts(parts))
            if record_id in views:
                _index_view(index, ordinals[record_id], views[record_id])
    index["span_by_ordinal"] = span_by_ordinal
    index["signature"] = _search_signature(root, stat, len(records))
    index = _sorted_search_index(index)
    target = search_index_path(root)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(index, sort_keys=True, ensure_ascii=False,
                              separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return meta, index


def _spans_digest(relationship_offsets):
    digest = hashlib.sha256()
    for start, size in relationship_offsets:
        digest.update(f"{start}:{size}\n".encode("ascii"))
    return digest.hexdigest()


def _write_adjacency(root, relationships, relationship_offsets):
    """Publish incoming/outgoing byte-span adjacency for O(degree) reads."""
    out, incoming = {}, {}
    for rel, span in zip(relationships, relationship_offsets):
        out.setdefault(rel["from"], []).append(span)
        incoming.setdefault(rel["to"], []).append(span)
    digest = hashlib.sha256()
    for rel in relationships:
        digest.update(f"{rel['from']}\x1f{rel['type']}\x1f{rel['to']}\n"
                      .encode("utf-8", "replace"))
    spans = _spans_digest(relationship_offsets)
    meta = {"schema": ADJACENCY_SCHEMA, "count": len(relationships),
            "out_count": sum(len(value) for value in out.values()),
            "in_count": sum(len(value) for value in incoming.values()),
            "digest": digest.hexdigest(), "spans": spans}
    payload = {"schema": ADJACENCY_SCHEMA, "count": len(relationships),
               "digest": meta["digest"], "spans": spans,
               "out": {key: sorted(value) for key, value in sorted(out.items())},
               "in": {key: sorted(value) for key, value in sorted(incoming.items())}}
    target = adjacency_path(root)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                              separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    _ADJACENCY_CACHE.clear()
    return meta


def _save(root, dictionary, previous=None, dirty_records=None,
          dirty_relationships=None):
    """Publish the dictionary, search projection and index atomically.

    ``previous`` (``{"index", "reader", "relationships"}``) enables body reuse
    for unchanged records and relationships. Publication is ordered so a crash
    can never make the index describe a different dictionary: readers verify
    size + mtime and fall back to the dictionary file when they disagree.
    """
    for rel in dictionary.get("relationships", []) or []:
        rel.setdefault("category", _relation_category(
            rel.get("type"), rel.get("relation_raw")))
    data, offsets, bounds, extras = _serialize_dictionary(
        dictionary, previous=previous, dirty_records=dirty_records,
        dirty_relationships=dirty_relationships)
    path = dictionary_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    journal = {
        "status": "applying",
        "revision": dictionary.get("revision"),
        "base_sha256": ((previous or {}).get("index") or {}).get("dictionary_sha256"),
        "records": len(dictionary.get("records", []) or []),
        "relationships": len(dictionary.get("relationships", []) or []),
        "started_at": _stamp(),
    }
    _write_json(journal_path(root), journal)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    previous_index = (previous or {}).get("index") or {}
    records_unchanged = (previous is not None and dirty_records is not None
                         and not dirty_records
                         and previous_index.get("record_count")
                         == len(dictionary.get("records", []) or []))
    search_meta = None
    search_index_meta = None
    adjacency_meta = None
    index_error = None
    try:
        if (records_unchanged and previous_index.get("search")
                and search_path(root).exists()
                and (previous or {}).get("search_index") is not None):
            # Same record set: the projection bytes are unchanged, only the
            # dictionary stat the sidecar guards needs refreshing.
            search_meta = dict(previous_index["search"])
            search_meta["dictionary_size"] = path.stat().st_size
            search_meta["dictionary_mtime_ns"] = path.stat().st_mtime_ns
            search_path(root).with_name(SEARCH_META_NAME).write_text(
                json.dumps(search_meta, sort_keys=True) + "\n", encoding="utf-8")
            search_index_meta = {"schema": SEARCH_INDEX_SCHEMA,
                                 "count": search_meta.get("count")}
        else:
            search_meta, built_index = _write_search_artifacts(
                root, dictionary, previous=previous,
                dirty_records=dirty_records)
            search_index_meta = {"schema": SEARCH_INDEX_SCHEMA,
                                 "count": built_index.get("count", len(
                                     dictionary.get("records", []) or []))}
    except OSError as exc:
        index_error = f"search index not published: {exc}"
        for name in (search_path(root), search_path(root).with_name(SEARCH_META_NAME),
                     search_index_path(root)):
            try:
                name.unlink()
            except OSError:
                pass
    relationships = dictionary.get("relationships", []) or []
    digest = hashlib.sha256()
    for rel in relationships:
        digest.update(f"{rel['from']}\x1f{rel['type']}\x1f{rel['to']}\n"
                      .encode("utf-8", "replace"))
    relationship_digest = digest.hexdigest()
    relationship_spans = _spans_digest(extras["relationship_offsets"])
    previous_adjacency = (previous_index.get("adjacency") or {})
    # Digest only covers endpoints; byte spans also shift when any body length
    # changes, so reuse requires identical spans in the new layout.
    if (previous_adjacency.get("digest") == relationship_digest
            and previous_adjacency.get("spans") == relationship_spans
            and adjacency_path(root).exists()):
        adjacency_meta = previous_adjacency
    else:
        try:
            adjacency_meta = _write_adjacency(
                root, relationships, extras["relationship_offsets"])
        except OSError as exc:
            index_error = f"adjacency index not published: {exc}"
            try:
                adjacency_path(root).unlink()
            except OSError:
                pass
    children = previous_index.get("children") if records_unchanged else None
    if not isinstance(children, dict):
        children = _children_index(dictionary.get("records", []) or [])
    index = {
        "schema": INDEX_SCHEMA,
        "revision": dictionary.get("revision"),
        "generated_at": dictionary.get("generated_at") or _stamp(),
        "dictionary_size": len(data),
        "dictionary_mtime_ns": path.stat().st_mtime_ns,
        "snapshot": dictionary.get("snapshot"),
        "dictionary_sha256": hashlib.sha256(data).hexdigest(),
        "records": bounds.get("records"),
        "relationships": bounds.get("relationships"),
        "record_offsets": offsets,
        "relationship_offsets": extras["relationship_offsets"],
        "strings": extras["strings"],
        "evidence": extras["evidence"],
        "children": children,
        "record_count": len(dictionary.get("records", []) or []),
        "relationship_count": len(relationships),
        "relationship_digest": relationship_digest,
        "relationship_spans": relationship_spans,
        "search": search_meta,
        "search_index": search_index_meta,
        "adjacency": adjacency_meta,
    }
    target = index_path(root)
    try:
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(index, sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":")) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    except OSError as exc:
        index_error = f"index not published: {exc}"
        try:
            target.unlink()
        except OSError:
            pass
    journal["status"] = "committed" if index_error is None else "failed"
    journal["error"] = index_error
    journal["finished_at"] = _stamp()
    journal["dictionary_sha256"] = index["dictionary_sha256"]
    try:
        _write_json(journal_path(root), journal)
    except OSError:
        pass
    _INDEX_CACHE.clear()
    return {"search": search_meta, "error": index_error,
            "strings": len(extras["strings"]), "evidence": len(extras["evidence"]),
            "dictionary_sha256": index["dictionary_sha256"]}


_INDEX_CACHE = {}
_SEARCH_INDEX_CACHE = {}
_ADJACENCY_CACHE = {}


def _artifact_signature(root):
    try:
        dictionary = dictionary_path(root).stat()
        search = search_path(root).stat()
        search_index = search_index_path(root).stat()
    except OSError:
        return None
    return (str(root), dictionary.st_mtime_ns, dictionary.st_size,
            search.st_mtime_ns, search.st_size,
            search_index.st_mtime_ns, search_index.st_size)


def _read_search_index(root):
    """Return the inverted index when it matches the current projections."""
    signature = _artifact_signature(root)
    if signature is None:
        return None
    cached = _SEARCH_INDEX_CACHE.get(signature)
    if cached is not None:
        return cached
    index = _read_json(search_index_path(root))
    if not isinstance(index, dict) or index.get("schema") != SEARCH_INDEX_SCHEMA:
        return None
    recorded = index.get("signature") or {}
    try:
        dictionary_stat = dictionary_path(root).stat()
        search_stat = search_path(root).stat()
    except OSError:
        return None
    if (recorded.get("dictionary_size") != dictionary_stat.st_size
            or recorded.get("dictionary_mtime_ns") != dictionary_stat.st_mtime_ns
            or recorded.get("search_size") != search_stat.st_size
            or recorded.get("search_mtime_ns") != search_stat.st_mtime_ns):
        return None
    index["_vocab_sorted"] = sorted(index.get("vocab") or {})
    _SEARCH_INDEX_CACHE.clear()
    _SEARCH_INDEX_CACHE[signature] = index
    return index


def _adjacency_signature(root):
    try:
        dictionary = dictionary_path(root).stat()
        adjacency = adjacency_path(root).stat()
    except OSError:
        return None
    return (str(root), dictionary.st_mtime_ns, dictionary.st_size,
            adjacency.st_mtime_ns, adjacency.st_size)


def _read_adjacency(root):
    """Return the adjacency index when it matches the published dictionary."""
    signature = _adjacency_signature(root)
    if signature is None:
        return None
    cached = _ADJACENCY_CACHE.get(signature)
    if cached is not None:
        return cached
    cached_index = _read_index(root)
    if cached_index is None:
        return None
    sidecar = cached_index[0]
    data = _read_json(adjacency_path(root))
    if not isinstance(data, dict) or data.get("schema") != ADJACENCY_SCHEMA:
        return None
    if (data.get("count") != sidecar.get("relationship_count")
            or data.get("digest") != sidecar.get("relationship_digest")):
        return None
    if not data.get("spans") or data.get("spans") != sidecar.get(
            "relationship_spans"):
        return None
    if (sum(len(value) for value in (data.get("out") or {}).values())
            != data.get("count")
            or sum(len(value) for value in (data.get("in") or {}).values())
            != data.get("count")):
        return None
    _ADJACENCY_CACHE.clear()
    _ADJACENCY_CACHE[signature] = data
    return data


def _read_spans(root, spans):
    """Read several dictionary byte spans with one file open."""
    if not spans:
        return []
    rows = []
    path = dictionary_path(root)
    try:
        with open(path, "rb") as handle:
            for span in spans:
                handle.seek(span[0])
                rows.append(handle.read(span[1]))
    except OSError:
        return []
    return rows


def _index_signature(root):
    try:
        dictionary = dictionary_path(root).stat()
        index = index_path(root).stat()
    except OSError:
        return None
    return (str(root), dictionary.st_mtime_ns, dictionary.st_size,
            index.st_mtime_ns, index.st_size)


class _SpanReader:
    """Reads one byte range at a time so small queries never load the dictionary."""

    def __init__(self, path):
        self.path = path

    def read(self, span):
        with open(self.path, "rb") as handle:
            handle.seek(span[0])
            return handle.read(span[1])

    def read_all(self):
        return self.path.read_bytes()


def _read_index(root):
    """Return ``(index, reader)`` when the sidecar matches the dictionary file."""
    signature = _index_signature(root)
    if signature is None:
        return None
    cached = _INDEX_CACHE.get(signature)
    if cached is not None:
        return cached
    index = _read_json(index_path(root))
    if not isinstance(index, dict) or index.get("schema") != INDEX_SCHEMA:
        return None
    dictionary = dictionary_path(root)
    try:
        stat = dictionary.stat()
    except OSError:
        return None
    if stat.st_size != index.get("dictionary_size"):
        return None
    recorded_mtime = index.get("dictionary_mtime_ns")
    if isinstance(recorded_mtime, int):
        if stat.st_mtime_ns != recorded_mtime:
            return None
    else:
        try:
            data = dictionary.read_bytes()
        except OSError:
            return None
        if hashlib.sha256(data).hexdigest() != index.get("dictionary_sha256"):
            return None
    reader = _SpanReader(dictionary)
    _INDEX_CACHE.clear()
    _INDEX_CACHE[signature] = (index, reader)
    return index, reader


def _section(index, reader, name):
    span = index.get(name)
    if not isinstance(span, list) or len(span) != 2:
        return None
    try:
        chunk = reader.read(span).decode("utf-8")
        value = json.loads(chunk)
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, list) else None


def load_records(root):
    cached = _read_index(root)
    if cached:
        index, reader = cached
        rows = _section(index, reader, "records")
        if rows is not None:
            strings = index.get("strings") or []
            evidence = index.get("evidence") or []
            return [_expand_record(row, strings, evidence) for row in rows]
    dictionary = load(root) or {}
    return dictionary.get("records", [])


def load_relationships(root):
    cached = _read_index(root)
    if cached:
        index, reader = cached
        rows = _section(index, reader, "relationships")
        if rows is not None:
            strings = index.get("strings") or []
            evidence = index.get("evidence") or []
            return [_expand_relationship(row, strings, evidence) for row in rows]
    dictionary = load(root) or {}
    return dictionary.get("relationships", [])


def load_query_dictionary(root):
    """Records and relationships only, without diagnostics/history payloads."""
    cached = _read_index(root)
    if cached:
        index, reader = cached
        records = _section(index, reader, "records")
        relationships = _section(index, reader, "relationships")
        if records is not None and relationships is not None:
            strings = index.get("strings") or []
            evidence = index.get("evidence") or []
            return {"records": [_expand_record(row, strings, evidence)
                                for row in records],
                    "relationships": [_expand_relationship(row, strings, evidence)
                                      for row in relationships]}
    return load(root) or {"records": [], "relationships": []}


def get_record(root, record_id):
    cached = _read_index(root)
    if cached:
        index, reader = cached
        span = (index.get("record_offsets") or {}).get(record_id)
        if isinstance(span, list) and len(span) == 2:
            try:
                body = reader.read(span).decode("utf-8")
                return _expand_record(json.loads(body), index.get("strings") or [],
                                      index.get("evidence") or [])
            except (UnicodeDecodeError, ValueError):
                pass
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    return get(dictionary, record_id)


def get_children(root, record_id, limit=200):
    cached = _read_index(root)
    if cached:
        index, reader = cached
        child_ids = (index.get("children") or {}).get(record_id)
        offsets = index.get("record_offsets") or {}
        if child_ids is not None:
            rows = []
            for child_id in child_ids:
                span = offsets.get(child_id)
                if not isinstance(span, list) or len(span) != 2:
                    return children(load_query_dictionary(root), record_id, limit)
                try:
                    record = json.loads(reader.read(span).decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    return children(load_query_dictionary(root), record_id, limit)
                rows.append(_expand_record(record, index.get("strings") or [],
                                           index.get("evidence") or []))
            rows.sort(key=lambda record: (TYPE_ORDER.get(record["type"], 99),
                                          record["name"]))
            return [{"id": record["id"], "type": record["type"],
                     "name": record["name"],
                     "verification": record["verification_status"],
                     "lifecycle": record["lifecycle_status"]}
                    for record in rows[:limit]]
    return children(load_query_dictionary(root), record_id, limit)


def get_parents(root, record_id, limit=20):
    chain = []
    seen = {record_id}
    current_id = record_id
    while len(chain) < limit:
        record = get_record(root, current_id)
        if record is None:
            break
        parent_id = record.get("parent_id")
        if not parent_id or parent_id in seen:
            break
        parent = get_record(root, parent_id)
        if parent is None:
            break
        chain.append({"id": parent["id"], "type": parent["type"],
                      "name": parent["name"]})
        seen.add(parent_id)
        current_id = parent_id
    if not chain:
        get_record(root, record_id)
    return chain


# ---------------------------------------------------------------------------
# document discovery (docs are not part of the source index)
# ---------------------------------------------------------------------------
def _text(root, rel, cfg, cache):
    if rel in cache:
        return cache[rel]
    path = Path(root) / rel
    try:
        if path.stat().st_size > int(cfg.get("max_file_bytes") or 3000000):
            cache[rel] = ""
            return ""
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    cache[rel] = text
    return text


def _doc_description(text):
    in_front = False
    for index, line in enumerate(text.splitlines()[:80]):
        stripped = line.strip()
        if index == 0 and stripped == "---":
            in_front = True
            continue
        if in_front:
            if stripped == "---":
                in_front = False
            continue
        if not stripped:
            continue
        if stripped.startswith("#"):
            return _word_cap(stripped.lstrip("#").strip(), 30)
        return _word_cap(re.sub(r"[*_`\[\]()>]", "", stripped), 30)
    return "Document"


def _iter_documents(root, cfg):
    # `docs` is excluded from the source index, but it is exactly where
    # documentation lives, so only the generated sub-trees are pruned here.
    excluded = set(cfg.get("excluded_directories") or DEFAULT_EXCLUDED) - {"docs"}
    skip_prefixes = ("docs/architecture/snapshots", "docs/architecture/knowledge",
                     "docs/architecture/task-scopes")
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in excluded and not name.startswith("."))
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        if rel_dir == ".":
            rel_dir = ""
        if any(rel_dir == prefix or rel_dir.startswith(prefix + "/")
               for prefix in skip_prefixes):
            dirnames[:] = []
            continue
        for filename in sorted(filenames):
            if not filename.lower().endswith(".md"):
                continue
            rel = f"{rel_dir}/{filename}" if rel_dir else filename
            if rel == "docs/architecture/INDEX.md":
                continue
            yield rel


# ---------------------------------------------------------------------------
# builder
# ---------------------------------------------------------------------------
SEED_RECORD_TYPES = frozenset(SYMBOL_TYPES)


def _clone_record(record):
    """Copy a carried record so the previous dictionary is never mutated."""
    clone = dict(record)
    for key in ("source", "aliases", "evidence", "stale_links"):
        value = record.get(key)
        if isinstance(value, dict):
            clone[key] = dict(value)
        elif isinstance(value, list):
            clone[key] = list(value)
    return clone


class _Builder:
    def __init__(self, root, snapshot, revision, cfg, plan=None, previous=None):
        self.root = root
        self.snapshot = snapshot
        self.revision = revision
        self.cfg = cfg
        self.records = {}
        self.relationships = {}
        self.unresolved = []
        self.texts = {}
        self.lines = {}
        self.files = {item["path"]: item for item in snapshot["files"]}
        self.by_file_name = {}
        self.fq_suffix = {}
        self.type_records = {}
        self.module_records = {}
        self.namespace_records = {}
        self.file_records = {}
        self.file_namespace = {}
        self.doc_fingerprints = {}
        self.plan = plan if plan is not None else {}
        self.previous = previous
        self.incremental = bool(plan and plan.get("mode") == "incremental")
        self.affected = set(plan.get("affected") or []) if self.incremental else None
        self.removed = set(plan.get("removed") or []) if self.incremental else set()
        self.previous_paths = {}
        self.seeded_ids = set(plan.get("seeded_ids") or ()) if plan else set()
        if self.incremental:
            for record in previous.get("records", []):
                path = (record.get("source") or {}).get("path")
                if path:
                    self.previous_paths[record["id"]] = path
        repo_name = _slug(root.name) or "repository"
        self.repo_id = f"repository:{repo_name}"
        self.repo_name = root.name

    def seed_previous(self):
        """Carry records of unaffected files so only affected files are re-derived."""
        affected = self.affected | self.removed
        seeded = 0
        seeded_ids = set()
        for record in self.previous.get("records", []):
            if record["type"] not in SEED_RECORD_TYPES:
                continue
            path = (record.get("source") or {}).get("path")
            if not path or path in affected:
                continue
            clone = _clone_record(record)
            self.records[clone["id"]] = clone
            seeded_ids.add(clone["id"])
            seeded += 1
            if clone["type"] in TYPE_RECORD_TYPES:
                self.type_records.setdefault(clone["name"], []).append(clone)
            self.by_file_name.setdefault((path, clone["name"]), []).append(clone)
            fqname = clone.get("fqname")
            if fqname:
                parts = fqname.split(".")
                for size in range(1, len(parts) + 1):
                    self.fq_suffix.setdefault(".".join(parts[-size:]), clone["id"])
            if clone.get("namespace"):
                self.file_namespace.setdefault(path, clone["namespace"])
        self.plan["seeded_records"] = seeded
        self.plan["seeded_ids"] = seeded_ids

    def seed_relationships(self):
        """Carry graph edges no affected file participates in.

        Knowledge links are owned by K1 records and are re-added or carried by
        reconciliation; every derived edge is seeded and then merged against
        the edges recomputed for affected files.
        """
        affected = self.affected | self.removed
        seeded = 0
        keys = set()
        for rel in self.previous.get("relationships", []):
            category = rel.get("category") or _relation_category(
                rel["type"], rel.get("relation_raw"))
            if category == "knowledge":
                continue
            if self._touches_affected(rel["from"], rel["to"], affected):
                continue
            key = (rel["from"], rel["type"], rel["to"])
            self.relationships[key] = rel
            keys.add(key)
            seeded += 1
        self.plan["seeded_relationships"] = seeded
        self.plan["seeded_rel_keys"] = keys

    def _touches_affected(self, from_id, to_id, affected):
        paths = self.previous_paths
        return (paths.get(from_id) in affected) or (paths.get(to_id) in affected)

    def _skip_path(self, path):
        return self.incremental and path not in self.affected

    def line_cache(self, path, text):
        cached = self.lines.get(path)
        if cached is None:
            cached = text.splitlines()
            self.lines[path] = cached
        return cached

    # -- record / relationship primitives --------------------------------
    def add(self, record):
        existing = self.records.get(record["id"])
        if existing is None:
            self.records[record["id"]] = record
            return record
        merged = existing["evidence"] + [
            item for item in record.get("evidence", [])
            if item not in existing["evidence"]]
        existing["evidence"] = merged[:6]
        existing["verification_status"] = _best_verification(
            existing["verification_status"], record["verification_status"])
        if not existing.get("source") and record.get("source"):
            existing["source"] = record["source"]
        return existing

    def add_rel(self, from_id, relation, to_id, description, evidence,
                verification, *, relation_raw=None, verified_fingerprint=None):
        if not from_id or not to_id or from_id == to_id:
            return
        if relation not in RELATION_TYPES:
            raise ValueError(f"Unknown relationship type: {relation}")
        key = (from_id, relation, to_id)
        existing = self.relationships.get(key)
        if existing is None:
            item = {
                "id": f"rel:{_key(from_id)}|{relation}|{_key(to_id)}",
                "from": from_id,
                "type": relation,
                "to": to_id,
                "category": _relation_category(relation, relation_raw),
                "description": _word_cap(description, REL_DESC_CAP),
                "evidence": [evidence],
                "verification": verification,
                "source_revision": self.revision,
            }
            if relation_raw:
                item["relation_raw"] = relation_raw
            if verified_fingerprint:
                item["verified_fingerprint"] = verified_fingerprint
            self.relationships[key] = item
            return
        # Seeded relationships are shared with the previous dictionary; copy
        # on merge so reconciliation can still compare against clean history.
        existing = dict(existing)
        self.relationships[key] = existing
        if evidence not in existing["evidence"]:
            existing["evidence"] = (existing["evidence"] + [evidence])[:4]
        if _relation_category(relation, relation_raw) == "http":
            existing["category"] = "http"
        existing["verification"] = _best_verification(
            existing["verification"], verification)
        existing["source_revision"] = min(existing["source_revision"],
                                          self.revision)

    def symbol_id(self, path, name, line=None):
        candidates = self.by_file_name.get((path, name)) or []
        if not candidates:
            simple = name.split(":")[-1].split(".")[-1]
            candidates = self.by_file_name.get((path, simple)) or []
        if not candidates:
            return None
        if line:
            for record in candidates:
                source = record.get("source") or {}
                if source.get("start_line", 0) <= line <= source.get("end_line", 0):
                    return record["id"]
        return sorted(candidates, key=lambda item: item["id"])[0]["id"]

    def resolve_type(self, name, preferred_file=None):
        simple = name.split(":")[-1].split(".")[-1]
        candidates = [record for record in self.type_records.get(simple, [])
                      if record["type"] in TYPE_RECORD_TYPES]
        if not candidates:
            return None
        if preferred_file:
            local = [record for record in candidates
                     if (record.get("source") or {}).get("path") == preferred_file]
            if len(local) == 1:
                return local[0]["id"]
        return sorted(candidates, key=lambda item: item["id"])[0]["id"]

    # -- build phases -----------------------------------------------------
    def build(self):
        if self.incremental:
            self.seed_previous()
            self.seed_relationships()
        self._repository()
        self._modules()
        self._folders()
        self._namespaces()
        self._files()
        self._symbols()
        self._members()
        self._objects()
        self._inheritance()
        self._documents()
        self._task_scopes()
        self._verifications()
        self._contains()
        self._graph_relationships()
        self._asset_relationships()
        self._module_dependencies()
        return self.snapshot["files"]

    def _repository(self):
        manifest = self.snapshot["manifest"]
        self.add(_record(
            "repository", self.repo_id, self.repo_name, str(self.root),
            f"Repository {self.repo_name} indexed at snapshot {manifest.get('snapshot')}.",
            None, _source(".", 1, 1), None, "",
            str(manifest.get("git_head") or ""),
            [_evidence("snapshot-manifest", "UPI snapshot manifest", "statically-extracted")],
            "statically-extracted"))

    def _modules(self):
        counts = Counter(item.get("module") or "unclassified"
                         for item in self.snapshot["files"])
        for name in sorted(counts):
            module_id = rid("module", name)
            self.module_records[name] = module_id
            self.add(_record(
                "module", module_id, name, name,
                f"Module {name} owning {counts[name]} indexed files.",
                self.repo_id, None, name, "", "",
                [_evidence("snapshot-file-ownership", f"{counts[name]} files",
                           "statically-extracted")],
                "statically-extracted"))

    def _folders(self):
        stats = {}
        for item in self.snapshot["files"]:
            parts = Path(item["path"]).parts[:-1]
            module = item.get("module") or "unclassified"
            for depth in range(1, len(parts) + 1):
                rel = "/".join(parts[:depth])
                entry = stats.setdefault(rel, {"files": 0, "modules": Counter()})
                entry["files"] += 1
                entry["modules"][module] += 1
        for rel in sorted(stats, key=lambda value: (value.count("/"), value)):
            module = stats[rel]["modules"].most_common(1)[0][0]
            parent_rel = rel.rsplit("/", 1)[0] if "/" in rel else None
            parent_id = rid("folder", parent_rel) if parent_rel else self.repo_id
            self.add(_record(
                "folder", rid("folder", rel), rel.rsplit("/", 1)[-1], rel,
                f"Folder {rel} containing {stats[rel]['files']} indexed files.",
                parent_id, None, module, "", "",
                [_evidence("file-path", "derived from indexed file paths",
                           "statically-extracted")],
                "statically-extracted"))

    def _namespaces(self):
        grouped = {}
        for item in self.snapshot["files"]:
            namespace = item.get("namespace")
            if namespace:
                grouped.setdefault(namespace, []).append(item)
        for namespace in sorted(grouped):
            items = sorted(grouped[namespace], key=lambda item: item["path"])
            first = items[0]
            module = Counter(item.get("module") or "unclassified"
                             for item in items).most_common(1)[0][0]
            text = _text(self.root, first["path"], self.cfg, self.texts)
            line = 1
            match = re.search(r"^\s*namespace\s+" + re.escape(namespace), text, re.M)
            if match:
                line = text.count("\n", 0, match.start()) + 1
            self.namespace_records[namespace] = rid("namespace", namespace)
            self.add(_record(
                "namespace", rid("namespace", namespace), namespace, namespace,
                f"Namespace {namespace} declared across {len(items)} files.",
                self.module_records.get(module, self.repo_id),
                _source(first["path"], line, line), module,
                _record_fingerprint(first.get("sha256"), "namespace", namespace,
                                    _source(first["path"], line, line)),
                first.get("sha256") or "",
                [_evidence("source-namespace-declaration",
                           f"declared in {first['path']}", "statically-extracted")],
                "statically-extracted"))

    def _files(self):
        for item in sorted(self.snapshot["files"], key=lambda row: row["path"]):
            path = item["path"]
            parts = Path(path).parts[:-1]
            parent_id = rid("folder", "/".join(parts)) if parts else self.repo_id
            namespace = item.get("namespace")
            kind = item.get("kind") or "source"
            description = f"{kind} file"
            if namespace:
                description += f" in namespace {namespace}"
            description += f" with {item.get('symbols', 0)} indexed declarations."
            record_id = rid("file", path)
            self.file_records[path] = record_id
            if namespace:
                self.file_namespace[path] = namespace
            self.add(_record(
                "file", record_id, Path(path).name, path, description, parent_id,
                _source(path, 1, max(1, int(item.get("lines") or 1))),
                item.get("module") or "unclassified",
                _record_fingerprint(item.get("sha256"), "file", path,
                                    _source(path, 1, item.get("lines") or 1)),
                item.get("sha256") or "",
                [_evidence("snapshot-file-index",
                           f"{kind} file from UPI snapshot", "statically-extracted")],
                "statically-extracted", kind_raw=kind, namespace=namespace,
                file_metadata=item.get("file_metadata")))

    def _asset_relationships(self):
        if "inventory" not in self.snapshot:
            return
        asset_suffixes = set().union(*(extensions for kind, extensions in inventory.KINDS.items()
                                       if kind in {"image", "font", "audio", "video", "archive", "binary"}))
        assets = {path for path in self.files
                  if Path(path).suffix.lower() in asset_suffixes
                  and not self.files[path].get("file_metadata", {}).get("metadata_only")}
        if not assets:
            return
        asset_change = bool(self.incremental and any(
            Path(path).suffix.lower() in asset_suffixes for path in self.affected | self.removed))
        pattern = re.compile(r"""['"]((?:(?:\.\.?/)+|/)?(?:[@\w.-]+/)*[\w .-]+\.[A-Za-z0-9]+)(?:[?#][^'"]*)?['"]""")
        text_kinds = {"source", "script", "configuration", "deployment", "schema", "documentation"}
        for path, item in self.files.items():
            if self.incremental and not asset_change and path not in self.affected:
                continue
            if (item.get("file_metadata", {}).get("metadata_only") or
                    inventory.KINDS_BY_SUFFIX.get(Path(path).suffix.lower()) not in text_kinds):
                continue
            source = _text(self.root, path, self.cfg, self.texts)
            for match in pattern.finditer(source):
                value = match.group(1)
                if Path(value).suffix.lower() not in asset_suffixes:
                    continue
                import posixpath
                if value.startswith("/"):
                    candidates = {value.lstrip("/")}
                elif value.startswith("."):
                    candidates = {posixpath.normpath(posixpath.join(posixpath.dirname(path), value))}
                else:
                    # Bare path is only usable when uniquely traceable in this inventory.
                    candidates = {value, posixpath.normpath(posixpath.join(posixpath.dirname(path), value))}
                found = assets.intersection(candidates)
                if len(found) != 1:
                    continue
                target = next(iter(found))
                line = source.count("\n", 0, match.start()) + 1
                self.add_rel(self.file_records.get(path), "references", self.file_records.get(target),
                             "References a project asset through a static literal.",
                             _evidence("asset-path-literal", f"{path}:{line}", "statically-extracted"),
                             "statically-extracted", relation_raw="ASSET_USAGE")

    def _declared_type(self, path, name, line):
        text = _text(self.root, path, self.cfg, self.texts)
        lines = text.splitlines()
        if 1 <= line <= len(lines):
            match = re.search(r"\b(class|interface|struct|enum|record|type)\s+"
                              + re.escape(name) + r"\b", lines[line - 1])
            if match:
                keyword = match.group(1)
                if keyword == "class":
                    return "class", "class"
                if keyword == "interface":
                    return "interface", "interface"
                if keyword == "struct":
                    return "struct", "struct"
                if keyword == "enum":
                    return "enum", "enum"
                if keyword == "record":
                    return "class", "record"
                return "class", "type-alias"
        return "class", "type"

    def _semantic_type(self, kind):
        kind = (kind or "").lower()
        if kind == "record":
            return "class", "record"
        if kind in ("class", "interface", "struct", "enum"):
            return kind, kind
        if kind in ("component",):
            return "component", "component"
        return "class", kind or "type"

    def _symbols(self):
        heuristic = {}
        for item in self.snapshot.get("symbols") or []:
            heuristic.setdefault(item["file"], []).append(item)
        semantic = {}
        for item in self.snapshot.get("semantic_symbols") or []:
            semantic.setdefault(item["file"], []).append(item)

        # semantic non-method records first so containing types resolve
        fqmap = {}
        for path in sorted(semantic):
            item = self.files.get(path)
            if not item or self._skip_path(path):
                continue
            for symbol in sorted(semantic[path], key=lambda row: (row.get("start_line", 0),
                                                                 row.get("name", ""))):
                kind = (symbol.get("kind") or "").lower()
                if kind in ("method", "constructor", "property", "field"):
                    continue
                record_type, raw = self._semantic_type(kind)
                if Path(path).suffix.lower() in (".tsx", ".jsx") and record_type == "class":
                    record_type, raw = "component", "component"
                source = _source(path, symbol.get("start_line", 1),
                                 symbol.get("end_line", symbol.get("start_line", 1)))
                text = _text(self.root, path, self.cfg, self.texts)
                lines = self.line_cache(path, text)
                content = _content_fingerprint(text, source["start_line"],
                                               source["end_line"], lines)
                qname = symbol.get("fqname") or symbol.get("name")
                key = qname
                record_id = rid(record_type, f"{path}#{key}")
                record = _record(
                    record_type, record_id, symbol.get("name"), qname,
                    f"{raw} {symbol.get('name')} declared in {Path(path).name}.",
                    self._semantic_parent(symbol, item, fqmap), source,
                    item.get("module") or "unclassified",
                    _record_fingerprint(item.get("sha256"), record_type,
                                        symbol.get("name"), source, content),
                    item.get("sha256") or "",
                    [_evidence("semantic-symbol",
                               f"{kind} from {symbol.get('provider')} provider",
                               "compiler-confirmed")],
                    "compiler-confirmed", kind_raw=raw,
                    signature=symbol.get("signature"),
                    provider=symbol.get("provider"), fqname=qname,
                    namespace=self.file_namespace.get(path),
                    content_fingerprint=content,
                    rename_fingerprint=_name_free_fingerprint(
                        text, source["start_line"], source["end_line"],
                        symbol.get("name"), lines))
                record["qualified_name"] = qname or record["qualified_name"]
                stored = self.add(record)
                fqmap[qname] = record_id
                parts = qname.split(".")
                for size in range(1, len(parts) + 1):
                    self.fq_suffix.setdefault(".".join(parts[-size:]), record_id)
                self.by_file_name.setdefault((path, symbol.get("name")), []).append(stored)
                if record_type in TYPE_RECORD_TYPES:
                    self.type_records.setdefault(symbol.get("name"), []).append(stored)

        # overloads share a qualified name; disambiguate by parameter types
        overload_groups = {}
        for path, rows in semantic.items():
            if self._skip_path(path):
                continue
            for symbol in rows:
                if (symbol.get("kind") or "").lower() in ("method", "constructor"):
                    overload_groups.setdefault(
                        (path, symbol.get("fqname") or symbol.get("name")), []).append(
                        symbol)

        # semantic methods and members
        for path in sorted(semantic):
            item = self.files.get(path)
            if not item or self._skip_path(path):
                continue
            for symbol in sorted(semantic[path], key=lambda row: (row.get("start_line", 0),
                                                                 row.get("name", ""))):
                kind = (symbol.get("kind") or "").lower()
                if kind not in ("method", "constructor", "property", "field"):
                    continue
                record_type = "property" if kind == "property" else (
                    "field" if kind == "field" else "method")
                source = _source(path, symbol.get("start_line", 1),
                                 symbol.get("end_line", symbol.get("start_line", 1)))
                text = _text(self.root, path, self.cfg, self.texts)
                lines = self.line_cache(path, text)
                content = _content_fingerprint(text, source["start_line"],
                                               source["end_line"], lines)
                qname = symbol.get("fqname") or symbol.get("name")
                parent_id = self._semantic_parent(symbol, item, fqmap)
                param_key = _signature_params(symbol.get("signature"))
                ambiguous = False
                id_key = f"{path}#{qname}"
                group = overload_groups.get((path, qname)) or []
                if len(group) > 1:
                    keys = [_signature_params(row.get("signature")) for row in group]
                    if not param_key or keys.count(param_key) > 1:
                        ambiguous = True
                        id_key = (f"{path}#{qname}({param_key or 'args'})"
                                  f"~{content[:8]}")
                    else:
                        id_key = f"{path}#{qname}({param_key})"
                record_id = rid(record_type, id_key)
                record = _record(
                    record_type, record_id, symbol.get("name"), qname,
                    self._member_description(record_type, symbol),
                    parent_id, source, item.get("module") or "unclassified",
                    _record_fingerprint(item.get("sha256"), record_type,
                                        symbol.get("name"), source, content),
                    item.get("sha256") or "",
                    [_evidence("semantic-symbol",
                               f"{kind} from {symbol.get('provider')} provider",
                               "compiler-confirmed")],
                    "needs-verification" if ambiguous else "compiler-confirmed",
                    signature=symbol.get("signature"),
                    provider=symbol.get("provider"), fqname=qname,
                    namespace=self.file_namespace.get(path),
                    content_fingerprint=content,
                    rename_fingerprint=_name_free_fingerprint(
                        text, source["start_line"], source["end_line"],
                        symbol.get("name"), lines),
                    overload_key=param_key if len(group) > 1 else None,
                    identity_ambiguous=ambiguous)
                stored = self.add(record)
                self.by_file_name.setdefault((path, symbol.get("name")), []).append(stored)
                if record_type == "method":
                    self._parameters(stored, symbol, item)
        # heuristic symbols, merged into semantic records where they overlap
        for path in sorted(heuristic):
            item = self.files.get(path)
            if not item or self._skip_path(path):
                continue
            rows = sorted(heuristic[path], key=lambda row: (row["start_line"], row["name"]))
            type_rows = [row for row in rows if row["kind"] == "type"]
            semantic_rows = semantic.get(path) or []
            for symbol in rows:
                overlap = None
                for other in semantic_rows:
                    if other.get("name") != symbol["name"]:
                        continue
                    if (other.get("start_line", 0) <= symbol["start_line"]
                            <= other.get("end_line", 0)):
                        overlap = other
                        break
                if overlap is not None:
                    continue
                source = _source(path, symbol["start_line"], symbol["end_line"])
                text = _text(self.root, path, self.cfg, self.texts)
                lines = self.line_cache(path, text)
                content = _content_fingerprint(
                    text, source["start_line"], source["end_line"], lines)
                suffix = Path(path).suffix.lower()
                if symbol["kind"] == "type":
                    record_type, raw = self._declared_type(path, symbol["name"],
                                                           symbol["start_line"])
                else:
                    record_type, raw = "function", "function"
                enclosing = None
                for candidate in type_rows:
                    if (candidate["start_line"] <= symbol["start_line"]
                            and candidate["end_line"] >= symbol["end_line"]
                            and candidate["name"] != symbol["name"]):
                        if enclosing is None or (candidate["end_line"] - candidate["start_line"]
                                                 < enclosing["end_line"] - enclosing["start_line"]):
                            enclosing = candidate
                if record_type == "function" and enclosing is not None:
                    record_type = "method"
                if suffix in (".tsx", ".jsx") and symbol["name"][:1].isupper():
                    if record_type in ("function", "class"):
                        record_type, raw = "component", "component"
                if enclosing is not None:
                    qname = f"{enclosing['name']}.{symbol['name']}"
                else:
                    qname = symbol["name"]
                record_id = rid(record_type, f"{path}#{qname}")
                ambiguous = False
                if record_id in self.records:
                    # Duplicate declarations are disambiguated by body hash, not
                    # by encounter order, so reordering does not change IDs.
                    token = (content or _sha256_text(symbol["name"]))[:8]
                    candidate = rid(record_type, f"{path}#{qname}~{token}")
                    counter = 2
                    while candidate in self.records:
                        candidate = rid(record_type, f"{path}#{qname}~{token}-{counter}")
                        counter += 1
                    ambiguous = candidate.endswith(f"~{token}-2")
                    qname = f"{qname}~{token}"
                    record_id = candidate
                parent_id = self.file_records.get(path, self.repo_id)
                if record_type == "method" and enclosing is not None:
                    parent_id = self._heuristic_type_id(path, enclosing["name"])
                description = {
                    "component": f"UI component {symbol['name']} declared in {Path(path).name}.",
                    "function": f"Function {symbol['name']}.",
                    "method": f"Method {symbol['name']}.",
                }.get(record_type, f"{raw} {symbol['name']} declared in {Path(path).name}.")
                record = _record(
                    record_type, record_id, symbol["name"], qname, description,
                    parent_id, source, item.get("module") or "unclassified",
                    _record_fingerprint(item.get("sha256"), record_type,
                                        symbol["name"], source, content),
                    item.get("sha256") or "",
                    [_evidence("heuristic-symbol",
                               "declaration scan of indexed source", "inferred")],
                    "needs-verification" if ambiguous else "inferred", kind_raw=raw,
                    namespace=self.file_namespace.get(path),
                    content_fingerprint=content,
                    rename_fingerprint=_name_free_fingerprint(
                        text, source["start_line"], source["end_line"],
                        symbol["name"], lines),
                    identity_ambiguous=ambiguous)
                self.add(record)
                self.by_file_name.setdefault((path, symbol["name"]), []).append(record)
                if record_type in TYPE_RECORD_TYPES:
                    self.type_records.setdefault(symbol["name"], []).append(record)

    def _heuristic_type_id(self, path, name):
        for record in self.by_file_name.get((path, name), []):
            if record["type"] in TYPE_RECORD_TYPES:
                return record["id"]
        return self.file_records.get(path, self.repo_id)

    def _semantic_parent(self, symbol, file_item, fqmap):
        fqname = symbol.get("fqname") or symbol.get("name") or ""
        parts = fqname.split(".")
        for end in range(len(parts) - 1, 0, -1):
            parent = ".".join(parts[:end])
            if parent in fqmap:
                return fqmap[parent]
        containing = symbol.get("containing")
        if containing:
            parent = self.fq_suffix.get(containing)
            if parent:
                return parent
        return self.file_records.get(file_item["path"], self.repo_id)

    def _member_description(self, record_type, symbol):
        sig = symbol.get("signature")
        if record_type == "method" and sig:
            return _word_cap(f"Method {symbol.get('name')} signature {sig}.", 20)
        return f"Member {symbol.get('name')} of its containing type."

    def _parameters(self, method_record, symbol, file_item):
        signature = symbol.get("signature") or ""
        match = re.search(r"\(([^)]*)\)", signature)
        if not match:
            return
        inner = match.group(1).strip()
        if not inner:
            return
        for position, part in enumerate(_split_top(inner)[:32]):
            cleaned = re.sub(r"^(?:ref|out|in|params|this)\s+", "", part.strip())
            typed = re.match(r"(.+?)\s+([A-Za-z_]\w*)(?:\s*=.*)?$", cleaned)
            if typed:
                name, type_name = typed.group(2), typed.group(1).strip()
            elif re.fullmatch(r"[A-Za-z_]\w*", cleaned):
                name, type_name = cleaned, None
            else:
                continue
            source = method_record.get("source") or _source(file_item["path"], 1, 1)
            content = _sha256_text(f"{signature}:{position}:{name}")
            record = _record(
                "parameter", rid("parameter", f"{method_record['id']}#{name}"),
                name, f"{method_record['qualified_name']}({name})",
                f"Parameter {name}" + (f" of type {type_name}." if type_name else "."),
                method_record["id"], source,
                file_item.get("module") or "unclassified",
                _record_fingerprint(file_item.get("sha256"), "parameter", name, source,
                                    content),
                file_item.get("sha256") or "",
                [_evidence("semantic-signature",
                           "compiler provider method signature", "compiler-confirmed")],
                "compiler-confirmed", type_name=type_name, position=position,
                namespace=method_record.get("namespace"), content_fingerprint=content)
            self.add(record)
            self.by_file_name.setdefault((file_item["path"], name), []).append(record)

    def _members(self):
        typed_by_path = {}
        for record in self.records.values():
            if record["type"] in TYPE_RECORD_TYPES:
                record_path = (record.get("source") or {}).get("path")
                if record_path:
                    typed_by_path.setdefault(record_path, []).append(record)
        for item in sorted(self.snapshot["files"], key=lambda row: row["path"]):
            path = item["path"]
            if self._skip_path(path):
                continue
            for member in item.get("typed_members") or []:
                name = member.get("name")
                line = member.get("line")
                if not name or not line:
                    continue
                text = _text(self.root, path, self.cfg, self.texts)
                lines = self.line_cache(path, text)
                if not (1 <= line <= len(lines)):
                    continue
                if not re.search(rf"\b{re.escape(name)}\s*(?:[;=]|\{{)", lines[line - 1]):
                    continue
                parent = None
                for record in typed_by_path.get(path, ()):
                    if (record["type"] in TYPE_RECORD_TYPES
                            and record["source"]["start_line"] <= line <= record["source"]["end_line"]):
                        if parent is None or (record["source"]["end_line"] - record["source"]["start_line"]
                                              < parent["source"]["end_line"] - parent["source"]["start_line"]):
                            parent = record
                if parent is None:
                    continue
                if self.by_file_name.get((path, name)):
                    continue
                source = _source(path, line, line)
                content = _sha256_text(re.sub(r"\s+", " ", lines[line - 1]).strip())
                record = _record(
                    "field", rid("field", f"{path}#{parent['qualified_name']}.{name}"),
                    name, f"{parent['qualified_name']}.{name}",
                    f"Field {name}" + (f" of type {member.get('type')}."
                                       if member.get("type") else "."),
                    parent["id"], source, item.get("module") or "unclassified",
                    _record_fingerprint(item.get("sha256"), "field", name, source,
                                        content),
                    item.get("sha256") or "",
                    [_evidence("typed-member-scan",
                               "declaration heuristic, may include locals", "inferred")],
                    "inferred", type_name=member.get("type"),
                    namespace=self.file_namespace.get(path),
                    content_fingerprint=content,
                    rename_fingerprint=_name_free_fingerprint(text, line, line, name,
                                                              lines))
                self.add(record)
                self.by_file_name.setdefault((path, name), []).append(record)

    def _objects(self):
        pattern = re.compile(
            r"(?:(?P<var>[A-Za-z_$][\w$]*)\s*=\s*)?new\s+(?P<type>[A-Za-z_][\w.]*)"
            r"\s*(?:<[^;\n()]*>)?\s*\(")
        scoped_by_path = {}
        for record in self.records.values():
            if record["type"] in ("method", "function", "component"):
                record_path = (record.get("source") or {}).get("path")
                if record_path:
                    scoped_by_path.setdefault(record_path, []).append(record)
        for item in sorted(self.snapshot["files"], key=lambda row: row["path"]):
            path = item["path"]
            if self._skip_path(path):
                continue
            if Path(path).suffix.lower() not in (".cs", ".ts", ".tsx", ".js", ".jsx", ".py"):
                continue
            text = _text(self.root, path, self.cfg, self.texts)
            if not text:
                continue
            for match in list(pattern.finditer(text))[:200]:
                type_name = match.group("type").split(".")[-1]
                line = text.count("\n", 0, match.start()) + 1
                var = match.group("var")
                content = _sha256_text(re.sub(r"\s+", " ", match.group(0)).strip())
                token = content[:8]
                if var:
                    key = f"{path}#{var}~{token}"
                    name = var
                else:
                    key = f"{path}#{type_name}~{token}"
                    name = f"{type_name} instance"
                record_id = rid("object", key)
                counter = 2
                while record_id in self.records:
                    record_id = rid("object", f"{key}-{counter}")
                    counter += 1
                parent = None
                for record in scoped_by_path.get(path, ()):
                    if (record["type"] in ("method", "function", "component")
                            and record["source"]["start_line"] <= line <= record["source"]["end_line"]):
                        if parent is None or (record["source"]["end_line"] - record["source"]["start_line"]
                                              < parent["source"]["end_line"] - parent["source"]["start_line"]):
                            parent = record
                source = _source(path, line, line)
                record = _record(
                    "object", record_id, name,
                    f"{parent['qualified_name'] if parent else Path(path).stem}.{name}",
                    f"Static declaration of {type_name} at line {line}; not runtime evidence.",
                    parent["id"] if parent else self.file_records.get(path),
                    source, item.get("module") or "unclassified",
                    _record_fingerprint(item.get("sha256"), "object", name, source,
                                        content),
                    item.get("sha256") or "",
                    [_evidence("instantiation-scan",
                               "source-text new expression", "statically-extracted")],
                    "statically-extracted", instance_kind="static-declaration",
                    type_name=type_name,
                    namespace=self.file_namespace.get(path),
                    content_fingerprint=content,
                    rename_fingerprint=_sha256_text(re.sub(
                        rf"(?<![\w$]){re.escape(str(name))}(?![\w$])", "NAME",
                        re.sub(r"\s+", " ", match.group(0)).strip())))
                self.add(record)
                target = self.resolve_type(type_name, preferred_file=path)
                if target:
                    self.add_rel(record["id"], "instantiates", target,
                                 f"instantiates {target.split('#')[-1]}",
                                 _evidence("instantiation-scan", f"new {type_name} at line {line}",
                                           "statically-extracted"),
                                 "statically-extracted", relation_raw="INSTANTIATES")
                else:
                    self.unresolved.append({
                        "kind": "unresolved-instantiation",
                        "from": record["id"], "target": type_name,
                        "line": line, "reason": "type not indexed",
                    })

    def _inheritance(self):
        csharp = re.compile(r"\bclass\s+(?P<name>[A-Za-z_]\w*)\s*(?:<[^>\n]*>)?\s*:\s*(?P<bases>[^\n{]+)")
        typescript = re.compile(r"\bclass\s+(?P<name>[A-Za-z_]\w*)[^\n{]*?\bextends\s+(?P<base>[A-Za-z_][\w.]*)")
        for item in sorted(self.snapshot["files"], key=lambda row: row["path"]):
            path = item["path"]
            if self._skip_path(path):
                continue
            if Path(path).suffix.lower() not in (".cs", ".ts", ".tsx", ".js", ".jsx"):
                continue
            text = _text(self.root, path, self.cfg, self.texts)
            if not text:
                continue
            for match in csharp.finditer(text):
                owner = self._heuristic_type_id(path, match.group("name"))
                bases = re.split(r",", re.sub(r"\bwhere\b.*$", "", match.group("bases")))
                for base in bases:
                    base = re.sub(r"<.*", "", base.strip())
                    if not base:
                        continue
                    relation = "implements" if re.match(r"I[A-Z]", base) else "inherits"
                    self._inheritance_edge(owner, base, relation, path, match.start(), text)
            for match in typescript.finditer(text):
                owner = self._heuristic_type_id(path, match.group("name"))
                self._inheritance_edge(owner, match.group("base"), "inherits", path,
                                       match.start(), text)

    def _inheritance_edge(self, owner_id, base, relation, path, offset, text):
        target = self.resolve_type(base, preferred_file=None)
        line = text.count("\n", 0, offset) + 1
        if not target:
            self.unresolved.append({
                "kind": "unresolved-inheritance", "from": owner_id,
                "target": base, "line": line, "file": path,
                "reason": "base type not indexed",
            })
            return
        self.add_rel(owner_id, relation, target,
                     f"{relation} {base}",
                     _evidence("declaration-scan", f"{base} at line {line}",
                               "statically-extracted"),
                     "statically-extracted",
                     relation_raw="IMPLEMENTS_INTERFACE" if relation == "implements" else "INHERITS")

    def _documents(self):
        if "inventory" in self.snapshot:
            paths = (row["path"] for row in self.snapshot["files"]
                     if row["path"].lower().endswith(".md") and
                     not row.get("file_metadata", {}).get("metadata_only"))
        else:
            paths = _iter_documents(self.root, self.cfg)
        for rel in paths:
            if inventory.sensitive(rel) or inventory.safe_regular(self.root, rel) is None:
                continue
            path = self.root / rel
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                fingerprint = _sha256_file(path)
            except OSError:
                continue
            self.doc_fingerprints[rel] = fingerprint
            self.add(_record(
                "document", rid("document", rel), Path(rel).stem, rel,
                _doc_description(inventory.sanitized(text)), self.file_records.get(rel, self.repo_id),
                _source(rel, 1, max(1, len(text.splitlines()))), None,
                fingerprint, fingerprint,
                [_evidence("document-discovery", "markdown file", "statically-extracted")],
                "statically-extracted"))

    def _task_scopes(self):
        folder = self.root / "docs" / "architecture" / "task-scopes"
        if not folder.is_dir():
            return
        for manifest_path in sorted(folder.glob("*.json")):
            manifest = _read_json(manifest_path)
            if not isinstance(manifest, dict):
                continue
            task_text = str(manifest.get("task") or "").strip()
            if not task_text:
                continue
            rel_manifest = manifest_path.relative_to(self.root).as_posix()
            report_path = manifest.get("report_path")
            source_rel = report_path if isinstance(report_path, str) and inventory.safe_regular(self.root, report_path) and not inventory.sensitive(report_path) else rel_manifest
            stem = manifest_path.stem
            record_id = rid("task", f"scope/{stem}")
            self.add(_record(
                "task", record_id, _word_cap(task_text, 10), rel_manifest,
                _word_cap(task_text, 300), self.repo_id,
                _source(source_rel, 1, 1), None, "", "",
                [_evidence("task-manifest", "historical task scope manifest",
                           "statically-extracted")],
                "statically-extracted", lifecycle="archived", topic=f"scope/{stem}",
                canonical_path=source_rel))
            for entry in (manifest.get("selected_files") or [])[:40]:
                if not isinstance(entry, dict):
                    continue
                target_path = entry.get("path")
                if target_path in self.file_records:
                    self.add_rel(record_id, "documents", self.file_records[target_path],
                                 f"documents {Path(target_path).name}",
                                 _evidence("task-manifest", "selected by task manifest",
                                           "statically-extracted"),
                                 "statically-extracted")
                for symbol in (entry.get("symbols") or [])[:10]:
                    if isinstance(symbol, dict) and symbol.get("name"):
                        target = self.symbol_id(target_path, symbol["name"],
                                                symbol.get("line"))
                        if target:
                            self.add_rel(record_id, "documents", target,
                                         f"documents {symbol['name']}",
                                         _evidence("task-manifest",
                                                   "selected symbol by task manifest",
                                                   "statically-extracted"),
                                         "statically-extracted")

    def _verifications(self):
        for item in sorted(self.snapshot["files"], key=lambda row: row["path"]):
            path = item["path"]
            if item.get("kind") != "test":
                continue
            record_id = rid("verification", path)
            self.add(_record(
                "verification", record_id, Path(path).stem, path,
                f"Verification file {Path(path).name}.", self.file_records.get(path),
                _source(path, 1, max(1, int(item.get("lines") or 1))),
                item.get("module") or "unclassified",
                _record_fingerprint(item.get("sha256"), "verification", path,
                                    _source(path, 1, item.get("lines") or 1)),
                item.get("sha256") or "",
                [_evidence("test-file", "indexed test file", "statically-extracted")],
                "statically-extracted"))
            module_id = self.module_records.get(item.get("module") or "unclassified")
            if module_id:
                self.add_rel(record_id, "verifies", module_id,
                             f"verifies module {item.get('module')}",
                             _evidence("test-file-ownership",
                                       "test filename module ownership", "inferred"),
                             "inferred")

    def _contains(self):
        for record in list(self.records.values()):
            if record["id"] in self.seeded_ids:
                continue
            parent = record.get("parent_id")
            if parent and parent in self.records:
                self.add_rel(parent, "contains", record["id"],
                             f"contains {record['name']}",
                             _evidence("record-parent", "record hierarchy",
                                       record["verification_status"]),
                             record["verification_status"])
        for item in self.snapshot["files"]:
            if self._skip_path(item["path"]):
                continue
            module_id = self.module_records.get(item.get("module") or "unclassified")
            file_id = self.file_records.get(item["path"])
            if module_id and file_id:
                self.add_rel(module_id, "contains", file_id,
                             f"contains {Path(item['path']).name}",
                             _evidence("file-ownership", "module ownership",
                                       "statically-extracted"),
                             "statically-extracted")
        # Logical namespace membership is a relationship, not a second parent.
        for record in list(self.records.values()):
            if record["type"] not in TYPE_RECORD_TYPES or record["id"] in self.seeded_ids:
                continue
            path = (record.get("source") or {}).get("path")
            namespace_id = self.namespace_records.get(self.file_namespace.get(path, ""))
            if namespace_id:
                self.add_rel(namespace_id, "contains", record["id"],
                             f"contains {record['name']}",
                             _evidence("namespace-declaration", "type declared in namespace",
                                       "statically-extracted"),
                             "statically-extracted")

    def _graph_relationships(self):
        edges = list(self.snapshot.get("edges") or []) + list(self.snapshot.get("semantic_edges") or [])
        for edge in edges:
            if self.incremental and not (
                    edge.get("from") in self.affected or edge.get("to") in self.affected):
                continue
            raw = edge.get("relation") or ""
            relation = EDGE_RELATION_MAP.get(raw)
            from_path = edge.get("from")
            to_path = edge.get("to")
            if not relation:
                self.unresolved.append({
                    "kind": "unmapped-relation", "relation_raw": raw,
                    "from": from_path, "to": to_path,
                    "reason": "relationship outside K1 vocabulary",
                })
                continue
            from_id = (self.symbol_id(from_path, edge.get("from_symbol"), None)
                       if edge.get("from_symbol") else None)
            to_id = (self.symbol_id(to_path, edge.get("to_symbol"), None)
                     if edge.get("to_symbol") else None)
            from_id = from_id or self.file_records.get(from_path)
            to_id = to_id or self.file_records.get(to_path)
            if not from_id or not to_id:
                self.unresolved.append({
                    "kind": "unresolved-relationship", "relation_raw": raw,
                    "from": from_path, "to": to_path,
                    "from_symbol": edge.get("from_symbol"),
                    "to_symbol": edge.get("to_symbol"),
                    "reason": "endpoint not indexed",
                })
                continue
            confidence = str(edge.get("confidence") or "")
            verification = CONFIDENCE_TO_STATE.get(
                confidence,
                "inferred" if "inferred" in confidence else "statically-extracted")
            detail = str(edge.get("evidence") or raw)
            self.add_rel(
                from_id, relation, to_id,
                f"{relation} {Path(to_path or '').name}",
                _evidence("dependency-edge", detail, verification),
                verification, relation_raw=raw)

    def _module_dependencies(self):
        pairs = {}
        for rel in self.relationships.values():
            if rel.get("category") not in DEPENDENCY_CATEGORIES:
                continue
            source = self.records.get(rel["from"])
            target = self.records.get(rel["to"])
            if not source or not target:
                continue
            from_module = source.get("module")
            to_module = target.get("module")
            if not from_module or not to_module or from_module == to_module:
                continue
            entry = pairs.setdefault((from_module, to_module),
                                     {"count": 0, "states": set(), "types": Counter()})
            entry["count"] += 1
            entry["states"].add(rel["verification"])
            entry["types"][rel["type"]] += 1
        for (from_module, to_module), entry in sorted(pairs.items()):
            states = entry["states"]
            if states == {"compiler-confirmed"}:
                verification = "compiler-confirmed"
            elif "inferred" in states:
                verification = "inferred"
            else:
                verification = "statically-extracted"
            top = ", ".join(name for name, _count in entry["types"].most_common(3))
            self.add_rel(
                self.module_records[from_module], "depends-on",
                self.module_records[to_module],
                f"{top} ({entry['count']} edges)",
                _evidence("module-edge-aggregation",
                          f"{entry['count']} cross-module edges", verification),
                verification)


def _split_top(value):
    parts, depth, current = [], 0, []
    for char in value:
        if char in "(<[": 
            depth += 1
        elif char in ")>]":
            depth = max(0, depth - 1)
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    if current:
        parts.append("".join(current))
    return [part for part in (item.strip() for item in parts) if part]


# ---------------------------------------------------------------------------
# build / reconcile
# ---------------------------------------------------------------------------
TRACKED_FIELDS = ("name", "qualified_name", "description", "parent_id", "module",
                  "fingerprint", "content_fingerprint", "signature", "kind_raw",
                  "namespace", "type_name", "position", "overload_key",
                  "verification_status", "lifecycle_status")


def _tracked(record):
    """Fields whose change means the record's knowledge changed.

    Source line numbers and the file-level hash are intentionally excluded:
    unrelated edits in the same file must not bump every record, and a moved
    element with an unchanged body keeps its identity.
    """
    return tuple(record.get(key) for key in TRACKED_FIELDS)


def _carry_identity(record, previous):
    for key in ("created_revision", "created_at", "aliases", "topic",
                "canonical_path", "status", "superseded_by", "stale_links",
                "instance_kind"):
        if key in previous and key not in record:
            record[key] = previous[key]
    if not record.get("created_revision"):
        record["created_revision"] = record.get("updated_revision") or 0


def _mark_needs_verification(record, target_id, reason):
    record["verification_status"] = "needs-verification"
    links = record.setdefault("stale_links", [])
    entry = {"id": target_id, "reason": reason}
    if entry not in links:
        links.append(entry)
        del links[:-20]


def _unique_name_map(records, path):
    grouped = {}
    for record in records:
        if record["type"] not in SYMBOL_TYPES:
            continue
        if (record.get("source") or {}).get("path") != path:
            continue
        grouped.setdefault((record["type"], record["name"]), []).append(record)
    return {key: rows[0] for key, rows in grouped.items() if len(rows) == 1}


def _rel_content(rel):
    """Relationship fields whose change is a real knowledge change."""
    return (rel.get("description"), rel.get("category"),
            tuple((item.get("kind"), item.get("detail"), item.get("confidence"))
                  for item in rel.get("evidence") or []),
            rel.get("verification"), rel.get("relation_raw"),
            rel.get("verified_fingerprint"), rel.get("current_fingerprint"))


def _reconcile(previous, current, revision, plan=None):
    if not previous or previous.get("schema") not in (KNOWLEDGE_SCHEMA, *LEGACY_SCHEMAS):
        return current
    legacy = previous.get("schema") in LEGACY_SCHEMAS
    prev_records = {record["id"]: record for record in previous.get("records", [])}
    cur_records = {record["id"]: record for record in current.get("records", [])}
    seeded = (plan or {}).get("seeded_ids") or set()
    remap = {}
    current_remap = {}
    used = set()
    pending_ambiguous = set()
    stats = {"renamed": 0, "relocated": 0, "ambiguous_identity": 0}

    # 1. file renames: identical content fingerprint, different path
    prev_files = sorted((rec for rec in prev_records.values() if rec["type"] == "file"),
                        key=lambda rec: rec["id"])
    cur_files = sorted((rec for rec in cur_records.values() if rec["type"] == "file"),
                       key=lambda rec: rec["id"])
    added_files = [rec for rec in cur_files if rec["id"] not in prev_records]
    preserve_file_ids = "inventory" in (current.get("diagnostics") or {})
    for old in prev_files:
        if old["id"] in cur_records:
            continue
        old_path = (old.get("source") or {}).get("path")
        same_path = [rec for rec in added_files if rec["id"] not in used
                     and (rec.get("source") or {}).get("path") == old_path] if preserve_file_ids else []
        candidates = same_path or [rec for rec in added_files if rec["id"] not in used
                                   and old.get("source_fingerprint")
                                   and rec.get("source_fingerprint") == old["source_fingerprint"]]
        if len(candidates) != 1:
            if len(candidates) > 1 and preserve_file_ids:
                pending_ambiguous.update(candidate["id"] for candidate in candidates)
            continue
        new = candidates[0]
        new_id = new["id"]
        used.add(new_id)
        _carry_identity(new, old)
        if preserve_file_ids:
            del cur_records[new_id]
            new["id"] = old["id"]
            current_remap[new_id] = old["id"]
            cur_records[old["id"]] = new
            new["aliases"] = sorted(set((old.get("aliases") or []) + [new_id]))
        else:
            remap[old["id"]] = new_id
            new["aliases"] = sorted(set((old.get("aliases") or []) + [old["id"]]))
        if not same_path:
            new["renamed_from"] = old_path
        old_symbols = _unique_name_map(prev_records.values(),
                                       (old.get("source") or {}).get("path"))
        new_symbols = _unique_name_map(cur_records.values(), new["source"]["path"])
        for key, old_symbol in old_symbols.items():
            new_symbol = new_symbols.get(key)
            if new_symbol and new_symbol["id"] != old_symbol["id"]:
                remap.setdefault(old_symbol["id"], new_symbol["id"])

    def _preserve(old, new, reason):
        used.add(new["id"])
        candidate_id = new["id"]
        del cur_records[candidate_id]
        new["id"] = old["id"]
        current_remap[candidate_id] = old["id"]
        old_path = (old.get("source") or {}).get("path")
        if (old.get("name") == new.get("name")
                and old_path == (new.get("source") or {}).get("path")
                and old.get("content_fingerprint") == new.get("content_fingerprint")):
            # Same element whose key encoding changed between revisions: the
            # identity is carried, not renamed.
            reason = "carried"
        if reason == "relocated":
            new["relocated_from"] = old_path
            stats["relocated"] += 1
        elif reason == "renamed":
            new["renamed_from"] = old["name"]
            stats["renamed"] += 1
        new["aliases"] = sorted(set((old.get("aliases") or []) + [old["name"]]))
        _carry_identity(new, old)
        cur_records[old["id"]] = new
        return new

    # 2. symbol identity by content, never by source line alone.
    old_symbols = sorted((rec for rec in prev_records.values()
                          if rec["type"] in SYMBOL_TYPES and rec["id"] not in cur_records),
                         key=lambda rec: rec["id"])
    new_symbols = [rec for rec in cur_records.values()
                   if rec["type"] in SYMBOL_TYPES
                   and rec["id"] not in prev_records and rec["id"] not in used]
    by_fingerprint = {}
    for record in new_symbols:
        if record.get("fingerprint"):
            by_fingerprint.setdefault((record["type"], record["fingerprint"]),
                                      []).append(record)
    for old in old_symbols:
        if old["id"] in cur_records:
            continue
        fingerprint = old.get("fingerprint")
        if not fingerprint:
            continue
        candidates = [rec for rec in by_fingerprint.get((old["type"], fingerprint), [])
                      if rec["id"] not in used]
        old_path = (old.get("source") or {}).get("path")
        same_path = [rec for rec in candidates
                     if (rec.get("source") or {}).get("path") == old_path]
        if len(same_path) == 1:
            _preserve(old, same_path[0], "renamed")
        elif len(candidates) == 1:
            _preserve(old, candidates[0], "relocated")
        elif candidates:
            pending_ambiguous.update(rec["id"] for rec in candidates)

    # 2b. changed body with unchanged name and parent: keep the identity when
    # exactly one candidate exists; ambiguous matches require verification.
    remaining_old = [rec for rec in old_symbols if rec["id"] not in cur_records]
    remaining_new = [rec for rec in cur_records.values()
                     if rec["type"] in SYMBOL_TYPES and rec["id"] not in prev_records
                     and rec["id"] not in used]
    for old in remaining_old:
        candidates = [rec for rec in remaining_new
                      if rec["type"] == old["type"]
                      and rec["name"] == old["name"]
                      and rec.get("parent_id") == old.get("parent_id")]
        if len(candidates) == 1:
            _preserve(old, candidates[0], "renamed")
        elif candidates:
            pending_ambiguous.update(rec["id"] for rec in candidates)

    # 2c. renamed element with an otherwise unchanged body: reconcile from the
    # name-free content fingerprint, never from the source line.
    remaining_old = [rec for rec in old_symbols if rec["id"] not in cur_records]
    by_rename = {}
    if remaining_old:
        for record in cur_records.values():
            if (record["type"] in SYMBOL_TYPES and record["id"] not in prev_records
                    and record["id"] not in used and record.get("rename_fingerprint")):
                by_rename.setdefault((record["type"], record["rename_fingerprint"]),
                                     []).append(record)
    for old in remaining_old:
        key = (old["type"], old.get("rename_fingerprint"))
        if not key[1]:
            continue
        candidates = [rec for rec in by_rename.get(key, []) if rec["id"] not in used]
        old_path = (old.get("source") or {}).get("path")
        same_path = [rec for rec in candidates
                     if (rec.get("source") or {}).get("path") == old_path]
        if len(same_path) == 1:
            _preserve(old, same_path[0], "renamed")
        elif len(candidates) == 1:
            _preserve(old, candidates[0], "relocated")
        elif candidates:
            pending_ambiguous.update(rec["id"] for rec in candidates)

    # 2d. only candidates that no identity proof claimed remain ambiguous
    ambiguous_records = [cur_records[record_id]
                         for record_id in sorted(pending_ambiguous)
                         if record_id in cur_records]
    for record in ambiguous_records:
        record["identity_ambiguous"] = True
        record["verification_status"] = "needs-verification"
    stats["ambiguous_identity"] = len(ambiguous_records)

    # 3. carry identity and revisions
    for record_id, record in cur_records.items():
        if record_id in seeded:
            continue
        parent = record.get("parent_id")
        if parent in current_remap:
            record["parent_id"] = current_remap[parent]
        previous_record = prev_records.get(record_id)
        if not previous_record:
            record["created_revision"] = record.get("created_revision") or revision
            record["updated_revision"] = revision
            continue
        _carry_identity(record, previous_record)
        record["created_revision"] = previous_record.get("created_revision") or revision
        if _tracked(record) != _tracked(previous_record):
            record["updated_revision"] = revision
        else:
            record["updated_revision"] = previous_record.get("updated_revision") or revision

    # 3b. parameters follow the preserved identity of their method
    for record in list(cur_records.values()):
        if record["type"] != "parameter" or record["id"] in seeded:
            continue
        old_id = record["id"]
        parent = record.get("parent_id")
        if not parent:
            continue
        expected = rid("parameter", f"{parent}#{record['name']}")
        if expected == old_id or expected not in prev_records or expected in cur_records:
            continue
        del cur_records[old_id]
        record["id"] = expected
        current_remap[old_id] = expected
        record["aliases"] = sorted(set((record.get("aliases") or []) + [old_id]))
        previous_record = prev_records[expected]
        _carry_identity(record, previous_record)
        record["created_revision"] = previous_record.get("created_revision") or revision
        record["updated_revision"] = (revision
                                      if _tracked(record) != _tracked(previous_record)
                                      else previous_record.get("updated_revision") or revision)
        cur_records[expected] = record

    # 4. persistent knowledge survives discovery gaps
    for record_id, record in prev_records.items():
        if record["type"] not in PERSISTENT_KNOWLEDGE or record_id in cur_records:
            continue
        carried = dict(record)
        if carried["type"] == "document":
            carried["lifecycle_status"] = "deleted"
            carried["updated_revision"] = revision
        cur_records[record_id] = carried

    # 5. merge relationships, remap endpoints, verify content fingerprints
    seeded_rel_keys = (plan or {}).get("seeded_rel_keys") or set()
    previous_by_key = None
    current_rels = {}
    for rel in current.get("relationships", []):
        raw_key = (rel["from"], rel["type"], rel["to"])
        if raw_key in seeded_rel_keys:
            current_rels[raw_key] = rel
            continue
        if previous_by_key is None:
            previous_by_key = {
                (remap.get(old["from"], old["from"]), old["type"],
                 remap.get(old["to"], old["to"])): old
                for old in previous.get("relationships", [])}
        carried = dict(rel)
        carried["from"] = current_remap.get(rel["from"], rel["from"])
        carried["to"] = current_remap.get(rel["to"], rel["to"])
        if carried["from"] == carried["to"]:
            continue
        if carried["from"] != rel["from"] or carried["to"] != rel["to"]:
            carried["id"] = (f"rel:{_key(carried['from'])}|{carried['type']}|"
                             f"{_key(carried['to'])}")
        key = (carried["from"], carried["type"], carried["to"])
        old_rel = (previous_by_key or {}).get(key)
        if old_rel is not None and _rel_content(old_rel) == _rel_content(carried):
            # An edge that did not change keeps the revision that derived it.
            carried["source_revision"] = (old_rel.get("source_revision")
                                          or carried.get("source_revision"))
        current_rels[key] = carried
    for old_rel in previous.get("relationships", []):
        if old_rel["type"] not in KNOWLEDGE_RELATION_TYPES:
            continue
        from_id = remap.get(old_rel["from"], old_rel["from"])
        to_id = remap.get(old_rel["to"], old_rel["to"])
        if from_id not in cur_records or to_id not in cur_records:
            origin = cur_records.get(from_id)
            if origin and origin["type"] in PERSISTENT_KNOWLEDGE:
                _mark_needs_verification(origin, to_id, "linked source removed")
            continue
        key = (from_id, old_rel["type"], to_id)
        if key in current_rels:
            continue
        carried = dict(old_rel)
        carried["from"] = from_id
        carried["to"] = to_id
        target = cur_records[to_id]
        expected = carried.get("verified_fingerprint")
        current_fingerprint = target.get("fingerprint") or target.get("source_fingerprint")
        if expected and current_fingerprint and current_fingerprint != expected:
            if legacy:
                # one-time migration from file-hash links: re-baseline instead
                # of flagging every historical report for review.
                carried["verified_fingerprint"] = current_fingerprint
            else:
                carried["verification"] = "needs-verification"
                carried["current_fingerprint"] = current_fingerprint
                origin = cur_records.get(from_id)
                if origin:
                    _mark_needs_verification(origin, to_id, "linked source changed")
        current_rels[key] = carried

    # 6. drop dangling relationships from the freshly built set
    for key in list(current_rels):
        if key[0] not in cur_records or key[2] not in cur_records:
            del current_rels[key]

    removed = sorted(record_id for record_id in prev_records
                     if record_id not in cur_records
                     and prev_records[record_id]["type"] not in PERSISTENT_KNOWLEDGE)
    history = list(previous.get("history") or [])
    for record_id in removed:
        record = prev_records[record_id]
        history.append({
            "id": record_id, "type": record["type"], "name": record["name"],
            "last_revision": record.get("updated_revision") or 0,
            "reason": "source-removed",
        })
    current["history"] = history[-1000:]
    if previous.get("finalize"):
        current["finalize"] = previous["finalize"]
    current["reconciliation"] = {
        "remapped": len(remap),
        "removed_source_records": len(removed),
        "invalidated_relationships": max(0, len(previous.get("relationships", [])) - len(current_rels)),
        "renamed_symbols": stats["renamed"],
        "relocated_symbols": stats["relocated"],
        "ambiguous_identity": stats["ambiguous_identity"],
        "legacy_migrated": legacy,
    }
    if plan is not None and plan.get("mode") == "incremental":
        dirty_records = set()
        for record_id, record in cur_records.items():
            if record_id not in seeded and prev_records.get(record_id) != record:
                dirty_records.add(record_id)
        plan["dirty_records"] = dirty_records
        dirty_relationships = set()
        for key, rel in current_rels.items():
            if key in seeded_rel_keys:
                continue
            if (previous_by_key or {}).get(key) != rel:
                dirty_relationships.add(key)
        plan["dirty_relationships"] = dirty_relationships
    current["records"] = [cur_records[record_id] for record_id in sorted(cur_records)]
    current["relationships"] = [current_rels[rel_key] for rel_key in sorted(current_rels)]
    current.setdefault("diagnostics", {})["identity_ambiguous"] = sum(
        1 for rec in cur_records.values() if rec.get("identity_ambiguous"))
    return current


def _assemble(root, snapshot, revision, previous=None, plan=None):
    builder = _Builder(root, snapshot, revision, _project_config(root),
                       plan=plan, previous=previous)
    builder.build()
    for record in builder.records.values():
        if not record.get("updated_revision"):
            record["updated_revision"] = revision
        if not record.get("created_revision"):
            record["created_revision"] = revision
    dictionary = {
        "schema": KNOWLEDGE_SCHEMA,
        "revision": revision,
        "generated_at": _stamp(),
        "snapshot": snapshot["manifest"].get("snapshot"),
        "git_head": snapshot["manifest"].get("git_head"),
        "records": sorted(builder.records.values(), key=lambda rec: rec["id"]),
        "relationships": sorted(builder.relationships.values(),
                                key=lambda rel: (rel["from"], rel["type"], rel["to"])),
        "diagnostics": {
            "unresolved": builder.unresolved[:500],
            "unresolved_total": len(builder.unresolved),
            "record_counts": dict(Counter(rec["type"] for rec in builder.records.values())),
            "relationship_counts": dict(Counter(rel["type"]
                                                for rel in builder.relationships.values())),
            "relationship_categories": dict(Counter(
                rel.get("category") or _relation_category(rel["type"], rel.get("relation_raw"))
                for rel in builder.relationships.values())),
            "identity_ambiguous": sum(1 for rec in builder.records.values()
                                      if rec.get("identity_ambiguous")),
        },
        "history": [],
        "reconciliation": {},
    }
    semantic_inputs = (plan or {}).get("semantic_inputs")
    if not semantic_inputs:
        semantic_inputs = _semantic_input_digest(
            snapshot, per_file=(plan or {}).get("mode") != "incremental")
    if semantic_inputs.get("files") is None:
        prior = ((previous or {}).get("diagnostics") or {}).get("semantic_inputs") or {}
        if ("files" in prior and prior.get("digest") == semantic_inputs.get("digest")):
            semantic_inputs = dict(prior)
    dictionary["diagnostics"]["semantic_inputs"] = semantic_inputs
    if "inventory" in snapshot:
        dictionary["diagnostics"]["inventory"] = snapshot["inventory"]
    if plan:
        dictionary["diagnostics"]["incremental"] = {
            "mode": plan.get("mode"),
            "reason": plan.get("reason"),
            "affected_files": len(plan.get("affected") or []),
            "removed_files": len(plan.get("removed") or []),
            "seeded_records": plan.get("seeded_records", 0),
            "seeded_relationships": plan.get("seeded_relationships", 0),
        }
    if previous:
        dictionary = _reconcile(previous, dictionary, revision, plan)
    return dictionary


INCREMENTAL_FILE_LIMIT = 500


def _semantic_input_digest(snapshot, per_file=False):
    """Digest of the compiler evidence the dictionary is derived from.

    A provider reanalysis can change semantic symbols/edges for files whose
    source hash did not move (for example after a build-config change), so
    seeding is only safe while these digests are unchanged. ``per_file`` adds
    one digest per source path so an ordinary edit only invalidates its own
    file instead of the whole dictionary.
    """
    digest = hashlib.sha256()
    symbols = snapshot.get("semantic_symbols") or []
    edges = snapshot.get("semantic_edges") or []
    per = {} if per_file else None
    for item in symbols:
        line = (
            f"{item.get('file')}\x1f{item.get('kind')}\x1f{item.get('name')}\x1f"
            f"{item.get('fqname')}\x1f{item.get('containing')}\x1f"
            f"{item.get('start_line')}\x1f{item.get('end_line')}\x1f"
            f"{item.get('signature')}\n").encode("utf-8", "replace")
        digest.update(line)
        if per is not None:
            path = item.get("file")
            hasher = per.get(path)
            if hasher is None:
                hasher = per[path] = hashlib.sha256()
            hasher.update(line)
    for item in edges:
        line = (
            f"{item.get('from')}\x1f{item.get('to')}\x1f{item.get('relation')}\x1f"
            f"{item.get('from_symbol')}\x1f{item.get('to_symbol')}\x1f"
            f"{item.get('confidence')}\n").encode("utf-8", "replace")
        digest.update(line)
        if per is not None:
            path = item.get("from")
            hasher = per.get(path)
            if hasher is None:
                hasher = per[path] = hashlib.sha256()
            hasher.update(line)
    result = {"digest": digest.hexdigest(), "symbols": len(symbols),
              "edges": len(edges)}
    if per is not None:
        result["files"] = {str(path): hasher.hexdigest()
                           for path, hasher in per.items()}
    return result


def _plan_refresh(root, snapshot, previous, current_snapshot=None):
    """Decide between affected-record maintenance and a full rebuild.

    Every fallback carries an explicit reason so an incremental result is never
    silently claimed when the foundation changed underneath it.
    """
    files = snapshot.get("files") or []
    if not previous:
        return {"mode": "full", "reason": "no-previous-dictionary"}
    if previous.get("schema") != KNOWLEDGE_SCHEMA:
        return {"mode": "full", "reason": "schema-migration"}
    journal = _read_json(journal_path(root)) or {}
    if journal.get("status") not in (None, "committed"):
        return {"mode": "full", "reason": "interrupted-update"}
    prev_files = {}
    for record in previous.get("records") or []:
        if record.get("type") == "file":
            path = (record.get("source") or {}).get("path")
            if path:
                prev_files[path] = record
    current = {item["path"]: item for item in files}
    affected = sorted(path for path, item in current.items()
                      if path not in prev_files
                      or (prev_files[path].get("source_fingerprint") or "")
                      != (item.get("sha256") or ""))
    removed = sorted(path for path in prev_files if path not in current)
    changed = len(affected) + len(removed)
    if changed > INCREMENTAL_FILE_LIMIT or (files and changed > max(50, len(files) // 4)):
        return {"mode": "full", "reason": "change-scope",
                "affected": affected, "removed": removed}
    semantic_inputs = _semantic_input_digest(snapshot)
    previous_inputs = (previous.get("diagnostics") or {}).get("semantic_inputs") or {}
    if previous_inputs.get("digest") != semantic_inputs["digest"]:
        semantic_inputs = _semantic_input_digest(snapshot, per_file=True)
        previous_files = previous_inputs.get("files")
        if previous_files is None:
            return {"mode": "full", "reason": "semantic-input-changed",
                    "semantic_inputs": semantic_inputs}
        changed_paths = set(affected) | set(removed)
        drift = sorted(
            path for path in set(previous_files) | set(semantic_inputs["files"])
            if path not in changed_paths
            and previous_files.get(path) != semantic_inputs["files"].get(path))
        if drift:
            return {"mode": "full", "reason": "semantic-input-drift",
                    "drifted_files": drift[:50],
                    "semantic_inputs": semantic_inputs}
    return {"mode": "incremental", "reason": "source-changes",
            "affected": affected, "removed": removed,
            "semantic_inputs": semantic_inputs}


def _previous_view(root, previous):
    """Previous index/reader plus the relationship order the index describes."""
    if not previous:
        return None
    cached = _read_index(root)
    if not cached:
        return None
    index, reader = cached
    offsets = index.get("relationship_offsets") or []
    relationships = previous.get("relationships") or []
    if len(offsets) != len(relationships):
        return None
    search_index = _read_search_index(root)
    return {"index": index, "reader": reader,
            "relationships": relationships, "search_index": search_index,
            "search_reader": (_SpanReader(search_path(root))
                              if search_index is not None else None)}


def build(root, snapshot=None, previous=None, write=True, universal=None, publication_plan=None):
    root = _repo_root(root)
    explicit_snapshot = snapshot is not None
    snapshot = snapshot or _load_snapshot(root)
    previous = previous if previous is not None else load(root)
    if universal is None:
        universal = "inventory" in ((previous or {}).get("diagnostics") or {})
    if universal:
        snapshot = dict(snapshot)
        snapshot["files"], snapshot["inventory"] = inventory.collect(
            root, snapshot["files"], previous, _project_config(root).get("excluded_directories", ()))
        known_paths = {row["path"] for row in snapshot["files"] if not row.get("file_metadata", {}).get("metadata_only")}
        snapshot["symbols"] = [row for row in snapshot["symbols"] if row.get("file") in known_paths]
        snapshot["edges"] = [row for row in snapshot["edges"] if not (
            (row.get("from_file") and row["from_file"] not in known_paths) or
            (row.get("to_file") and row["to_file"] not in known_paths))]
    revision = int((previous or {}).get("revision") or 0) + 1
    if explicit_snapshot:
        # A caller-supplied snapshot is external input: its per-file heuristic
        # and semantic inputs cannot be proven identical to the previous
        # dictionary, so identity seeding is not safe.
        plan = {"mode": "full", "reason": "explicit-snapshot"}
    else:
        plan = _plan_refresh(root, snapshot, previous)
    dictionary = _assemble(root, snapshot, revision, previous, plan)
    if publication_plan is not None:
        publication_plan.update(plan)
    if write:
        if plan.get("mode") == "incremental":
            view = _previous_view(root, previous)
            previous = None  # only index spans are needed past this point
            _save(root, dictionary, previous=view,
                  dirty_records=plan.get("dirty_records"),
                  dirty_relationships=plan.get("dirty_relationships"))
        else:
            _save(root, dictionary)
    return dictionary


def refresh(root, snapshot=None, write=True):
    return build(root, snapshot=snapshot, write=write)


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------
_IDENT_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_IDENT_SPLIT = re.compile(r"[^a-z0-9]+")


@functools.lru_cache(maxsize=65536)
def _term_tuple(value):
    spaced = _IDENT_BOUNDARY.sub(" ", str(value))
    return tuple(term for term in _IDENT_SPLIT.split(spaced.lower())
                 if len(term) > 1 and term not in STOPWORDS)


def _terms(value):
    return list(_term_tuple(value))


def _index(dictionary):
    records = {record["id"]: record for record in dictionary.get("records", [])}
    return records


def _tier(record):
    if record["type"] in KNOWLEDGE_RECORD_TYPES and record["lifecycle_status"] == "active":
        return 0
    if record["type"] not in KNOWLEDGE_RECORD_TYPES and record["lifecycle_status"] == "active":
        return 1
    return 2


SEARCH_FIELDS = ("id", "type", "name", "qualified_name", "description", "score",
                 "verification", "lifecycle", "historical", "current", "status",
                 "stale", "source", "module", "namespace")
SEARCH_VOCAB_PREFIX_LIMIT = 512


def _search_rows(records, query=None, record_type=None, include_deleted=False,
                 module=None):
    terms = _search_tokens(query or "")
    if not terms and not record_type and not module:
        raise ValueError("search requires --query, --type or --module")
    needle = (query or "").strip().lower()
    module_lower = str(module).lower() if module else None
    rows = []
    for record in records:
        if record_type and record["type"] != record_type:
            continue
        if module_lower and str(record.get("module") or "").lower() != module_lower:
            continue
        if record["lifecycle_status"] == "deleted" and not include_deleted:
            continue
        view = _search_view(record)
        score = _score_view(view, needle, terms)
        if terms and score <= 0:
            continue
        rows.append((view, score))
    rows.sort(key=lambda item: _search_sort_key(item[0], item[1]))
    return rows


def _window_output(rows, limit, offset, fields, ids_only):
    total = len(rows)
    offset = max(0, int(offset or 0))
    limit = max(1, int(limit or 20))
    window = rows[offset:offset + limit]
    if ids_only:
        return {"ids": [view["id"] for view, _score in window], "total": total,
                "offset": offset, "limit": limit, "count": len(window)}
    keys = tuple(fields) if fields else SEARCH_FIELDS
    results = []
    for view, score in window:
        item = _search_result_item(view, score)
        results.append({key: item[key] for key in keys if key in item})
    return {"results": results, "total": total, "offset": offset, "limit": limit,
            "count": len(results)}


def search(dictionary, query=None, record_type=None, limit=20, include_deleted=False,
           module=None):
    rows = _search_rows(dictionary.get("records", []), query, record_type,
                        include_deleted, module)
    payload = []
    for view, score in rows[:max(1, limit)]:
        item = _search_result_item(view, score)
        payload.append({key: item[key] for key in SEARCH_FIELDS})
    return payload


def search_page(dictionary, query=None, record_type=None, limit=20, offset=0,
                include_deleted=False, fields=None, ids_only=False, module=None):
    rows = _search_rows(dictionary.get("records", []), query, record_type,
                        include_deleted, module)
    return _window_output(rows, limit, offset, fields, ids_only)


def _candidate_ids(index, needle, terms, record_type=None, module=None):
    """Candidate ordinals guaranteed to contain every positive scorer."""
    vocab = index.get("vocab") or {}
    types = index.get("types") or {}
    modules = index.get("modules") or {}
    ordinals = index.get("ordinals") or {}
    found = set()
    if terms:
        order = index.get("_vocab_sorted")
        if not isinstance(order, list):
            order = sorted(vocab)
        expansions = 0
        for term in terms:
            position = bisect.bisect_left(order, term)
            while position < len(order) and order[position].startswith(term):
                expansions += 1
                if expansions > SEARCH_VOCAB_PREFIX_LIMIT:
                    return None
                found.update(vocab.get(order[position], ()))
                position += 1
            for field in ("names", "qnames", "aliases"):
                found.update((index.get(field) or {}).get(term, ()))
        if needle:
            for field in ("names", "qnames", "aliases"):
                found.update((index.get(field) or {}).get(needle, ()))
            for record_id, ordinal in ordinals.items():
                if record_id.startswith(needle):
                    found.add(ordinal)
        if record_type:
            found &= set(types.get(record_type, ()))
        if module:
            found &= set(modules.get(str(module).lower(), ()))
        return found
    if record_type:
        found = set(types.get(record_type, ()))
    if module:
        allowed = set(modules.get(str(module).lower(), ()))
        found = allowed if not record_type else found & allowed
    return found


def _fast_search_page(root, query=None, record_type=None, limit=20, offset=0,
                      include_deleted=False, fields=None, ids_only=False,
                      module=None):
    """Score candidates from the inverted index, reproducing ``search_page``.

    Returns ``None`` when an artifact is missing or stale so callers fall back
    to the exhaustive path; correctness never depends on the index existing.
    """
    path = search_path(root)
    try:
        meta = _read_json(path.with_name(SEARCH_META_NAME))
        stat = path.stat()
        dictionary_stat = dictionary_path(root).stat()
    except OSError:
        return None
    if not isinstance(meta, dict):
        return None
    if (meta.get("size") != stat.st_size or meta.get("mtime_ns") != stat.st_mtime_ns
            or meta.get("dictionary_size") != dictionary_stat.st_size
            or meta.get("dictionary_mtime_ns") != dictionary_stat.st_mtime_ns):
        return None
    index = _read_search_index(root)
    if index is None:
        return None
    terms = _search_tokens(query or "")
    if not terms and not record_type and not module:
        raise ValueError("search requires --query, --type or --module")
    needle = (query or "").strip().lower()
    candidates = _candidate_ids(index, needle, terms, record_type, module)
    if candidates is None:
        return None
    spans = index.get("span_by_ordinal") or []
    module_lower = str(module).lower() if module else None
    rows = []
    with open(path, "rb") as handle:
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data:
            for ordinal in sorted(candidates):
                if not isinstance(ordinal, int) or ordinal >= len(spans):
                    return None
                span = spans[ordinal]
                if not isinstance(span, list) or len(span) != 2:
                    return None
                line = data[span[0]:span[0] + span[1]].decode("utf-8").rstrip("\n")
                if not line:
                    continue
                parts = line.split("\x1f")
                if len(parts) < 13:
                    return None
                if record_type and parts[1] != record_type:
                    continue
                if module_lower and parts[8].lower() != module_lower:
                    continue
                if parts[6] == "deleted" and not include_deleted:
                    continue
                view = _view_from_parts(parts)
                score = _score_view(view, needle, terms)
                if terms and score <= 0:
                    continue
                rows.append((view, score))
    rows.sort(key=lambda item: _search_sort_key(item[0], item[1]))
    return _window_output(rows, limit, offset, fields, ids_only)


def get(dictionary, record_id):
    record = _index(dictionary).get(record_id)
    if record is None:
        raise ValueError(f"Unknown knowledge record: {record_id}")
    return record


def children(dictionary, record_id, limit=200):
    get(dictionary, record_id)
    rows = [record for record in dictionary.get("records", [])
            if record.get("parent_id") == record_id]
    rows.sort(key=lambda record: (TYPE_ORDER.get(record["type"], 99), record["name"]))
    return [{"id": record["id"], "type": record["type"], "name": record["name"],
             "verification": record["verification_status"],
             "lifecycle": record["lifecycle_status"]} for record in rows[:limit]]


def parents(dictionary, record_id, limit=20):
    records = _index(dictionary)
    record = get(dictionary, record_id)
    chain = []
    seen = {record_id}
    current = record
    while current.get("parent_id") and len(chain) < limit:
        parent = records.get(current["parent_id"])
        if parent is None or parent["id"] in seen:
            break
        chain.append({"id": parent["id"], "type": parent["type"], "name": parent["name"]})
        seen.add(parent["id"])
        current = parent
    return chain


def _relation_matches(rel, relation=None, category=None, raw_relation=None):
    if relation and rel["type"] != relation:
        return False
    if category and (rel.get("category") or _relation_category(
            rel["type"], rel.get("relation_raw"))) != category:
        return False
    if raw_relation and str(rel.get("relation_raw") or "").upper() != str(
            raw_relation).upper():
        return False
    return True


def relationships(dictionary, record_id, direction="both", relation=None, limit=500,
                  category=None, raw_relation=None, offset=0):
    get(dictionary, record_id)
    if direction not in ("out", "in", "both"):
        raise ValueError("direction must be out, in or both")
    records = _index(dictionary)
    rows = []
    for rel in dictionary.get("relationships", []):
        if not _relation_matches(rel, relation, category, raw_relation):
            continue
        outgoing = rel["from"] == record_id
        incoming = rel["to"] == record_id
        if direction == "out" and not outgoing:
            continue
        if direction == "in" and not incoming:
            continue
        if not outgoing and not incoming:
            continue
        other = records.get(rel["to"] if outgoing else rel["from"])
        rows.append({
            "id": rel["id"],
            "type": rel["type"],
            "category": rel.get("category") or _relation_category(
                rel["type"], rel.get("relation_raw")),
            "direction": "out" if outgoing else "in",
            "from": rel["from"],
            "to": rel["to"],
            "other": {"id": other["id"], "type": other["type"], "name": other["name"]}
            if other else None,
            "verification": rel["verification"],
            "description": rel.get("description"),
            "source_revision": rel.get("source_revision"),
        })
    rows.sort(key=lambda row: (row["type"], row["direction"], row["other"]["id"]
                               if row["other"] else ""))
    offset = max(0, int(offset or 0))
    return rows[offset:offset + limit]


def _node(record, depth=None):
    node = {
        "id": record["id"], "type": record["type"], "name": record["name"],
        "module": record.get("module"),
        "verification": record.get("verification_status"),
        "lifecycle": record.get("lifecycle_status"),
    }
    if depth is not None:
        node["depth"] = depth
    return node


def _walk(dictionary, start, depth=1, direction="out", relation=None, category=None,
          raw_relation=None, categories=None, limit=200, include_structure=False):
    """Deterministic breadth-first traversal over typed relationships."""
    records = _index(dictionary)
    if direction not in ("out", "in", "both"):
        raise ValueError("direction must be out, in or both")
    allowed = set(categories) if categories else None
    adjacency = {}
    edges = []
    for rel in dictionary.get("relationships", []):
        if not _relation_matches(rel, relation, category, raw_relation):
            continue
        rel_category = rel.get("category") or _relation_category(
            rel["type"], rel.get("relation_raw"))
        if allowed is not None and rel_category not in allowed:
            continue
        if not include_structure and rel_category in ("structure", "knowledge"):
            continue
        if direction in ("out", "both"):
            adjacency.setdefault(rel["from"], []).append((rel["to"], rel))
        if direction in ("in", "both"):
            adjacency.setdefault(rel["to"], []).append((rel["from"], rel))
    for value in adjacency.values():
        value.sort(key=lambda item: (item[0], item[1]["type"]))
    seen = {start}
    nodes = [_node(records[start], 0)] if start in records else []
    queue = [(start, 0)]
    truncated = False
    while queue:
        current, level = queue.pop(0)
        if level >= depth:
            continue
        for other_id, rel in adjacency.get(current, []):
            edges.append({
                "from": rel["from"], "to": rel["to"], "type": rel["type"],
                "category": rel.get("category") or _relation_category(
                    rel["type"], rel.get("relation_raw")),
                "verification": rel["verification"],
                "raw": rel.get("relation_raw"),
            })
            if other_id in seen:
                continue
            seen.add(other_id)
            record = records.get(other_id)
            if record is not None:
                nodes.append(_node(record, level + 1))
            if len(nodes) >= limit:
                truncated = True
                queue = []
                break
            queue.append((other_id, level + 1))
    return {"root": start, "depth": depth, "direction": direction,
            "nodes": nodes, "edges": edges, "truncated": truncated}


def traverse(dictionary, record_id, depth=1, direction="out", relation=None,
             category=None, raw_relation=None, categories=None, limit=200,
             include_structure=False):
    get(dictionary, record_id)
    return _walk(dictionary, record_id, depth=depth, direction=direction,
                 relation=relation, category=category, raw_relation=raw_relation,
                 categories=categories, limit=limit,
                 include_structure=include_structure)


def impact(dictionary, record_id, depth=3, limit=300):
    """Transitive incoming dependencies: what a change to the record may affect."""
    record = get(dictionary, record_id)
    walk = _walk(dictionary, record_id, depth=depth, direction="in",
                 categories=DEPENDENCY_CATEGORIES, limit=limit,
                 include_structure=False)
    affected = [node for node in walk["nodes"] if node["id"] != record_id]
    modules = Counter(node.get("module") or "unclassified" for node in affected)
    files = sorted({(node["id"] if node["type"] == "file" else None)
                    for node in affected if node["type"] == "file"})
    docs = related_docs(dictionary, record_id, limit=20)
    docs.extend(related_docs(dictionary, record_id, limit=20, incoming=False))
    unique_docs = {}
    for item in docs:
        unique_docs.setdefault(item["id"], item)
    return {
        "root": _node(record),
        "depth": depth,
        "affected": affected,
        "affected_total": len(affected),
        "modules": [{"module": name, "records": count}
                    for name, count in modules.most_common()],
        "files": files,
        "documents": sorted(unique_docs.values(), key=lambda item: item["id"]),
        "relationships": walk["edges"],
        "truncated": walk["truncated"],
    }


def http_edges(dictionary, limit=200, offset=0):
    records = _index(dictionary)
    rows = []
    for rel in dictionary.get("relationships", []):
        category = rel.get("category") or _relation_category(
            rel["type"], rel.get("relation_raw"))
        if category != "http":
            continue
        source = records.get(rel["from"]) or {}
        target = records.get(rel["to"]) or {}
        rows.append({
            "id": rel["id"], "from": rel["from"], "to": rel["to"],
            "from_name": source.get("name"), "to_name": target.get("name"),
            "from_module": source.get("module"), "to_module": target.get("module"),
            "raw": rel.get("relation_raw"), "verification": rel["verification"],
            "evidence": rel.get("evidence"),
        })
    rows.sort(key=lambda row: (row["from"], row["to"]))
    offset = max(0, int(offset or 0))
    return {"total": len(rows), "edges": rows[offset:offset + limit]}


def context(dictionary, record_id, depth=1, limit=50):
    record = get(dictionary, record_id)
    return {
        "record": {key: record.get(key) for key in
                   ("id", "type", "name", "qualified_name", "description",
                    "verification_status", "lifecycle_status", "source", "module",
                    "namespace")},
        "parents": parents(dictionary, record_id, limit=depth + 5),
        "children": children(dictionary, record_id, limit=limit),
        "relationships": relationships(dictionary, record_id, limit=limit),
        "documents": related_docs(dictionary, record_id, limit=20),
        "neighbours": _walk(dictionary, record_id, depth=depth, direction="out",
                            limit=limit)["nodes"][1:],
    }


def related_docs(dictionary, record_id, limit=50, incoming=True):
    get(dictionary, record_id)
    records = _index(dictionary)
    rows = []
    for rel in dictionary.get("relationships", []):
        if rel["type"] != "documents":
            continue
        if incoming:
            endpoint_id = rel["from"] if rel["to"] == record_id else None
        else:
            endpoint_id = rel["to"] if rel["from"] == record_id else None
        source = records.get(endpoint_id) if endpoint_id else None
        if source and source["type"] in KNOWLEDGE_RECORD_TYPES:
            rows.append({
                "id": source["id"], "type": source["type"], "name": source["name"],
                "path": (source.get("source") or {}).get("path"),
                "lifecycle": source["lifecycle_status"],
                "verification": rel["verification"],
            })
    rows.sort(key=lambda row: (row["lifecycle"] != "active", row["id"]))
    unique = {}
    for row in rows:
        unique.setdefault(row["id"], row)
    return list(unique.values())[:limit]


def _decode_span_rows(root, spans, expand):
    """Decode dictionary rows by byte span; returns ``None`` on corruption."""
    bodies = _read_spans(root, spans)
    if len(bodies) != len(spans):
        return None
    rows = [expand(body) for body in bodies]
    if any(row is None for row in rows):
        return None
    return rows


def _expand_record_bytes(body, index):
    try:
        return _expand_record(json.loads(body.decode("utf-8")),
                              index.get("strings") or [],
                              index.get("evidence") or [])
    except (UnicodeDecodeError, ValueError):
        return None


def _expand_relationship_bytes(body, index):
    try:
        return _expand_relationship(json.loads(body.decode("utf-8")),
                                    index.get("strings") or [],
                                    index.get("evidence") or [])
    except (UnicodeDecodeError, ValueError):
        return None


def _record_headers(root, index, ids):
    offsets = index.get("record_offsets") or {}
    ordered = [record_id for record_id in ids
               if isinstance(offsets.get(record_id), list)]
    bodies = _read_spans(root, [offsets[record_id] for record_id in ordered])
    headers = {}
    for record_id, body in zip(ordered, bodies):
        record = _expand_record_bytes(body, index)
        if record is not None:
            headers[record_id] = record
    return headers


def _indexed_spans(adjacency, record_id, direction):
    spans = []
    if direction in ("out", "both"):
        spans.extend(adjacency.get("out", {}).get(record_id, ()))
    if direction in ("in", "both"):
        spans.extend(adjacency.get("in", {}).get(record_id, ()))
    return spans


def _relationships_payload(records, rel, record_id):
    outgoing = rel["from"] == record_id
    other_id = rel["to"] if outgoing else rel["from"]
    other = records.get(other_id)
    return {
        "id": rel["id"], "type": rel["type"],
        "category": rel.get("category") or _relation_category(
            rel["type"], rel.get("relation_raw")),
        "direction": "out" if outgoing else "in",
        "from": rel["from"], "to": rel["to"],
        "other": ({"id": other["id"], "type": other["type"],
                   "name": other["name"]} if other else None),
        "verification": rel["verification"],
        "description": rel.get("description"),
        "source_revision": rel.get("source_revision"),
    }


def relationships_for(root, record_id, direction="both", relation=None, limit=500,
                      category=None, raw_relation=None, offset=0, categories=None):
    """Adjacency-indexed relationships: only the record's edges are read."""
    if direction not in ("out", "in", "both"):
        raise ValueError("direction must be out, in or both")
    if isinstance(categories, str):
        categories = _split(categories)
    cached = _read_index(root)
    adjacency = _read_adjacency(root)
    if cached is None or adjacency is None:
        dictionary = load_query_dictionary(root)
        get(dictionary, record_id)
        return relationships(dictionary, record_id, direction=direction,
                             relation=relation, limit=limit, category=category,
                             raw_relation=raw_relation, offset=offset)
    index, _reader = cached
    if record_id not in (index.get("record_offsets") or {}):
        raise ValueError(f"Unknown knowledge record: {record_id}")
    spans = _indexed_spans(adjacency, record_id, direction)
    rows = _decode_span_rows(
        root, spans, lambda body: _expand_relationship_bytes(body, index))
    if rows is None:
        dictionary = load_query_dictionary(root)
        return relationships(dictionary, record_id, direction=direction,
                             relation=relation, limit=limit, category=category,
                             raw_relation=raw_relation, offset=offset)
    rows = [rel for rel in rows if _relation_matches(rel, relation, category,
                                                      raw_relation)]
    if categories:
        allowed = set(categories)
        rows = [rel for rel in rows
                if (rel.get("category") or _relation_category(
                    rel["type"], rel.get("relation_raw"))) in allowed]
    others = {rel["to"] if rel["from"] == record_id else rel["from"]
              for rel in rows}
    headers = _record_headers(root, index, others)
    payload = [_relationships_payload(headers, rel, record_id) for rel in rows]
    payload.sort(key=lambda row: (row["type"], row["direction"],
                                  row["other"]["id"] if row["other"] else ""))
    offset = max(0, int(offset or 0))
    return payload[offset:offset + limit]


def _walk_indexed(root, start, depth=1, direction="out", relation=None,
                  category=None, raw_relation=None, categories=None, limit=200,
                  include_structure=False):
    """Adjacency-indexed BFS with the same semantics as ``_walk``."""
    cached = _read_index(root)
    adjacency = _read_adjacency(root)
    if cached is None or adjacency is None:
        raise LookupError("adjacency index unavailable")
    index, _reader = cached
    if start not in (index.get("record_offsets") or {}):
        raise ValueError(f"Unknown knowledge record: {start}")
    if isinstance(categories, str):
        categories = _split(categories)
    allowed = set(categories) if categories else None
    decoded = {}

    def rel_for(span):
        key = (span[0], span[1])
        if key not in decoded:
            decoded[key] = _expand_relationship_bytes(
                _read_spans(root, [span])[0], index)
        return decoded[key]

    nodes = []
    root_header = _record_headers(root, index, [start]).get(start)
    if root_header is not None:
        nodes.append(_node(root_header, 0))
    seen = {start}
    edges = []
    queue = [(start, 0)]
    truncated = False
    while queue:
        current, level = queue.pop(0)
        if level >= depth:
            continue
        items = []
        for span in _indexed_spans(adjacency, current, direction):
            rel = rel_for(span)
            if rel is None:
                raise LookupError("corrupt relationship span")
            if not _relation_matches(rel, relation, category, raw_relation):
                continue
            rel_category = rel.get("category") or _relation_category(
                rel["type"], rel.get("relation_raw"))
            if allowed is not None and rel_category not in allowed:
                continue
            if not include_structure and rel_category in ("structure", "knowledge"):
                continue
            other_id = rel["to"] if rel["from"] == current else rel["from"]
            items.append((other_id, rel))
        items.sort(key=lambda item: (item[0], item[1]["type"]))
        new_ids = [other_id for other_id, _rel in items if other_id not in seen]
        headers = _record_headers(root, index, new_ids) if new_ids else {}
        for other_id, rel in items:
            edges.append({
                "from": rel["from"], "to": rel["to"], "type": rel["type"],
                "category": rel.get("category") or _relation_category(
                    rel["type"], rel.get("relation_raw")),
                "verification": rel["verification"],
                "raw": rel.get("relation_raw"),
            })
            if other_id in seen:
                continue
            seen.add(other_id)
            record = headers.get(other_id)
            if record is not None:
                nodes.append(_node(record, level + 1))
            if len(nodes) >= limit:
                truncated = True
                queue = []
                break
            queue.append((other_id, level + 1))
    return {"root": start, "depth": depth, "direction": direction,
            "nodes": nodes, "edges": edges, "truncated": truncated}


def traverse_for(root, record_id, depth=1, direction="out", relation=None,
                 category=None, raw_relation=None, categories=None, limit=200,
                 include_structure=False):
    get_record(root, record_id)
    try:
        return _walk_indexed(root, record_id, depth=depth, direction=direction,
                             relation=relation, category=category,
                             raw_relation=raw_relation, categories=categories,
                             limit=limit, include_structure=include_structure)
    except LookupError:
        dictionary = load_query_dictionary(root)
        return traverse(dictionary, record_id, depth=depth, direction=direction,
                        relation=relation, category=category,
                        raw_relation=raw_relation, categories=categories,
                        limit=limit, include_structure=include_structure)


def impact_for(root, record_id, depth=3, limit=300):
    record = get_record(root, record_id)
    try:
        walk = _walk_indexed(root, record_id, depth=depth, direction="in",
                             categories=DEPENDENCY_CATEGORIES, limit=limit,
                             include_structure=False)
    except LookupError:
        return impact(load_query_dictionary(root), record_id, depth=depth,
                      limit=limit)
    affected = [node for node in walk["nodes"] if node["id"] != record_id]
    modules = Counter(node.get("module") or "unclassified" for node in affected)
    files = sorted({node["id"] for node in affected if node["type"] == "file"})
    docs = related_docs_for(root, record_id, limit=20)
    docs.extend(related_docs_for(root, record_id, limit=20, incoming=False))
    unique_docs = {}
    for item in docs:
        unique_docs.setdefault(item["id"], item)
    return {
        "root": _node(record),
        "depth": depth,
        "affected": affected,
        "affected_total": len(affected),
        "modules": [{"module": name, "records": count}
                    for name, count in modules.most_common()],
        "files": files,
        "documents": sorted(unique_docs.values(), key=lambda item: item["id"]),
        "relationships": walk["edges"],
        "truncated": walk["truncated"],
    }


def related_docs_for(root, record_id, limit=50, incoming=True):
    cached = _read_index(root)
    adjacency = _read_adjacency(root)
    if cached is None or adjacency is None:
        return related_docs(load_query_dictionary(root), record_id, limit=limit,
                            incoming=incoming)
    index, _reader = cached
    if record_id not in (index.get("record_offsets") or {}):
        raise ValueError(f"Unknown knowledge record: {record_id}")
    direction = "in" if incoming else "out"
    rows = []
    for span in _indexed_spans(adjacency, record_id, direction):
        rel = _expand_relationship_bytes(_read_spans(root, [span])[0], index)
        if rel is None or rel["type"] != "documents":
            continue
        other_id = rel["from"] if rel["to"] == record_id else rel["to"]
        header = _record_headers(root, index, [other_id]).get(other_id)
        if header and header["type"] in KNOWLEDGE_RECORD_TYPES:
            rows.append({
                "id": header["id"], "type": header["type"],
                "name": header["name"],
                "path": (header.get("source") or {}).get("path"),
                "lifecycle": header["lifecycle_status"],
                "verification": rel["verification"],
            })
    rows.sort(key=lambda row: (row["lifecycle"] != "active", row["id"]))
    unique = {}
    for row in rows:
        unique.setdefault(row["id"], row)
    return list(unique.values())[:limit]


EXECUTION_CATEGORIES = ("call", "http", "instantiation", "inheritance",
                        "registration", "import", "reference", "dependency")


def execution_path(root, record_id, target=None, depth=4, limit=200):
    """Static execution-path discovery; never claims runtime dispatch."""
    get_record(root, record_id)
    if target is None:
        walk = traverse_for(root, record_id, depth=depth, direction="out",
                            categories=EXECUTION_CATEGORIES, limit=limit)
        return {"start": record_id, "target": None, "found": None,
                "nodes": walk["nodes"], "edges": walk["edges"],
                "truncated": walk["truncated"],
                "verification": "static-relationships-only",
                "uncertainty": ("Relationships are statically extracted; runtime "
                                "dispatch and dependency injection are not proven.")}
    get_record(root, target)
    cached = _read_index(root)
    adjacency = _read_adjacency(root)
    if cached is None or adjacency is None:
        dictionary = load_query_dictionary(root)
        walk = _walk(dictionary, record_id, depth=depth, direction="out",
                     categories=EXECUTION_CATEGORIES, limit=limit,
                     include_structure=False)
        edges = walk["edges"]
        parents = {}
        for edge in edges:
            parents.setdefault(edge["to"], (edge["from"], edge))
    else:
        index, _reader = cached
        parents = {}
        seen = {record_id}
        frontier = [record_id]
        found = record_id == target
        for _level in range(max(1, int(depth))):
            if found or not frontier:
                break
            next_frontier = []
            for current in frontier:
                for span in adjacency.get("out", {}).get(current, ()):
                    rel = _expand_relationship_bytes(
                        _read_spans(root, [span])[0], index)
                    if rel is None:
                        continue
                    rel_category = rel.get("category") or _relation_category(
                        rel["type"], rel.get("relation_raw"))
                    if rel_category not in EXECUTION_CATEGORIES:
                        continue
                    other_id = rel["to"]
                    if other_id in parents or other_id == record_id:
                        continue
                    parents[other_id] = (current, rel)
                    if other_id == target:
                        found = True
                        break
                    if other_id not in seen:
                        seen.add(other_id)
                        next_frontier.append(other_id)
                if found:
                    break
            frontier = sorted(next_frontier)
    if target not in parents and target != record_id:
        return {"start": record_id, "target": target, "found": False,
                "path": [], "edges": [], "depth": depth,
                "verification": "static-relationships-only",
                "uncertainty": ("No static execution path found within the depth "
                                "limit; this is not proof that no runtime path "
                                "exists.")}
    path = [target]
    edges = []
    current = target
    while current != record_id:
        parent, rel = parents[current]
        edges.append({"from": rel["from"], "to": rel["to"], "type": rel["type"],
                      "category": rel.get("category") or _relation_category(
                          rel["type"], rel.get("relation_raw")),
                      "verification": rel["verification"]})
        path.append(parent)
        current = parent
    path.reverse()
    edges.reverse()
    return {"start": record_id, "target": target, "found": True,
            "path": path, "edges": edges, "depth": depth,
            "verification": "static-relationships-only",
            "uncertainty": ("Statically extracted path; runtime dispatch is not "
                            "proven.")}


def _estimated_tokens(data):
    return int(round(len(data) / 3.5))


def _trim_to_limits(payload, max_bytes=None, max_tokens=None):
    """Deterministically trim list sections until byte/token caps are met."""
    caps = []
    if max_bytes:
        caps.append(int(max_bytes))
    if max_tokens:
        caps.append(int(round(float(max_tokens) * 3.5)))
    if not caps:
        return payload
    cap = min(caps)

    def size(value):
        return len(json.dumps(value, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8"))

    omitted = {}
    truncated = False
    sections = ("neighbours", "relationships", "dependencies", "documents",
                "children", "related_knowledge")
    changed = True
    while size(payload) > cap and changed:
        changed = False
        for section in sections:
            value = payload.get(section)
            if isinstance(value, list) and value:
                keep = max(0, len(value) // 2)
                omitted[section] = omitted.get(section, 0) + len(value) - keep
                payload[section] = value[:keep]
                truncated = True
                changed = True
                break
        if not changed:
            record = payload.get("record")
            if isinstance(record, dict):
                for key in ("description", "root_cause", "summary"):
                    text = record.get(key)
                    if isinstance(text, str) and text:
                        record[key] = text[:max(0, len(text) // 2)]
                        truncated = True
                        changed = True
                        break
    if truncated:
        payload["truncated"] = True
        payload["omitted"] = omitted
    if size(payload) > cap:
        payload["exceeds_limit"] = True
    payload["limits"] = {"max_bytes": max_bytes, "max_tokens": max_tokens,
                         "estimated_bytes": size(payload),
                         "estimated_tokens": _estimated_tokens(
                             json.dumps(payload, ensure_ascii=False,
                                        separators=(",", ":")).encode("utf-8"))}
    return payload


CONTEXT_LEVEL_KEYS = {
    1: ("id", "type", "name", "description"),
    2: ("qualified_name", "signature", "status", "source", "module", "namespace",
        "verification", "lifecycle", "related_knowledge"),
    3: ("relationships", "dependencies", "documents", "children"),
    4: ("source_ranges",),
}


def _read_source_ranges(root, path, ranges, max_bytes=None):
    if inventory.sensitive(path) or inventory.safe_regular(root, path) is None:
        return {"error": "source unavailable or metadata only"}
    candidate = (Path(root) / path).resolve()
    root_path = Path(root).resolve()
    if root_path not in candidate.parents and candidate != root_path:
        return {"path": path, "error": "path escapes the repository"}
    try:
        lines = candidate.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return {"path": path, "error": str(exc)}
    payload = {"path": path, "ranges": []}
    budget = int(max_bytes) if max_bytes else 16000
    for item in ranges:
        try:
            start, end = item
        except (TypeError, ValueError):
            continue
        start = max(1, int(start))
        end = min(len(lines), max(start, int(end)))
        text = inventory.sanitized("\n".join(lines[start - 1:end]))
        if len(text.encode("utf-8")) > budget:
            text = text.encode("utf-8")[:budget].decode("utf-8", "ignore")
            payload["truncated"] = True
        payload["ranges"].append({"start": start, "end": end, "content": text})
        budget -= len(text.encode("utf-8"))
        if budget <= 0:
            payload["truncated"] = True
            break
    return payload


def _parse_source_ranges(value):
    if not value:
        return None
    ranges = []
    for item in str(value).split(","):
        item = item.strip()
        if not item:
            continue
        if "-" in item:
            left, right = item.split("-", 1)
        else:
            left = right = item
        try:
            ranges.append((int(left), int(right)))
        except ValueError:
            raise ValueError(f"Invalid source range: {item}")
    return ranges or None


def context_for(root, record_id, level=1, depth=1, limit=50, max_bytes=None,
                max_tokens=None, delta=False, source_ranges=None):
    """Progressive context: level 1 metadata, 2 location/knowledge, 3 edges,
    4 explicitly requested source ranges."""
    level = max(1, min(4, int(level or 1)))
    record = get_record(root, record_id)
    view = _search_view(record)
    tier, current = _search_tier(view)
    base = {key: view[key] for key in ("id", "type", "name", "description")}
    payload = {"record": base, "level": level, "current": current}
    if level >= 2:
        extra = {
            "qualified_name": view["qualified_name"],
            "signature": view["signature"] or None,
            "status": view["status"] or None,
            "source": view["source"] if view["source"]["path"] else None,
            "module": view["module"] or None,
            "namespace": view["namespace"] or None,
            "verification": view["verification"],
            "lifecycle": view["lifecycle"],
        }
        if delta:
            payload["record"].update(extra)
        else:
            payload["record"].update({key: base[key] for key in base})
            payload["record"].update(extra)
        knowledge = []
        for row in relationships_for(root, record_id, direction="both",
                                     limit=20):
            if row["type"] in ("documents", "verifies", "resolves", "supersedes"):
                other = row["other"] or {}
                knowledge.append({
                    "id": other.get("id"), "type": other.get("type"),
                    "name": other.get("name"), "relation": row["type"],
                    "verification": row["verification"],
                })
        payload["related_knowledge"] = knowledge
    if level >= 3:
        relations = relationships_for(root, record_id, direction="both",
                                      limit=limit)
        payload["relationships"] = [
            {"type": row["type"], "direction": row["direction"],
             "other": (row["other"] or {}).get("name"),
             "other_id": (row["other"] or {}).get("id"),
             "verification": row["verification"]}
            for row in relations
        ]
        dependencies = relationships_for(
            root, record_id, direction="out", limit=limit,
            categories=list(DEPENDENCY_CATEGORIES))
        payload["dependencies"] = [
            {"type": row["type"], "to": (row["other"] or {}).get("id"),
             "verification": row["verification"]}
            for row in dependencies
        ]
        payload["documents"] = related_docs_for(root, record_id, limit=20)
        payload["children"] = get_children(root, record_id, limit=limit)
        payload["execution_evidence"] = "static-relationships-only"
    if level >= 4:
        if source_ranges and view["source"]["path"]:
            payload["source_ranges"] = _read_source_ranges(
                root, view["source"]["path"], source_ranges, max_bytes=max_bytes)
        elif source_ranges:
            payload["source_ranges"] = None
            payload["source_ranges_note"] = "Record has no source location."
        else:
            payload["source_ranges"] = None
            payload["source_ranges_note"] = (
                "No source ranges requested; pass --source-ranges "
                "\"start-end\" to read explicit excerpts.")
    if delta and level > 1:
        kept = {"id": base["id"]}
        if level == 2:
            kept.update(extra)
        payload["record"] = kept
        for lower in range(1, level):
            for section in CONTEXT_LEVEL_KEYS.get(lower, ()):
                payload.pop(section, None)
    return _trim_to_limits(payload, max_bytes=max_bytes, max_tokens=max_tokens)


def _location_payload(record, root=None):
    source = record.get("source")
    payload = {"id": record["id"], "source": source,
               "content_fingerprint": record.get("content_fingerprint"),
               "source_fingerprint": record.get("source_fingerprint"),
               "verified_current": None}
    if root and source and source.get("path") and source["path"] != ".":
        path = Path(root) / source["path"]
        payload["absolute_path"] = str(path)
        if path.exists():
            payload["verified_current"] = (_sha256_file(path)
                                           == record.get("source_fingerprint"))
    return payload


def location(dictionary, record_id, root=None):
    return _location_payload(get(dictionary, record_id), root)


def location_for(root, record_id):
    return _location_payload(get_record(root, record_id), root)


def _mermaid(name):
    return re.sub(r"[^A-Za-z0-9_]", "_", str(name))[:60] or "X"


def _labels(records):
    labels = {}
    used = Counter()
    for record in records:
        label = _mermaid(record["name"])
        used[label] += 1
        if used[label] > 1:
            label = f"{label}_{used[label]}"
        labels[record["id"]] = label
    return labels


def _class_diagram(records, relationships, relation=None):
    ids = {record["id"] for record in records}
    labels = _labels(records)
    lines = ["classDiagram"]
    for record in records:
        lines.append(f"  class {labels[record['id']]} {{")
        if record["type"] == "interface":
            lines.append("    <<interface>>")
        elif record["type"] == "component":
            lines.append("    <<component>>")
        lines.append("  }")
        lines.append(f"  %% {record['id']}")
    for rel in relationships:
        if rel["type"] not in ("implements", "inherits"):
            continue
        if relation and rel["type"] != relation:
            continue
        if rel["from"] not in ids or rel["to"] not in ids:
            continue
        arrow = "<|.." if rel["type"] == "implements" else "<|--"
        lines.append(f"  {labels[rel['to']]} {arrow} {labels[rel['from']]} : {rel['type']}")
    return "\n".join(lines) + "\n"


def _flowchart(records, edges, relation=None, direction="LR"):
    ids = {record["id"] for record in records}
    labels = _labels(records)
    lines = [f"flowchart {direction}"]
    for record in records:
        display = f"{record['name']}\\n{record['type']}"
        lines.append(f'  {labels[record["id"]]}["{display}"]')
    seen = set()
    for edge in edges:
        if relation and edge["type"] != relation and edge.get("category") != relation:
            continue
        if edge["from"] not in ids or edge["to"] not in ids:
            continue
        key = (edge["from"], edge["to"], edge["type"])
        if key in seen:
            continue
        seen.add(key)
        lines.append(f'  {labels[edge["from"]]} -->|{edge["type"]}| '
                     f'{labels[edge["to"]]}')
    return "\n".join(lines) + "\n"


def diagram(dictionary, module=None, max_nodes=25, kind="class", record_id=None,
            relation=None, depth=2, direction="out"):
    """Generate a Mermaid diagram on demand from records and relationships."""
    records_by_id = _index(dictionary)
    if record_id:
        get(dictionary, record_id)
    relationships = dictionary.get("relationships", [])
    if kind == "class":
        selected = [record for record in records_by_id.values()
                    if record["type"] in TYPE_RECORD_TYPES
                    and record["lifecycle_status"] != "deleted"
                    and (not module or record.get("module") == module)]
        if record_id:
            walk = _walk(dictionary, record_id, depth=depth, direction="both",
                         include_structure=True, limit=max_nodes * 4)
            keep = {node["id"] for node in walk["nodes"]
                    if records_by_id.get(node["id"], {}).get("type") in TYPE_RECORD_TYPES}
            keep.add(record_id)
            selected = [records_by_id[item] for item in keep if item in records_by_id]
        selected.sort(key=lambda record: (TYPE_ORDER.get(record["type"], 99),
                                          record["qualified_name"], record["id"]))
        return _class_diagram(selected[:max_nodes], relationships, relation)
    if kind == "module":
        selected = [record for record in records_by_id.values()
                    if record["type"] == "module"
                    and (not module or record["name"] == module)]
        selected.sort(key=lambda record: record["id"])
        edges = [rel for rel in relationships if rel["type"] == "depends-on"]
        return _flowchart(selected[:max_nodes], edges, relation)
    if kind == "objects":
        selected = [record for record in records_by_id.values()
                    if record["type"] == "object"
                    and record["lifecycle_status"] != "deleted"
                    and (not module or record.get("module") == module)]
        edges = [rel for rel in relationships if rel["type"] == "instantiates"]
        target_ids = {edge["to"] for edge in edges
                      if edge["from"] in {record["id"] for record in selected}}
        selected += [records_by_id[item] for item in sorted(target_ids)
                     if item in records_by_id
                     and records_by_id[item]["type"] in TYPE_RECORD_TYPES]
        selected.sort(key=lambda record: record["id"])
        return _flowchart(selected[:max_nodes], edges, relation)
    if kind in ("flow", "impact"):
        if not record_id:
            raise ValueError(f"diagram kind {kind} requires --id")
        categories = (("call", "http", "instantiation", "inheritance", "import",
                       "reference", "dependency") if kind == "flow"
                      else DEPENDENCY_CATEGORIES)
        direction_edges = "out" if kind == "flow" else "in"
        walk = _walk(dictionary, record_id, depth=depth, direction=direction_edges,
                     categories=categories, limit=max_nodes)
        selected = [records_by_id[node["id"]] for node in walk["nodes"]
                    if node["id"] in records_by_id]
        selected.sort(key=lambda record: record["id"])
        return _flowchart(selected[:max_nodes], walk["edges"], relation)
    raise ValueError("diagram kind must be class, module, objects, flow or impact")


# ---------------------------------------------------------------------------
# engineering memory operations
# ---------------------------------------------------------------------------
def _safe_rel(root, rel):
    path = (Path(root) / rel).resolve()
    if root not in path.parents and path != root:
        raise ValueError(f"Path escapes the repository: {rel}")
    return path.relative_to(Path(root).resolve()).as_posix()


def _resolve_link(dictionary, link):
    records = _index(dictionary)
    if link in records:
        return link
    file_matches = [record for record in records.values()
                    if record["type"] == "file" and record["qualified_name"] == link]
    if len(file_matches) == 1:
        return file_matches[0]["id"]
    if "/" in link or link.endswith(".md"):
        matches = [record for record in records.values()
                   if record["type"] in ("document", "task")
                   and (record.get("source") or {}).get("path") == link]
        if len(matches) == 1:
            return matches[0]["id"]
    name = link.split(":")[-1]
    matches = [record for record in records.values()
               if record["name"] == name and record["type"] in SYMBOL_TYPES]
    if len(matches) == 1:
        return matches[0]["id"]
    raise ValueError(f"Cannot resolve link to one record: {link}")


def _bump(dictionary):
    dictionary["revision"] = int(dictionary.get("revision") or 0) + 1
    dictionary["generated_at"] = _stamp()
    return dictionary["revision"]


def record_report(root, topic, title, path, summary=None, links=None, content=None,
                  decision=None, write=True):
    root = _repo_root(root)
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    previous_view = _previous_view(root, dictionary)
    rel = _safe_rel(root, path)
    if not rel.lower().endswith(".md"):
        raise ValueError("Canonical report path must be a .md file")
    target = root / rel
    if content is not None:
        if not rel.startswith("docs/"):
            raise ValueError("Report content can only be written under docs/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if not target.exists():
        raise ValueError(f"Report file not found: {rel}")
    text = target.read_text(encoding="utf-8", errors="replace")
    document_sha = _sha256_file(target)
    revision = _bump(dictionary)
    records = _index(dictionary)
    topic_slug = _slug(topic)
    record_id = rid("task", topic_slug)
    for record in records.values():
        if (record["type"] == "task" and record.get("topic") == topic_slug
                and record["id"] != record_id and record["lifecycle_status"] == "active"):
            raise ValueError(f"Topic already has canonical record {record['id']}; "
                             "use UPDATE or MERGE policy")
    existing = records.get(record_id)
    if existing and existing.get("canonical_path") and existing["canonical_path"] != rel:
        raise ValueError(f"Topic canonical path is {existing['canonical_path']}; "
                         "use REPLACE policy explicitly")
    description = summary or _doc_description(text)
    record = existing or _record(
        "task", record_id, title or Path(rel).stem, rel, "", None,
        _source(rel, 1, 1), None, "", "",
        [_evidence("task-report", "canonical topic report", "statically-extracted")],
        "unverified")
    record.update({
        "type": "task",
        "name": title or Path(rel).stem,
        "qualified_name": rel,
        "description": _word_cap(description, _desc_cap(root, "task")),
        "parent_id": None,
        "source": _source(rel, 1, max(1, len(text.splitlines()))),
        "module": None,
        "source_fingerprint": document_sha,
        "fingerprint": document_sha,
        "verification_status": "unverified",
        "lifecycle_status": "active",
        "topic": topic_slug,
        "canonical_path": rel,
        "updated_revision": revision,
    })
    if not record.get("created_revision"):
        record["created_revision"] = revision
    record.pop("stale_links", None)
    record.setdefault("evidence", [])
    records[record_id] = record

    touched = {record_id}
    rels = {(item["from"], item["type"], item["to"]): item
            for item in dictionary.get("relationships", [])}
    for link in links or []:
        target_id = _resolve_link(dictionary, link)
        target_record = records[target_id]
        key = (record_id, "documents", target_id)
        rels[key] = {
            "id": f"rel:{_key(record_id)}|documents|{_key(target_id)}",
            "from": record_id, "type": "documents", "to": target_id,
            "description": _word_cap(f"documents {target_record['name']}", _rel_cap(root)),
            "evidence": [_evidence("task-report", "declared report link",
                                   "unverified")],
            "verification": "unverified",
            "verified_fingerprint": (target_record.get("fingerprint")
                                   or target_record.get("source_fingerprint")),
            "source_revision": revision,
        }
        if target_record["type"] in ("file", "document"):
            target_record["verification_status"] = _best_verification(
                target_record["verification_status"], "statically-extracted")
            touched.add(target_id)
    if decision:
        decision_id = _resolve_link(dictionary, decision)
        decision_record = records.get(decision_id)
        if not decision_record or decision_record["type"] != "decision":
            raise ValueError(f"Not a decision record: {decision}")
        key = (decision_id, "documents", record_id)
        rels[key] = {
            "id": f"rel:{_key(decision_id)}|documents|{_key(record_id)}",
            "from": decision_id, "type": "documents", "to": record_id,
            "description": _word_cap(f"documents {record['name']}", _rel_cap(root)),
            "evidence": [_evidence("decision-topic-link", "explicit link",
                                   "unverified")],
            "verification": "unverified",
            "source_revision": revision,
        }
    dictionary["records"] = sorted(records.values(), key=lambda item: item["id"])
    dictionary["relationships"] = sorted(rels.values(),
                                         key=lambda item: (item["from"], item["type"],
                                                           item["to"]))
    if write:
        _save(root, dictionary, previous=previous_view, dirty_records=touched)
    return record


def record_decision(root, slug, title, status, summary, topic=None, supersedes=None,
                    write=True):
    root = _repo_root(root)
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    if status not in ("proposed", "approved", "rejected", "superseded"):
        raise ValueError("status must be proposed, approved, rejected or superseded")
    previous_view = _previous_view(root, dictionary)
    touched = set()
    revision = _bump(dictionary)
    records = _index(dictionary)
    record_id = rid("decision", _slug(slug))
    touched.add(record_id)
    record = records.get(record_id) or _record(
        "decision", record_id, title, _slug(slug), summary, None,
        None, None, "", "",
        [_evidence("decision-record", "explicit decision record", "unverified")],
        "unverified")
    record.update({
        "name": title, "description": _word_cap(summary, _desc_cap(root, "decision")),
        "status": status,
        "lifecycle_status": "active" if status != "superseded" else "superseded",
        "updated_revision": revision,
    })
    if not record.get("created_revision"):
        record["created_revision"] = revision
    records[record_id] = record
    rels = {(item["from"], item["type"], item["to"]): item
            for item in dictionary.get("relationships", [])}
    if topic:
        topic_id = _resolve_link(dictionary, topic)
        rels[(record_id, "documents", topic_id)] = {
            "id": f"rel:{_key(record_id)}|documents|{_key(topic_id)}",
            "from": record_id, "type": "documents", "to": topic_id,
            "description": _word_cap(f"documents {records[topic_id]['name']}",
                                     _rel_cap(root)),
            "evidence": [_evidence("decision-topic-link", "explicit link",
                                   "unverified")],
            "verification": "unverified",
            "source_revision": revision,
        }
    if supersedes:
        old_id = _resolve_link(dictionary, supersedes)
        old = records.get(old_id)
        if not old or old["type"] != "decision":
            raise ValueError(f"Not a decision record: {supersedes}")
        old["lifecycle_status"] = "superseded"
        old["superseded_by"] = record_id
        old["updated_revision"] = revision
        touched.add(old_id)
        rels[(record_id, "supersedes", old_id)] = {
            "id": f"rel:{_key(record_id)}|supersedes|{_key(old_id)}",
            "from": record_id, "type": "supersedes", "to": old_id,
            "description": _word_cap(f"supersedes {old['name']}", _rel_cap(root)),
            "evidence": [_evidence("decision-supersession", "explicit link",
                                   "unverified")],
            "verification": "unverified",
            "source_revision": revision,
        }
    dictionary["records"] = sorted(records.values(), key=lambda item: item["id"])
    dictionary["relationships"] = sorted(rels.values(),
                                         key=lambda item: (item["from"], item["type"],
                                                           item["to"]))
    if write:
        _save(root, dictionary, previous=previous_view, dirty_records=touched)
    return record


KNOWLEDGE_EXPLICIT_TYPES = ("business_rule", "bug", "workflow", "verification",
                            "issue", "solution", "blocker", "outcome")
DEFAULT_STATUS = {
    "outcome": "in-progress", "issue": "open", "blocker": "open",
    "solution": "proposed", "bug": "open",
}


def record_knowledge(root, record_type, slug, title, summary, links=None,
                     status=None, write=True, root_cause=None, supersedes=None,
                     create_only=False, update_only=False, verification=None, _dictionary=None):
    if record_type not in KNOWLEDGE_EXPLICIT_TYPES:
        raise ValueError("type must be one of " + ", ".join(KNOWLEDGE_EXPLICIT_TYPES))
    root = _repo_root(root)
    title, summary = inventory.sanitized(title), inventory.sanitized(summary)
    root_cause = inventory.sanitized(root_cause) if root_cause else None
    dictionary = _dictionary if _dictionary is not None else load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    previous_view = _previous_view(root, dictionary)
    revision = _bump(dictionary)
    records = _index(dictionary)
    record_id = rid(record_type, _slug(slug))
    existing = records.get(record_id)
    if create_only and existing:
        raise ValueError(f"Canonical record already exists: {record_id}; apply UPDATE")
    if update_only and not existing:
        raise ValueError(f"No canonical record {record_id}; apply CREATE first")
    if existing and existing.get("lifecycle_status") in ("superseded", "deleted"):
        raise ValueError(f"Record {record_id} is {existing['lifecycle_status']}; "
                         "create a new canonical record instead of rewriting history")
    status = _check_status(record_type, status)
    record = existing or _record(
        record_type, record_id, title, _slug(slug), summary, None, None, None,
        "", "",
        [_evidence("knowledge-record", "explicit knowledge record", "unverified")],
        "unverified")
    resolved_status = status if status is not None else (
        existing.get("status") if existing else DEFAULT_STATUS.get(record_type))
    record.update({
        "name": title,
        "description": _word_cap(summary, _desc_cap(root, record_type)),
        "updated_revision": revision,
        "lifecycle_status": "active",
    })
    if resolved_status:
        record["status"] = resolved_status
    if root_cause:
        record["root_cause"] = _word_cap(root_cause, 100)
    if verification:
        if verification not in VERIFICATION_STATES:
            raise ValueError(f"Unknown verification state: {verification}")
        record["verification_status"] = verification
        if verification in CONFIRMED_VERIFICATION:
            record.pop("stale_links", None)
    if not record.get("created_revision"):
        record["created_revision"] = revision
    evidence_entry = _evidence(
        "knowledge-record",
        f"{record_type} {resolved_status or 'recorded'}",
        verification or "unverified")
    if evidence_entry not in record.setdefault("evidence", []):
        record["evidence"].append(evidence_entry)
    records[record_id] = record
    rels = {(item["from"], item["type"], item["to"]): item
            for item in dictionary.get("relationships", [])}
    for link in links or []:
        target_id = _resolve_link(dictionary, link)
        relation = "verifies" if record_type == "verification" else "documents"
        rels[(record_id, relation, target_id)] = {
            "id": f"rel:{_key(record_id)}|{relation}|{_key(target_id)}",
            "from": record_id, "type": relation, "to": target_id,
            "description": _word_cap(f"{relation} {records[target_id]['name']}",
                                     _rel_cap(root)),
            "evidence": [_evidence("knowledge-record", "explicit link",
                                   "unverified")],
            "verification": "unverified",
            "verified_fingerprint": (records[target_id].get("fingerprint")
                                     or records[target_id].get("source_fingerprint")),
            "source_revision": revision,
        }
    if supersedes:
        _supersede_existing(records, rels, record_id, _resolve_link(dictionary, supersedes),
                            revision, root)
    dictionary["records"] = sorted(records.values(), key=lambda item: item["id"])
    dictionary["relationships"] = sorted(rels.values(),
                                         key=lambda item: (item["from"], item["type"],
                                                           item["to"]))
    if write:
        _save(root, dictionary, previous=previous_view, dirty_records={record_id})
    return record


def _supersede_existing(records, rels, new_id, old_id, revision, root):
    """Mark ``old_id`` superseded by ``new_id``; never delete history."""
    if old_id == new_id:
        raise ValueError("A record cannot supersede itself")
    old = records.get(old_id)
    new = records.get(new_id)
    if not old or not new:
        raise ValueError(f"Cannot supersede missing record: {old_id}")
    if old["type"] not in KNOWLEDGE_RECORD_TYPES:
        raise ValueError(f"Only knowledge records can be superseded: {old_id}")
    if old.get("lifecycle_status") == "deleted":
        raise ValueError(f"Deleted record cannot be superseded: {old_id}")
    old["lifecycle_status"] = "superseded"
    old["superseded_by"] = new_id
    old["updated_revision"] = revision
    rels[(new_id, "supersedes", old_id)] = {
        "id": f"rel:{_key(new_id)}|supersedes|{_key(old_id)}",
        "from": new_id, "type": "supersedes", "to": old_id,
        "description": _word_cap(f"supersedes {old['name']}", _rel_cap(root)),
        "evidence": [_evidence("supersession", "explicit replacement",
                               "unverified")],
        "verification": "unverified",
        "source_revision": revision,
    }


def replace_record(root, record_id, summary=None, title=None, reason=None,
                   verification=None, write=True):
    """REPLACE obsolete content inside the canonical record; ID stays stable."""
    if summary is None and title is None and verification is None:
        raise ValueError("replace requires a new summary, title or verification")
    root = _repo_root(root)
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    records = _index(dictionary)
    record = records.get(_resolve_link(dictionary, record_id))
    if record is None:
        raise ValueError(f"Unknown record: {record_id}")
    if record["type"] not in KNOWLEDGE_RECORD_TYPES:
        raise ValueError(f"Not a knowledge record: {record['id']}")
    if record["lifecycle_status"] in ("superseded", "deleted"):
        raise ValueError(f"Record {record['id']} is {record['lifecycle_status']}; "
                         "create a new canonical record")
    previous_view = _previous_view(root, dictionary)
    revision = _bump(dictionary)
    history = list(record.get("replace_history") or [])
    history.append({
        "revision": record.get("updated_revision") or 0,
        "name": record["name"],
        "description": record.get("description"),
        "status": record.get("status"),
        "reason": _word_cap(reason or "replaced", 30),
        "at": _stamp(),
    })
    record["replace_history"] = history[-10:]
    if title:
        record["name"] = title
    if summary is not None:
        record["description"] = _word_cap(summary, _desc_cap(root, record["type"]))
    if verification:
        if verification not in VERIFICATION_STATES:
            raise ValueError(f"Unknown verification state: {verification}")
        record["verification_status"] = verification
        if verification in CONFIRMED_VERIFICATION:
            record.pop("stale_links", None)
    record["updated_revision"] = revision
    dictionary["records"] = sorted(records.values(), key=lambda item: item["id"])
    if write:
        _save(root, dictionary, previous=previous_view,
              dirty_records={record["id"]})
    return {"id": record["id"], "revision": revision,
            "replace_history": len(record["replace_history"])}


def merge_records(root, canonical_id, merged_ids, reason=None, write=True):
    """MERGE overlapping knowledge records into one active canonical record.

    The canonical ID survives. Merged records are retained as ``superseded``
    with ``superseded_by``/``merged_into`` so history and references remain
    resolvable; their prior descriptions are preserved in ``merge_history``.
    Unsafe consolidations (mixed types, archived/deleted members) are refused
    and no dictionary write occurs.
    """
    root = _repo_root(root)
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    previous_view = _previous_view(root, dictionary)
    records = _index(dictionary)
    canonical = records.get(_resolve_link(dictionary, canonical_id))
    if canonical is None:
        raise ValueError(f"Unknown canonical record: {canonical_id}")
    if canonical["type"] not in KNOWLEDGE_RECORD_TYPES:
        raise ValueError(f"Not a knowledge record: {canonical['id']}")
    if canonical["lifecycle_status"] != "active":
        raise ValueError(f"Canonical record is {canonical['lifecycle_status']}")
    targets = []
    for value in merged_ids or []:
        target = records.get(_resolve_link(dictionary, value))
        if target is None:
            raise ValueError(f"Unknown record to merge: {value}")
        if target["id"] == canonical["id"]:
            raise ValueError("Cannot merge a record into itself")
        if target["type"] != canonical["type"]:
            raise ValueError(f"Refusing unsafe merge: {target['id']} is "
                             f"{target['type']}, canonical is {canonical['type']}")
        if target["lifecycle_status"] in ("archived", "deleted", "superseded"):
            raise ValueError(f"Refusing unsafe merge: {target['id']} is "
                             f"{target['lifecycle_status']}")
        if target.get("superseded_by") == canonical["id"]:
            continue
        targets.append(target)
    if not targets:
        return {"canonical": canonical["id"], "merged": [], "already_merged": 0,
                "retargeted_relationships": 0,
                "revision": dictionary.get("revision")}
    revision = _bump(dictionary)
    rels = {(item["from"], item["type"], item["to"]): item
            for item in dictionary.get("relationships", [])}
    merged_info, retargeted = [], 0
    for target in targets:
        merged_info.append({
            "id": target["id"], "name": target["name"],
            "description": target.get("description"),
            "status": target.get("status"),
            "verification": target["verification_status"],
            "revision": target.get("updated_revision") or 0,
            "reason": _word_cap(reason or "overlapping knowledge", 30),
        })
        canonical["aliases"] = sorted(set(
            (canonical.get("aliases") or []) + [target["id"], target["name"]]))
        for key in list(rels):
            rel = rels[key]
            if target["id"] not in (rel["from"], rel["to"]):
                continue
            new_from = canonical["id"] if rel["from"] == target["id"] else rel["from"]
            new_to = canonical["id"] if rel["to"] == target["id"] else rel["to"]
            if new_from == new_to:
                del rels[key]
                continue
            new_key = (new_from, rel["type"], new_to)
            if new_key == key:
                continue
            del rels[key]
            if new_key in rels:
                continue
            retargeted_rel = dict(rel)
            retargeted_rel["from"], retargeted_rel["to"] = new_from, new_to
            retargeted_rel["id"] = _relationship_id(new_from, rel["type"], new_to)
            retargeted_rel["source_revision"] = revision
            rels[new_key] = retargeted_rel
            retargeted += 1
        target["lifecycle_status"] = "superseded"
        target["superseded_by"] = canonical["id"]
        target["merged_into"] = canonical["id"]
        target["updated_revision"] = revision
        rels[(canonical["id"], "supersedes", target["id"])] = {
            "id": _relationship_id(canonical["id"], "supersedes", target["id"]),
            "from": canonical["id"], "type": "supersedes", "to": target["id"],
            "description": _word_cap(f"supersedes {target['name']}", _rel_cap(root)),
            "evidence": [_evidence("merge", "explicit consolidation", "unverified")],
            "verification": "unverified",
            "source_revision": revision,
        }
        if target["verification_status"] == "needs-verification":
            canonical["verification_status"] = "needs-verification"
    canonical["merge_history"] = (list(canonical.get("merge_history") or [])
                                  + merged_info)[-50:]
    canonical["updated_revision"] = revision
    dictionary["records"] = sorted(records.values(), key=lambda item: item["id"])
    dictionary["relationships"] = sorted(rels.values(),
                                         key=lambda item: (item["from"], item["type"],
                                                           item["to"]))
    if write:
        _save(root, dictionary, previous=previous_view,
              dirty_records={canonical["id"]} | {item["id"] for item in targets})
    return {"canonical": canonical["id"],
            "merged": [item["id"] for item in merged_info],
            "retargeted_relationships": retargeted, "revision": revision}


def supersede_record(root, old_id, new_id, reason=None, write=True):
    """SUPERSEDE: keep the old record and its history, ranked as historical."""
    root = _repo_root(root)
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    records = _index(dictionary)
    old = records.get(_resolve_link(dictionary, old_id))
    new = records.get(_resolve_link(dictionary, new_id))
    if old is None or new is None:
        raise ValueError("Both the superseded and the superseding record must exist")
    previous_view = _previous_view(root, dictionary)
    revision = _bump(dictionary)
    rels = {(item["from"], item["type"], item["to"]): item
            for item in dictionary.get("relationships", [])}
    _supersede_existing(records, rels, new["id"], old["id"], revision, root)
    old["superseded_reason"] = _word_cap(reason or "superseded", 30)
    dictionary["records"] = sorted(records.values(), key=lambda item: item["id"])
    dictionary["relationships"] = sorted(rels.values(),
                                         key=lambda item: (item["from"], item["type"],
                                                           item["to"]))
    if write:
        _save(root, dictionary, previous=previous_view,
              dirty_records={old["id"], new["id"]})
    return {"superseded": old["id"], "superseded_by": new["id"],
            "revision": revision}


def verify_links(root, topic, write=True):
    root = _repo_root(root)
    dictionary = load(root)
    if dictionary is None:
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    records = _index(dictionary)
    topic_id = rid("task", _slug(topic)) if f"task:{_slug(topic)}" in records else _resolve_link(dictionary, topic)
    record = records.get(topic_id)
    if not record or record["type"] != "task":
        raise ValueError(f"Not a task record: {topic}")
    previous_view = _previous_view(root, dictionary)
    revision = _bump(dictionary)
    verified = 0
    touched_relationships = set()
    for rel in dictionary.get("relationships", []):
        if rel["from"] != topic_id or rel["type"] != "documents":
            continue
        target = records.get(rel["to"])
        if target:
            rel["verified_fingerprint"] = (target.get("fingerprint")
                                           or target.get("source_fingerprint"))
            rel["verification"] = "unverified"
            rel.pop("current_fingerprint", None)
            touched_relationships.add((rel["from"], rel["type"], rel["to"]))
            verified += 1
    record.pop("stale_links", None)
    record["verification_status"] = "unverified"
    record["updated_revision"] = revision
    if write:
        _save(root, dictionary, previous=previous_view,
              dirty_records={record["id"]},
              dirty_relationships=touched_relationships)
    return {"topic": topic_id, "reverified_links": verified, "revision": revision}


# ---------------------------------------------------------------------------
# knowledge quality
# ---------------------------------------------------------------------------
def _similarity(left, right):
    a = {term for term in _terms(left)}
    b = {term for term in _terms(right)}
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _knowledge_topics(dictionary, records):
    topics = {}
    for rel in dictionary.get("relationships", []):
        origin = records.get(rel.get("from"))
        target = records.get(rel.get("to"))
        if (origin and target and origin["type"] in KNOWLEDGE_RECORD_TYPES
                and target["type"] == "task" and rel.get("type") in
                ("documents", "verifies", "resolves")):
            topics.setdefault(origin["id"], set()).add(target["id"])
    for record in records.values():
        topic = record.get("topic")
        if (record["type"] in KNOWLEDGE_RECORD_TYPES and topic
                and not str(topic).startswith("scope/")):
            topics.setdefault(record["id"], set()).add(f"topic:{topic}")
    return topics


def _claim_has_confirmation(record, records, outgoing, incoming):
    if record["verification_status"] in CONFIRMED_VERIFICATION:
        return True
    for rel in outgoing.get(record["id"], ()):
        if rel.get("type") not in ("verifies", "documents"):
            continue
        if rel.get("verification") == "needs-verification":
            continue
        target = records.get(rel.get("to"))
        if target and target["verification_status"] in CONFIRMED_VERIFICATION:
            return True
    for rel in incoming.get(record["id"], ()):
        if rel.get("type") != "verifies":
            continue
        origin = records.get(rel.get("from"))
        if (origin and origin["type"] == "verification" and origin.get("status") == "passed"
                and origin.get("evidence")):
            return True
    return False


def quality_report(root, dictionary=None):
    """Detect duplicates, stale knowledge, conflicts, broken/orphan records,
    over-length reports, missing evidence and unverified implementation claims.

    Confirmed conflicts and definite defects are reported for action; semantic
    overlap is reported separately as suspected duplication requiring agent
    review. Nothing is deleted or merged automatically.
    """
    root = _repo_root(root)
    dictionary = dictionary if dictionary is not None else load(root)
    empty = {"conflicts": [], "suspected_duplication": [], "outdated": [],
             "broken_references": [], "orphan_records": [],
             "excessive_length": [], "missing_evidence": [],
             "unverified_claims": [], "counts": {}}
    if dictionary is None:
        return empty
    records = {record.get("id"): record for record in dictionary.get("records", [])}
    rels = dictionary.get("relationships", [])
    knowledge = {record_id: record for record_id, record in records.items()
                 if record.get("type") in KNOWLEDGE_RECORD_TYPES}
    active = {record_id: record for record_id, record in knowledge.items()
              if record.get("lifecycle_status") == "active"
              and not str(record.get("topic") or "").startswith("scope/")}
    outgoing, incoming, touched = {}, {}, set()
    for rel in rels:
        outgoing.setdefault(rel.get("from"), []).append(rel)
        incoming.setdefault(rel.get("to"), []).append(rel)
        touched.add(rel.get("from"))
        touched.add(rel.get("to"))

    # confirmed conflicts and duplicate active canonical records per topic
    topics = _knowledge_topics(dictionary, records)
    grouped = {}
    for record_id, record in active.items():
        for topic in topics.get(record_id, ()):
            grouped.setdefault((record["type"], topic), []).append(record)
    conflicts = []
    conflicting_pairs = set()
    for (record_type, topic), group in sorted(grouped.items()):
        if len(group) < 2:
            continue
        statuses = sorted({str(record.get("status")) for record in group
                           if record.get("status")})
        kind = "status-conflict" if len(statuses) > 1 else "duplicate-active"
        ids = sorted(record["id"] for record in group)
        conflicts.append({"kind": kind, "type": record_type, "topic": topic,
                          "records": ids, "statuses": statuses})
        for index, left in enumerate(ids):
            for right in ids[index + 1:]:
                conflicting_pairs.add((left, right))

    # suspected semantic duplication: review required, never auto-merge
    similarity = None
    configured = (_project_config(root).get("knowledge") or {}).get(
        "duplicate_similarity", 0.72)
    if isinstance(configured, (int, float)) and 0 < configured <= 1:
        similarity = float(configured)
    suspected = []
    by_type = {}
    for record in active.values():
        by_type.setdefault(record["type"], []).append(record)
    for record_type, group in sorted(by_type.items()):
        group = sorted(group, key=lambda record: record["id"])
        for index, left in enumerate(group):
            for right in group[index + 1:]:
                pair = tuple(sorted((left["id"], right["id"])))
                if pair in conflicting_pairs:
                    continue
                score = _similarity(left.get("description"), right.get("description"))
                same_name = left.get("name") == right.get("name")
                if similarity is not None and (score >= similarity
                                               or (same_name and score >= 0.4)):
                    suspected.append({"type": record_type, "records": list(pair),
                                      "similarity": round(score, 3),
                                      "review_required": True})

    outdated = {}
    broken = []
    orphan = []
    excessive = []
    missing_evidence = []
    claims = []
    rel_cap = _rel_cap(root)
    for record_id, record in sorted(active.items()):
        reasons = list(outdated.get(record_id, []))
        if record.get("stale_links"):
            reasons.append("linked source changed")
        canonical = record.get("canonical_path")
        if canonical and record["type"] == "task":
            path = root / canonical
            expected = record.get("source_fingerprint")
            if not path.exists():
                broken.append({"kind": "missing-report", "id": record_id,
                               "path": canonical})
            elif expected and _sha256_file(path) != expected:
                reasons.append("canonical report changed outside UPDATE")
        source = record.get("source") or {}
        if source.get("path") and not (root / source["path"]).exists():
            broken.append({"kind": "missing-source", "id": record_id,
                           "path": source["path"]})
        superseded_by = record.get("superseded_by")
        if superseded_by and superseded_by not in records:
            broken.append({"kind": "missing-supersession", "id": record_id,
                           "superseded_by": superseded_by})
        merged_into = record.get("merged_into")
        if merged_into and merged_into not in records:
            broken.append({"kind": "missing-merge-target", "id": record_id,
                           "merged_into": merged_into})
        if reasons:
            outdated[record_id] = reasons
        if record_id not in touched:
            orphan.append({"id": record_id, "type": record["type"]})
        words = len(str(record.get("description") or "").split())
        cap = _desc_cap(root, record["type"])
        if words > cap:
            excessive.append({"kind": "record-description", "id": record_id,
                              "words": words, "cap": cap})
        if not record.get("evidence"):
            missing_evidence.append({"id": record_id, "type": record["type"]})
        if (record.get("status") in CLAIM_STATUSES
                and not _claim_has_confirmation(record, records, outgoing, incoming)):
            claims.append({"id": record_id, "status": record.get("status"),
                           "verification": record["verification_status"],
                           "reason": "status claims implementation without "
                                     "confirmed evidence"})
    for rel in rels:
        if len(str(rel.get("description") or "").split()) > rel_cap:
            excessive.append({"kind": "relationship-description",
                              "id": rel.get("id"), "cap": rel_cap})
            if len(excessive) >= 50:
                break
    outdated_items = [{"id": record_id, "reasons": reasons}
                      for record_id, reasons in sorted(outdated.items())]
    result = {
        "conflicts": conflicts,
        "suspected_duplication": suspected,
        "outdated": outdated_items,
        "broken_references": broken,
        "orphan_records": orphan,
        "excessive_length": excessive,
        "missing_evidence": missing_evidence,
        "unverified_claims": claims,
    }
    result["counts"] = {key: len(value) for key, value in result.items()}
    result["review_required"] = len(suspected)
    return result


def _pending_post_task_updates(dictionary, since_revision):
    records = {record.get("id"): record for record in dictionary.get("records", [])}
    linked = set()
    for rel in dictionary.get("relationships", []):
        origin = records.get(rel.get("from"))
        target = records.get(rel.get("to"))
        if (origin and target and origin.get("lifecycle_status") == "active"
                and origin.get("type") in KNOWLEDGE_RECORD_TYPES
                and target.get("lifecycle_status") == "active"
                and rel.get("type") in ("documents", "verifies", "resolves")):
            linked.add(rel.get("to"))
    pending = []
    for record_id, record in sorted(records.items()):
        topic = str(record.get("topic") or "")
        if (record.get("type") == "task" and topic.startswith("scope/")
                and record.get("lifecycle_status") == "archived"
                and int(record.get("created_revision") or 0) > int(since_revision or 0)
                and record_id not in linked):
            pending.append({"id": record_id,
                            "task": record.get("name"),
                            "created_revision": record.get("created_revision")})
    return pending


def finalize(root, dictionary=None, outcome=None, write=True):
    """Refresh, optionally record a task outcome, validate and report gaps.

    Automated: snapshot refresh already performed by the CLI, source record and
    relationship refresh, needs-verification marking, outcome recording when
    supplied, validation, conflict/quality detection and post-task gap listing.
    Manual: authoring report content, resolving suspected duplication, approving
    decisions and judging re-verification.
    """
    root = _repo_root(root)
    if dictionary is None:
        dictionary = refresh(root)
    outcome_record = None
    if outcome and (outcome.get("summary") or outcome.get("title")):
        topic = outcome.get("topic") or "task-outcome"
        outcome_record = record_knowledge(
            root, "outcome", topic, outcome.get("title") or f"Outcome: {topic}",
            outcome.get("summary") or outcome.get("title"),
            links=outcome.get("links"),
            status=outcome.get("status") or "completed",
            root_cause=outcome.get("root_cause"),
            verification=outcome.get("verification"))
    dictionary = load(root)
    previous = dictionary.get("finalize") or {}
    report = validate(root, dictionary)
    pending = _pending_post_task_updates(dictionary, previous.get("revision") or 0)
    revision = _bump(dictionary)
    dictionary["finalize"] = {
        "revision": revision, "at": _stamp(),
        "outcome": outcome_record["id"] if outcome_record else previous.get("outcome"),
        "pending_post_task_updates": len(pending),
    }
    if write:
        _save(root, dictionary)
    payload = _summary(load(root))
    payload.update({
        "validation": report,
        "outcome": outcome_record["id"] if outcome_record else None,
        "pending_post_task_updates": pending,
        "automated": [
            "source record and relationship refresh", "needs-verification marking",
            "outcome recording when --topic/--summary supplied",
            "documentation integrity and quality validation",
            "conflict, stale, orphan and unverified-claim reporting",
        ],
        "manual": [
            "authoring or replacing report content", "resolving suspected duplication",
            "approving decisions", "judging re-verification of changed sources",
        ],
    })
    code = 2 if not report["ok"] else 3 if report["warnings"] else 0
    return payload, code


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
def validate(root, dictionary=None, check_source=True):
    root = _repo_root(root)
    dictionary = dictionary if dictionary is not None else load(root)
    errors, warnings = [], []
    if dictionary is None:
        return {"ok": False, "errors": ["No knowledge dictionary; run knowledge build"],
                "warnings": [], "records": 0, "relationships": 0}
    if dictionary.get("schema") != KNOWLEDGE_SCHEMA:
        errors.append("Invalid knowledge schema")
    records = {record.get("id"): record for record in dictionary.get("records", [])}
    if len(records) != len(dictionary.get("records", [])):
        errors.append("Duplicate record IDs")
    for record_id, record in records.items():
        if not record_id or record_id != record.get("id"):
            errors.append(f"Invalid record ID: {record_id}")
            continue
        if record.get("type") not in RECORD_TYPES:
            errors.append(f"Invalid record type: {record_id}")
        if record.get("verification_status") not in VERIFICATION_STATES:
            errors.append(f"Invalid verification state: {record_id}")
        if record.get("lifecycle_status") not in LIFECYCLE_STATES:
            errors.append(f"Invalid lifecycle state: {record_id}")
        if record.get("identity_ambiguous") and record.get(
                "verification_status") != "needs-verification":
            errors.append(f"Ambiguous identity not marked for verification: {record_id}")
        allowed_status = STATUS_VALUES.get(record.get("type"))
        if (record.get("status") and allowed_status
                and record["status"] not in allowed_status):
            warnings.append(f"Unknown status '{record['status']}': {record_id}")
        parent = record.get("parent_id")
        if parent and parent not in records:
            errors.append(f"Dangling parent: {record_id}")
        if parent == record_id:
            errors.append(f"Self parent: {record_id}")
        source = record.get("source")
        if source:
            start = source.get("start_line")
            end = source.get("end_line")
            if not isinstance(start, int) or not isinstance(end, int) or start < 1 or end < start:
                errors.append(f"Invalid source range: {record_id}")
    seen = set()
    for rel in dictionary.get("relationships", []):
        key = (rel.get("from"), rel.get("type"), rel.get("to"))
        if rel.get("type") not in RELATION_TYPES:
            errors.append(f"Invalid relationship type: {rel.get('id')}")
        if rel.get("category") and rel["category"] not in RELATION_CATEGORY_VALUES:
            errors.append(f"Invalid relationship category: {rel.get('id')}")
        if rel.get("from") not in records or rel.get("to") not in records:
            errors.append(f"Dangling relationship: {rel.get('id')}")
        if rel.get("from") == rel.get("to"):
            errors.append(f"Self relationship: {rel.get('id')}")
        if key in seen:
            errors.append(f"Duplicate relationship: {rel.get('id')}")
        seen.add(key)
        if rel.get("verification") == "needs-verification":
            warnings.append(f"Relationship needs verification: {rel.get('id')}")
    if check_source:
        hashes = {}
        for record in records.values():
            if record.get("lifecycle_status") == "deleted":
                continue
            source = record.get("source")
            if not source or not source.get("path") or source["path"] == ".":
                continue
            rel_path = source["path"]
            path = root / rel_path
            if not path.exists():
                if record["type"] in ("file", "document"):
                    warnings.append(f"Stale (deleted): {rel_path}")
                continue
            if (record.get("file_metadata") or {}).get("metadata_only") or inventory.sensitive(rel_path):
                continue
            if inventory.safe_regular(root, rel_path) is None:
                warnings.append(f"Unavailable source: {record['id']}")
                continue
            if rel_path not in hashes:
                hashes[rel_path] = _sha256_file(path)
            expected = record.get("source_fingerprint")
            if expected and hashes[rel_path] != expected and record["type"] in (
                    "file", "document", "class", "interface", "struct", "enum",
                    "component", "function", "method", "property", "field",
                    "parameter", "object", "namespace"):
                warnings.append(f"Stale (source changed): {record['id']}")
        for record in records.values():
            if record.get("verification_status") == "needs-verification":
                warnings.append(f"Knowledge needs verification: {record['id']}")
        if dictionary_path(root).exists() and index_path(root).exists():
            sidecar = _read_json(index_path(root))
            try:
                actual = _sha256_file(dictionary_path(root))
            except OSError:
                actual = None
            if (isinstance(sidecar, dict) and actual
                    and sidecar.get("dictionary_sha256") != actual):
                errors.append("Knowledge dictionary does not match its sidecar hash")
        if dictionary_path(root).exists() and _read_index(root) is None:
            warnings.append("Knowledge index sidecar missing or stale; "
                            "run 'knowledge --action refresh'")
        if (dictionary_path(root).exists() and dictionary.get("relationships")
                and _read_search_index(root) is None):
            warnings.append("Knowledge search index missing or stale; "
                            "run 'knowledge --action refresh'")
        if (dictionary_path(root).exists() and dictionary.get("relationships")
                and _read_adjacency(root) is None):
            warnings.append("Knowledge adjacency index missing or stale; "
                            "run 'knowledge --action refresh'")
    quality = quality_report(root, dictionary)
    for item in quality["conflicts"]:
        warnings.append(f"Knowledge conflict ({item['kind']}): "
                        + ", ".join(item["records"][:3]))
    for item in quality["broken_references"]:
        warnings.append(f"Broken knowledge reference ({item['kind']}): {item['id']}")
    for item in quality["orphan_records"]:
        warnings.append(f"Orphan knowledge record: {item['id']}")
    for item in quality["excessive_length"]:
        warnings.append(f"Documentation over limit: {item['id']}")
    for item in quality["missing_evidence"]:
        warnings.append(f"Knowledge record lacks evidence: {item['id']}")
    for item in quality["unverified_claims"]:
        warnings.append(f"Unverified implementation claim: {item['id']}")
    return {
        "ok": not errors,
        "errors": errors[:100],
        "warnings": warnings[:100],
        "records": len(records),
        "relationships": len(dictionary.get("relationships", [])),
        "revision": dictionary.get("revision"),
        "schema": dictionary.get("schema"),
        "record_counts": dictionary.get("diagnostics", {}).get("record_counts", {}),
        "unresolved_relationships": dictionary.get("diagnostics", {}).get(
            "unresolved_total", 0),
        "quality": quality,
    }


# ---------------------------------------------------------------------------
# CLI entry
# ---------------------------------------------------------------------------
def _summary(dictionary):
    diagnostics = dictionary.get("diagnostics", {}) or {}
    return {
        "schema": dictionary.get("schema"),
        "revision": dictionary.get("revision"),
        "snapshot": dictionary.get("snapshot"),
        "records": len(dictionary.get("records", [])),
        "relationships": len(dictionary.get("relationships", [])),
        "record_counts": diagnostics.get("record_counts", {}),
        "relationship_counts": diagnostics.get("relationship_counts", {}),
        "relationship_categories": diagnostics.get("relationship_categories", {}),
        "identity_ambiguous": diagnostics.get("identity_ambiguous", 0),
        "unresolved_total": diagnostics.get("unresolved_total", 0),
        "incremental": diagnostics.get("incremental"),
        "reconciliation": dictionary.get("reconciliation", {}),
        "path": str(KNOWLEDGE_DIR / DICTIONARY_NAME).replace("\\", "/"),
        "index_path": str(KNOWLEDGE_DIR / INDEX_NAME).replace("\\", "/"),
    }


def _query_dictionary(root):
    """Load only records and relationships for a read-only query."""
    dictionary = load_query_dictionary(root)
    if not dictionary.get("records") and not dictionary.get("relationships"):
        raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
    dictionary.setdefault("diagnostics", {})
    dictionary.setdefault("reconciliation", {})
    return dictionary


def _split(value):
    if not value:
        return None
    if isinstance(value, (list, tuple)):
        items = value
    else:
        items = str(value).split(",")
    return [item.strip() for item in items if item and item.strip()] or None


def run(root, action, **options):
    """Return ``(payload, exit_code)`` for the upi.py knowledge command."""
    root = _repo_root(root)
    if action == "build":
        return _summary(build(root)), 0
    if action == "refresh":
        return _summary(refresh(root)), 0
    if action == "finalize":
        return finalize(root, outcome={
            "topic": options.get("topic"), "title": options.get("title"),
            "summary": options.get("summary"), "status": options.get("status"),
            "links": options.get("links"), "root_cause": options.get("root_cause"),
            "verification": options.get("verification"),
        })
    if action == "quality":
        report = validate(root, check_source=False)
        return {"ok": report["ok"], "quality": report["quality"]}, 0
    if action in ("create", "update"):
        if not options.get("record_type") or not options.get("topic"):
            raise ValueError(f"{action} requires --type and --topic")
        record = record_knowledge(
            root, options["record_type"], options["topic"],
            options.get("title") or options["topic"],
            options.get("summary") or "",
            links=options.get("links"), status=options.get("status"),
            root_cause=options.get("root_cause"),
            supersedes=options.get("supersedes"),
            create_only=(action == "create"), update_only=(action == "update"),
            verification=options.get("verification"))
        return _summary(load(root)) | {"record": record["id"]}, 0
    if action == "replace":
        if not options.get("record_id"):
            raise ValueError("replace requires --id")
        result = replace_record(
            root, options["record_id"], summary=options.get("summary"),
            title=options.get("title"), reason=options.get("reason"),
            verification=options.get("verification"))
        return _summary(load(root)) | {"replacement": result}, 0
    if action == "merge":
        if not options.get("record_id"):
            raise ValueError("merge requires --id as the canonical record")
        if not options.get("links"):
            raise ValueError("merge requires at least one --link to merge")
        result = merge_records(root, options["record_id"], options["links"],
                               reason=options.get("reason"))
        return _summary(load(root)) | {"merge": result}, 0
    if action == "supersede":
        if not options.get("record_id") or not options.get("supersedes"):
            raise ValueError("supersede requires --id (old) and --supersedes (new)")
        result = supersede_record(root, options["record_id"],
                                  options["supersedes"], reason=options.get("reason"))
        return _summary(load(root)) | {"supersession": result}, 0
    if action == "validate":
        report = validate(root)
        return report, (2 if not report["ok"] else 3 if report["warnings"] else 0)
    if action == "search":
        page = _fast_search_page(
            root, query=options.get("query"),
            record_type=options.get("record_type"),
            limit=int(options.get("limit") or 20),
            offset=int(options.get("offset") or 0),
            include_deleted=bool(options.get("include_deleted")),
            fields=_split(options.get("fields")),
            ids_only=bool(options.get("ids_only")),
            module=options.get("module"))
        if page is None:
            records = load_records(root)
            if not records:
                raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
            page = search_page(
                {"records": records}, query=options.get("query"),
                record_type=options.get("record_type"),
                limit=int(options.get("limit") or 20),
                offset=int(options.get("offset") or 0),
                include_deleted=bool(options.get("include_deleted")),
                fields=_split(options.get("fields")),
                ids_only=bool(options.get("ids_only")),
                module=options.get("module"))
        return _cap_search_page(page, options.get("max_bytes"),
                                options.get("max_tokens")), 0
    if action == "get":
        return get_record(root, options["record_id"]), 0
    if action == "children":
        return {"id": options["record_id"],
                "children": get_children(root, options["record_id"],
                                         limit=int(options.get("limit") or 200))}, 0
    if action == "parents":
        return {"id": options["record_id"],
                "parents": get_parents(root, options["record_id"],
                                       limit=int(options.get("limit") or 20))}, 0
    if action == "relationships":
        return {"id": options["record_id"],
                "relationships": relationships_for(
                    root, options["record_id"],
                    direction=options.get("direction") or "both",
                    relation=options.get("relation"),
                    limit=int(options.get("limit") or 500),
                    category=options.get("category"),
                    raw_relation=options.get("raw_relation"),
                    offset=int(options.get("offset") or 0),
                    categories=_split(options.get("categories")))}, 0
    if action == "docs":
        return {"id": options["record_id"],
                "documents": related_docs_for(root, options["record_id"])}, 0
    if action == "traverse":
        return traverse_for(
            root, options["record_id"],
            depth=int(options.get("depth") or 1),
            direction=options.get("direction") or "out",
            relation=options.get("relation"),
            category=options.get("category"),
            raw_relation=options.get("raw_relation"),
            categories=_split(options.get("categories")),
            limit=int(options.get("limit") or 200),
            include_structure=bool(options.get("include_structure"))), 0
    if action == "impact":
        return impact_for(root, options["record_id"],
                          depth=int(options.get("depth") or 3),
                          limit=int(options.get("limit") or 300)), 0
    if action == "path":
        if not options.get("record_id"):
            raise ValueError("path requires --id")
        return execution_path(
            root, options["record_id"], target=options.get("to"),
            depth=int(options.get("depth") or 4),
            limit=int(options.get("limit") or 200)), 0
    if action == "http":
        return http_edges(_query_dictionary(root),
                          limit=int(options.get("limit") or 200),
                          offset=int(options.get("offset") or 0)), 0
    if action == "context":
        return context_for(
            root, options["record_id"],
            level=int(options.get("level") or 1),
            depth=int(options.get("depth") or 1),
            limit=int(options.get("limit") or 50),
            max_bytes=options.get("max_bytes"),
            max_tokens=options.get("max_tokens"),
            delta=bool(options.get("delta")),
            source_ranges=_parse_source_ranges(options.get("source_ranges"))), 0
    if action == "location":
        return location_for(root, options["record_id"]), 0
    if action == "diagram":
        text = diagram(_query_dictionary(root), module=options.get("module"),
                       max_nodes=int(options.get("limit") or 25),
                       kind=options.get("kind") or "class",
                       record_id=options.get("record_id"),
                       relation=options.get("relation"),
                       depth=int(options.get("depth") or 2),
                       direction=options.get("direction") or "out")
        if options.get("out"):
            out = _safe_rel(root, options["out"])
            target = root / out
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return {"module": options.get("module"), "kind": options.get("kind") or "class",
                "mermaid": text}, 0
    if action == "record-report":
        if not options.get("topic") or not options.get("path"):
            raise ValueError("record-report requires --topic and --path")
        record = record_report(
            root, options["topic"], options.get("title") or options["topic"],
            options["path"], summary=options.get("summary"),
            links=options.get("links") or [], content=options.get("content"),
            decision=options.get("decision"))
        return _summary(load(root)) | {"record": record["id"]}, 0
    if action == "record-decision":
        if not options.get("topic"):
            raise ValueError("record-decision requires --topic as the slug")
        record = record_decision(
            root, options["topic"], options.get("title") or options["topic"],
            options.get("status") or "proposed", options.get("summary") or "",
            topic=options.get("link"), supersedes=options.get("supersedes"))
        return _summary(load(root)) | {"record": record["id"]}, 0
    if action == "record":
        if not options.get("record_type") or not options.get("topic"):
            raise ValueError("record requires --type and --topic")
        record = record_knowledge(
            root, options["record_type"], options["topic"],
            options.get("title") or options["topic"],
            options.get("summary") or "", links=options.get("links"),
            status=options.get("status"), root_cause=options.get("root_cause"),
            supersedes=options.get("supersedes"),
            verification=options.get("verification"))
        return _summary(load(root)) | {"record": record["id"]}, 0
    if action == "verify":
        if not options.get("topic"):
            raise ValueError("verify requires --topic")
        return verify_links(root, options["topic"]), 0
    if action == "stats":
        dictionary = load(root)
        if dictionary is None:
            raise ValueError("Knowledge dictionary missing; run 'knowledge --action build'")
        artifacts = {}
        for name, path in (("dictionary", dictionary_path(root)),
                           ("index", index_path(root)),
                           ("search", search_path(root)),
                           ("search_index", search_index_path(root)),
                           ("adjacency", adjacency_path(root))):
            try:
                artifacts[name] = path.stat().st_size
            except OSError:
                artifacts[name] = None
        return _summary(dictionary) | {"artifacts": artifacts}, 0
    raise ValueError(f"Unknown knowledge action: {action}")


def _payload_size(value):
    return len(json.dumps(value, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8"))


def _cap_search_page(page, max_bytes=None, max_tokens=None):
    caps = []
    if max_bytes:
        caps.append(int(max_bytes))
    if max_tokens:
        caps.append(int(round(float(max_tokens) * 3.5)))
    if not caps or "results" not in page:
        return page
    cap = min(caps)
    payload = dict(page)
    results = list(payload.get("results") or [])
    omitted = 0
    while results and _payload_size({"results": results}) > cap:
        keep = len(results) // 2
        omitted += len(results) - keep
        results = results[:keep]
    if omitted:
        payload["truncated"] = True
        payload["omitted"] = {"results": omitted}
    payload["results"] = results
    payload["count"] = len(results)
    payload["limits"] = {"max_bytes": max_bytes, "max_tokens": max_tokens,
                         "estimated_bytes": _payload_size({"results": results}),
                         "estimated_tokens": _estimated_tokens(
                             json.dumps({"results": results},
                                        separators=(",", ":")).encode("utf-8"))}
    return payload


ACTIONS = ("build", "refresh", "finalize", "validate", "quality", "search", "get",
           "children", "parents", "relationships", "docs", "location", "diagram",
           "traverse", "impact", "path", "http", "context", "record-report",
           "record-decision", "record", "create", "update", "replace", "merge",
           "supersede", "verify", "stats")
