#!/usr/bin/env python3
"""PCE22 AUTO READ isolated qualification: issue one-use head-bound proof only after every suite passes."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
MAIN=ROOT.parent/"Windows Relay"
PROOF=Path(os.environ.get("LOCALAPPDATA",str(Path.home()))) / "GPTWindowsRelayDesktop" / "qualification-pr36.json"

def git(*arguments,cwd=ROOT):
    result=subprocess.run(["git",*arguments],cwd=str(cwd),capture_output=True,
                          text=True,encoding="utf-8",errors="replace",timeout=30)
    if result.returncode:
        raise RuntimeError("GIT_"+arguments[0]+"_FAILED")
    return result.stdout.strip()

def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write_qualification_proof(head):
    PROOF.parent.mkdir(parents=True,exist_ok=True)
    data={
        "version":1,"status":"PASS","source_head":head,
        "worktree":str(ROOT.resolve()),"completed_epoch":int(time.time()),
        "native_sha256":sha256_file(ROOT/"windows-relay"/"desktop_native_relay.py"),
        "hud_sha256":sha256_file(ROOT/"windows-relay"/"hud.py"),
        "reader_sha256":sha256_file(ROOT/"windows-relay"/"tools"/"Read-Foreground-Action.ps1"),
    }
    temporary=PROOF.with_name(PROOF.name+".tmp")
    try:
        temporary.write_text(json.dumps(data,sort_keys=True),encoding="utf-8")
        os.replace(temporary,PROOF)
    finally:
        if temporary.exists():
            temporary.unlink()
    print("PCE22_QUALIFICATION_PROOF=FRESH_HEAD_BOUND",flush=True)

def run(label,args,cwd=ROOT,timeout=200,marker=None,min_tests=0):
    result=subprocess.run(args,cwd=str(cwd),capture_output=True,text=True,
                          encoding="utf-8",errors="replace",timeout=timeout)
    full=result.stdout+"\n"+result.stderr
    summary=re.findall(r"Ran (\d+) tests? in [^\r\n]+",full)
    count=int(summary[-1]) if summary else 0
    good=(result.returncode==0 and (marker is None or marker in full)
          and (min_tests==0 or count>=min_tests))
    status="PASS" if good else "FAIL"
    print(label+"="+status+"; EXIT="+str(result.returncode)+
          ("; Ran "+str(count)+" tests" if summary else ""),flush=True)
    print(label+"_TAIL="+" | ".join(full.splitlines()[-14:])[-2200:],flush=True)
    return good

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--expected",required=True)
    ns=parser.parse_args()
    if ROOT.name!="Windows Relay PR36" or not MAIN.is_dir():
        print("PCE22_QUALIFICATION=BLOCKED_NOT_ISOLATED_PR36",flush=True)
        return 2
    main_before=git("rev-parse","HEAD",cwd=MAIN)
    if git("rev-parse","HEAD")!=ns.expected:
        print("PCE22_QUALIFICATION=BLOCKED_SOURCE_MISMATCH",flush=True)
        return 2
    if git("status","--porcelain","--untracked-files=no"):
        print("PCE22_QUALIFICATION=BLOCKED_DIRTY_SOURCE",flush=True)
        return 2
    # Never trust a stale passing receipt from an earlier run.
    PROOF.unlink(missing_ok=True)
    checked=[ROOT/"windows-relay"/"desktop_native_relay.py",
             ROOT/"windows-relay"/"hud.py",
             ROOT/"windows-relay"/"tests"/"test_force_read.py",
             ROOT/"windows-relay"/"tests"/"test_auto_read.py",
             ROOT/"windows-relay"/"tools"/"qualify_force_read_gui.py",
             ROOT/"windows-relay"/"tools"/"qualify_auto_read_gui.py",
             ROOT/"windows-relay"/"tools"/"qualify_auto_read_release.py"]
    good=run("PY_COMPILE",[sys.executable,"-m","py_compile",*map(str,checked)],timeout=35)
    if good:
        good=run("RELAY",[sys.executable,"-m","unittest","discover",
                          "-s","windows-relay/tests","-p","test_*.py"],
                 timeout=200,min_tests=684)
    if good:
        good=run("CONSUMER",[sys.executable,"-m","unittest","discover",
                             "-s","tests","-p","test_*.py"],
                 cwd=ROOT/"consumer",timeout=180,min_tests=123)
    if good:
        good=run("WINFORMS_GUI",[sys.executable,"windows-relay/tools/qualify_universal_courier_gui.py"],
                 timeout=280,marker="GUI_QUALIFICATION=PASS")
    if good:
        good=run("NOTEPADPP_GUI",[sys.executable,"windows-relay/tools/qualify_notepadpp_gui.py"],
                 timeout=220,marker="NOTEPADPP_GUI=PASS")
    if good:
        good=run("FORCE_READ_GUI",[sys.executable,"windows-relay/tools/qualify_force_read_gui.py"],
                 timeout=160,marker="PCE21_FORCE_READ_GUI=PASS; CASES_PASSED=2/2")
    if good:
        good=run("AUTO_READ_GUI",[sys.executable,"windows-relay/tools/qualify_auto_read_gui.py"],
                 timeout=180,marker="PCE22_AUTO_READ_GUI=PASS; REAL_UI_CAPTURE=TRUE; MOCKED_EXECUTION_ONCE=TRUE; AUTO_SEND=OFF")
    main_unchanged=git("rev-parse","HEAD",cwd=MAIN)==main_before
    source_unchanged=(git("rev-parse","HEAD")==ns.expected and
                      not git("status","--porcelain","--untracked-files=no"))
    print("MAIN_HEAD_UNCHANGED="+str(main_unchanged).upper(),flush=True)
    print("SOURCE_HEAD_UNCHANGED="+str(source_unchanged).upper(),flush=True)
    good=good and main_unchanged and source_unchanged
    if good:
        write_qualification_proof(ns.expected)
    print("PRODUCTION_RESTART=NO; AUTO_SEND_CHANGED=NO",flush=True)
    print("PCE22_QUALIFICATION="+("PASS" if good else "NOT_YET_PASS"),flush=True)
    return 0 if good else 1

if __name__=="__main__":
    try:
        sys.exit(main())
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        print("PCE22_QUALIFICATION=BLOCKED_"+type(exc).__name__,flush=True)
        sys.exit(2)
