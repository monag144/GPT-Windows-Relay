#!/usr/bin/env python3
"""One-shot real native owner -> isolated Notepad++ delivery qualification.

Consumes ONLY the exact Director-supplied, previously queued PCE20 live test
text, and ONLY when its durable journal says READY/zero attempts. No user file,
command replay, or general queued output is ever sent by this test.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop_native_relay as native
from qualify_notepadpp_gui import (
    USER, find_notepadpp, top_windows, child_windows,
    focus_test_editor, read_scintilla
)

ACTION = "PCE20-LIVE-E2E-20261128-01"
MARKER = "COURIER-PCE20-LIVE-E2E-20261128-01"

def safe_known_queued_text():
    if not native.STATE.is_file():
        return None
    data = json.loads(native.STATE.read_text(encoding="utf-8"))
    record = data.get("outbound_deliveries", {}).get(ACTION)
    if not isinstance(record, dict):
        return None
    if (record.get("phase") != "READY"
            or record.get("wire_format") != "plain_text"
            or record.get("has_attachments") is not False
            or int(record.get("attempt_count", 0) or 0) != 0):
        return None
    value = record.get("wire_result_path")
    if not isinstance(value, str) or not value:
        return None
    path = Path(value).resolve()
    if path.parent != (native.STATE.parent / "outbound").resolve() or not path.is_file():
        print("LIVE_NATIVE_FORCE=BLOCKED_OUTBOUND_SOURCE_MISSING")
        return None
    raw = path.read_bytes()
    if len(raw) > 16000 or not raw:
        return None
    if hashlib.sha256(raw).hexdigest() != record.get("text_sha256"):
        print("LIVE_NATIVE_FORCE=BLOCKED_HASH_MISMATCH")
        return None
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return None
    return text if text.strip() == MARKER else None

def main():
    if os.name != "nt" or USER is None:
        print("LIVE_NATIVE_FORCE=BLOCKED_WINDOWS_REQUIRED")
        return 2
    text = safe_known_queued_text()
    if text is None:
        # Do not silently pass when the known pending test is still READY
        # but its saved bytes are unavailable or fail integrity validation.
        if native.STATE.is_file():
            snapshot = json.loads(native.STATE.read_text(encoding="utf-8"))
            entry = snapshot.get("outbound_deliveries", {}).get(ACTION, {})
            if isinstance(entry, dict) and entry.get("phase") == "READY":
                print("LIVE_NATIVE_FORCE=FAIL_KNOWN_READY_TEST_SOURCE_INVALID")
                return 1
        print("LIVE_NATIVE_FORCE=BLOCKED_NO_EXACT_READY_TEST_OUTPUT")
        return 2
    if "--preflight" in sys.argv[1:]:
        print("LIVE_NATIVE_PREFLIGHT=PASS; EXACT_READY_ZERO_ATTEMPTS=TRUE")
        return 0
    status = native.get_status()
    if not status["native_running"] or not status["native_armed"] or status["auto_send"]:
        print("LIVE_NATIVE_FORCE=BLOCKED_RUNTIME_MUST_BE_ARMED_WITH_AUTO_SEND_OFF")
        return 2
    executable = find_notepadpp()
    if not executable:
        print("LIVE_NATIVE_FORCE=BLOCKED_NOTEPADPP_NOT_FOUND")
        return 2
    original = int(USER.GetForegroundWindow() or 0)
    process = None
    with tempfile.TemporaryDirectory(prefix="pce20-real-native-npp-") as tmp:
        tmp = Path(tmp)
        settings = tmp / "npp-settings"
        settings.mkdir()
        doc = tmp / "controlled-native-delivery.txt"
        doc.write_text("", encoding="utf-8")
        try:
            process = subprocess.Popen([
                executable, "-multiInst", "-nosession", "-noPlugin",
                "-settingsDir="+str(settings), str(doc),
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            hwnd = editor = None
            expiry = time.monotonic()+20
            while time.monotonic() < expiry and process.poll() is None:
                for window in top_windows(process.pid):
                    children = child_windows(window)
                    if children:
                        hwnd, editor = window, children[0]
                        break
                if editor:
                    break
                time.sleep(.2)
            if not editor or not focus_test_editor(hwnd, editor):
                print("LIVE_NATIVE_FORCE=FAIL_ISOLATED_EDITOR_UNAVAILABLE")
                return 1
            request_id = native.request_force_send(ACTION, hwnd)
            receipt_path = native.FORCE_SEND_RECEIPTS / (request_id + ".json")
            receipt = None
            expiry = time.monotonic()+50
            while time.monotonic() < expiry:
                if receipt_path.is_file():
                    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                    break
                time.sleep(.25)
            if not isinstance(receipt, dict):
                print("LIVE_NATIVE_FORCE=FAIL_RECEIPT_TIMEOUT")
                return 1
            result = str(receipt.get("result") or "UNKNOWN")
            reason = str(receipt.get("reason_code") or "")
            print("LIVE_NATIVE_FORCE_RECEIPT=" + result +
                  ((" REASON=" + reason) if reason else ""))
            if result != "TEXT_INSERTED":
                print("LIVE_NATIVE_FORCE=FAIL_JOURNAL_OUTCOME")
                return 1
            expected = text.replace("\r", " ").replace("\n", " ")
            actual = read_scintilla(editor)
            if actual != expected:
                print("LIVE_NATIVE_FORCE=FAIL_NOTEPADPP_READBACK")
                return 1
            # No other ready, pending or uncertain deliveries may be replayed.
            latest = json.loads(native.STATE.read_text(encoding="utf-8"))
            after = latest.get("outbound_deliveries", {}).get(ACTION, {})
            if after.get("phase") != "TEXT_INSERTED":
                print("LIVE_NATIVE_FORCE=FAIL_JOURNAL_NOT_SETTLED")
                return 1
            eligible = [v for v in latest.get("outbound_deliveries", {}).values()
                        if isinstance(v, dict) and v.get("phase")
                        in ("READY", "SEND_PENDING", "PRE_SUBMIT_FAILED", "SUBMIT_UNCERTAIN")]
            if not eligible:
                native.update_control("auto-send-on")
                print("AUTO_SEND=ON_AFTER_CONFIRMED_TEST_DELIVERY")
            else:
                print("AUTO_SEND=OFF_OTHER_UNRESOLVED_DELIVERIES")
            print("LIVE_NATIVE_FORCE=PASS; REAL_OWNER=TRUE; UNIQUE_TEXT_INSERTION=TRUE")
            return 0
        except (OSError, RuntimeError, ValueError) as exc:
            print("LIVE_NATIVE_FORCE=FAIL_EXCEPTION_" + type(exc).__name__)
            return 1
        finally:
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            if original:
                USER.SetForegroundWindow(ctypes.c_void_p(original))

if __name__ == "__main__":
    sys.exit(main())
