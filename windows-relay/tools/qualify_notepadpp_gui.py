#!/usr/bin/env python3
"""Isolated Notepad++/Scintilla end-to-end sender acceptance.

Creates its own temporary editor document and LOCALAPPDATA sender journal.
Never reads a user's open tabs, clears a production outbox, or invokes the
native command executor. This test must run in an interactive Windows session.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ID1 = "PCE20-NPP-ISOLATED-EMPTY-001"
ID2 = "PCE20-NPP-ISOLATED-NONEMPTY-002"
SENDER = Path(__file__).resolve().with_name("Send-Foreground-TextResult.ps1")
USER = ctypes.windll.user32 if os.name == "nt" else None
if USER:
    USER.GetForegroundWindow.restype = ctypes.c_void_p
    USER.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    USER.SetForegroundWindow.restype = ctypes.c_int
    USER.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    USER.SendMessageTimeoutW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                         ctypes.c_size_t, ctypes.c_void_p,
                                         ctypes.c_uint, ctypes.c_uint,
                                         ctypes.c_void_p]
    USER.SendMessageTimeoutW.restype = ctypes.c_void_p

def find_notepadpp():
    options = [shutil.which("notepad++.exe")]
    for name in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
        root = os.environ.get(name)
        if root:
            options.append(str(Path(root) / "Notepad++" / "notepad++.exe"))
    return next((str(Path(p)) for p in options if p and Path(p).is_file()), None)

def class_name(hwnd):
    buffer = ctypes.create_unicode_buffer(128)
    USER.GetClassNameW(ctypes.c_void_p(hwnd), buffer, 128)
    return buffer.value

def child_windows(hwnd):
    found = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    def inspect(child, _):
        if class_name(child).casefold() == "scintilla" and USER.IsWindowVisible(ctypes.c_void_p(child)):
            found.append(int(child))
        return 1
    cb = callback(inspect)
    USER.EnumChildWindows(ctypes.c_void_p(hwnd), cb, 0)
    return found

def top_windows(pid):
    found = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    def inspect(hwnd, _):
        owner = ctypes.c_uint32()
        USER.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid and USER.IsWindowVisible(ctypes.c_void_p(hwnd)):
            found.append(int(hwnd))
        return 1
    cb = callback(inspect)
    USER.EnumWindows(cb, 0)
    return found

def focus_test_editor(window, child):
    # Operate exclusively on a child HWND belonging to our separate process.
    rect = (ctypes.c_long * 4)()
    if not USER.GetWindowRect(ctypes.c_void_p(child), ctypes.byref(rect)):
        return False
    x, y = (rect[0]+rect[2])//2, (rect[1]+rect[3])//2
    point = (ctypes.c_long * 2)()
    USER.GetCursorPos(ctypes.byref(point))
    try:
        USER.SetForegroundWindow(ctypes.c_void_p(window))
        time.sleep(.12)
        if int(USER.GetForegroundWindow() or 0) != window:
            return False
        USER.SetCursorPos(x, y)
        USER.mouse_event(2, 0, 0, 0, 0)
        time.sleep(.05)
        USER.mouse_event(4, 0, 0, 0, 0)
        time.sleep(.15)
        return int(USER.GetForegroundWindow() or 0) == window
    finally:
        USER.SetCursorPos(point[0], point[1])

def read_scintilla(hwnd):
    # WM_GETTEXT is marshalled by Windows between processes; SCI_GETTEXT isn't.
    buf = ctypes.create_unicode_buffer(16384)
    result = ctypes.c_size_t()
    success = USER.SendMessageTimeoutW(
        ctypes.c_void_p(hwnd), 13, len(buf),
        ctypes.cast(buf, ctypes.c_void_p), 2, 1000,
        ctypes.byref(result))
    return buf.value if success else None

def sender_case(testhome, env, aid, text):
    out = testhome / "outbox"
    out.mkdir(parents=True, exist_ok=True)
    path = out / (aid + ".txt")
    path.write_text(text, encoding="utf-8")
    marker = "NATIVE-RECEIPT-" + uuid.uuid4().hex
    (out / (aid + ".receipt.json")).write_text(json.dumps({
        "id": aid, "receipt": marker,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()
    }), encoding="utf-8")
    result = subprocess.run([
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA",
        "-File", str(SENDER), "-NativeResultPath", str(path),
        "-NativeActionId", aid, "-NativeReceiptMarker", marker,
        "-PlainText", "-ManualForceSend",
    ], env=env, capture_output=True, text=True, encoding="utf-8",
       errors="replace", timeout=75,
       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    status = "RESULT=TEXT_INSERTED_VERIFIED" in result.stdout and result.returncode == 0
    details = [line for line in result.stdout.splitlines()
               if line.startswith(("SENDER_STAGE=", "HEARTBEAT_ERROR=",
                                   "SENDER_TARGET_DIAGNOSTIC=", "RESULT="))]
    return status, " | ".join(details[-12:])[-900:]

def main():
    if USER is None or not shutil.which("powershell.exe"):
        print("NOTEPADPP_GUI=BLOCKED_NON_WINDOWS")
        return 2
    executable = find_notepadpp()
    if not executable:
        print("NOTEPADPP_GUI=BLOCKED_EXECUTABLE_MISSING")
        return 2
    initial = int(USER.GetForegroundWindow() or 0)
    process = None
    with tempfile.TemporaryDirectory(prefix="pce20-isolated-npp-") as scratch:
        scratch = Path(scratch)
        document = scratch / "isolated-courier-test.txt"
        document.write_text("", encoding="utf-8")
        local = scratch / "local"
        settings = scratch / "npp-settings"
        settings.mkdir()
        home = local / "GPTWindowsRelayDesktop"
        home.mkdir(parents=True)
        (home / "desktop-control.json").write_text(json.dumps({
            "version": 1, "armed": True, "off": False, "auto_send": True,
            "trust_visible_desktop_packets": False
        }), encoding="utf-8")
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(local)
        try:
            # -multiInst and -nosession prevent reuse of the user's open tabs.
            process = subprocess.Popen([
                executable, "-multiInst", "-nosession", "-noPlugin",
                "-settingsDir="+str(settings), str(document)
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            window = None
            editor = None
            deadline = time.monotonic()+20
            while time.monotonic() < deadline and process.poll() is None:
                for candidate in top_windows(process.pid):
                    editors = child_windows(candidate)
                    if editors:
                        window, editor = candidate, editors[0]
                        break
                if editor:
                    break
                time.sleep(.2)
            if not editor or not focus_test_editor(window, editor):
                print("NOTEPADPP_GUI=FAIL_ISOLATED_FOREGROUND_UNAVAILABLE")
                return 1
            first = "PCE20-NPP-EMPTY-CHECK-01"
            ok, diag = sender_case(home, env, ID1, first)
            actual = read_scintilla(editor)
            if not ok or actual != first:
                print("NOTEPADPP_EMPTY=FAIL; " + diag)
                return 1
            print("NOTEPADPP_EMPTY=PASS")
            # The same receipt must not type the payload twice.
            ok, diag = sender_case(home, env, ID1, first)
            if not ok or read_scintilla(editor) != first:
                print("NOTEPADPP_DUPLICATE=FAIL; " + diag)
                return 1
            print("NOTEPADPP_DUPLICATE=PASS")
            second = "-MANUAL-NONEMPTY-02"
            ok, diag = sender_case(home, env, ID2, second)
            if not ok or read_scintilla(editor) != first+second:
                print("NOTEPADPP_NONEMPTY=FAIL; " + diag)
                return 1
            print("NOTEPADPP_NONEMPTY=PASS")
            print("NOTEPADPP_GUI=PASS; TEST_DOCUMENT=TEMPORARY; PRODUCTION_JOURNAL=UNTOUCHED")
            return 0
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            print("NOTEPADPP_GUI=FAIL; EXCEPTION="+type(exc).__name__)
            return 1
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            if initial:
                USER.SetForegroundWindow(ctypes.c_void_p(initial))

if __name__ == "__main__":
    sys.exit(main())
