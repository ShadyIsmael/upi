"""Deterministic inventory; semantic providers remain responsible for declarations."""
from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import stat
import struct

PRUNED = frozenset({".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv",
                    ".cache", ".pytest_cache", "bin", "obj", "dist", "coverage"})
STATE = "docs/architecture/"
GENERATED = (STATE + "snapshots", STATE + "knowledge", STATE + "task-scopes",
             STATE + "workflow", STATE + "semantic-cache", STATE + "current.json", STATE + "index.md")
SECRET_SUFFIXES = {".key", ".pem", ".pfx", ".p12", ".jks", ".kdbx"}
SENSITIVE = re.compile(r"(?i)(?:^|[/._-])(?:secrets?|credentials?|private[-_]keys?|id_rsa|id_ed25519)(?=$|[./_-])")
TOKEN = re.compile(r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----|(?<![A-Z0-9_-])(?:gh[pousr]_|github_pat_|sk-(?:proj-|live-|ant-)?)[A-Z0-9_-]{24,}|(?:AKIA|ASIA)[A-Z0-9]{16}|(?:password|api[_-]?key|access[_-]?token|secret|connection[_-]?string)\s*['\"]?\s*[:=]\s*['\"][^'\"]+['\"]")

KINDS = {
    "image": {".png", ".gif", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".svg", ".avif"},
    "font": {".ttf", ".otf", ".woff", ".woff2"}, "audio": {".mp3", ".wav", ".ogg"},
    "video": {".mp4", ".webm", ".avi", ".mov"}, "archive": {".zip", ".gz", ".7z", ".tar", ".rar"},
    "binary": {".bin", ".dat", ".dll", ".exe", ".glb", ".pdf"},
    "documentation": {".md", ".rst", ".txt"}, "report": {".csv", ".xlsx", ".docx", ".pptx"},
    "configuration": {".json", ".yaml", ".yml", ".toml", ".ini", ".xml", ".config", ".editorconfig"},
    "deployment": {".csproj", ".sln", ".slnx", ".tf", ".hcl"},
    "schema": {".sql", ".prisma", ".graphql"}, "script": {".sh", ".ps1", ".bat", ".cmd"},
    "source": {".cs", ".ts", ".tsx", ".js", ".jsx", ".py", ".rb", ".go", ".rs", ".java"},
}
KINDS_BY_SUFFIX = {ext: name for name, extensions in KINDS.items() for ext in extensions}

def sensitive(path):
    name = Path(path).name.lower()
    return (name.startswith(".env") and name not in {".env.example", ".env.sample"}
            or name in {"appsettings.json", "launchsettings.json", ".npmrc", ".pypirc", ".netrc"}
            or name.startswith("appsettings.") or Path(name).suffix in SECRET_SUFFIXES
            or bool(SENSITIVE.search(str(path).replace("\\", "/"))))

def sanitized(text):
    return TOKEN.sub("[redacted]", text)

def safe_regular(root, relative):
    rel = Path(relative)
    if rel.anchor or rel.drive or ".." in rel.parts or not rel.parts:
        return None
    path = Path(root)
    try:
        for segment in rel.parts:
            path = path / segment
            info = path.lstat()
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)):
                return None
        return path if stat.S_ISREG(info.st_mode) else None
    except OSError:
        return None

def _metadata(info, suffix):
    return {"size_bytes": info.st_size, "mtime_ns": info.st_mtime_ns, "format": suffix.lstrip(".") or None}

def _read_info(path, suffix):
    digest = hashlib.sha256()
    dimensions = {}
    with path.open("rb") as file:
        first = file.read(24)
        digest.update(first)
        if suffix == ".png" and first.startswith(b"\x89PNG\r\n\x1a\n") and len(first) == 24 and first[12:16] == b"IHDR":
            dimensions["width"], dimensions["height"] = struct.unpack(">II", first[16:24])
        if suffix == ".gif" and len(first) >= 10 and first[:6] in (b"GIF87a", b"GIF89a"):
            dimensions["width"], dimensions["height"] = struct.unpack("<HH", first[6:10])
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest(), dimensions

def collect(root, source_files, previous=None, excluded=()):
    """Integrate filesystem-only rows without reading protected values or traversing opaque trees."""
    root = Path(root)
    base_files = {row["path"]: row for row in source_files}
    old = {row["source"]["path"]: row for row in (previous or {}).get("records", [])
           if row.get("type") == "file" and row.get("source") and row.get("file_metadata")}
    files = []
    omissions = []
    ignored_dirs = (set(excluded) - {"docs", ".agents"}) | PRUNED
    def omit(rel, reason, scope):
        omissions.append({"path": rel, "reason": reason, "scope": scope})
    def walk(directory, prefix=""):
        try:
            with os.scandir(directory) as entries:
                ordered = sorted(entries, key=lambda e: e.name)
        except OSError:
            omit(prefix or ".", "inaccessible", "subtree")
            return
        for entry in ordered:
            rel = prefix + "/" + entry.name if prefix else entry.name
            folded = rel.lower()
            if TOKEN.search(rel):
                omit(sanitized(rel), "sensitive-name", "entry")
                continue
            if any(folded == path or folded.startswith(path + "/") for path in GENERATED):
                omit(rel, "upi-generated", "entry")
                continue
            try:
                info = entry.stat(follow_symlinks=False)
                if entry.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024):
                    omit(rel, "link-not-followed", "entry")
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if entry.name.lower() in ignored_dirs:
                        omit(rel, "excluded-subtree", "subtree")
                    else:
                        walk(entry.path, rel)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    omit(rel, "not-regular", "entry")
                    continue
                suffix = Path(rel).suffix.lower()
                meta = _metadata(info, suffix)
                known = base_files.get(rel)
                protected = sensitive(rel)
                if protected:
                    fingerprint = ""
                    meta["metadata_only"] = True
                elif known is not None:
                    fingerprint = known.get("sha256") or ""
                else:
                    prior = old.get(rel, {})
                    prior_meta = prior.get("file_metadata", {})
                    if prior_meta.get("mtime_ns") == info.st_mtime_ns and prior_meta.get("size_bytes") == info.st_size:
                        fingerprint = prior.get("source_fingerprint", "")
                        meta.update({k: prior_meta[k] for k in ("width", "height") if k in prior_meta})
                    else:
                        fingerprint, extra = _read_info(Path(entry.path), suffix)
                        meta.update(extra)
                row = dict(known or {})
                kind = "sensitive-metadata" if protected else KINDS_BY_SUFFIX.get(suffix, "unknown")
                if "migration" in folded and suffix in {".sql", ".cs", ".py", ".ts"}:
                    kind = "migration"
                elif Path(rel).name.lower() in {"dockerfile", "makefile", "procfile"} or folded.startswith(".github/workflows/"):
                    kind = "deployment"
                row.update(path=rel, sha256=fingerprint, file_metadata=meta)
                row.setdefault("kind", kind)
                files.append(row)
            except OSError:
                omit(rel, "inaccessible", "entry")
    walk(root)
    return files, {"scope": "regular repository files, including hidden/untracked; opaque subtrees are not traversed",
                   "indexed_files": len(files), "excluded_entries": len(omissions),
                   "counts": dict(Counter(item["reason"] for item in omissions)),
                   "exclusions": omissions}


class writer:
    """A same-host advisory process lock released by the OS after a crash."""
    def __init__(self, root, timeout=20):
        self.path = Path(root) / "docs" / "architecture" / "knowledge" / ".writer.lock"
        self.timeout = timeout
        self.handle = None

    def __enter__(self):
        import time
        parents = (self.path, self.path.parent, *self.path.parents)
        for target in parents:
            try:
                info = target.lstat()
            except FileNotFoundError:
                continue
            if (stat.S_ISLNK(info.st_mode) or
                    getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)):
                raise ValueError("UPI writer path must not be a symbolic link or junction")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        end = time.monotonic() + self.timeout
        while True:
            try:
                self.handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.monotonic() >= end:
                    self.handle.close()
                    raise ValueError("UPI writer busy; retry rather than overwriting current knowledge") from None
                time.sleep(0.03)

    def __exit__(self, *_):
        try:
            self.handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()


def sanitized_value(value):
    """Redact recognized credential forms in JSON-shaped generated evidence."""
    if isinstance(value, str):
        return sanitized(value)
    if isinstance(value, dict):
        return {key: sanitized_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitized_value(item) for item in value]
    return value
