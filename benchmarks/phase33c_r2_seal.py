#!/usr/bin/env python3
"""Seal the Phase 3.3-C-R2 replacement dataset (30 real-repository scenarios).

Writes runner-safe metadata to the repository and private reference answers to
a sealed directory outside the repository. Records raw and canonical (UTF-8/LF)
SHA-256 identities. The original Phase 3.3-B seal is never touched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def pretty_bytes(payload) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def canonical_bytes(payload) -> bytes:
    return (json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_private(path: Path, payload) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = pretty_bytes(payload)
    canonical = canonical_bytes(payload)
    canonical_path = path.with_name(path.stem + ".canonical.json")
    path.write_bytes(raw)
    canonical_path.write_bytes(canonical)
    return {
        "raw_sha256": sha256_bytes(raw),
        "canonical_sha256": sha256_bytes(canonical),
        "raw_path": str(path),
        "canonical_path": str(canonical_path),
        "bytes": len(raw),
    }


def projection(scenario: dict) -> dict:
    return {
        key: scenario.get(key)
        for key in ("id", "repository", "snapshot_id", "task", "budget",
                    "task_intent", "complexity", "architectural_layers")
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--sealed-root", type=Path, required=True)
    parser.add_argument("--repo-runner-out", type=Path, required=True)
    parser.add_argument("--repo-manifest-out", type=Path, required=True)
    parser.add_argument("--runner-schema", default="upi-phase33c-r2-runner/1")
    parser.add_argument("--reference-schema", default="upi-phase33c-r2-reference/1")
    parser.add_argument("--manifest-schema", default="upi-phase33c-r2-manifest/1")
    parser.add_argument("--seal-schema", default="upi-phase33c-r2-seal/1")
    parser.add_argument("--baseline-revision", default="0704ab8cbe2140946742c25fc9f3966f4d8e5512")
    parser.add_argument("--candidate-revision", default="edb2d62e2eed56c0d4799d03f6a4d5e99c3bd22b")
    args = parser.parse_args(argv)

    runner = load_json(args.runner)
    reference = load_json(args.reference)
    identity = load_json(args.identity)
    validation = load_json(args.validation)

    if not validation.get("ok"):
        raise SystemExit("refusing to seal an invalid dataset")
    if len(runner.get("scenarios", [])) != 30 or len(reference.get("scenarios", [])) != 30:
        raise SystemExit("seal requires exactly 30 replacement scenarios")

    private = {
        "schema": args.reference_schema,
        "dataset": "phase33c-r2-replacement",
        "scenarios": reference["scenarios"],
    }
    runner_safe = {
        "schema": args.runner_schema,
        "dataset": "phase33c-r2-replacement",
        "frozen": {"baseline": args.baseline_revision, "candidate": args.candidate_revision},
        "scenarios": [projection(item) for item in reference["scenarios"]],
    }
    if [item["id"] for item in runner_safe["scenarios"]] != [item.get("id") for item in runner.get("scenarios", [])]:
        raise SystemExit("runner/reference projection id order mismatch")

    sealed_refs = write_private(
        args.sealed_root / "references" / "phase33c-r2-private-reference.json", private
    )
    sealed_runner = write_private(
        args.sealed_root / "runner-safe" / "phase33c-r2-runner-safe-scenarios.json", runner_safe
    )
    repo_runner_bytes = canonical_bytes(runner_safe)
    args.repo_runner_out.parent.mkdir(parents=True, exist_ok=True)
    args.repo_runner_out.write_bytes(repo_runner_bytes)

    snapshot_identities = {
        "schema": "upi-phase33c-r2-snapshot-identities-sealed/1",
        "repositories": {
            name: {
                key: item.get(key)
                for key in ("source_path", "master_path", "recovery_path", "git", "config_sha256",
                            "harness_source_snapshot_sha256", "harness_dependency_snapshot_sha256",
                            "harness_file_count", "source_tree_sha256", "source_tree_file_count",
                            "content_tree_sha256", "content_tree_file_count",
                            "typescript_declared_version", "typescript_supplied_version",
                            "master_readonly", "recovery_readonly")
            }
            for name, item in identity.get("repositories", {}).items()
        },
    }
    identity_record = write_private(
        args.sealed_root / "provenance" / "snapshot-identities.json", snapshot_identities
    )
    validation_record = write_private(
        args.sealed_root / "provenance" / "validation.json", validation
    )

    provenance = {
        "schema": "upi-phase33c-r2-provenance/1",
        "dataset": "phase33c-r2-replacement",
        "scenario_count": 30,
        "repositories": {name: count for name, count in validation.get("counts_by_repository", {}).items()},
        "coverage_tag_counts": validation.get("coverage_tag_counts"),
        "readiness": validation.get("readiness"),
        "runner_schema": args.runner_schema,
        "reference_schema": args.reference_schema,
        "frozen_engines": {"baseline": args.baseline_revision, "candidate": args.candidate_revision},
        "generic_fixture_dataset": {
            "origin": "Phase 3.3-B preserved generic scenarios",
            "preserved_seal": "C:\\p33a\\phase33b-sealed\\provenance\\SEALED.json",
            "note": "10 generic fixture scenarios remain under the original Phase 3.3-B seal and are not resealed here.",
        },
        "snapshot_identity_hashes": identity_record,
        "validation_hashes": validation_record,
        "private_reference_hashes": sealed_refs,
        "runner_safe_hashes": sealed_runner,
        "repo_runner_safe_path": str(args.repo_runner_out),
        "repo_runner_safe_sha256": sha256_bytes(repo_runner_bytes),
        "no_acceptance_routes_during_authoring": True,
    }
    provenance_record = write_private(
        args.sealed_root / "provenance" / "dataset-provenance.json", provenance
    )

    manifest = {
        "schema": args.manifest_schema,
        "dataset": "phase33c-r2-replacement",
        "frozen": {"baseline": args.baseline_revision, "candidate": args.candidate_revision},
        "evaluation_composition": {
            "generic_fixture_scenarios": 10,
            "replacement_real_repository_scenarios": 30,
            "total": 40,
            "generic_origin": "Phase 3.3-B preserved seal (unchanged)",
            "replacement_origin": "Phase 3.3-C-R2 seal (this record)",
        },
        "scenarios": [
            {
                key: scenario.get(key)
                for key in ("id", "repository", "complexity", "implementation_ready", "confidence_ceiling")
            }
            for scenario in reference["scenarios"]
        ],
        "runner_safe_file": str(args.repo_runner_out),
        "runner_safe_sha256": sha256_bytes(repo_runner_bytes),
        "coverage_tag_counts": validation.get("coverage_tag_counts"),
        "readiness": validation.get("readiness"),
        "private_reference": {
            "stored_outside_repository": True,
            "raw_sha256": sealed_refs["raw_sha256"],
            "canonical_sha256": sealed_refs["canonical_sha256"],
        },
        "validation_sha256": validation_record["canonical_sha256"],
    }
    args.repo_manifest_out.parent.mkdir(parents=True, exist_ok=True)
    args.repo_manifest_out.write_bytes(pretty_bytes(manifest))
    manifest_sha256 = sha256_bytes(args.repo_manifest_out.read_bytes())

    seal = {
        "schema": args.seal_schema,
        "dataset": "phase33c-r2-replacement",
        "scenario_count": 30,
        "runner_reference_sha256": sealed_runner["canonical_sha256"],
        "private_reference_sha256": sealed_refs["canonical_sha256"],
        "snapshot_identities_sha256": identity_record["canonical_sha256"],
        "validation_sha256": validation_record["canonical_sha256"],
        "provenance_sha256": provenance_record["canonical_sha256"],
        "repo_manifest_sha256": manifest_sha256,
        "generic_dataset_untouched": True,
        "sealed_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
                             .strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    seal_record = write_private(args.sealed_root / "provenance" / "SEALED.json", seal)
    print(json.dumps({
        "ok": True,
        "runner_safe_sha256": sha256_bytes(repo_runner_bytes),
        "private_reference": sealed_refs,
        "seal": seal_record,
        "repo_manifest_sha256": manifest_sha256,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
