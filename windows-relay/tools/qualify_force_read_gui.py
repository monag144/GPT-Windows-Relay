#!/usr/bin/env python3
"""PCE21 Windows GUI acceptance: read-only capture from a disposable WinForms window.

This test never executes the captured code, starts a native owner, touches a
production journal, or sends text. A separate fixture process owns the window.
"""
from __future__ import annotations
import base64
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

from qualify_universal_courier_gui import compiler, run_process, HIDDEN

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/"tools"/"UniversalCourierTestWindow.cs"
READER=ROOT/"tools"/"Read-Foreground-Action.ps1"
WINDOW_TITLE="PCE21 FORCE READ "


def main():
    if os.name!="nt":
        print("PCE21_FORCE_READ_GUI=BLOCKED_WINDOWS_REQUIRED",flush=True)
        return 2
    csc=compiler()
    if not csc or not READER.is_file():
        print("PCE21_FORCE_READ_GUI=BLOCKED_COMPILER_OR_SCANNER_MISSING",flush=True)
        return 2
    import shutil
    powershell=shutil.which("powershell.exe")
    if not powershell:
        print("PCE21_FORCE_READ_GUI=BLOCKED_POWERSHELL_MISSING",flush=True)
        return 2
    u32=ctypes.windll.user32
    u32.FindWindowW.argtypes=[ctypes.c_wchar_p,ctypes.c_wchar_p]
    u32.FindWindowW.restype=ctypes.c_void_p
    u32.GetForegroundWindow.restype=ctypes.c_void_p
    u32.SetForegroundWindow.argtypes=[ctypes.c_void_p]
    u32.SetForegroundWindow.restype=ctypes.c_bool
    u32.PostMessageW.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]
    u32.PostMessageW.restype=ctypes.c_bool
    u32.GetWindowThreadProcessId.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong)]
    u32.GetWindowThreadProcessId.restype=ctypes.c_ulong
    original=int(u32.GetForegroundWindow() or 0)
    passed=0
    with tempfile.TemporaryDirectory(prefix="pce21-force-read-gui-") as tmp:
        base=Path(tmp)
        exe=base/"CourierTest.exe"
        compiled=run_process([csc,"/nologo","/target:winexe",
                     "/reference:System.Windows.Forms.dll",
                     "/reference:System.Drawing.dll",
                     "/out:"+str(exe),str(FIXTURE)],base,timeout=35)
        if compiled.returncode!=0 or not exe.is_file():
            print("PCE21_FORCE_READ_GUI=BLOCKED_FIXTURE_BUILD",flush=True)
            print("COMPILER_ERROR="+(compiled.stdout+compiled.stderr)[-700:],flush=True)
            return 2
        action={
            "version":1,"platform":"windows","id":"PCE21-READ-GUI-001",
            "session":"katana.native","action":"EXEC","shell":"python",
            "command":"print('read-only capture; do not execute')","timeout":20
        }
        packet="[GPT_WINDOWS_ACTION]\n"+json.dumps(action,separators=(",",":"))+"\n[/GPT_WINDOWS_ACTION]"
        cases=(("DISPLAYED_ACTION",packet,True),
               ("NO_DISPLAYED_ACTION","ordinary unrelated sample text",False))
        try:
            for name,initial,expected_found in cases:
                folder=base/name
                folder.mkdir()
                title=WINDOW_TITLE+uuid.uuid4().hex
                process=None
                result=None
                try:
                    process=subprocess.Popen([str(exe),title,str(folder),initial,"editor"],
                                    cwd=str(base),creationflags=HIDDEN,
                                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    hwnd=0
                    for _ in range(100):
                        hwnd=int(u32.FindWindowW(None,title) or 0)
                        if hwnd and (folder/"ready.txt").exists() and (
                            int(u32.GetForegroundWindow() or 0)==hwnd):
                            break
                        if process.poll() is not None:
                            break
                        time.sleep(.12)
                    if not hwnd or int(u32.GetForegroundWindow() or 0)!=hwnd:
                        print(name+"=FAIL_FIXTURE_NOT_FOREGROUND",flush=True)
                        return 1
                    r=run_process([powershell,"-NoProfile","-NonInteractive",
                                   "-ExecutionPolicy","Bypass","-STA",
                                   "-File",str(READER),"-ExpectedHwnd",str(hwnd)],
                                  base,timeout=45)
                    if r.returncode!=0:
                        print(name+"=FAIL_SCANNER_EXIT_"+str(r.returncode),flush=True)
                        return 1
                    try:
                        result=json.loads(r.stdout.strip())
                    except (ValueError,TypeError):
                        print(name+"=FAIL_BAD_RECEIPT",flush=True)
                        return 1
                    if expected_found:
                        received=base64.b64decode(result.get("packet_b64",""),validate=True).decode("utf-8")
                        # WinForms multiline TextBox may normalize LF into CRLF.
                        # Compare the exact packet after newline normalization.
                        ok=(result.get("status")=="FOUND" and
                            received.replace("\r\n","\n")==packet.replace("\r\n","\n"))
                    else:
                        ok=(result.get("status")=="NO_PACKET" and
                            "packet_b64" not in result)
                finally:
                    if process and process.poll() is None:
                        # Graceful WM_CLOSE is essential: the WinForms FormClosed
                        # handler writes final-editor.txt for exact immutability.
                        # Only close the window belonging to our own fixture PID.
                        current=int(u32.FindWindowW(None,title) or 0)
                        if current:
                            owner=ctypes.c_ulong()
                            u32.GetWindowThreadProcessId(ctypes.c_void_p(current),ctypes.byref(owner))
                            if owner.value==process.pid:
                                u32.PostMessageW(ctypes.c_void_p(current),0x0010,None,None)
                        try:
                            process.wait(timeout=7)
                        except subprocess.TimeoutExpired:
                            process.terminate()
                            try:process.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                process.kill()
                                process.wait(timeout=5)
                final=(folder/"final-editor.txt").read_text(encoding="utf-8") if (
                    folder/"final-editor.txt").is_file() else None
                untouched=(final is not None and
                          final.replace("\r\n","\n")==initial.replace("\r\n","\n"))
                if not ok or not untouched:
                    print(name+"=FAIL; CAPTURE="+str(result.get("status") if
                          isinstance(result,dict) else "UNKNOWN")+
                          "; REASON="+str(result.get("reason") if
                          isinstance(result,dict) else "BAD_RECEIPT")+
                          "; EDITOR_UNCHANGED="+str(untouched),flush=True)
                    return 1
                passed+=1
                print(name+"=PASS; EDITOR_UNCHANGED=TRUE",flush=True)
        finally:
            if original:
                u32.SetForegroundWindow(ctypes.c_void_p(original))
    print("PCE21_FORCE_READ_GUI="+("PASS" if passed==2 else "FAIL")+
          "; CASES_PASSED="+str(passed)+"/2; NO_EXECUTION=TRUE",flush=True)
    return 0 if passed==2 else 1


if __name__=="__main__":
    sys.exit(main())
