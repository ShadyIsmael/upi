#!/usr/bin/env python3
"""K3 vs K4 knowledge retrieval benchmark on disposable repository copies.

Run once per engine:

    python benchmarks/k4_retrieval_bench.py --engine <dir> --name k3 \
        --root <copy> --repo pmo --out k3-pmo.json

The script only touches the disposable root it is given. It never reads the
UPI repository dictionary and never reuses historical benchmark answers.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def load_engine(engine):
    engine = Path(engine).resolve()
    sys.path.insert(0, str(engine))
    upi_spec = importlib.util.spec_from_file_location(
        "bench_upi", engine / "upi.py")
    upi = importlib.util.module_from_spec(upi_spec)
    upi_spec.loader.exec_module(upi)
    knowledge_spec = importlib.util.spec_from_file_location(
        "bench_knowledge", engine / "knowledge.py")
    knowledge = importlib.util.module_from_spec(knowledge_spec)
    knowledge_spec.loader.exec_module(knowledge)
    return upi, knowledge


def ms(value):
    return round(value * 1000.0, 3)


def stats(samples):
    if not samples:
        return {"n": 0}
    ordered = sorted(samples)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return {"n": len(samples), "median_ms": ms(statistics.median(samples)),
            "p95_ms": ms(p95), "max_ms": ms(max(ordered))}


def payload_bytes(value):
    return len(json.dumps(value, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8"))


def queries_from(dictionary, limit=10):
    counts = Counter()
    for record in dictionary.get("records", []):
        for token in str(record.get("name") or "").lower().split():
            token = "".join(ch for ch in token if ch.isalnum() or ch == "_")
            if len(token) > 3:
                counts[token] += 1
    return [token for token, _count in counts.most_common(limit)]


def pick(records, record_type, predicate=None):
    for record in records:
        if record["type"] != record_type:
            continue
        if predicate and not predicate(record):
            continue
        return record
    return None


def cli(engine, root, *args, runs=3):
    command = [sys.executable, str(Path(engine) / "upi.py"),
               "knowledge", "--root", str(root), *args]
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        samples.append(time.perf_counter() - start)
        if result.returncode != 0:
            return {"error": result.stderr.strip()[:400], "samples": samples}
    return stats(samples)


def artifact_sizes(knowledge, root):
    names = {
        "dictionary": knowledge.dictionary_path(root),
        "index": knowledge.index_path(root),
        "search": knowledge.search_path(root),
        "search_index": getattr(knowledge, "search_index_path",
                                lambda value: None)(root)
        if hasattr(knowledge, "search_index_path") else None,
        "adjacency": getattr(knowledge, "adjacency_path",
                             lambda value: None)(root)
        if hasattr(knowledge, "adjacency_path") else None,
    }
    sizes = {}
    for name, path in names.items():
        try:
            sizes[name] = Path(path).stat().st_size
        except (OSError, TypeError):
            sizes[name] = None
    return sizes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--skip-build", action="store_true",
                        help="measure against the existing index (paired reruns)")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    engine = Path(args.engine).resolve()
    upi, knowledge = load_engine(engine)
    cfg = upi.load_config(root)
    result = {"engine": args.name, "repo": args.repo, "root": str(root)}
    timings = {}

    if args.skip_build:
        dictionary = knowledge.load(root)
    else:
        start = time.perf_counter()
        upi.scan(root, cfg, force=True)
        timings["structural_scan_s"] = round(time.perf_counter() - start, 3)

        tracemalloc.start()
        start = time.perf_counter()
        dictionary = knowledge.build(root)
        timings["knowledge_build_s"] = round(time.perf_counter() - start, 3)
        timings["knowledge_build_peak_mb"] = round(
            tracemalloc.get_traced_memory()[1] / 1048576.0, 1)
        tracemalloc.stop()
    result["record_count"] = len(dictionary.get("records", []))
    result["relationship_count"] = len(dictionary.get("relationships", []))
    result["artifacts"] = artifact_sizes(knowledge, root)

    queries = queries_from(dictionary)
    result["queries"] = queries
    records = dictionary.get("records", [])
    class_record = pick(records, "class")
    file_record = pick(records, "file", lambda row: bool(row.get("source", {}).get("path")))
    ids = [row["id"] for row in records]

    # Warm in-process search, fast path only (CLI-equivalent projection read).
    knowledge._fast_search_page(root, query=queries[0], limit=10)
    samples = []
    parity = 0
    payload_sizes = []
    for repeat in range(3):
        for query in queries:
            start = time.perf_counter()
            page = knowledge._fast_search_page(root, query=query, limit=10)
            samples.append(time.perf_counter() - start)
            if repeat == 0 and page is not None:
                page = page
            if repeat == 0:
                exhaustive = knowledge.search_page(dictionary, query=query, limit=10)
                fast_ids = [row["id"] for row in (page or {}).get("results", [])]
                slow_ids = [row["id"] for row in exhaustive["results"]]
                parity += int(fast_ids == slow_ids)
                payload_sizes.append(payload_bytes(page))
    result["search"] = stats(samples)
    result["search_parity"] = {"queries": len(queries), "identical_top10": parity}
    result["search_payload_bytes"] = payload_sizes

    tracemalloc.start()
    for query in queries:
        knowledge._fast_search_page(root, query=query, limit=10)
    result["search_peak_mb"] = round(tracemalloc.get_traced_memory()[1] / 1048576.0, 1)
    tracemalloc.stop()

    # Exact identity / relationship / traversal / context in-process.
    if class_record and file_record:
        get_samples = []
        for _ in range(20):
            start = time.perf_counter()
            knowledge.get_record(root, class_record["id"])
            get_samples.append(time.perf_counter() - start)
        result["get"] = stats(get_samples)
        if hasattr(knowledge, "traverse_for"):
            walk_samples = []
            for _ in range(5):
                start = time.perf_counter()
                knowledge.traverse_for(root, file_record["id"], depth=2)
                walk_samples.append(time.perf_counter() - start)
            result["traverse"] = stats(walk_samples)
        else:
            walk_samples = []
            for _ in range(5):
                start = time.perf_counter()
                knowledge.traverse(dictionary, file_record["id"], depth=2)
                walk_samples.append(time.perf_counter() - start)
            result["traverse"] = stats(walk_samples)
        if hasattr(knowledge, "context_for"):
            start = time.perf_counter()
            context = knowledge.context_for(root, class_record["id"], level=3)
            result["context_s"] = round(time.perf_counter() - start, 3)
            result["context_bytes"] = payload_bytes(context)
        else:
            start = time.perf_counter()
            context = knowledge.context(dictionary, class_record["id"], depth=1)
            result["context_s"] = round(time.perf_counter() - start, 3)
            result["context_bytes"] = payload_bytes(context)

    # End-to-end CLI latency (fresh interpreter, real command surface).
    result["cli_search"] = cli(engine, root, "--action", "search",
                               "--query", queries[0], "--limit", "10", runs=5)
    if class_record:
        result["cli_get"] = cli(engine, root, "--action", "get",
                                "--id", class_record["id"], runs=3)
        result["cli_context"] = cli(engine, root, "--action", "context",
                                    "--id", class_record["id"], "--depth", "1",
                                    runs=3)
    if file_record:
        result["cli_traverse"] = cli(engine, root, "--action", "traverse",
                                     "--id", file_record["id"], "--depth", "2",
                                     runs=3)

    # Single-file incremental updates on three real source files.
    sources = []
    for record in records:
        path = (record.get("source") or {}).get("path")
        if record["type"] != "file" or not path:
            continue
        if not path.endswith((".cs", ".ts", ".tsx", ".js", ".py")):
            continue
        try:
            size = (root / path).stat().st_size
        except OSError:
            continue
        if 500 < size < 60000:
            sources.append(path)
        if len(sources) == 3:
            break
    update_samples = []
    for path in sources:
        target = root / path
        with open(target, "a", encoding="utf-8") as handle:
            handle.write("\n// k4 benchmark touch\n")
        start = time.perf_counter()
        upi.scan(root, cfg)
        knowledge.refresh(root)
        update_samples.append(time.perf_counter() - start)
    result["single_file_update"] = stats(update_samples)
    result["single_file_update_files"] = sources

    # Report-only publication (knowledge record, no source change).
    report_samples = []
    for index in range(2):
        topic = f"k4bench-{args.repo}-{args.name}-{index}"
        start = time.perf_counter()
        knowledge.record_report(
            root, topic, f"Benchmark report {index}",
            f"docs/reports/{topic}.md", summary="benchmark report",
            content=f"# Benchmark report {index}\n")
        report_samples.append(time.perf_counter() - start)
    result["report_update"] = stats(report_samples)

    result["timings"] = timings
    result["artifacts_after"] = artifact_sizes(knowledge, root)
    result["artifacts_total_bytes"] = sum(
        value for value in result["artifacts_after"].values() if value)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True),
                              encoding="utf-8")
    print(json.dumps({"engine": args.name, "repo": args.repo,
                      "records": result["record_count"],
                      "build_s": timings.get("knowledge_build_s"),
                      "search": result["search"],
                      "update": result["single_file_update"],
                      "report": result["report_update"]}))


if __name__ == "__main__":
    main()
