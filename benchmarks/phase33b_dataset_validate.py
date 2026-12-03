#!/usr/bin/env python3
"""Validate a Phase 3.3-B dataset package (structure/schema/integrity only).

This tool does NOT score routes and does NOT call UPI. It checks that runner-safe
and private reference artifacts are well-formed and source-verifiable against
frozen snapshots. It intentionally avoids printing reference answers.
"""
from __future__ import annotations
import argparse, json, hashlib, re
from pathlib import Path

LABELS = {"critical","relevant","supporting","irrelevant","unjudged"}
HOP_RELS = None  # allow any non-empty relation string; scorer normalizes

def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

def load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))

def norm(path: str) -> str:
    return path.replace("\\","/").lstrip("./")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runner", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--snapshot", action="append", default=[], help="name=path")
    args = ap.parse_args()
    snapshots = {}
    for item in args.snapshot:
        name, path = item.split("=",1)
        snapshots[name] = Path(path)
    runner = load_json(Path(args.runner))
    ref = load_json(Path(args.reference))
    errors=[]; warnings=[]
    rsc = runner.get("scenarios",[])
    psc = ref.get("scenarios",[])
    if len(rsc)!=40: errors.append(f"runner scenario count {len(rsc)} != 40")
    if len(psc)!=40: errors.append(f"reference scenario count {len(psc)} != 40")
    by_repo={}
    ids=set()
    for s in psc:
        sid=s.get("id")
        if not sid or sid in ids: errors.append(f"duplicate/missing id {sid}")
        ids.add(sid)
        repo=s.get("repository")
        by_repo.setdefault(repo,0); by_repo[repo]+=1
        snap=snapshots.get(repo)
        if not snap: errors.append(f"{sid}: no snapshot for repo {repo}"); continue
        # files
        seen_paths={}
        crit=0
        for f in s.get("files",[]):
            pth=norm(f.get("path",""))
            lbl=f.get("label")
            if lbl not in LABELS: errors.append(f"{sid}: bad label {lbl} for {pth}")
            if pth in seen_paths and seen_paths[pth]!=lbl: errors.append(f"{sid}: conflicting label {pth}")
            seen_paths[pth]=lbl
            if not (snap/pth).is_file(): errors.append(f"{sid}: missing file {pth}")
            if lbl=="critical": crit+=1
        if crit==0: warnings.append(f"{sid}: no critical files")
        # symbols
        seen_syms=set()
        for sym in s.get("symbols",[]):
            pth=norm(sym.get("path",""))
            if not (snap/pth).is_file(): errors.append(f"{sid}: missing symbol file {pth}")
            q=sym.get("qualified_name") or sym.get("qualified_identity") or sym.get("symbol_id")
            if not q: errors.append(f"{sid}: symbol missing qualified identity {pth}")
            line=sym.get("line")
            key=(pth,q,str(line))
            if key in seen_syms: errors.append(f"{sid}: duplicate symbol {pth} {q} {line}")
            seen_syms.add(key)
            if isinstance(line,int):
                sp=snap/pth
                try:
                    lines=sp.read_text(encoding="utf-8",errors="replace").splitlines()
                    if line<1 or line>len(lines): errors.append(f"{sid}: symbol line out of range {pth}:{line}")
                except Exception as e:
                    errors.append(f"{sid}: cannot read {pth}: {e}")
        # hops
        for hop in s.get("execution_hops",[]):
            if hop.get("applicable", True) not in (True,False): errors.append(f"{sid}: bad applicable")
            rel=str(hop.get("relation","")).strip()
            if not rel: errors.append(f"{sid}: empty hop relation")
            for end in ("from","to"):
                v=hop.get(end)
                if isinstance(v,str):
                    vv=norm(v)
                    if "/" in vv or "\\" in vv:
                        # Mirror scorer: path-like endpoints are file paths only when they resolve
                        # to an actual file; symbolic/API endpoint strings are allowed.
                        if (snap/vv).is_file():
                            pass
                        elif re.search(r"\.[A-Za-z0-9]{1,8}$", Path(vv).name):
                            errors.append(f"{sid}: missing hop endpoint {vv}")
                elif isinstance(v,dict):
                    pth=v.get("path")
                    if pth and not (snap/norm(pth)).is_file(): errors.append(f"{sid}: missing hop endpoint {pth}")
            if not hop.get("evidence"): warnings.append(f"{sid}: hop missing evidence")
        # readiness/confidence
        if s.get("confidence_ceiling") not in {"low","medium","high"}: errors.append(f"{sid}: bad confidence_ceiling")
        if not isinstance(s.get("implementation_ready"), bool): errors.append(f"{sid}: implementation_ready not bool")
    # runner/private alignment
    rids=[s.get("id") for s in rsc]
    pids=[s.get("id") for s in psc]
    if rids!=pids: errors.append("runner/reference id order mismatch")
    for rs,ps in zip(rsc,psc):
        for k in ("id","repository","snapshot_id","task","budget"):
            if rs.get(k)!=ps.get(k): errors.append(f"{rs.get('id')}: runner/ref mismatch {k}")
        # runner-safe should not contain answers
        for forbidden in ("files","symbols","execution_hops","source_evidence","readiness_rationale","required_verification_actions","ambiguities","alternative_valid_implementations","confidence_ceiling","implementation_ready"):
            if forbidden in rs: errors.append(f"{rs.get('id')}: runner contains forbidden {forbidden}")
    report={
        "ok": len(errors)==0,
        "errors": errors,
        "warnings": warnings,
        "counts": by_repo,
        "runner_sha256": sha256_file(Path(args.runner)),
        "reference_sha256": sha256_file(Path(args.reference)),
    }
    print(json.dumps(report, indent=2))
    return 0 if not errors else 1

if __name__=="__main__":
    raise SystemExit(main())
