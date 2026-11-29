#!/usr/bin/env python3
"""PCE22 isolated real-UI AUTO READ test: own WinForms window and temporary journal."""
from __future__ import annotations
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
from unittest import mock

from qualify_universal_courier_gui import compiler,run_process,HIDDEN
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import desktop_native_relay as native
import windows_relay as wr

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/"tools"/"UniversalCourierTestWindow.cs"
TITLE="PCE21 FORCE READ "
ACTION_ID="PCE22-AUTO-READ-GUI-"+uuid.uuid4().hex[:12]
PACKET="[GPT_WINDOWS_ACTION]\n"+json.dumps({
    "version":1,"platform":"windows","id":ACTION_ID,"session":"katana.native",
    "action":"EXEC","shell":"python","timeout":20,
    "command":"print('PCE22_AUTO_READ_GUI_NOT_EXECUTED')"
},separators=(",",":"))+"\n[/GPT_WINDOWS_ACTION]"

def main():
    if os.name!="nt":
        print("PCE22_AUTO_READ_GUI=BLOCKED_WINDOWS_REQUIRED",flush=True)
        return 2
    compiler_path=compiler()
    if not compiler_path:
        print("PCE22_AUTO_READ_GUI=BLOCKED_CSC_REQUIRED",flush=True)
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
    with tempfile.TemporaryDirectory(prefix="pce22-auto-read-gui-") as temp:
        base=Path(temp)
        exe=base/"CourierAutoReadTest.exe"
        built=run_process([compiler_path,"/nologo","/target:winexe",
                           "/reference:System.Windows.Forms.dll",
                           "/reference:System.Drawing.dll",
                           "/out:"+str(exe),str(FIXTURE)],base,timeout=35)
        if built.returncode or not exe.exists():
            print("PCE22_AUTO_READ_GUI=BLOCKED_FIXTURE_BUILD",flush=True)
            return 2
        folder=base/"case"
        folder.mkdir()
        title=TITLE+uuid.uuid4().hex
        proc=None
        try:
            proc=subprocess.Popen([str(exe),title,str(folder),PACKET,"editor"],
                                  cwd=str(base),creationflags=HIDDEN,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            hwnd=0
            for _ in range(100):
                hwnd=int(u32.FindWindowW(None,title) or 0)
                if (hwnd and (folder/"ready.txt").exists()
                        and int(u32.GetForegroundWindow() or 0)==hwnd):
                    break
                if proc.poll() is not None:
                    break
                time.sleep(.12)
            if not hwnd or int(u32.GetForegroundWindow() or 0)!=hwnd:
                print("PCE22_AUTO_READ_GUI=FAIL_FOREGROUND_UNAVAILABLE",flush=True)
                return 1
            result={
                "version":1,"platform":"windows","id":ACTION_ID,
                "session":"katana.native","action":"EXEC","shell":"python",
                "status":"OK","exit_code":0,"cwd":str(base),
                "started_at":wr.now(),"finished_at":wr.now(),
                "duration_ms":1,"stdout":"MOCKED_NOT_EXECUTED","stderr":""
            }
            cfg={
                "version":1,"armed":True,"off":False,"auto_send":False,
                "auto_read":False,"trust_visible_desktop_packets":False
            }
            config=base/"desktop-control.json"
            config.write_text(json.dumps(cfg),encoding="utf-8")
            with mock.patch.object(native,"CONFIG",config), \
                 mock.patch.object(native,"STATUS",base/"runtime-status.json"), \
                 mock.patch.object(native,"execute_with_stop",return_value=result) as execute:
                state=wr.State(base/"state.json")
                disabled=native.auto_read_foreground_once(state)
                native.update_control("auto-read-on")
                first=native.auto_read_foreground_once(state)
                repeat=native.auto_read_foreground_once(state)
                queued=state.outbound_lookup(ACTION_ID)
                send_off=native.configuration()["auto_send"] is False
                native.update_control("auto-read-off")
                disabled_again=native.auto_read_foreground_once(state)
                calls=execute.call_count
            outcomes=(disabled,first,repeat,disabled_again)
            print("PCE22_AUTO_READ_GUI_OUTCOMES="+"/".join(outcomes),flush=True)
            print("PCE22_AUTO_READ_GUI_EXECUTOR_CALLS="+str(calls),flush=True)
            ok=(outcomes==("DISABLED","EXECUTED","DUPLICATE_SUPPRESSED","DISABLED")
                and calls==1 and queued and queued["phase"]=="READY" and send_off)
        finally:
            if proc and proc.poll() is None:
                current=int(u32.FindWindowW(None,title) or 0)
                if current:
                    owner=ctypes.c_ulong()
                    u32.GetWindowThreadProcessId(ctypes.c_void_p(current),ctypes.byref(owner))
                    if owner.value==proc.pid:
                        u32.PostMessageW(ctypes.c_void_p(current),0x0010,None,None)
                try:
                    proc.wait(timeout=7)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            if original:u32.SetForegroundWindow(ctypes.c_void_p(original))
        after=(folder/"final-editor.txt").read_text(encoding="utf-8") if (folder/"final-editor.txt").is_file() else ""
        untouched=after.replace("\r\n","\n")==PACKET
        if not ok or not untouched:
            print("PCE22_AUTO_READ_GUI=FAIL; EDITOR_UNCHANGED="+str(untouched),flush=True)
            return 1
    print("PCE22_AUTO_READ_GUI=PASS; REAL_UI_CAPTURE=TRUE; MOCKED_EXECUTION_ONCE=TRUE; AUTO_SEND=OFF",flush=True)
    return 0

if __name__=="__main__":
    sys.exit(main())
