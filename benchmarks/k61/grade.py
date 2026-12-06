#!/usr/bin/env python3
"""Grade a K6.1 pilot output against its sealed reference (file-level checks only).

Usage: python grade.py --pilot sg-p2 --output out.json [--reference DIR]
Prints JSON: matched/missing key files, trap hits, and the required-fact checklist
for human verification. It never awards a correctness score on its own.
"""
import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_REFS = Path(r"C:\k61\sealed\references")


def normalise(path):
    text = str(path or "").replace("\\", "/").lower()
    while text.startswith("./"):
        text = text[2:]
    if text.startswith("repo/"):
        text = text[len("repo/"):]
    return text


def extract_json(text):
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if blocks:
        return json.loads(blocks[-1])
    return json.loads(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--reference", default=str(DEFAULT_REFS))
    args = ap.parse_args()

    ref = json.loads((Path(args.reference) / f"{args.pilot}.json").read_text(encoding="utf-8"))
    raw = Path(args.output).read_text(encoding="utf-8", errors="replace")
    try:
        answer = extract_json(raw)
    except (json.JSONDecodeError, IndexError):
        print(json.dumps({"pilot": args.pilot, "error": "no JSON answer block found"}))
        return 2

    reported = {normalise(p) for p in answer.get("key_files") or []}
    chain_files = {normalise(step.get("file")) for step in answer.get("chain") or [] if step.get("file")}
    seen = reported | chain_files
    keys = {normalise(p): p for p in ref.get("key_files") or []}
    traps = {normalise(p): p for p in ref.get("traps") or []}
    matched = [p for n, p in keys.items() if n in seen]
    missing = [p for n, p in keys.items() if n not in seen]
    trap_hits = [p for n, p in traps.items() if n in seen]

    result = {
        "pilot": args.pilot,
        "files": {
            "reported": len(reported),
            "key_total": len(keys),
            "matched": matched,
            "missing": missing,
            "recall": round(len(matched) / len(keys), 3) if keys else None,
            "trap_hits": trap_hits,
        },
        "facts_to_verify_manually": ref.get("required_facts") or [],
        "confidence_self_reported": answer.get("confidence"),
        "uncertainties": answer.get("uncertainties"),
        "tool_log_entries": len(answer.get("tool_log") or []),
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
