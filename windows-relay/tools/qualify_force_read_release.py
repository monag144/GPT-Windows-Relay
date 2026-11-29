#!/usr/bin/env python3
"""PCE21 isolated PR35 qualification: no native restart and no production writes."""
from __future__ import annotations
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
MAIN=ROOT.parent/"Windows Relay"

def run(label,args,cwd=ROOT,timeout=200):
    result=subprocess.run(args,cwd=str(cwd),capture_output=True,text=True,
                          encoding="utf-8",errors="replace",timeout=timeout)
    full=result.stdout+"\n"+result.stderr
    summary=re.findall(r"Ran \d+ tests? in [^\r\n]+",full)
    status="PASS" if result.returncode==0 else "FAIL"
    print(label+"="+status+"; EXIT="+str(result.returncode)+
          ("; "+summary[-1] if summary else ""),flush=True)
    tail=" | ".join(full.splitlines()[-14:])
    print(label+"_TAIL="+tail[-2200:],flush=True)
    return result.returncode==0

def git(*arguments,cwd=ROOT):
    result=subprocess.run(["git",*arguments],cwd=str(cwd),capture_output=True,
                          text=True,encoding="utf-8",errors="replace",timeout=30)
    if result.returncode:
        raise RuntimeError("GIT_"+arguments[0]+"_FAILED")
    return result.stdout.strip()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--expected",required=True)
    ns=parser.parse_args()
    if ROOT.name!="Windows Relay PR35" or not MAIN.is_dir():
        print("PCE21_QUALIFICATION=BLOCKED_NOT_ISOLATED_PR35",flush=True)
        return 2
    start=git("rev-parse","HEAD",cwd=MAIN)
    if git("rev-parse","HEAD")!=ns.expected:
        print("PCE21_QUALIFICATION=BLOCKED_SOURCE_MISMATCH",flush=True)
        return 2
    if git("status","--porcelain","--untracked-files=no"):
        print("PCE21_QUALIFICATION=BLOCKED_DIRTY_SOURCE",flush=True)
        return 2
    checked=[ROOT/"windows-relay"/"desktop_native_relay.py",
             ROOT/"windows-relay"/"hud.py",
             ROOT/"windows-relay"/"tests"/"test_force_read.py",
             ROOT/"windows-relay"/"tools"/"qualify_force_read_gui.py"]
    good=run("PY_COMPILE",[sys.executable,"-m","py_compile",*map(str,checked)],timeout=35)
    if good:
        good=run("RELAY",[sys.executable,"-m","unittest","discover",
                           "-s","windows-relay/tests","-p","test_*.py"],timeout=200)
    if good:
        good=run("CONSUMER",[sys.executable,"-m","unittest","discover",
                              "-s","tests","-p","test_*.py"],
                 cwd=ROOT/"consumer",timeout=180)
    if good:
        good=run("WINFORMS_GUI",[sys.executable,"windows-relay/tools/qualify_universal_courier_gui.py"],
                 timeout=280)
    if good:
        good=run("NOTEPADPP_GUI",[sys.executable,"windows-relay/tools/qualify_notepadpp_gui.py"],
                 timeout=220)
    if good:
        good=run("FORCE_READ_GUI",[sys.executable,"windows-relay/tools/qualify_force_read_gui.py"],
                 timeout=160)
    print("MAIN_HEAD_UNCHANGED="+str(git("rev-parse","HEAD",cwd=MAIN)==start).upper(),flush=True)
    print("PRODUCTION_RESTART=NO; AUTO_SEND_CHANGED=NO",flush=True)
    print("PCE21_QUALIFICATION="+("PASS" if good else "NOT_YET_PASS"),flush=True)
    return 0 if good else 1

if __name__=="__main__":
    try:
        sys.exit(main())
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as exc:
        print("PCE21_QUALIFICATION=BLOCKED_"+type(exc).__name__,flush=True)
        sys.exit(2)
