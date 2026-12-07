"""UPI K5 — mandatory knowledge-first workflow and task-lifecycle governance.

Platform-independent. The engine records lifecycle evidence and mechanically
refuses closure when a checkable requirement is missing. Requirements that only
an agent can honour (relevant search, minimal reads, honest verification) are
labelled instructional and are reported, never asserted as proven.

State lives under ``docs/architecture/workflow/`` only. No source file, database
or network service is touched.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

CONTRACT_SCHEMA = "upi-workflow-contract/1"
TASK_SCHEMA = "upi-workflow-task/1"
CONTRACT_VERSION = "1.0"
WORKFLOW_DIR = ("docs", "architecture", "workflow")

STEPS = (
    {
        "id": "freshness",
        "name": "Validate knowledge freshness",
        "mandatory": True,
        "enforcement": "mechanical",
        "evidence": "begin records the active snapshot, whether index and dictionary were refreshed, and the dictionary revision baseline",
        "failure": "begin refuses to start when the knowledge dictionary is unavailable",
    },
    {
        "id": "memory",
        "name": "Search relevant engineering memory and approved decisions",
        "mandatory": True,
        "enforcement": "mechanical-partial",
        "evidence": "at least one recorded query; referenced knowledge IDs must resolve in the dictionary",
        "failure": "step refused without a query",
    },
    {
        "id": "dictionary",
        "name": "Search dictionary records",
        "mandatory": True,
        "enforcement": "mechanical-partial",
        "evidence": "at least one recorded query",
        "failure": "step refused without a query",
    },
    {
        "id": "relationships",
        "name": "Follow typed relationships",
        "mandatory": True,
        "enforcement": "mechanical-partial",
        "evidence": "at least one referenced knowledge record ID",
        "failure": "step refused without a record ID",
    },
    {
        "id": "source",
        "name": "Retrieve only required source ranges",
        "mandatory": True,
        "enforcement": "mechanical",
        "evidence": "each entry names an existing repository file, an optional line range and a justification; zero-file reads need a justification",
        "failure": "step refused for a missing, unsafe or out-of-root path, or without justification",
    },
    {
        "id": "implement",
        "name": "Implement the authorized task",
        "mandatory": True,
        "enforcement": "mechanical",
        "evidence": "changed files inside the authorized scope; report-only and no-change modes may record a justified no-change instead",
        "failure": "step refused for out-of-scope or missing files",
    },
    {
        "id": "verify",
        "name": "Verify implementation",
        "mandatory": True,
        "enforcement": "mechanical-recording",
        "evidence": "commands with integer exit codes; the engine records them and does not re-execute them",
        "failure": "step refused without a command and exit code",
    },
    {
        "id": "knowledge_update",
        "name": "Update canonical engineering knowledge",
        "mandatory": True,
        "enforcement": "mechanical-partial",
        "evidence": "one knowledge operation (create, update, replace, merge, supersede, record, report, outcome) with the target record ID; strict ops must match record existence and advance past the task baseline",
        "failure": "create of an existing record is refused as a duplicate; close blocks when the record did not advance",
    },
    {
        "id": "maintain",
        "name": "Refresh affected records and relationships",
        "mandatory": True,
        "enforcement": "mechanical",
        "evidence": "performed by close through knowledge finalize; deferred only for a no-change task without a knowledge update",
        "failure": "close blocks when a required finalize did not run",
    },
    {
        "id": "finalize",
        "name": "Validate and finalize the task",
        "mandatory": True,
        "enforcement": "mechanical",
        "evidence": "close runs knowledge finalize once and records its validation result and exit code",
        "failure": "close blocks on validation errors (exit code 2)",
    },
)

STEP_IDS = tuple(step["id"] for step in STEPS)
AGENT_STEPS = ("memory", "dictionary", "relationships", "source", "implement",
               "verify", "knowledge_update")
AUTO_STEPS = ("freshness", "maintain", "finalize")

MODES = ("implementation", "report-only", "no-change")

KNOWLEDGE_OPS = {
    "create": False,
    "update": True,
    "replace": True,
    "merge": True,
    "supersede": True,
    "record": None,
    "report": None,
    "outcome": None,
}

EXIT_CODES = {
    "0": "task closed, or the requested read-only action completed",
    "2": "invalid request, unsafe path, invalid evidence or unavailable engine state",
    "4": "closure blocked: mandatory lifecycle steps are missing",
    "5": "closure blocked: knowledge maintenance or validation is incomplete",
}

_RANGE_RE = re.compile(r"^\d+-\d+(?:,\d+-\d+)*$")


class WorkflowError(ValueError):
    """Invalid lifecycle request; the CLI maps it to exit code 2."""


# ---------------------------------------------------------------------------
# contract
# ---------------------------------------------------------------------------
def contract():
    """Return the machine-readable workflow contract."""
    return {
        "schema": CONTRACT_SCHEMA,
        "version": CONTRACT_VERSION,
        "status": "K5",
        "objective": "Optional strict audit: record evidence for the lifecycle when explicitly enabled. Ordinary lookup and navigation are advisory and do not require this workflow.",
        "storage": "docs/architecture/workflow/",
        "steps": deepcopy(list(STEPS)),
        "modes": {
            "implementation": {"finalize_required": True,
                               "no_change_allowed": False,
                               "implement_requires_files": True},
            "report-only": {"finalize_required": True,
                            "no_change_allowed": False,
                            "implement_requires_files": True},
            "no-change": {"finalize_required": False,
                          "no_change_allowed": True,
                          "implement_requires_files": False},
        },
        "commands": {
            "begin": "upi.py workflow --root . --action begin --task \"<task>\" --agent <id> [--mode <mode>] [--owns <glob> ...]",
            "join": "upi.py workflow --root . --action join --task-id <id> --agent <id> [--owns <glob> ...]",
            "step": "upi.py workflow --root . --action step --task-id <id> --step <step> --agent <id> [evidence flags]",
            "expand": "upi.py workflow --root . --action expand --task-id <id> --agent <id> --reason \"<why>\" --file <path> ...",
            "status": "upi.py workflow --root . --action status --task-id <id>",
            "list": "upi.py workflow --root . --action list",
            "recover": "upi.py workflow --root . --action recover [--task-id <id>]",
            "abandon": "upi.py workflow --root . --action abandon --task-id <id> --reason \"<why>\"",
            "close": "upi.py workflow --root . --action close --task-id <id> [--topic <slug> --summary \"<outcome>\"]",
            "contract": "upi.py workflow --root . --action contract",
        },
        "evidence_flags": {
            "memory": ["--query", "--id"],
            "dictionary": ["--query", "--id"],
            "relationships": ["--id", "--query"],
            "source": ["--file <path[:ranges]>", "--justification"],
            "implement": ["--changed-file", "--no-change <reason>"],
            "verify": ["--command", "--exit-code", "--no-change <reason>"],
            "knowledge_update": ["--knowledge-op", "--id", "--no-change <reason>"],
        },
        "fallback_router": {
            "command": "upi.py route --root . --task \"<task>\" --budget <N>",
            "policy": "fallback only; --manifest at begin or expand requires --fallback-reason",
        },
        "exit_codes": EXIT_CODES,
        "enforcement_boundaries": {
            "mechanical": [
                "index freshness check and one refresh at task start",
                "mandatory step presence",
                "path safety, file existence and authorized-scope matching",
                "knowledge record existence rules and duplicate-create refusal",
                "knowledge record revision advancement past the task baseline",
                "finalize execution and validation-error refusal",
                "atomic ledger publication, locking and recovery",
            ],
            "instructional": [
                "that recorded searches were relevant and complete",
                "that source reads were minimal",
                "that recorded verification commands were actually run as reported",
                "that other agents' knowledge was genuinely reused",
                "that knowledge updates are faithful",
            ],
            "statement": "The engine enforces the checkable lifecycle; it cannot prove agent intent, and documentation alone does not guarantee compliance. Enforcement applies only to agents that use the workflow commands.",
        },
        "task_fields": [
            "id", "schema", "objective", "mode", "status", "created_at",
            "created_epoch", "agents", "scope", "freshness", "knowledge_baseline",
            "manifest", "steps", "changed_files", "knowledge_evidence", "closure",
            "history",
        ],
        "limitations": [
            "Instructional requirements are recorded but not proven.",
            "Route manifests remain advisory; the router is not an access-control boundary.",
            "Closure validates that verification commands were recorded, not re-executed.",
            "The workflow ledger is an audit record, not a security boundary.",
            "No automatic background process enforces the workflow on agents that bypass the CLI.",
            "Freshness covers source-index staleness; documentation-only edits are picked up by finalize at close.",
        ],
    }


# ---------------------------------------------------------------------------
# paths, locking, atomic publication
# ---------------------------------------------------------------------------
def workflow_path(root):
    return Path(root).resolve().joinpath(*WORKFLOW_DIR)


def tasks_path(root):
    return workflow_path(root) / "tasks"


def journal_path(root):
    return workflow_path(root) / "journal.jsonl"


def task_path(root, task_id):
    return tasks_path(root) / f"{_safe_name(task_id)}.json"


def _safe_name(value):
    name = str(value or "")
    if not name or re.search(r"[^A-Za-z0-9._-]", name):
        raise WorkflowError("Invalid task ID")
    return name


def _slug(value, limit=48):
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")
    return (text[:limit].rstrip("-") or "task")


def _stamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now(now=None):
    epoch = float(now) if now is not None else time.time()
    return _stamp(epoch), epoch


def _read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, indent=2, ensure_ascii=False)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}-{int(time.time() * 1000)}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


class _Lock:
    STALE_SECONDS = 60.0

    def __init__(self, target, timeout=10.0):
        self.path = Path(target).with_name(Path(target).name + ".lock")
        self.timeout = timeout
        self.fd = None

    def __enter__(self):
        deadline = time.time() + self.timeout
        while True:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, str(os.getpid()).encode("ascii"))
                return self
            except FileExistsError:
                try:
                    age = time.time() - self.path.stat().st_mtime
                except OSError:
                    age = 0.0
                if age > self.STALE_SECONDS:
                    try:
                        self.path.unlink()
                    except OSError:
                        pass
                    continue
                if time.time() > deadline:
                    raise WorkflowError(
                        f"Workflow lock held: {self.path.name}; retry after the other agent finishes")
                time.sleep(0.02)

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
        try:
            self.path.unlink()
        except OSError:
            pass
        return False


def _append_journal(root, task_id, event, agent=None, detail=None, now=None):
    stamp, _ = _now(now)
    line = json.dumps({"schema": "upi-workflow-journal/1", "at": stamp,
                       "task": task_id, "event": event, "agent": agent,
                       "detail": detail or {}}, ensure_ascii=True)
    path = journal_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _load_task(root, task_id):
    task = _read_json(task_path(root, task_id))
    if not isinstance(task, dict):
        raise WorkflowError(f"No workflow task {task_id}; run begin first")
    if task.get("schema") != TASK_SCHEMA:
        raise WorkflowError(f"Workflow task {task_id} has an unsupported schema")
    return task


def _save_task(root, task, agent=None, event="update", detail=None, now=None):
    path = task_path(root, task["id"])
    current = _read_json(path)
    if isinstance(current, dict):
        backup = path.with_name(path.name + ".bak")
        _write_json(backup, current)
    task["updated_at"], task["updated_epoch"] = _now(now)
    _write_json(path, task)
    _append_journal(root, task["id"], event, agent=agent, detail=detail, now=now)


# ---------------------------------------------------------------------------
# validation helpers
# ---------------------------------------------------------------------------
def _rel_path(root, value, *, must_exist):
    raw = str(value or "").strip().replace("\\", "/")
    if not raw:
        raise WorkflowError("Empty path")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise WorkflowError(f"Absolute paths are not allowed: {raw}")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise WorkflowError(f"Unsafe path: {raw}")
    rel = "/".join(parts)
    root_path = Path(root).resolve()
    target = (root_path / rel).resolve()
    if root_path != target and root_path not in target.parents:
        raise WorkflowError(f"Path escapes the repository: {raw}")
    if must_exist and not target.exists():
        raise WorkflowError(f"Path does not exist: {rel}")
    return rel


def _split_file_arg(value):
    raw = str(value or "").strip()
    candidate = raw.replace("\\", "/")
    if ":" in candidate:
        head, _, tail = candidate.rpartition(":")
        if _RANGE_RE.match(tail):
            return head, tail
    return raw, ""


def _posix(value):
    return str(value or "").replace("\\", "/").strip("/")


def _in_scope(path, patterns):
    path = _posix(path)
    for pattern in patterns or []:
        pattern = _posix(pattern)
        if not pattern:
            continue
        if pattern == "**":
            return True
        if fnmatch.fnmatchcase(path, pattern):
            return True
        if not any(ch in pattern for ch in "*?["):
            if path == pattern or path.startswith(pattern + "/"):
                return True
    return False


def _require_str(value, label):
    text = str(value or "").strip()
    if not text:
        raise WorkflowError(f"{label} is required")
    return text


def _require_list(value, label):
    values = [item for item in (value or []) if str(item or "").strip()]
    if not values:
        raise WorkflowError(f"{label} requires at least one value")
    return values


# ---------------------------------------------------------------------------
# lifecycle
# ---------------------------------------------------------------------------
def begin(root, *, task, agent, mode="implementation", owns=None,
          manifest=None, fallback_reason=None, freshness=None,
          knowledge_baseline=None, now=None):
    root = Path(root).resolve()
    objective = _require_str(task, "Task text")
    agent = _require_str(agent, "Agent")
    mode = str(mode or "implementation")
    if mode not in MODES:
        raise WorkflowError(f"Unknown mode: {mode}; expected one of {', '.join(MODES)}")
    if not isinstance(freshness, dict) or not freshness.get("snapshot"):
        raise WorkflowError("Freshness evidence with an active snapshot is required")
    if not isinstance(knowledge_baseline, dict) or not isinstance(
            knowledge_baseline.get("revision"), int) or knowledge_baseline["revision"] < 0:
        raise WorkflowError("Knowledge baseline revision is required; build the dictionary first")
    manifest_entry = None
    if manifest:
        rel = _rel_path(root, manifest, must_exist=True)
        reason = _require_str(fallback_reason,
                              "--fallback-reason for fallback route evidence")
        manifest_entry = {"path": rel, "fallback_reason": reason,
                          "kind": "legacy-adaptive-router-fallback"}
    elif fallback_reason:
        raise WorkflowError("--fallback-reason requires --manifest evidence")

    stamp, epoch = _now(now)
    base_id = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(epoch))}-{_slug(objective, 40)}"
    task_id = base_id
    suffix = 1
    while task_path(root, task_id).exists():
        suffix += 1
        task_id = f"{base_id}-{suffix}"
    authorized = [_posix(value) for value in (owns or []) if str(value or "").strip()]
    if not authorized:
        authorized = ["**"]
    record = {
        "schema": TASK_SCHEMA,
        "id": task_id,
        "objective": objective,
        "mode": mode,
        "status": "open",
        "created_at": stamp,
        "created_epoch": epoch,
        "agents": [{"id": agent, "owns": authorized, "joined_at": stamp}],
        "scope": {"authorized": authorized, "expansions": []},
        "freshness": {
            "begin": {
                "snapshot": str(freshness.get("snapshot")),
                "index_updated": bool(freshness.get("updated")),
                "validated": bool(freshness.get("validated", True)),
                "knowledge_refreshed": bool(knowledge_baseline.get("refreshed")),
                "knowledge_revision": knowledge_baseline["revision"],
            },
            "close": None,
        },
        "knowledge_baseline": {
            "revision": knowledge_baseline["revision"],
            "available": bool(knowledge_baseline.get("available", True)),
        },
        "manifest": manifest_entry,
        "steps": {},
        "changed_files": [],
        "knowledge_evidence": [],
        "closure": None,
        "history": [{"at": stamp, "event": "begin", "agent": agent,
                     "detail": {"mode": mode}}],
    }
    record["steps"]["freshness"] = [{
        "step": "freshness", "agent": "upi", "at": stamp, "epoch": epoch,
        "snapshot": record["freshness"]["begin"]["snapshot"],
        "index_updated": record["freshness"]["begin"]["index_updated"],
        "knowledge_refreshed": record["freshness"]["begin"]["knowledge_refreshed"],
        "knowledge_revision": knowledge_baseline["revision"],
    }]
    with _Lock(task_path(root, task_id)):
        _save_task(root, record, agent=agent, event="begin", now=now,
                   detail={"mode": mode, "manifest": manifest_entry is not None})
    return _public(record)


def join(root, *, task_id, agent, owns=None, now=None):
    root = Path(root).resolve()
    agent = _require_str(agent, "Agent")
    task_id = _safe_name(task_id)
    with _Lock(task_path(root, task_id)):
        task = _load_task(root, task_id)
        if task.get("status") != "open":
            raise WorkflowError(f"Task {task_id} is {task.get('status')}, not open")
        registered = {entry["id"] for entry in task.get("agents", [])}
        if agent in registered:
            raise WorkflowError(f"Agent {agent} already joined {task_id}")
        claims = [value for value in (owns or []) if str(value or "").strip()]
        claims = [_posix(value) for value in claims] or ["**"]
        for entry in task.get("agents", []):
            for existing in entry.get("owns") or []:
                for claim in claims:
                    if _patterns_overlap(existing, claim):
                        raise WorkflowError(
                            f"Ownership conflict: {claim} overlaps {existing} owned by {entry['id']}")
        stamp, _ = _now(now)
        task.setdefault("agents", []).append({"id": agent, "owns": claims,
                                              "joined_at": stamp})
        task["scope"].setdefault("authorized", [])
        for claim in claims:
            if claim not in task["scope"]["authorized"]:
                task["scope"]["authorized"].append(claim)
        task.setdefault("history", []).append(
            {"at": stamp, "event": "join", "agent": agent, "detail": {"owns": claims}})
        _save_task(root, task, agent=agent, event="join", now=now)
    return _public(task)


def _patterns_overlap(left, right):
    left, right = _posix(left), _posix(right)
    if left == "**" or right == "**":
        return True
    if not any(ch in left for ch in "*?[") and not any(ch in right for ch in "*?["):
        return left == right or left.startswith(right + "/") or right.startswith(left + "/")
    return fnmatch.fnmatchcase(left, right) or fnmatch.fnmatchcase(right, left)


def record_step(root, *, task_id, step, agent, evidence, now=None):
    root = Path(root).resolve()
    task_id = _safe_name(task_id)
    agent = _require_str(agent, "Agent")
    step = _require_str(step, "Step")
    if step not in AGENT_STEPS:
        if step in AUTO_STEPS:
            raise WorkflowError(f"Step '{step}' is recorded automatically")
        raise WorkflowError(f"Unknown step: {step}; expected one of {', '.join(AGENT_STEPS)}")
    evidence = evidence or {}
    with _Lock(task_path(root, task_id)):
        task = _load_task(root, task_id)
        if task.get("status") != "open":
            raise WorkflowError(f"Task {task_id} is {task.get('status')}, not open")
        if agent not in {entry["id"] for entry in task.get("agents", [])}:
            raise WorkflowError(f"Agent {agent} has not joined {task_id}; run begin or join")
        stamp, epoch = _now(now)
        record = _normalise_evidence(step, evidence, task, agent, stamp, epoch, root)
        task.setdefault("steps", {}).setdefault(step, []).append(record)
        if step == "implement":
            for rel in record.get("changed_files") or []:
                if rel not in task.setdefault("changed_files", []):
                    task["changed_files"].append(rel)
        if step == "knowledge_update":
            for entry in record.get("knowledge") or []:
                task.setdefault("knowledge_evidence", []).append(entry)
        task.setdefault("history", []).append(
            {"at": stamp, "event": f"step:{step}", "agent": agent, "detail": None})
        _save_task(root, task, agent=agent, event=f"step:{step}", now=now)
    return _public(task)


def _normalise_evidence(step, evidence, task, agent, stamp, epoch, root):
    record = {"step": step, "agent": agent, "at": stamp, "epoch": epoch}
    note = evidence.get("note")
    if note:
        record["note"] = str(note)[:2000]
    knowledge_ids = [str(item) for item in (evidence.get("knowledge_ids") or [])
                     if str(item or "").strip()]

    if step in ("memory", "dictionary"):
        query = _require_str(evidence.get("query"), "--query")
        record["query"] = query[:500]
        record["knowledge_ids"] = knowledge_ids
        return record
    if step == "relationships":
        if not knowledge_ids:
            raise WorkflowError("relationships requires --id (knowledge record)")
        record["knowledge_ids"] = knowledge_ids
        if evidence.get("query"):
            record["query"] = str(evidence["query"])[:500]
        return record
    if step == "source":
        files = []
        justification = str(evidence.get("justification") or "").strip()
        for item in evidence.get("files") or []:
            rel, ranges = _split_file_arg(item)
            rel = _rel_path(root, rel, must_exist=True)
            entry = {"path": rel, "ranges": ranges or None,
                     "justification": str(evidence.get("justification") or "").strip()
                     or None}
            files.append(entry)
        if not files and not justification:
            raise WorkflowError("source requires --file entries or a --justification for no source reading")
        if files and not justification and not any(entry["justification"] for entry in files):
            raise WorkflowError("source entries require --justification")
        record["files"] = files
        record["justification"] = justification or None
        return record
    if step == "implement":
        changed = []
        for item in evidence.get("changed_files") or []:
            rel = _rel_path(root, item, must_exist=True)
            if not _in_scope(rel, task["scope"].get("authorized")):
                raise WorkflowError(
                    f"Changed file outside authorized scope: {rel}; run expand with a reason")
            changed.append(rel)
        no_change = str(evidence.get("no_change") or "").strip()
        if not changed:
            if task.get("mode") != "no-change":
                raise WorkflowError(
                    "implement requires --changed-file except in no-change mode")
            if not no_change:
                raise WorkflowError("implement requires --no-change <reason> in no-change mode")
        record["changed_files"] = changed
        if no_change:
            record["no_change"] = no_change
        return record
    if step == "verify":
        command = str(evidence.get("command") or "").strip()
        exit_code = evidence.get("exit_code")
        no_change = str(evidence.get("no_change") or "").strip()
        if command:
            if not isinstance(exit_code, int):
                raise WorkflowError("verify requires an integer --exit-code with --command")
            record["command"] = command[:1000]
            record["exit_code"] = exit_code
            record["outcome"] = "passed" if exit_code == 0 else "failed"
            return record
        if task.get("mode") == "no-change" and no_change:
            record["no_change"] = no_change
            return record
        raise WorkflowError("verify requires --command and --exit-code")
    if step == "knowledge_update":
        op = str(evidence.get("knowledge_op") or "").strip()
        record_id = str(evidence.get("knowledge_id") or "").strip()
        no_change = str(evidence.get("no_change") or "").strip()
        if no_change:
            if task.get("mode") != "no-change":
                raise WorkflowError("--no-change is only valid for no-change tasks")
            record["no_change"] = no_change
            return record
        if op not in KNOWLEDGE_OPS:
            raise WorkflowError(
                f"knowledge_update requires --knowledge-op ({', '.join(KNOWLEDGE_OPS)})")
        if not record_id:
            raise WorkflowError("knowledge_update requires --id (knowledge record)")
        exists = evidence.get("knowledge_exists")
        if not isinstance(exists, bool):
            raise WorkflowError("knowledge_update requires the record existence check")
        rule = KNOWLEDGE_OPS[op]
        if rule is False and exists:
            raise WorkflowError(
                f"Canonical record already exists: {record_id}; apply UPDATE or REPLACE instead of CREATE")
        if rule is True and not exists:
            raise WorkflowError(f"No canonical record {record_id}; apply CREATE first")
        record["knowledge"] = [{"op": op, "id": record_id, "exists": exists,
                                "agent": agent, "at": stamp}]
        return record
    raise WorkflowError(f"Unknown step: {step}")


def expand(root, *, task_id, agent, reason, files, manifest=None,
           fallback_reason=None, now=None):
    root = Path(root).resolve()
    task_id = _safe_name(task_id)
    agent = _require_str(agent, "Agent")
    reason = _require_str(reason, "--reason")
    entries = _require_list(files, "expand")
    with _Lock(task_path(root, task_id)):
        task = _load_task(root, task_id)
        if task.get("status") != "open":
            raise WorkflowError(f"Task {task_id} is {task.get('status')}, not open")
        if agent not in {entry["id"] for entry in task.get("agents", [])}:
            raise WorkflowError(f"Agent {agent} has not joined {task_id}")
        authorised = []
        for item in entries:
            rel, _ = _split_file_arg(item)
            rel = _rel_path(root, rel, must_exist=False)
            authorised.append(rel)
            if rel not in task["scope"]["authorized"]:
                task["scope"]["authorized"].append(rel)
        manifest_entry = None
        if manifest:
            rel = _rel_path(root, manifest, must_exist=True)
            manifest_entry = {"path": rel, "kind": "legacy-adaptive-router-fallback",
                              "fallback_reason": _require_str(
                                  fallback_reason, "--fallback-reason for fallback route evidence")}
        elif fallback_reason:
            raise WorkflowError("--fallback-reason requires --manifest evidence")
        stamp, epoch = _now(now)
        task["scope"].setdefault("expansions", []).append({
            "at": stamp, "agent": agent, "reason": reason,
            "files": authorised, "manifest": manifest_entry})
        task.setdefault("history", []).append(
            {"at": stamp, "event": "expand", "agent": agent,
             "detail": {"reason": reason, "files": authorised}})
        _save_task(root, task, agent=agent, event="expand", now=now,
                   detail={"files": authorised})
    return _public(task)


def _missing_steps(task):
    missing = []
    for step in STEP_IDS:
        if step in AUTO_STEPS and step != "freshness":
            continue
        if not task.get("steps", {}).get(step):
            missing.append(step)
    return missing


def status(root, task_id):
    task = _load_task(Path(root).resolve(), _safe_name(task_id))
    return _public(task, detailed=True)


def list_tasks(root):
    root = Path(root).resolve()
    rows = []
    for path in sorted(tasks_path(root).glob("*.json")):
        task = _read_json(path)
        if not isinstance(task, dict) or task.get("schema") != TASK_SCHEMA:
            continue
        rows.append({
            "task_id": task.get("id"),
            "status": task.get("status"),
            "mode": task.get("mode"),
            "created_at": task.get("created_at"),
            "agents": [entry.get("id") for entry in task.get("agents", [])],
            "missing_steps": _missing_steps(task),
        })
    return {"tasks": rows, "count": len(rows)}


def close(root, *, task_id, agent=None, finalize_result=None, finalize_code=0,
          knowledge_lookup=None, freshness=None, now=None):
    root = Path(root).resolve()
    task_id = _safe_name(task_id)
    knowledge_lookup = knowledge_lookup or {}
    with _Lock(task_path(root, task_id)):
        task = _load_task(root, task_id)
        if task.get("status") == "abandoned":
            return {"task_id": task_id, "closed": False, "status": "abandoned",
                    "errors": ["Task was abandoned; start a new task"], "missing_steps": []}, 5
        if task.get("status") != "open":
            raise WorkflowError(f"Task {task_id} is already {task.get('status')}")
        if agent and agent not in {entry["id"] for entry in task.get("agents", [])}:
            raise WorkflowError(f"Agent {agent} has not joined {task_id}")
        stamp, epoch = _now(now)
        missing = _missing_steps(task)
        errors, warnings = [], []
        if freshness is not None:
            task["freshness"]["close"] = {
                "snapshot": str(freshness.get("snapshot")),
                "index_updated": bool(freshness.get("updated")),
                "validated": bool(freshness.get("validated", True)),
                "checked_at": stamp,
            }
        if missing:
            _record_closure_attempt(task, stamp, missing, ["missing mandatory steps"])
            _save_task(root, task, agent=agent, event="close:blocked", now=now,
                       detail={"missing": missing})
            return {"task_id": task_id, "closed": False, "status": "blocked",
                    "reason": "missing mandatory steps", "missing_steps": missing,
                    "errors": ["Record the missing lifecycle steps before closing"],
                    "warnings": warnings}, 4

        finalize_required = (task.get("mode") != "no-change"
                             or bool(task.get("knowledge_evidence")))
        maintenance_records = []
        if finalize_required:
            if not isinstance(finalize_result, dict):
                errors.append("Knowledge finalize did not run; maintenance is incomplete")
            elif finalize_code == 2:
                errors.append("Knowledge finalize reported validation errors")
            else:
                maintenance_records = [
                    {"step": "maintain", "agent": "upi", "at": stamp, "epoch": epoch,
                     "source": "knowledge.finalize",
                     "refresh": "source records and relationships refreshed"},
                    {"step": "finalize", "agent": "upi", "at": stamp, "epoch": epoch,
                     "validation_ok": bool((finalize_result.get("validation") or {}).get("ok", True)),
                     "exit_code": finalize_code,
                     "warnings": len((finalize_result.get("validation") or {}).get("warnings") or []),
                     "pending_post_task_updates": finalize_result.get("pending_post_task_updates")},
                ]
                pending = finalize_result.get("pending_post_task_updates") or 0
                if pending:
                    warnings.append(f"{pending} task-scope archive(s) have no linked knowledge")
                validation_warnings = (finalize_result.get("validation") or {}).get("warnings") or []
                if validation_warnings:
                    warnings.append(f"Knowledge validation reported {len(validation_warnings)} warning(s)")
                if not (finalize_result.get("validation") or {}).get("ok", True):
                    errors.append("Knowledge validation is not ok")
        else:
            task["closure_deferred"] = "no-change task without a knowledge update"

        errors.extend(_verify_knowledge(task, knowledge_lookup))
        if freshness and freshness.get("updated") and not finalize_required:
            errors.append("Index changed during the task and no finalize was performed")

        for rel in task.get("changed_files") or []:
            path = root / rel
            if not path.exists():
                errors.append(f"Changed file no longer exists: {rel}")
                continue
            try:
                if path.stat().st_mtime < float(task.get("created_epoch") or 0):
                    warnings.append(f"Unchanged since task start (pre-existing): {rel}")
            except OSError:
                errors.append(f"Changed file is unreadable: {rel}")

        if errors:
            _record_closure_attempt(task, stamp, [], errors)
            _save_task(root, task, agent=agent, event="close:blocked", now=now,
                       detail={"errors": errors})
            return {"task_id": task_id, "closed": False, "status": "blocked",
                    "reason": "knowledge maintenance or validation incomplete",
                    "missing_steps": [], "errors": errors, "warnings": warnings}, 5

        for record in maintenance_records:
            task.setdefault("steps", {}).setdefault(record["step"], []).append(record)
        task["status"] = "closed"
        task["closure"] = {
            "closed": True,
            "at": stamp,
            "agent": agent,
            "freshness": task["freshness"].get("close"),
            "finalize_required": finalize_required,
            "finalize_exit_code": finalize_code if finalize_result else None,
            "warnings": warnings,
            "pending_post_task_updates": (finalize_result or {}).get(
                "pending_post_task_updates"),
            "deferred": task.get("closure_deferred"),
        }
        task.setdefault("history", []).append(
            {"at": stamp, "event": "close", "agent": agent, "detail": None})
        _save_task(root, task, agent=agent, event="close", now=now)
    return {"task_id": task_id, "closed": True, "status": "closed",
            "warnings": warnings, "finalize_required": finalize_required,
            "pending_post_task_updates": task["closure"]["pending_post_task_updates"],
            "changed_files": task.get("changed_files") or [],
            "knowledge_evidence": [entry["id"] for entry in task.get("knowledge_evidence") or []]}, 0


def _verify_knowledge(task, lookup):
    errors = []
    baseline = int((task.get("knowledge_baseline") or {}).get("revision") or 0)
    referenced = set()
    for step in ("memory", "dictionary", "relationships"):
        for record in task.get("steps", {}).get(step, []):
            referenced.update(record.get("knowledge_ids") or [])
    for record_id in sorted(referenced):
        if record_id in lookup and not lookup[record_id].get("exists"):
            errors.append(f"Referenced knowledge record not found: {record_id}")
    evidence = task.get("knowledge_evidence") or []
    if not evidence and task.get("mode") in ("report-only", "no-change"):
        no_change = [rec for rec in task.get("steps", {}).get("knowledge_update", [])
                     if rec.get("no_change")]
        if not no_change:
            errors.append("No knowledge update evidence; record it or justify no-change")
        return errors
    for entry in evidence:
        record = lookup.get(entry.get("id")) or {}
        exists = bool(record.get("exists"))
        created = int(record.get("created_revision") or 0)
        updated = int(record.get("updated_revision") or 0)
        op = entry.get("op")
        if not exists:
            errors.append(f"Knowledge record not found after finalize: {entry.get('id')}")
            continue
        if op == "create" and created <= baseline:
            errors.append(
                f"Duplicate report prevention: {entry.get('id')} pre-dates the task; use UPDATE or REPLACE")
        elif updated <= baseline:
            errors.append(
                f"Knowledge record was not updated during the task: {entry.get('id')}")
    return errors


def _record_closure_attempt(task, stamp, missing, errors):
    task.setdefault("history", []).append(
        {"at": stamp, "event": "close:blocked",
         "detail": {"missing": missing, "errors": errors}})


def abandon(root, *, task_id, reason, agent=None, now=None):
    root = Path(root).resolve()
    task_id = _safe_name(task_id)
    reason = _require_str(reason, "--reason")
    with _Lock(task_path(root, task_id)):
        task = _load_task(root, task_id)
        if task.get("status") != "open":
            raise WorkflowError(f"Task {task_id} is {task.get('status')}, not open")
        stamp, _ = _now(now)
        task["status"] = "abandoned"
        task["closure"] = {"closed": False, "abandoned": True, "at": stamp,
                           "reason": reason}
        task.setdefault("history", []).append(
            {"at": stamp, "event": "abandon", "agent": agent, "detail": {"reason": reason}})
        _save_task(root, task, agent=agent, event="abandon", now=now)
    return _public(task)


def recover(root, task_id=None):
    root = Path(root).resolve()
    tasks = tasks_path(root)
    recovered, unrecoverable, cleaned = [], [], []
    targets = []
    explicit_missing = None
    if task_id:
        target = task_path(root, _safe_name(task_id))
        if target.exists():
            targets = [target]
        else:
            explicit_missing = _safe_name(task_id)
    elif tasks.is_dir():
        targets = sorted(tasks.glob("*.json"))
    for path in targets:
        for tmp in path.parent.glob(path.name + ".tmp-*"):
            try:
                if time.time() - tmp.stat().st_mtime > 60:
                    tmp.unlink()
                    cleaned.append(str(tmp.name))
            except OSError:
                pass
        task = _read_json(path)
        if isinstance(task, dict) and task.get("schema") == TASK_SCHEMA:
            continue
        backup = path.with_name(path.name + ".bak")
        restored = _read_json(backup)
        if isinstance(restored, dict) and restored.get("schema") == TASK_SCHEMA:
            _write_json(path, restored)
            recovered.append(path.stem)
            _append_journal(root, path.stem, "recover", detail={"source": "backup"})
        elif path.exists():
            unrecoverable.append({"task_id": path.stem,
                                  "reason": "ledger unreadable and no valid backup"})
    if explicit_missing:
        unrecoverable.append({"task_id": explicit_missing,
                              "reason": "no workflow ledger found"})
    return {"recovered": recovered, "unrecoverable": unrecoverable,
            "cleaned": cleaned, "ok": not unrecoverable}


# ---------------------------------------------------------------------------
# reporting
# ---------------------------------------------------------------------------
def _public(task, detailed=False):
    missing = _missing_steps(task) if task.get("status") == "open" else []
    payload = {
        "task_id": task.get("id"),
        "objective": task.get("objective"),
        "mode": task.get("mode"),
        "status": task.get("status"),
        "created_at": task.get("created_at"),
        "agents": task.get("agents") or [],
        "scope": task.get("scope"),
        "manifest": task.get("manifest"),
        "freshness": task.get("freshness"),
        "knowledge_baseline": task.get("knowledge_baseline"),
        "completed_steps": [step for step in STEP_IDS
                            if task.get("steps", {}).get(step)],
        "missing_steps": missing,
        "changed_files": task.get("changed_files") or [],
        "knowledge_evidence": task.get("knowledge_evidence") or [],
        "reuse_knowledge": sorted({entry.get("id") for entry in
                                   task.get("knowledge_evidence") or [] if entry.get("id")}),
        "closure": task.get("closure"),
    }
    if detailed:
        payload["steps"] = task.get("steps") or {}
        payload["history"] = (task.get("history") or [])[-20:]
    return payload
