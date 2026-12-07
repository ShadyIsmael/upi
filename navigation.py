"""Compact advisory navigation over the canonical knowledge artifacts."""
import json
from pathlib import Path

from project_inventory import sanitized


def _size(payload):
    return len(json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8"))


def _window(payload, limit):
    payload["truncated"] = bool(payload.get("truncated"))
    if _size(payload) <= limit:
        return payload
    payload["truncated"] = True
    for key in ("anchors", "relations", "reports"):
        while payload.get(key) and _size(payload) > limit:
            payload[key].pop()
    if _size(payload) > limit:
        return {"state": payload["state"], "truncated": True}
    return payload


def _state(k, root):
    journal = k._read_json(k.journal_path(root)) or {}
    if journal.get("status") not in (None, "committed"):
        return "recovery-required"
    if not k.dictionary_path(root).is_file():
        return "missing"
    if k._read_index(root) is None:
        return "stale"
    pointer = k._read_json(Path(root) / "docs" / "architecture" / "CURRENT.json") or {}
    cache = k._read_index(root)
    stored = cache[0].get("snapshot") if cache else None
    current = pointer.get("snapshot") or pointer.get("snapshot_id")
    if current and stored and stored != current:
        return "stale"
    # The last explicit publication is not proof that the working file is current.
    return "published"


def _compact(row, include_summary=False):
    source = row.get("source") or {}
    location = row.get("location") or {}
    path = source.get("path") or location.get("path") or row.get("path")
    line = source.get("start_line") or location.get("start_line") or row.get("start_line")
    end = source.get("end_line") or location.get("end_line") or row.get("end_line")
    item = {"id": row.get("id"), "kind": row.get("type"), "name": row.get("name"),
            "module": row.get("module"), "path": path, "line": line, "end": end,
            "parent": row.get("parent_id"), "evidence": row.get("verification") or row.get("verification_status")}
    if include_summary:
        item.update(summary=sanitized(row.get("description") or "")[:300],
                    status=row.get("status"), freshness="needs-verification" if row.get("stale") else "published")
    return {key: value for key, value in item.items() if value is not None}


def lookup(k, root, query=None, record_id=None, module=None, kind=None, count=5, offset=0, max_bytes=2048):
    state = _state(k, root)
    data = {"state": state, "reports": [], "anchors": [], "truncated": False}
    if state != "published":
        data["hint"] = "Use conventional discovery, or explicitly refresh the index."
        return data, 3
    if record_id is not None:
        try:
            record, _ = k.run(root, "get", record_id=record_id)
        except ValueError:
            return data, 0
        if record and record.get("lifecycle_status") not in {"deleted", "superseded", "merged"}:
            data["anchors"].append(_compact(record))
        return _window(data, max_bytes), 0
    if not query and not module and not kind:
        raise ValueError("lookup requires --query, --id, --module, or --type")
    # Reports and structural anchors share one indexed search. Do not invoke a
    # dictionary scan as a hidden fallback when more precise artifacts are stale.
    candidate_limit = max(24, count * 5)
    try:
        page = k._fast_search_page(root, query, kind, candidate_limit, offset,
                                   module=module)
    except ValueError:
        if query and not module and not kind:
            return data, 0
        raise
    if page is None:
        data.update(state="stale", hint="Use conventional discovery or refresh.")
        return data, 3
    known = getattr(k, "KNOWLEDGE_RECORD_TYPES", frozenset())
    for row in page["results"]:
        if row["type"] in known:
            if len(data["reports"]) < 2 and row.get("lifecycle") == "active" and row.get("status") != "rejected":
                report = _compact(row, include_summary=True)
                if k._read_adjacency(root) is not None:
                    links = k.relationships_for(root, row["id"], direction="out", limit=4)
                    report["related_ids"] = [other["id"] for link in links
                                             if (other := link.get("other")) and other.get("id")]
                data["reports"].append(report)
        elif len(data["anchors"]) < count and not row.get("historical"):
            data["anchors"].append(_compact(row))
    data["truncated"] = page["total"] > len(data["reports"]) + len(data["anchors"])
    if data["truncated"] and offset + count < page["total"]:
        data["next_offset"] = offset + count
    return _window(data, max_bytes), 0


def relations(k, root, ids, direction="both", relation=None, depth=1,
              count=10, offset=0, max_bytes=2048, kind=None, module=None):
    state = _state(k, root)
    data = {"state": state, "relations": [], "truncated": False}
    if state != "published" or k._read_adjacency(root) is None:
        data["state"] = "stale" if state == "published" else state
        return data, 3
    for record_id in ids:
        try:
            if kind:
                graph = k.traverse_for(root, record_id, depth=depth, direction=direction,
                                       limit=count, include_structure=True)
                graph_records = graph.get("nodes") or []
                graph_edges = graph.get("edges") or graph.get("relationships") or []
                mermaid = k._class_diagram(graph_records, graph_edges) if kind == "class" else k._flowchart(graph_records, graph_edges)
                data["relations"].append({"id": record_id, "mermaid": mermaid})
            elif depth > 1:
                graph = k.traverse_for(root, record_id, depth=depth, direction=direction,
                                       relation=relation, limit=count, include_structure=True)
                nodes = graph.get("nodes") or []
                edges = graph.get("edges") or graph.get("relationships") or []
                projected = [{"from": edge.get("from"), "to": edge.get("to"), "type": edge.get("type"),
                              "evidence": edge.get("verification")} for edge in edges[:count]]
                data["relations"].append({"id": record_id, "nodes": [_compact(node) for node in nodes[:count]], "edges": projected})
                data["truncated"] |= bool(graph.get("truncated"))
            else:
                rows = k.relationships_for(root, record_id, direction=direction,
                                           relation=relation, limit=count + 1, offset=offset)
                data["truncated"] |= len(rows) > count
                data["relations"].extend({"id": record_id, "type": row["type"],
                                          "direction": row["direction"],
                                          "evidence": row.get("verification"),
                                          "provenance": [item.get("kind") for item in row.get("evidence", [])][:2],
                                          "other": _compact(row.get("other") or {})}
                                         for row in rows[:count])
        except ValueError:
            data["relations"].append({"id": record_id, "status": "not-found"})
    return _window(data, max_bytes), 0


def refresh(k, root, fresh_source, topic=None, title=None, summary=None, links=None,
            status=None, verification=None, report_only=False):
    """Publish source and optional canonical knowledge together under a writer lock."""
    from project_inventory import writer
    with writer(root):
        previous = k.load(root)
        plan = {}
        if report_only:
            if _state(k, root) != "published":
                raise ValueError("report-only refresh requires a usable published index")
            dictionary = previous
            scan = {"mode": "report-only", "parsed": 0}
            updated = False
        else:
            _manifest, scan, updated = fresh_source()
            dictionary = k.build(root, previous=previous, write=False, universal=True,
                                 publication_plan=plan)
        reuse = report_only or plan.get("mode") == "incremental"
        view = k._previous_view(root, previous) if reuse else None
        changed_records = set(plan.get("dirty_records", ())) if reuse else None
        changed_relationships = set(plan.get("dirty_relationships", ())) if reuse else None
        topic_record = None
        if topic or title or summary or links:
            if not topic or not summary:
                raise ValueError("knowledge update requires --topic and --summary")
            topic_record = k.record_knowledge(
                root, "outcome", topic, title or topic, summary, links=links,
                status=status, verification=verification, write=False, _dictionary=dictionary)
            if reuse:
                record_id = topic_record["id"]
                changed_records.add(record_id)
                # Upserting a topic can update evidence on existing same-key links.
                changed_relationships.update(
                    (edge["from"], edge["type"], edge["to"])
                    for edge in dictionary["relationships"] if edge["from"] == record_id)
        if report_only and topic_record is None:
            return {"updated": False, "scan": scan, "revision": dictionary["revision"]}, 0
        dictionary["navigation_snapshot"] = dictionary.get("snapshot")
        records = {item["id"] for item in dictionary["records"]}
        if any(edge["from"] not in records or edge["to"] not in records
               for edge in dictionary["relationships"]):
            raise ValueError("Refusing to publish navigation state with dangling relationships")
        k._save(root, dictionary, previous=view, dirty_records=changed_records,
                dirty_relationships=changed_relationships)
        journal = k._read_json(k.journal_path(root)) or {}
        if journal.get("status") != "committed":
            return {"updated": False, "state": "recovery-required"}, 3
        return {"updated": updated or topic_record is not None, "scan": scan,
                "revision": dictionary["revision"], "record": topic_record and topic_record["id"],
                "inventory": (dictionary.get("diagnostics") or {}).get("inventory", {}).get("indexed_files")}, 0
