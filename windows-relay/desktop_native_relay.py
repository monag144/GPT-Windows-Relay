#!/usr/bin/env python3
"""Independent native ChatGPT Windows relay.

The browser integration, browser bridge.json, port 8766 and Firefox extension
are not used. State, arming, execution journal and result delivery are native.
Operator acceptance of desktop accessibility as an instruction source is explicit.
"""
from __future__ import annotations
import argparse
import base64
import datetime as dt
import hashlib
import json
try:
    import msvcrt
except ImportError:  # Allows non-Windows unit tests of packet parsing.
    msvcrt = None
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import windows_relay as wr
import courier_forwarder as forwarder

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "tools"
SCANNER = TOOLS / "Watch-ChatGPT-ActionCandidates.ps1"
SENDER = TOOLS / "Send-ChatGPT-DesktopHeartbeat.ps1"
FOREGROUND_SENDER = TOOLS / "Send-Foreground-TextResult.ps1"
SMART_SCROLL = TOOLS / "Follow-ChatGPT-DesktopGeneration.ps1"
HOME = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "GPTWindowsRelayDesktop"
CONFIG = HOME / "desktop-control.json"
STATE = HOME / "state.json"
OUTBOX = HOME / "outbox"
STATUS = HOME / "runtime-status.json"
LOCK = HOME / "desktop-runner.lock"
DELIVERY_HOLDS = HOME / "delivery-holds"
RECEIPT_REQUESTS = HOME / "receipt-reconciliations"
FORCE_CLEAR_REQUESTS = HOME / "force-clear-requests"
FORCE_CLEAR_RECEIPTS = HOME / "force-clear-receipts"
FORCE_READ_REQUESTS = HOME / "force-read-requests"
FORCE_READ_RECEIPTS = HOME / "force-read-receipts"
DELIVERY_CONTROL_REQUESTS = HOME / "delivery-control-requests"
STATUS_LOCK = threading.Lock()
FORCE_READ_HELPER = TOOLS / "Read-Foreground-Action.ps1"
LOOP_INTERVAL = 0.5
FOREGROUND_DELIVERY_INTERVAL = 1.0
NO_TARGET_RETRY_INTERVAL = 3.0
SOURCE_RE = re.compile(r"^CANDIDATE_(ID|PACKET_B64)=")
MAX_TRANSPORT_BYTES = 100_000


def note(*parts):
    print(" ".join(map(str, parts)), flush=True)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def write_json(path: Path, data: dict):
    wr.atomic_json(path, data)


def configuration() -> dict:
    if not CONFIG.exists():
        # The operator explicitly requested persistent native arming.
        write_json(CONFIG, {"version": 1, "armed": True, "off": False,
                            "auto_send": False, "auto_read": True, "smart_scroll": True,
                            "trust_visible_desktop_packets": True})
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    # Add the HUD policy flag without invalidating an existing native install.
    if "auto_send" not in data:
        data["auto_send"] = False
        write_json(CONFIG, data)
    if (data.get("version") != 1 or type(data.get("armed")) is not bool
            or type(data.get("off")) is not bool
            or type(data.get("auto_send")) is not bool
            or type(data.get("auto_read", True)) is not bool
            or type(data.get("smart_scroll", True)) is not bool
            or data.get("trust_visible_desktop_packets") is not True):
        raise RuntimeError("DESKTOP_CONFIG_INVALID")
    return data


def update_control(command: str) -> dict:
    control = configuration()
    if command == "arm":
        control.update(armed=True, off=False)
    elif command == "stop":
        control["armed"] = False
    elif command == "off":
        control.update(armed=False, off=True)
    elif command == "auto-send-on":
        control["auto_send"] = True
    elif command == "auto-send-off":
        control["auto_send"] = False
    elif command == "auto-read-on":
        control["auto_read"] = True
    elif command == "auto-read-off":
        control["auto_read"] = False
    elif command == "smart-scroll-on":
        control["smart_scroll"] = True
    elif command == "smart-scroll-off":
        control["smart_scroll"] = False
    else:
        raise ValueError(command)
    write_json(CONFIG, control)
    return control


def stop_requested() -> bool:
    cfg = configuration()
    return (not cfg["armed"] or cfg["off"])


def status_update(**fields):
    # Scanner and the single delivery worker publish independent activity.
    # Serialize read/modify/write so neither loses the other's status fields.
    with STATUS_LOCK:
        prior = {}
        try:
            prior = json.loads(STATUS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        prior.update(fields)
        prior["updated_utc"] = utc()
        write_json(STATUS, prior)


def runner_active() -> bool:
    if os.name != "nt" or msvcrt is None:
        return False
    HOME.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+b") as handle:
        if LOCK.stat().st_size == 0:
            handle.write(b"x")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return True
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return False


def delivery_hold_path(aid: str) -> Path:
    return DELIVERY_HOLDS / wr.safe_result_filename(aid)


def delivery_held(aid: str) -> bool:
    return delivery_hold_path(aid).is_file()


def delivery_force_clear_path(aid: str) -> Path:
    return DELIVERY_HOLDS / (wr.safe_result_filename(aid) + ".force-clear")


def hold_failed_delivery(aid: str, stage: str, reason: str):
    # One durable hold per action, without stdout, command bodies or credentials.
    path = delivery_hold_path(aid)
    write_json(path, {"id": aid, "stage": stage, "reason": reason,
                      "held_utc": utc(), "retry_requires_operator": True})


def release_failed_delivery(state: wr.State, aid: str, *, force_clear_composer: bool = False):
    if not wr.ID_RE.fullmatch(aid):
        raise ValueError("invalid action ID")
    record = state.outbound_lookup(aid)
    if not record or record.get("phase") != "PRE_SUBMIT_FAILED":
        raise RuntimeError("NATIVE_DELIVERY_NOT_SAFELY_RETRYABLE")
    hold = delivery_hold_path(aid)
    if not hold.is_file():
        raise RuntimeError("NATIVE_DELIVERY_HOLD_NOT_FOUND")
    hold.unlink()
    # A normal retry must never inherit a stale force-clear authorization from
    # a crashed sender. Only the explicit FORCE COMMAND can set this marker.
    force_marker = delivery_force_clear_path(aid)
    if force_clear_composer:
        write_json(force_marker, {"id": aid, "authorized_utc": utc()})
    else:
        force_marker.unlink(missing_ok=True)
    status_update(delivery_blocked=False, last_delivery_error=None,
                  last_delivery_stage=("FORCE_RETRY_AUTHORIZED" if force_clear_composer else "RETRY_AUTHORIZED"))
    note(("NATIVE_DELIVERY_FORCE_AUTHORIZED=" if force_clear_composer else "NATIVE_DELIVERY_RETRY_AUTHORIZED=") + aid)


def abort_failed_delivery(state: wr.State, aid: str):
    if not wr.ID_RE.fullmatch(aid):
        raise ValueError("invalid action ID")
    state.abort_outbound_delivery(aid)
    hold = delivery_hold_path(aid)
    if hold.exists(): hold.unlink()
    force = delivery_force_clear_path(aid)
    if force.exists(): force.unlink()
    status_update(phase="IDLE", last_action=aid, last_result="ABORTED",
                  delivery_blocked=False, last_delivery_error=None,
                  last_delivery_stage="OPERATOR_ABORTED")
    note("NATIVE_DELIVERY_ABORTED=" + aid)


def clear_pending_deliveries(state: wr.State):
    removed = state.clear_pending_outbound_deliveries()
    for aid in removed:
        hold = delivery_hold_path(aid)
        if hold.exists(): hold.unlink()
        force = delivery_force_clear_path(aid)
        if force.exists(): force.unlink()
    status_update(phase="IDLE", delivery_blocked=False, last_delivery_error=None,
                  last_delivery_stage="QUEUE_CLEARED", last_result="QUEUE_CLEARED")
    note("NATIVE_PENDING_DELIVERY_QUEUE_CLEARED=" + str(len(removed)))


def request_delivery_control(command: str, aid: str | None = None):
    # Never open a second writable State while its singleton owns the journal.
    allowed = {"retry-delivery", "force-delivery", "abort-delivery",
               "clear-pending-deliveries"}
    if command not in allowed or (command != "clear-pending-deliveries"
            and (not isinstance(aid, str) or not wr.ID_RE.fullmatch(aid))):
        raise ValueError("invalid delivery control")
    DELIVERY_CONTROL_REQUESTS.mkdir(parents=True, exist_ok=True)
    rid = uuid.uuid4().hex
    write_json(DELIVERY_CONTROL_REQUESTS / (rid + ".json"),
               {"id": rid, "command": command, "action_id": aid})
    note("NATIVE_DELIVERY_CONTROL_QUEUED=" + command, "REQUEST=" + rid)
    return rid


def reconcile_delivery_controls(state: wr.State):
    # Run only when the delivery worker is idle. Claim before mutation.
    for path in sorted(DELIVERY_CONTROL_REQUESTS.glob("*.json")):
        claimed = path.with_suffix(".claimed")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("id") != path.stem
                    or not re.fullmatch(r"[0-9a-f]{32}", path.stem)):
                raise ValueError("invalid delivery control request")
            path.replace(claimed)
            cmd, aid = data.get("command"), data.get("action_id")
            if cmd == "clear-pending-deliveries":
                clear_pending_deliveries(state)
            elif cmd in {"retry-delivery", "force-delivery", "abort-delivery"}:
                if not isinstance(aid, str) or not wr.ID_RE.fullmatch(aid):
                    raise ValueError("invalid delivery action")
                if cmd == "abort-delivery":
                    abort_failed_delivery(state, aid)
                else:
                    release_failed_delivery(state, aid,
                                            force_clear_composer=cmd == "force-delivery")
            else:
                raise ValueError("invalid delivery control command")
            note("NATIVE_DELIVERY_CONTROL_COMPLETE=" + cmd, "REQUEST=" + path.stem)
        except (RuntimeError, ValueError, OSError, wr.RelayError) as exc:
            note("NATIVE_DELIVERY_CONTROL_FAILED=" + type(exc).__name__,
                 "REQUEST=" + path.stem)
        finally:
            claimed.unlink(missing_ok=True)


def get_status() -> dict:
    cfg = configuration()
    try:
        live = json.loads(STATUS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        live = {}
    return {
        "native_armed": cfg["armed"] and not cfg["off"],
        "native_running": runner_active(),
        "native_off": cfg["off"],
        "auto_send": cfg["auto_send"],
        "auto_read": cfg.get("auto_read", True),
        "smart_scroll": cfg.get("smart_scroll", True),
        "runner_source_sha256": live.get("runner_source_sha256"),
        "last_read_scan_ms": live.get("last_read_scan_ms"),
        "pid": live.get("pid"),
        "heartbeat_utc": live.get("updated_utc"),
        "phase": live.get("phase", "STOPPED"),
        "last_action": live.get("last_action"),
        "delivery_action_id": live.get("delivery_action_id"),
        "delivery_active": bool(live.get("delivery_active")),
        "last_result": live.get("last_result"),
        "delivery_blocked": live.get("delivery_blocked", False),
        "last_delivery_error": live.get("last_delivery_error"),
        "last_delivery_stage": live.get("last_delivery_stage"),
        "runner_error_type": live.get("runner_error_type"),
        "runner_error_stage": live.get("runner_error_stage"),
        "browser_relay": "SEPARATE",
    }


def read_scan(*, require_app: bool = False) -> list[tuple[str, str]]:
    return read_scan_with_window(require_app=require_app)[0]


def read_scan_with_window(*, require_app: bool = False) -> tuple[list[tuple[str, str]], int]:
    """Return (candidates, foreground window handle read by the scanner)."""
    if not SCANNER.exists():
        raise RuntimeError("NATIVE_UIA_SCANNER_MISSING")
    ps = shutil.which("powershell.exe")
    if not ps:
        raise RuntimeError("WINDOWS_POWERSHELL_MISSING")
    cmd = [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-File", str(SCANNER), "-SinglePass", "-EmitPackets"]
    # A background scan must not open a console or steal editor focus.
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=25,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise RuntimeError("UIA_SCANNER_EXIT_%s: %s" % (proc.returncode, proc.stderr[-300:]))
    if require_app:
        # At Windows sign-in the foreground command app can start later than
        # the engine. Never treat an absent app as an empty accepted baseline:
        # old packets could otherwise be mistaken for newly issued commands.
        report = set(proc.stdout.splitlines())
        # Foreground-app scanning is the canonical path.  Accept the legacy
        # marker only while upgrading an already-installed scanner.
        ready = ("FOREGROUND_APP_FOUND=True" in report or
                 "CHATGPT_APP_FOUND=True" in report)
        document_rows = [x for x in report if x.startswith("DOCUMENT_READS=")]
        try:
            documents = int(document_rows[0].partition("=")[2]) if len(document_rows) == 1 else 0
        except ValueError:
            documents = 0
        if not ready or documents < 1:
            raise RuntimeError("NATIVE_FOREGROUND_APP_NOT_READY")
    window_handle = 0
    for line in proc.stdout.splitlines():
        if line.startswith("FOREGROUND_WINDOW_HANDLE="):
            try:
                window_handle = int(line.partition("=")[2])
            except ValueError:
                window_handle = 0
    items = []
    current_id = None
    for line in proc.stdout.splitlines():
        if not SOURCE_RE.match(line):
            continue
        if line.startswith("CANDIDATE_ID="):
            current_id = line.removeprefix("CANDIDATE_ID=")
        elif line.startswith("CANDIDATE_PACKET_B64=") and current_id is not None:
            encoded = line.removeprefix("CANDIDATE_PACKET_B64=")
            if len(encoded) > MAX_TRANSPORT_BYTES * 2:
                current_id = None
                continue
            try:
                packet = base64.b64decode(encoded, validate=True).decode("utf-8")
                action = wr.extract(packet)
                if action.id == current_id:
                    items.append((current_id, packet))
            except (ValueError, UnicodeError, wr.RelayError):
                pass
            current_id = None
    return items, window_handle


def foreground_change_rebaselines(last_window: int | None, window: int,
                                 candidates: list[tuple[str, str]],
                                 seen: set[str]) -> bool:
    """Mark packets on screen as seen when the operator moves to another window.

    Packets visible when a window first comes forward are context, not new
    instructions. They are never executed on that switch. A later packet that
    appears in the same window still runs. Returns True when a switch occurred.
    """
    if last_window is None or window == last_window:
        return False
    seen.update(aid for aid, _ in candidates)
    return True


def kill_process_tree(pid: int):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                   capture_output=True, check=False)


def execute_with_stop(action: wr.Action) -> dict:
    cwd = wr.resolve_cwd(action.cwd)
    started = wr.now()
    begin = time.monotonic()
    stdout = stderr = ""
    exit_code = None
    result = "EXEC_ERROR"
    try:
        proc = subprocess.Popen(
            wr.shell_argv(action), cwd=str(cwd), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
        )
        while True:
            try:
                output, error = proc.communicate(timeout=0.5)
                exit_code = proc.returncode
                result = "OK" if exit_code == 0 else "COMMAND_FAILED"
                break
            except subprocess.TimeoutExpired:
                if stop_requested():
                    result = "STOPPED"
                    kill_process_tree(proc.pid)
                    output, error = proc.communicate()
                    break
                if time.monotonic() - begin >= action.timeout:
                    result = "TIMEOUT"
                    kill_process_tree(proc.pid)
                    output, error = proc.communicate()
                    break
        stdout = output.decode("utf-8", errors="replace")
        stderr = wr.filter_powershell_progress_clixml(
            error.decode("utf-8", errors="replace"), action.shell)
    except (OSError, wr.RelayError) as exc:
        stderr = str(exc)
    return {
        "version": 1, "platform": "windows", "id": action.id,
        "session": action.session, "action": "EXEC", "shell": action.shell,
        "status": result, "exit_code": exit_code, "cwd": str(cwd),
        "started_at": started, "finished_at": wr.now(),
        "duration_ms": int((time.monotonic() - begin) * 1000),
        "stdout": stdout, "stderr": stderr,
    }


def process_packet(packet: str, state: wr.State):
    action = wr.extract(packet)
    if state.lookup(action.id) or state.outbound_lookup(action.id):
        note("NATIVE_ACTION_DUPLICATE_SUPPRESSED=" + action.id)
        return
    if stop_requested():
        note("NATIVE_ACTION_STOPPED=" + action.id)
        return
    # Reuse the proven persistent per-ID reservation/result journal. A
    # restart never reruns actions that were already reserved.
    state.reserve(action)
    note("NATIVE_ACTION_EXECUTE=" + action.id, "SHELL=" + action.shell)
    # A fresh reserved command ends the current scroll-follow session.
    # Separate token cannot be overwritten by another delivery's HUD ID.
    status_update(phase="EXECUTING", last_action=action.id,
                  scroll_command_token=uuid.uuid4().hex)
    result = execute_with_stop(action)
    saved_path = wr.save_full_result(state, result)
    presented = wr.present_result(action, result, saved_path)
    state.mark(action, presented)
    note("NATIVE_ACTION_RESULT=" + action.id, "STATUS=" + result["status"])
    status_update(phase="RESULT_READY", last_result=result["status"])


def outbox_result(state: wr.State, aid: str) -> tuple[Path, str]:
    source = wr.read_outbound_wire_result(state, aid)
    # A unique receipt proves a newly rendered result, not merely an old
    # command or previous mention of the action ID.
    marker = "NATIVE-RECEIPT-" + uuid.uuid4().hex
    _, _, source_body = wr.split_result_envelope(source)
    body = json.loads(source_body)
    if not isinstance(body, dict) or body.get("id") != aid:
        raise RuntimeError("NATIVE_OUTBOUND_RESULT_INVALID")
    # The historical browser wire adds an unrelated prose reminder.
    # Do not inject that browser-era prompt into the native CMD result.
    stdout = body.get("stdout")
    if isinstance(stdout, str) and stdout.rstrip().endswith(wr.SANDWICH_REMINDER):
        body["stdout"] = stdout.rstrip()[:-len(wr.SANDWICH_REMINDER)].rstrip()
    body["native_delivery_receipt"] = marker
    wire = wr.RO + "\n" + json.dumps(body, ensure_ascii=False, indent=2) + "\n" + wr.RC
    OUTBOX.mkdir(parents=True, exist_ok=True)
    path = OUTBOX / (wr.safe_result_filename(aid).removesuffix(".json") + ".txt")
    # Existing bytes represent an earlier attempted send: preserve nonce.
    if path.exists():
        prior = path.read_text(encoding="utf-8")
        existing = re.search(r'NATIVE-RECEIPT-[0-9a-f]{32}', prior)
        if existing:
            return path, existing.group(0)
        raise RuntimeError("NATIVE_EXISTING_OUTBOX_INVALID")
    path.write_text(wire, encoding="utf-8")
    return path, marker


def _verify_saved_receipt_binding(aid: str, receipt: str):
    """Exact saved-result binding; never infer delivery from a bare action ID."""
    if not wr.ID_RE.fullmatch(aid):
        raise RuntimeError("NATIVE_RECEIPT_ACK_ACTION_INVALID")
    if not re.fullmatch(r"NATIVE-RECEIPT-[0-9a-f]{32}", receipt):
        raise RuntimeError("NATIVE_RECEIPT_ACK_MARKER_INVALID")
    path = OUTBOX / (wr.safe_result_filename(aid).removesuffix(".json") + ".txt")
    if not path.is_file():
        raise RuntimeError("NATIVE_RECEIPT_ACK_OUTBOX_MISSING")
    try:
        wire = path.read_text(encoding="utf-8")
        if len(wire) > 250000:
            raise ValueError("invalid frame")
        _, _, result_body = wr.split_result_envelope(wire)
        payload = json.loads(result_body)
    except (OSError, UnicodeDecodeError, ValueError, wr.RelayError) as exc:
        raise RuntimeError("NATIVE_RECEIPT_ACK_OUTBOX_INVALID") from exc
    if (not isinstance(payload, dict) or payload.get("id") != aid
            or payload.get("native_delivery_receipt") != receipt):
        raise RuntimeError("NATIVE_RECEIPT_ACK_BINDING_MISMATCH")


def request_force_read(foreground_hwnd: int) -> str:
    """One explicit operator click requests capture of the selected foreground window."""
    if type(foreground_hwnd) is not int or not (0 < foreground_hwnd <= 0xFFFFFFFFFFFFFFFF):
        raise ValueError("FORCE_READ_WINDOW_INVALID")
    if not runner_active():
        raise RuntimeError("FORCE_READ_REQUIRES_RUNNING_SINGLETON")
    cfg = configuration()
    if not cfg["armed"] or cfg["off"]:
        raise RuntimeError("FORCE_READ_REQUIRES_ARMED_RUNNER")
    request_id = uuid.uuid4().hex
    FORCE_READ_REQUESTS.mkdir(parents=True, exist_ok=True)
    write_json(FORCE_READ_REQUESTS / (request_id + ".json"), {
        "id": request_id, "kind": "FORCE_READ", "foreground_hwnd": foreground_hwnd,
        "expires_epoch": time.time() + 45.0,
    })
    note("NATIVE_FORCE_READ=QUEUED", "REQUEST=" + request_id)
    return request_id


def scan_foreground_action(foreground_hwnd: int) -> tuple[str | None, str]:
    """Read one visible tagged action without modifying any application or clipboard."""
    powershell = shutil.which("powershell.exe")
    if not powershell or not FORCE_READ_HELPER.is_file():
        return None, "FORCE_READ_HELPER_UNAVAILABLE"
    response = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
         "Bypass", "-STA", "-File", str(FORCE_READ_HELPER),
         "-ExpectedHwnd", str(foreground_hwnd)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=35, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if response.returncode != 0:
        return None, "FORCE_READ_UIA_FAILED"
    result = json.loads(response.stdout.strip())
    if not isinstance(result, dict) or result.get("status") != "FOUND":
        return None, str(result.get("reason", "NO_PACKET"))[:90] if isinstance(result, dict) else "NO_PACKET"
    encoded = result.get("packet_b64")
    if not isinstance(encoded, str) or len(encoded) > 80000:
        return None, "FORCE_READ_PACKET_SIZE_INVALID"
    try:
        packet = base64.b64decode(encoded, validate=True).decode("utf-8", errors="strict")
    except (ValueError, UnicodeDecodeError) as exc:
        return None, "FORCE_READ_BASE64_INVALID"
    return packet, "EXACT_ACTION_PACKET"


def reconcile_force_read_requests(state: wr.State) -> int:
    """Single native owner consumes one manual UIA capture, then the normal journal."""
    if not FORCE_READ_REQUESTS.is_dir():
        return 0
    count = 0
    for path in sorted(FORCE_READ_REQUESTS.glob("*.json")):
        request_id = path.stem
        claimed = path.with_suffix(".claimed")
        outcome = "REJECTED"
        reason = None
        action_id = None
        try:
            if path.is_symlink() or not re.fullmatch(r"[0-9a-f]{32}", request_id):
                raise ValueError("FORCE_READ_INVALID_REQUEST_PATH")
            req = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(req, dict) or req.get("kind") != "FORCE_READ" or req.get("id") != request_id:
                raise ValueError("FORCE_READ_INVALID_REQUEST")
            hwnd = req.get("foreground_hwnd")
            deadline = req.get("expires_epoch")
            if type(hwnd) is not int or hwnd <= 0 or type(deadline) not in (int, float):
                raise ValueError("FORCE_READ_INVALID_FIELDS")
            # Claim BEFORE UIA or command execution; a process crash cannot replay the click.
            path.replace(claimed)
            if time.time() > deadline:
                outcome = "EXPIRED"
            elif stop_requested():
                outcome = "DISARMED"
            elif current_foreground_hwnd() != hwnd:
                outcome = "FOREGROUND_CHANGED"
            else:
                packet, scan_reason = scan_foreground_action(hwnd)
                if packet is None:
                    outcome = "NO_PACKET"
                    reason = scan_reason
                else:
                    action = wr.extract(packet)
                    action_id = action.id
                    if current_foreground_hwnd() != hwnd:
                        outcome = "FOREGROUND_CHANGED"
                    elif state.lookup(action.id):
                        prior = state.lookup(action.id)
                        outcome = ("DUPLICATE_SUPPRESSED" if
                                   prior.get("payload_hash") == action.hash
                                   else "ID_COLLISION")
                        if outcome == "DUPLICATE_SUPPRESSED":
                            delivery = state.outbound_lookup(action.id) or {}
                            phase = delivery.get("phase")
                            if phase in {"READY", "SEND_PENDING", "PRE_SUBMIT_FAILED",
                                         "SUBMIT_UNCERTAIN", "SUBMITTED", "TEXT_INSERTED", "ABORTED"}:
                                reason = "RESULT_" + phase
                    else:
                        # No second executor or replay path. The normal durable
                        # journal reserves the action before its first execution.
                        process_packet(packet, state)
                        outcome = "EXECUTED" if state.lookup(action.id) else "NOT_EXECUTED"
            note("NATIVE_FORCE_READ=" + outcome, "REQUEST=" + request_id,
                 "ACTION=" + str(action_id or "-"))
        except (OSError, ValueError, RuntimeError, wr.RelayError,
                subprocess.TimeoutExpired, json.JSONDecodeError, wr.PacketError) as exc:
            reason = type(exc).__name__.upper()
            note("NATIVE_FORCE_READ=REJECTED", "ERROR=" + reason,
                 "REQUEST=" + request_id)
        finally:
            if re.fullmatch(r"[0-9a-f]{32}", request_id):
                FORCE_READ_RECEIPTS.mkdir(parents=True, exist_ok=True)
                write_json(FORCE_READ_RECEIPTS / (request_id + ".json"), {
                    "id": request_id, "result": outcome,
                    "action_id": action_id, "reason_code": reason,
                    "completed_utc": utc(),
                })
            if claimed.exists():
                claimed.unlink()
            count += 1
    return count


def current_foreground_hwnd() -> int:
    """Read-only foreground identity, patchable for synthetic offline tests."""
    if os.name != "nt":
        return 0
    import ctypes
    ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def request_force_clear_pending() -> str:
    """Queue an operator-confirmed reset for the running journal owner.

    This function writes only an inbox request, never a second State instance
    while the singleton is live. No result is executed or resent.
    """
    if not runner_active():
        raise RuntimeError("NATIVE_FORCE_CLEAR_RUNNER_NOT_ACTIVE")
    request_id = uuid.uuid4().hex
    FORCE_CLEAR_REQUESTS.mkdir(parents=True, exist_ok=True)
    request = FORCE_CLEAR_REQUESTS / (request_id + ".json")
    write_json(request, {"id": request_id, "kind": "FORCE_CLEAR_PENDING",
                         "created_utc": utc()})
    note("NATIVE_FORCE_CLEAR=QUEUED", "REQUEST=" + request_id)
    return request_id


def wait_force_clear_receipt(request_id: str, timeout: float = 12.0) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ValueError("invalid force-clear request ID")
    target = FORCE_CLEAR_RECEIPTS / (request_id + ".json")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if target.is_file():
            data = json.loads(target.read_text(encoding="utf-8"))
            if (data.get("id") != request_id or
                    data.get("result") != "FORCE_CLEAR_COMPLETE"):
                raise RuntimeError("NATIVE_FORCE_CLEAR_RECEIPT_INVALID")
            return data
        time.sleep(0.15)
    raise RuntimeError("NATIVE_FORCE_CLEAR_REQUEST_PENDING_UNCONFIRMED_" + request_id)


def reconcile_force_clear_requests(state: wr.State) -> int:
    """Single native runner owns all persisted delivery transitions."""
    if not FORCE_CLEAR_REQUESTS.is_dir():
        return 0
    completed = 0
    for path in sorted(FORCE_CLEAR_REQUESTS.glob("*.json")):
        try:
            if path.is_symlink():
                raise RuntimeError("NATIVE_FORCE_CLEAR_REQUEST_SYMLINK_REFUSED")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise RuntimeError("NATIVE_FORCE_CLEAR_REQUEST_INVALID")
            request_id = data.get("id")
            if (not isinstance(request_id, str)
                    or not re.fullmatch(r"[0-9a-f]{32}", request_id)
                    or path.name != request_id + ".json"
                    or data.get("kind") != "FORCE_CLEAR_PENDING"):
                raise RuntimeError("NATIVE_FORCE_CLEAR_REQUEST_INVALID")
            receipt_path = FORCE_CLEAR_RECEIPTS / (request_id + ".json")
            if receipt_path.is_file():
                prior = json.loads(receipt_path.read_text(encoding="utf-8"))
                if prior.get("id") != request_id or prior.get("result") != "FORCE_CLEAR_COMPLETE":
                    raise RuntimeError("NATIVE_FORCE_CLEAR_RECEIPT_CONFLICT")
                path.unlink()
                continue
            holds = {}
            for aid,delivery in state.data.get("outbound_deliveries",{}).items():
                if not isinstance(delivery,dict):
                    continue
                if delivery.get("phase") not in {"READY","PRE_SUBMIT_FAILED","SUBMIT_UNCERTAIN","SEND_PENDING"}:
                    continue
                hold = delivery_hold_path(aid)
                if hold.is_file():
                    try:
                        record = json.loads(hold.read_text(encoding="utf-8"))
                        if isinstance(record,dict) and record.get("id") == aid:
                            holds[aid] = record
                    except (OSError,ValueError):
                        pass  # Preserve an unreadable hold on disk.
            affected = state.force_clear_unresolved_deliveries(request_id, holds)
            for aid in affected:
                # Executed results and journal entries remain untouched.
                # Hold evidence was copied into the terminal delivery record.
                hold = delivery_hold_path(aid)
                if aid in holds:
                    hold.unlink(missing_ok=True)
                delivery_force_clear_path(aid).unlink(missing_ok=True)
            remaining = sum(
                isinstance(d, dict) and d.get("phase") in
                {"READY","PRE_SUBMIT_FAILED","SUBMIT_UNCERTAIN","SEND_PENDING"}
                for d in state.data.get("outbound_deliveries",{}).values())
            receipt = {"id":request_id, "result":"FORCE_CLEAR_COMPLETE",
                       "aborted_ids":affected, "aborted_count":len(affected),
                       "unresolved_remaining":remaining,"finished_utc":utc()}
            write_json(receipt_path,receipt)
            path.unlink()
            status_update(phase="IDLE", last_result="FORCE_CLEAR_COMPLETE",
                          last_delivery_stage="OPERATOR_FORCE_CLEAR_PENDING",
                          delivery_blocked=False, last_delivery_error=None)
            note("NATIVE_FORCE_CLEAR=COMPLETE","REQUEST="+request_id,
                 "ABORTED="+str(len(affected)),"UNRESOLVED="+str(remaining))
            completed += 1
        except (RuntimeError, ValueError, OSError, wr.RelayError) as exc:
            note("NATIVE_FORCE_CLEAR=HELD",type(exc).__name__)
    return completed


def request_confirmed_receipt(aid: str, receipt: str):
    """Queue a known received result for the ACTIVE runner to reconcile.

    The CLI never opens its own writable State while the runner is active,
    never resends the result, and never clears the operator's composer.
    """
    _verify_saved_receipt_binding(aid, receipt)
    RECEIPT_REQUESTS.mkdir(parents=True, exist_ok=True)
    target = RECEIPT_REQUESTS / wr.safe_result_filename(aid)
    if target.is_file():
        current = json.loads(target.read_text(encoding="utf-8"))
        if current.get("id") != aid or current.get("receipt") != receipt:
            raise RuntimeError("NATIVE_RECEIPT_ACK_CONFLICTING_REQUEST")
        return "ALREADY_QUEUED"
    write_json(target, {"id": aid, "receipt": receipt, "queued_utc": utc()})
    note("NATIVE_RECEIPT_ACK=QUEUED", "ID=" + aid)
    return "QUEUED"


def reconcile_receipt_requests(state: wr.State):
    """Apply explicit operator-confirmed receipts using the runner's State."""
    if not RECEIPT_REQUESTS.is_dir():
        return 0
    completed = 0
    for path in sorted(RECEIPT_REQUESTS.glob("*.json")):
        try:
            if path.is_symlink():
                raise RuntimeError("NATIVE_RECEIPT_ACK_SYMLINK_REFUSED")
            request = json.loads(path.read_text(encoding="utf-8"))
            aid = request.get("id")
            receipt = request.get("receipt")
            if not isinstance(aid, str) or not isinstance(receipt, str):
                raise RuntimeError("NATIVE_RECEIPT_ACK_REQUEST_INVALID")
            if path.name != wr.safe_result_filename(aid):
                raise RuntimeError("NATIVE_RECEIPT_ACK_FILENAME_MISMATCH")
            _verify_saved_receipt_binding(aid, receipt)
            before = state.outbound_lookup(aid)
            if not before:
                raise RuntimeError("NATIVE_RECEIPT_ACK_DELIVERY_NOT_FOUND")
            if before.get("phase") == "SUBMITTED":
                prior = before.get("reconciled_receipt")
                if prior is not None and prior != receipt:
                    raise RuntimeError("NATIVE_RECEIPT_ACK_ALREADY_SUBMITTED_DIFFERENTLY")
                # Already submitted natively: receipt was accepted without an
                # operator reconciliation field. This request is idempotent.
            else:
                state.reconcile_outbound_receipt(aid, receipt)
            status_update(phase="IDLE", last_action=aid, last_result="SUBMITTED",
                          delivery_blocked=False, last_delivery_error=None,
                          last_delivery_stage="OPERATOR_RECEIPT_RECONCILED")
            path.unlink()
            note("NATIVE_RECEIPT_ACK=RECONCILED", "ID=" + aid)
            completed += 1
        except (OSError, ValueError, RuntimeError, wr.RelayError) as exc:
            # Preserve the request and saved evidence for investigation. The
            # problem must not prevent the runner from processing other work.
            note("NATIVE_RECEIPT_ACK_HELD=" + type(exc).__name__)
    return completed


def acknowledge_confirmed_receipt(aid: str, receipt: str):
    """Reconcile an already received native result; never send or execute.

    Require the operator to stop the singleton first.  This prevents a second
    State instance racing against the live runner's in-memory journal.
    Historical hold markers and saved result/outbox evidence are retained.
    """
    if runner_active() or not stop_requested():
        raise RuntimeError("NATIVE_RECEIPT_ACK_REQUIRES_STOPPED_DISARMED_RUNNER")
    _verify_saved_receipt_binding(aid, receipt)
    state = wr.State(STATE)
    before = state.outbound_lookup(aid)
    after = state.reconcile_outbound_receipt(aid, receipt)
    if before.get("phase") != "SUBMITTED":
        status_update(phase="OFF", last_action=aid, last_result="SUBMITTED",
                      delivery_blocked=False, last_delivery_error=None,
                      last_delivery_stage="OPERATOR_RECEIPT_RECONCILED")
        note("NATIVE_RECEIPT_ACK=RECONCILED", "ID=" + aid,
             "RECEIPT=" + receipt, "ATTEMPTS_UNCHANGED=" + str(after.get("attempt_count", 0)))
    else:
        note("NATIVE_RECEIPT_ACK=ALREADY_SUBMITTED", "ID=" + aid)
    return after


def deliver(state: wr.State, aid: str):
    if stop_requested() or delivery_held(aid):
        return
    delivery = state.outbound_lookup(aid)
    if not delivery or delivery.get("phase") not in {"READY", "PRE_SUBMIT_FAILED"}:
        return
    if delivery.get("has_attachments") is not False:
        note("NATIVE_ATTACHMENT_RESULT_FILE_ONLY=" + aid)
        return
    path, marker = outbox_result(state, aid)
    state.claim_outbound_delivery(aid)  # SUBMITTING persisted before click.
    note("NATIVE_DELIVERY_ATTEMPT=" + aid)
    status_update(phase="DELIVERING", last_action=aid)
    ps = shutil.which("powershell.exe")
    force_clear_composer = delivery_force_clear_path(aid).is_file()
    # Normal egress is app-neutral: the result is already owned by this relay.
    # Explicit legacy FORCE RESEND remains bound to the original ChatGPT
    # destination rather than taking over whichever application has focus.
    sender_script = SENDER if force_clear_composer else FOREGROUND_SENDER
    cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA",
           "-File", str(sender_script), "-NativeResultPath", str(path),
           "-NativeActionId", aid, "-NativeReceiptMarker", marker]
    if force_clear_composer:
        cmd.append("-ForceClearComposer")
    phase = "SUBMIT_UNCERTAIN"
    error_code = "SENDER_NO_RECEIPT"
    stage = "STARTING"
    try:
        response = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=70,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = response.stdout
        for line in output.splitlines():
            if line.startswith("SENDER_STAGE="):
                stage_label = line.partition("=")[2]
                if re.fullmatch(r"[A-Z_]{1,60}", stage_label):
                    stage = stage_label
            elif re.fullmatch(r"POST_CLICK=[A-Z_]+,[0-9]+,[a-zA-Z0-9_]+,[0-9]+",line):
                observation, errors, category, elapsed = line.partition("=")[2].split(",")
                delivery_event(aid, "POST_CLICK", observation=observation, errors=errors,
                               category=category, elapsed_ms=elapsed)
            elif line.startswith("UIA_GUARDED_SEND_BUTTON_CLICK_BEGIN"):
                stage = "CLICK_BEGIN"
            elif line.startswith("UIA_GUARDED_SEND_BUTTON_CLICK_COMPLETED"):
                stage = "CLICK_COMPLETED"
            elif line.startswith("COMPOSER_INPUT=SENDINPUT_UNICODE_ACCEPTED"):
                stage = "INPUT_ACCEPTED"
            elif line.startswith("COMPOSER_SENDINPUT_EVENTS="):
                stage = "INPUT_ATTEMPTED"
            elif line.startswith("COMPOSER_BASELINE="):
                stage = "COMPOSER_CHECKED"
            elif line.startswith("HEARTBEAT_ERROR="):
                # Sender errors are metadata; never persist the result packet.
                error_code = line.partition("=")[2][:180]
        if (sender_script == FOREGROUND_SENDER
                and response.returncode == 0
                and "RESULT=FOREGROUND_NO_TARGET" in output):
            # No editor was touched; return the saved result to READY without
            # counting a delivery attempt or creating a hold.
            state.defer_outbound_delivery(aid)
            state.record_outbound_sender_diagnostic(aid, stage, "")
            note("NATIVE_DELIVERY_DEFERRED_STAGE=" + stage, "ID=" + aid)
            status_update(phase="AWAITING_TEXT_FIELD", last_action=aid,
                          last_result="READY", last_delivery_stage=stage,
                          last_delivery_error=None)
            note("NATIVE_DELIVERY_WAITING_FOR_TEXT_FIELD=" + aid)
            return
        if response.returncode == 0 and "RESULT=HEARTBEAT_SUBMITTED" in output:
            phase = "SUBMITTED"
        elif (sender_script == FOREGROUND_SENDER
              and response.returncode == 0
              and "RESULT=TEXT_INSERTED_VERIFIED" in output):
            phase = "TEXT_INSERTED"
        elif (sender_script == FOREGROUND_SENDER
              and response.returncode == 0
              and "RESULT=CHAT_SEND_PENDING" in output):
            phase = "SEND_PENDING"
        elif ("UIA_GUARDED_SEND_BUTTON_CLICK_BEGIN" not in output
              and "RESULT=HEARTBEAT_FAILED_NO_CONFIRMED_DELIVERY" in output):
            phase = "PRE_SUBMIT_FAILED"
            if error_code == "SENDER_NO_RECEIPT":
                error_code = "SENDER_FAILED_BEFORE_CLICK"
        for line in output.splitlines():
            # These markers are bounded, payload-free diagnostics. The first
            # two explain whether a failed pre-click Send kept its draft.
            if line.startswith(("RESULT=", "HEARTBEAT_ERROR=", "DELIVERY=",
                                "SENDER_STAGE=", "OWN_UNSENT_DRAFT=",
                                "UIA_SEND_READY_DRAFT_MATCH=",
                                "UIA_SEND_READY_READ_FAILURES=", "UIA_DRAFT_READ_ERROR=")):
                note("NATIVE_DELIVERY_" + line[:200])
    except (OSError, subprocess.TimeoutExpired) as exc:
        error_code = type(exc).__name__
        note("NATIVE_DELIVERY_EXCEPTION=" + error_code)
    finally:
        if force_clear_composer:
            delivery_force_clear_path(aid).unlink(missing_ok=True)
    # Persist the durable outbound phase before any native-only hold update.
    state.finish_outbound_delivery(aid, phase)
    state.record_outbound_sender_diagnostic(
        aid, stage, "" if phase in {"SUBMITTED", "TEXT_INSERTED"} else error_code)
    if phase == "PRE_SUBMIT_FAILED":
        hold_failed_delivery(aid, stage, error_code)
        status_update(phase="DELIVERY_BLOCKED", last_action=aid, last_result=phase,
                      delivery_blocked=True, last_delivery_stage=stage,
                      last_delivery_error=error_code)
        note("NATIVE_DELIVERY_BLOCKED_ID=" + aid)
        note("NATIVE_DELIVERY_BLOCKED_STAGE=" + stage)
        note("NATIVE_DELIVERY_BLOCKED_ERROR=" + error_code)
        note("NATIVE_DELIVERY_RETRY=OPERATOR_REQUIRED_NO_AUTO_RETRY")
    else:
        completed=phase in {"SUBMITTED", "TEXT_INSERTED"}
        # SEND_PENDING has a saved draft eligible for bounded send-only
        # recovery; it is not a blocked engine or a completed delivery.
        recoverable=phase == "SEND_PENDING"
        status_update(phase=("IDLE" if completed else "DELIVERY_UNCERTAIN"),
                      last_action=aid, last_result=phase,
                      delivery_blocked=not (completed or recoverable),
                      last_delivery_stage=stage,
                      last_delivery_error=(None if completed or recoverable else error_code))
    delivery_event(aid, "DELIVERY", phase=phase, stage=stage)
    note("NATIVE_DELIVERY_PHASE=" + phase, "ID=" + aid)


def recover_submit_only(state: wr.State, aid: str):
    """Automatic recovery is limited to drafts with no earlier Send attempt."""
    record = state.outbound_lookup(aid)
    if not record or record.get("phase") != "SEND_PENDING":
        return
    return _submit_saved_draft(state, aid, manual=False)


def _submit_saved_draft(state: wr.State, aid: str, *, manual):
    """At most one saved-draft Send click; never retry ambiguous submissions or EXEC."""
    if stop_requested():
        return
    record = state.outbound_lookup(aid)
    eligible = {"SEND_PENDING", "SUBMIT_UNCERTAIN"} if manual else {"SEND_PENDING"}
    if (not record or record.get("phase") not in eligible
            or (not manual and int(record.get("submit_only_attempt_count", 0) or 0) >= 1)
            or record.get("has_attachments") is not False):
        return
    path, marker = outbox_result(state, aid)
    previous = state.claim_submit_only_retry(aid, manual=True) if manual else state.claim_submit_only_retry(aid)
    status_update(phase="DELIVERING", last_action=aid,
                  last_delivery_stage="SUBMIT_ONLY_VERIFICATION")
    stage = "SUBMIT_ONLY_STARTING"
    output = ""
    code = -1
    try:
        ps = shutil.which("powershell.exe")
        if not ps:
            raise RuntimeError("SUBMIT_ONLY_POWERSHELL_UNAVAILABLE")
        cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA",
               "-File", str(FOREGROUND_SENDER), "-NativeResultPath", str(path),
               "-NativeActionId", aid, "-NativeReceiptMarker", marker,
               "-SubmitExistingOnly"]
        response = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=70,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = response.stdout
        code = response.returncode
        for line in output.splitlines():
            if line.startswith("SENDER_STAGE="):
                part = line.partition("=")[2]
                if re.fullmatch(r"[A-Z0-9_]{1,60}", part):
                    stage = part
        for line in output.splitlines():
            if line.startswith(("SENDER_STAGE=", "UIA_DRAFT_READ_ERROR=", "RESULT=")):
                note("NATIVE_SUBMIT_ONLY_" + line[:200], "ID=" + aid)
        note("NATIVE_SUBMIT_ONLY_SENDER_STAGE=" + stage, "ID=" + aid)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        stage = "SUBMIT_ONLY_" + type(exc).__name__.upper()
        note("NATIVE_SUBMIT_ONLY_EXCEPTION=" + type(exc).__name__)
    submitted = code == 0 and "RESULT=HEARTBEAT_SUBMITTED" in output
    no_target = code == 0 and "RESULT=FOREGROUND_NO_TARGET" in output
    restore_ready = (not manual and code == 0 and stage == "SUBMIT_ONLY_RESTORE_READY"
                     and "RESULT=CHAT_DRAFT_RESTORE_READY" in output
                     and "SENDER_STAGE=SUBMIT_ONLY_CLICK_BEGIN" not in output)
    phase = "SUBMITTED" if submitted else "SUBMIT_UNCERTAIN"
    state.finish_submit_only_retry(aid, phase, no_target=no_target, stage=stage,
                                  restore_ready=restore_ready)
    delivery_event(aid, "SEND_ONLY", manual=manual, stage=stage,
                   phase=(state.outbound_lookup(aid) or {}).get("phase"))
    if restore_ready:
        state.record_outbound_sender_diagnostic(aid, stage, "")
        status_update(phase="AWAITING_TEXT_FIELD", last_action=aid,
                      last_result="READY", delivery_blocked=False,
                      last_delivery_stage=stage, last_delivery_error=None)
        note("NATIVE_SAVED_RESULT_RESTORE_READY=" + aid)
        return
    if not no_target:
        state.record_outbound_sender_diagnostic(
            aid, stage, "" if submitted else "SUBMIT_ONLY_UNCONFIRMED")
    if no_target:
        state.record_outbound_sender_diagnostic(aid, stage, "")
        status_update(phase="AWAITING_TEXT_FIELD", last_action=aid,
                      last_result=previous, delivery_blocked=False,
                      last_delivery_stage=stage,
                      last_delivery_error=None)
        note("NATIVE_SUBMIT_ONLY_WAITING_FOR_OWN_DRAFT=" + aid)
        return
    if submitted:
        if "SENDER_STAGE=SUBMIT_ONLY_ALREADY_IN_TRANSCRIPT" in output:
            state.record_submit_only_evidence(
                aid, "UIA_EXISTING_TRANSCRIPT_RECEIPT")
        status_update(phase="IDLE", last_action=aid, last_result="SUBMITTED",
                      delivery_blocked=False, last_delivery_stage=stage,
                      last_delivery_error=None)
        note("NATIVE_SUBMIT_ONLY_SUBMITTED=" + aid)
    else:
        status_update(phase="DELIVERY_UNCERTAIN", last_action=aid,
                      last_result="SUBMIT_UNCERTAIN", delivery_blocked=True,
                      last_delivery_stage=stage,
                      last_delivery_error="SUBMIT_ONLY_UNCONFIRMED")
        note("NATIVE_SUBMIT_ONLY_UNCONFIRMED=" + aid,
             "ORIGIN=" + previous, "NO_EXECUTION_RETRY")


QUEUE_PHASES = {"READY", "PRE_SUBMIT_FAILED", "SEND_PENDING", "SUBMIT_UNCERTAIN"}


def delivery_event(aid, event, **facts):
    """Local metadata only. A diagnostic failure must not change sender outcomes."""
    try:
        folder = HOME / "delivery-incidents"
        folder.mkdir(exist_ok=True, parents=True)
        with (folder / (utc()[:10]+".jsonl")).open("a", encoding="utf-8") as log:
            log.write(json.dumps(dict(at=utc(), action=aid, event=event, **facts))+"\n")
    except OSError as exc:
        note("DELIVERY_EVENT_WRITE_FAILED", type(exc).__name__)


def inspect_receipt(aid):
    path = OUTBOX / (wr.safe_result_filename(aid).removesuffix(".json") + ".txt")
    wire = path.read_text(encoding="utf-8")
    _, _, result_body = wr.split_result_envelope(wire)
    marker = json.loads(result_body)["native_delivery_receipt"]
    _verify_saved_receipt_binding(aid, marker)
    result = subprocess.run(
        [shutil.which("powershell.exe") or "powershell.exe", "-NoProfile",
         "-ExecutionPolicy", "Bypass", "-STA", "-File", str(FOREGROUND_SENDER),
         "-NativeResultPath", str(path), "-NativeActionId", aid,
         "-NativeReceiptMarker", marker, "-InspectPendingDraft"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
    report = json.loads(result.stdout)
    if report.get("action") != aid:
        raise ValueError("wrong observation")
    editors = report["composers"]
    for editor in editors:
        if any(r.get("receipt") for r in editor["reads"]):
            return marker, "DRAFT_RETAINED"
    for editor in editors:
        if (editor.get("posted_frame") is True and editor["reads"]
                and all(r.get("receipt") is False for r in editor["reads"])):
            return marker, "POSTED_FRAME"
    return marker, "UNVERIFIED" if editors else "NO_COMPOSER"


class DeliveryWatchdog:
    """Probe off the scanner thread. Apply results only on the idle journal owner."""
    def __init__(self):
        self.next_tick = 0
        self.due = {}
        self.job = None
        self.observation = None
        self.alerted = set()

    def observe(self, aid, version):
        try:
            marker, finding = inspect_receipt(aid)
        except Exception as exc:
            marker, finding = None, type(exc).__name__
        self.observation = aid, version, marker, finding

    def poll(self, state):
        if self.job is not None:
            if self.job.is_alive():
                return
            self.job.join()
            self.job = None
            aid, version, marker, finding = self.observation
            d = state.outbound_lookup(aid)
            if d and d.get("phase") == "SUBMIT_UNCERTAIN" and queue_version(d) == version:
                delivery_event(aid, "OBSERVED", finding=finding)
                if finding == "POSTED_FRAME" and marker:
                    _verify_saved_receipt_binding(aid, marker)
                    state.reconcile_outbound_receipt(aid, marker, observed=True)
                    delivery_event(aid, "RECONCILED")
                    if STATUS.exists():
                        prior = json.loads(STATUS.read_text(encoding="utf-8"))
                        if prior.get("last_action") == aid:
                            status_update(delivery_blocked=False, last_result="SUBMITTED",
                                          last_delivery_stage="RECONCILED", last_delivery_error=None)
        clock = time.monotonic()
        if clock < self.next_tick:
            return
        self.next_tick = clock + 10
        pending = queue_snapshot(state.data)
        self.alerted.intersection_update(pending)
        self.due = {k:v for k,v in self.due.items() if k in pending}
        candidates = []
        for aid,d in pending.items():
            try:
                age = time.time()-dt.datetime.fromisoformat(d["created_at"]).timestamp()
            except (KeyError, ValueError, TypeError, OverflowError):
                age = 300
            if age >= 300 and aid not in self.alerted:
                delivery_event(aid, "FIVE_MINUTE_SNAPSHOT", phase=d["phase"],
                               attempts=d.get("attempt_count"), stage=d.get("last_sender_stage"),
                               error=d.get("last_sender_error"))
                self.alerted.add(aid)
            if d["phase"] == "SUBMIT_UNCERTAIN" and self.due.get(aid,0) <= clock:
                candidates.append((self.due.get(aid,0), aid, age))
        if candidates:
            _,aid,age = min(candidates)
            self.due[aid] = clock + (300 if age >= 300 else 30 if age >= 60 else 10)
            self.job = threading.Thread(target=self.observe, args=(aid,queue_version(pending[aid])),
                                        name="receipt-observer", daemon=True)
            self.job.start()


def queue_snapshot(data):
    return {aid: d for aid, d in data.get("outbound_deliveries", {}).items()
            if isinstance(d, dict) and d.get("phase") in QUEUE_PHASES}


def queue_version(record):
    # Repeated no-target probes update timestamps while the dialog is open.
    identity = {k: record.get(k) for k in ("phase", "payload_hash", "created_at",
                "attempt_count", "submit_only_attempt_count", "manual_send_count")}
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def request_queue_action(kind, selected):
    if not runner_active():
        raise RuntimeError("Native runner offline")
    token = uuid.uuid4().hex
    write_json(HOME / "queue-actions" / (token + ".json"),
               {"kind": kind, "expires": time.time()+90,
                "selection": {k: queue_version(v) for k,v in selected.items()}})
    receipt = HOME / "queue-receipts" / (token + ".json")
    deadline = time.monotonic()+170
    while time.monotonic() < deadline:
        if receipt.is_file():
            return json.loads(receipt.read_text(encoding="utf-8"))
        time.sleep(0.25)
    raise RuntimeError("Outcome unknown. Check the journal before retrying. " + token)


def export_selected_queue(state, token, selected):
    holds = {}
    for aid in selected:
        path = delivery_hold_path(aid)
        if path.exists():
            hold = json.loads(path.read_text(encoding="utf-8"))
            if hold.get("id") != aid:
                raise ValueError("Hold ID mismatch")
            holds[aid] = hold
    log = HOME / "queue-exports" / ("queue-" + token + ".json")
    data = {"exported_utc": utc(), "deliveries": selected, "holds": holds}
    write_json(log, data)
    if json.loads(log.read_text(encoding="utf-8")) != data:
        raise RuntimeError("Queue archive verification failed")
    affected = state.force_clear_unresolved_deliveries(token, holds, selection=selected)
    for aid in affected:
        if aid in holds:
            delivery_hold_path(aid).unlink(missing_ok=True)
        delivery_force_clear_path(aid).unlink(missing_ok=True)
    return {"result": "Archived and cleared " + str(len(affected)), "log": str(log)}


def take_queue_action(state, policy):
    inbox = HOME / "queue-actions"
    if not inbox.is_dir():
        return None
    for path in inbox.glob("*.json"):
        token = path.stem
        if not re.fullmatch("[0-9a-f]{32}", token) or path.is_symlink():
            continue
        receipt = HOME / "queue-receipts" / path.name
        try:
            # Consume before any UI interaction. Never replay after a crash.
            claimed = path.with_suffix(".claimed")
            if claimed.exists() or receipt.exists():
                continue
            path.rename(claimed)
            request = json.loads(claimed.read_text(encoding="utf-8"))
            if time.time() > request["expires"]:
                raise RuntimeError("Request expired")
            versions = request["selection"]
            selected = {}
            for aid, version in versions.items():
                if not wr.ID_RE.fullmatch(aid):
                    raise ValueError("Invalid ID")
                d = state.outbound_lookup(aid)
                if not d or d.get("phase") not in QUEUE_PHASES or queue_version(d) != version:
                    raise RuntimeError("Queue changed. Reopen the action.")
                selected[aid] = d
            if not selected:
                raise RuntimeError("Queue empty")
            if request["kind"] == "export":
                write_json(receipt, export_selected_queue(state, token, selected))
                continue
            if request["kind"] != "send" or len(selected) != 1:
                raise ValueError("Invalid queue action")
            aid, d = next(iter(selected.items()))
            if d["phase"] not in {"SEND_PENDING", "SUBMIT_UNCERTAIN"} or d.get("has_attachments") is not False:
                raise RuntimeError("Expected an existing result draft")
            if not policy["armed"] or not policy["auto_send"] or stop_requested():
                raise RuntimeError("Native sender unavailable")
            return aid, receipt
        except Exception as exc:
            note("QUEUE_ACTION_ERROR", token, type(exc).__name__)
            try:
                write_json(receipt, {"error": str(exc)[:180]})
            except OSError:
                note("QUEUE_RECEIPT_WRITE_FAILED", token)
    return None


def foreground_probe_due(now: float, deadline: float,
                         deferred_hwnd: int | None, current_hwnd: int) -> bool:
    """Recheck promptly on focus change, not in a tight no-target retry loop."""
    return now >= deadline or (deferred_hwnd is not None
                               and current_hwnd != deferred_hwnd)


def foreground_probe_delay(delivery: dict | None) -> float:
    if (isinstance(delivery, dict) and delivery.get("phase") == "READY"
            and delivery.get("last_deferral") == "AWAITING_FOREGROUND_TEXT_FIELD"):
        return NO_TARGET_RETRY_INTERVAL
    return FOREGROUND_DELIVERY_INTERVAL


def rotate_delivery_candidates(ids: list[str], previous: str | None) -> list[str]:
    """Prevent one stale draft or wrong conversation from starving the queue."""
    if previous in ids:
        i = ids.index(previous) + 1
        return ids[i:] + ids[:i]
    return ids


def choose_delivery_job(ready: list[str], pending: list[str], last_kind: str | None,
                        last_ready: str | None, last_pending: str | None):
    ready = rotate_delivery_candidates(ready, last_ready)
    pending = rotate_delivery_candidates(pending, last_pending)
    if pending and (not ready or last_kind != "recovery"):
        return "recovery", pending[0]
    if ready:
        return "initial", ready[0]
    return None


def launch_delivery_job(state: wr.State, kind: str, aid: str, *, manual_receipt=None):
    """Exactly one sender process at a time; scanner never joins it mid-loop."""
    status_update(delivery_active=True, delivery_action_id=aid)
    def work():
        try:
            if manual_receipt is not None:
                _submit_saved_draft(state, aid, manual=True)
            elif kind == "recovery":
                recover_submit_only(state, aid)
            else:
                deliver(state, aid)
        except Exception as exc:
            # An interrupted SUBMITTING record is not a retryable input.
            note("NATIVE_DELIVERY_WORKER_ERROR=" + type(exc).__name__, "ID=" + aid)
            try:
                record = state.outbound_lookup(aid) or {}
                if record.get("phase") == "SUBMITTING":
                    if record.get("retry_origin_phase") in {"SEND_PENDING", "SUBMIT_UNCERTAIN"}:
                        state.finish_submit_only_retry(aid, "SUBMIT_UNCERTAIN",
                                                       stage="DELIVERY_WORKER_ERROR")
                    else:
                        state.finish_outbound_delivery(aid, "SUBMIT_UNCERTAIN")
                    state.record_outbound_sender_diagnostic(
                        aid, "DELIVERY_WORKER_ERROR", type(exc).__name__)
                status_update(last_delivery_stage="DELIVERY_WORKER_ERROR",
                              last_delivery_error=type(exc).__name__,
                              delivery_blocked=True)
            except Exception as journal_exc:
                note("NATIVE_DELIVERY_JOURNAL_ERROR=" + type(journal_exc).__name__,
                     "ID=" + aid)
        finally:
            status_update(delivery_active=False)
            if manual_receipt is not None:
                d = state.outbound_lookup(aid) or {}
                write_json(manual_receipt, {"result": aid + " • " + str(d.get("phase")) +
                                            " • " + str(d.get("last_sender_stage", ""))})
    job = threading.Thread(target=work, name="native-result-delivery", daemon=False)
    try:
        job.start()
    except Exception:
        status_update(delivery_active=False)
        raise
    return job


def launch_smart_scroll():
    """One native UIA follower, independent of command execution and egress."""
    ps = shutil.which("powershell.exe")
    if not ps or not SMART_SCROLL.is_file():
        raise RuntimeError("NATIVE_SMART_SCROLL_UNAVAILABLE")
    return subprocess.Popen(
        [ps, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-STA",
         "-File", str(SMART_SCROLL), "-OwnerPid", str(os.getpid()),
         "-IntervalMilliseconds", "1200"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def runner():
    if os.name != "nt" or msvcrt is None:
        raise RuntimeError("NATIVE_WINDOWS_ONLY")
    HOME.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+b") as mutex_file:
        if LOCK.stat().st_size == 0:
            mutex_file.write(b"x")
            mutex_file.flush()
        mutex_file.seek(0)
        try:
            msvcrt.locking(mutex_file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            note("NATIVE_DESKTOP_RELAY_ALREADY_RUNNING")
            return 2
        state = wr.State(STATE)
        initial_cfg = configuration()
        if state.armed != initial_cfg["armed"]:
            state.set_armed(initial_cfg["armed"])
        if state.outbound_owner != "windows":
            state.data["outbound_owner"] = "windows"
            state.save()
        note("NATIVE_CHATGPT_DESKTOP_RELAY_V1")
        note("MODE=INDEPENDENT_NATIVE_DESKTOP_NO_BROWSER_EXTENSION")
        note("CMD_PYTHON_POWERSHELL_BASE64=SUPPORTED")
        note("PERSISTENT_ARM=" + str(configuration()["armed"]).upper())
        status_update(pid=os.getpid(), phase="BASELINING",
                      delivery_active=False, delivery_action_id=None,
                      runner_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        # Keep the singleton alive at sign-in even if ChatGPT starts later.
        # Establish the first baseline only after its UIA document is ready.
        seen = set()
        baseline_ready = False
        last_foreground_window = None
        next_foreground_probe = 0.0
        deferred_foreground_hwnd = None
        watchdog = DeliveryWatchdog()
        next_submit_only_probe = 0.0
        delivery_job = None
        delivery_job_kind = None
        delivery_job_aid = None
        delivery_job_hwnd = None
        last_ready_aid = None
        last_pending_aid = None
        last_job_kind = None
        # This worker has its own journal lock and does not use ChatGPT UIA.
        # Slow API responses cannot delay the scanner or other native actions.
        forward_activity = {"active": False}
        def forward_worker():
            while True:
                try:
                    policy = configuration()
                    if policy["off"]:
                        return
                    if policy["armed"] and policy["auto_send"]:
                        report = forwarder.tick(HOME, enabled=True)
                        forward_activity["active"] = report["active"]
                        if (report["forwarded"] or report["held"]
                                or report.get("route_errors")):
                            note("NATIVE_TEXT_ROUTED=" + str(report["forwarded"]),
                                 "TEXT_HELD=" + str(report["held"]),
                                 "SOURCE_ERRORS=" + str(report.get("route_errors", 0)))
                    else:
                        forward_activity["active"] = False
                except (forwarder.ForwardingError, OSError, ValueError) as exc:
                    forward_activity["active"] = False
                    note("NATIVE_TEXT_ROUTE_ERROR=" + type(exc).__name__,
                         str(exc)[:120])
                time.sleep(1)
        threading.Thread(target=forward_worker, name="command-courier-text-forwarder",
                         daemon=True).start()
        smart_scroll_process = None
        next_smart_scroll_start = 0.0
        while not configuration()["off"]:
            if (time.monotonic() >= next_smart_scroll_start and
                    (smart_scroll_process is None or smart_scroll_process.poll() is not None)):
                next_smart_scroll_start = time.monotonic() + 10.0
                try:
                    smart_scroll_process = launch_smart_scroll()
                    note("NATIVE_SMART_SCROLL_STARTED")
                except (OSError, RuntimeError) as exc:
                    note("NATIVE_SMART_SCROLL_UNAVAILABLE=" + type(exc).__name__)
            # Observe completion without waiting on UIA. A single shared
            # State owns execution and delivery transitions in this process.
            if delivery_job is not None and not delivery_job.is_alive():
                delivery_job.join()
                if delivery_job_kind == "recovery":
                    next_submit_only_probe = time.monotonic() + 5.0
                else:
                    next_foreground_probe = time.monotonic() + FOREGROUND_DELIVERY_INTERVAL
                    delay = foreground_probe_delay(state.outbound_lookup(delivery_job_aid))
                    if delay == NO_TARGET_RETRY_INTERVAL:
                        deferred_foreground_hwnd = delivery_job_hwnd
                        next_foreground_probe = time.monotonic() + delay
                delivery_job = None
            policy = configuration()
            if state.armed != policy["armed"]:
                state.set_armed(policy["armed"])
            if delivery_job is None:
                # Queue mutations and manual focus-changing reads do not
                # race with a sender that may already have pressed Send.
                reconcile_receipt_requests(state)
                reconcile_force_clear_requests(state)
                reconcile_delivery_controls(state)
                reconcile_force_read_requests(state)
                policy = configuration()
                if policy["armed"] and policy.get("auto_read", True) and not stop_requested():
                    try:
                        watchdog.poll(state)
                    except Exception as exc:
                        note("RECEIPT_WATCHDOG_ERROR", type(exc).__name__)
                manual_job = take_queue_action(state, policy)
                if manual_job:
                    delivery_job_aid, receipt = manual_job
                    delivery_job_kind = "recovery"
                    try:
                        delivery_job = launch_delivery_job(state, "recovery", delivery_job_aid,
                                                           manual_receipt=receipt)
                    except (RuntimeError, OSError) as exc:
                        note("MANUAL_SEND_LAUNCH_FAILED", type(exc).__name__)
                elif policy["armed"] and policy["auto_send"] and not stop_requested():
                    pending = []
                    ready = []
                    if time.monotonic() >= next_submit_only_probe:
                        pending = [aid for aid in state.list_claimable_submit_retries()
                                   if (state.outbound_lookup(aid) or {}).get("phase") == "SEND_PENDING"]
                    if foreground_probe_due(time.monotonic(), next_foreground_probe,
                                             deferred_foreground_hwnd,
                                             current_foreground_hwnd()):
                        deferred_foreground_hwnd = None
                        for aid in state.list_claimable_outbound_ids():
                            if not delivery_held(aid):
                                ready.append(aid)
                    choice = choose_delivery_job(ready, pending, last_job_kind,
                                                 last_ready_aid, last_pending_aid)
                    if choice:
                        delivery_job_kind, delivery_job_aid = choice
                        delivery_job_hwnd = current_foreground_hwnd()
                        last_job_kind = delivery_job_kind
                        if delivery_job_kind == "recovery":
                            last_pending_aid = delivery_job_aid
                        else:
                            last_ready_aid = delivery_job_aid
                        try:
                            delivery_job = launch_delivery_job(
                                state, delivery_job_kind, delivery_job_aid)
                        except (RuntimeError, OSError) as exc:
                            note("NATIVE_DELIVERY_LAUNCH_FAILED=" + type(exc).__name__)
            # Read-only scanner runs while an outbound sender is recovering.
            forward_report = dict(forward_activity)
            runner_stage = "SCANNING_FOREGROUND_APP"
            try:
                cfg = configuration()
                read_started = time.monotonic()
                if cfg.get("auto_read", True):
                    candidates, window_handle = read_scan_with_window(require_app=True)
                else:
                    candidates = []
                    window_handle = 0
                    baseline_ready = False
                read_elapsed_ms = int((time.monotonic() - read_started) * 1000)
                if cfg.get("auto_read", True) and foreground_change_rebaselines(
                        last_foreground_window, window_handle, candidates, seen):
                    note("NATIVE_FOREGROUND_CHANGED_BASELINE=" + str(len(candidates)))
                if cfg.get("auto_read", True):
                    last_foreground_window = window_handle
                if cfg.get("auto_read", True) and not baseline_ready:
                    seen.update(aid for aid, _ in candidates)
                    baseline_ready = True
                    note("NATIVE_BASELINE_COMMANDS_SUPPRESSED=" + str(len(candidates)))
                    status_update(pid=os.getpid(), phase="BASELINED",
                                  last_read_scan_ms=read_elapsed_ms,
                                  runner_error_type=None, runner_error_stage=None)
                    time.sleep(LOOP_INTERVAL)
                    continue
                cfg = configuration()
                if state.armed != cfg["armed"]:
                    state.set_armed(cfg["armed"])
                if cfg["armed"] and cfg.get("auto_read", True) and not stop_requested():
                    runner_stage = "PROCESSING_NEW_INSTRUCTIONS"
                    for aid, packet in candidates:
                        if aid in seen:
                            continue
                        seen.add(aid)
                        try:
                            process_packet(packet, state)
                        except (ValueError, wr.RelayError, OSError) as exc:
                            note("NATIVE_ACTION_ERROR=" + aid, type(exc).__name__, str(exc)[:150])
                    # Result delivery is now owned by the independent
                    # foreground-output pass above; do not run it a second
                    # time inside ChatGPT's input-scanner branch.
                else:
                    # Commands seen while stopped must never auto-execute on
                    # a later arm, even if the app still displays them.
                    seen.update(aid for aid, _ in candidates)
                if not cfg["armed"]:
                    display_phase = "DISARMED"
                else:
                    prior = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
                    display_phase = ("AWAITING_TEXT_FIELD"
                                     if prior.get("phase") == "AWAITING_TEXT_FIELD"
                                     else "DELIVERY_BLOCKED" if prior.get("delivery_blocked")
                                     and prior.get("last_result") == "PRE_SUBMIT_FAILED"
                                     else "DELIVERY_UNCERTAIN" if prior.get("delivery_blocked")
                                     else "IDLE")
                status_update(pid=os.getpid(), phase=display_phase,
                              last_read_scan_ms=read_elapsed_ms,
                              runner_error_type=None, runner_error_stage=None)
            except RuntimeError as exc:
                if str(exc) in {"NATIVE_FOREGROUND_APP_NOT_READY", "NATIVE_CHATGPT_APP_NOT_READY"}:
                    # Do NOT reset baseline_ready here. A not-ready read (for
                    # example when the HUD is in front) must not make the next
                    # good read treat every packet on screen as new context.
                    # The baseline is set at startup and when Auto Read turns on,
                    # and on a window change via foreground_change_rebaselines.
                    # The independent text route can continue; unavailable
                    # A missing foreground command app must not make the
                    # entire courier appear stopped.
                    pending_phase = (json.loads(STATUS.read_text(encoding="utf-8"))
                                     if STATUS.is_file() else {})
                    phase = ("AWAITING_TEXT_FIELD"
                             if pending_phase.get("phase") == "AWAITING_TEXT_FIELD"
                             else "FORWARDING_NO_FOREGROUND_APP" if forward_report["active"]
                             else "WAITING_FOR_FOREGROUND_APP")
                    status_update(pid=os.getpid(), phase=phase,
                                  runner_error_type=None, runner_error_stage=None)
                else:
                    note("NATIVE_LOOP_ERROR=" + type(exc).__name__, str(exc)[:200])
                    status_update(pid=os.getpid(), phase="ERROR",
                                  runner_error_type=type(exc).__name__,
                                  runner_error_stage=runner_stage)
            except Exception as exc:
                note("NATIVE_LOOP_ERROR=" + type(exc).__name__, str(exc)[:200])
                status_update(pid=os.getpid(), phase="ERROR",
                              runner_error_type=type(exc).__name__,
                              runner_error_stage=runner_stage)
            time.sleep(LOOP_INTERVAL)
        if smart_scroll_process is not None and smart_scroll_process.poll() is None:
            try:
                smart_scroll_process.terminate()
            except OSError:
                pass
        # Do not release the singleton while an old sender can still act.
        # OFF is already set; sender checks it before any further input.
        if delivery_job is not None:
            delivery_job.join()
        status_update(pid=None, phase="OFF", delivery_active=False)
        note("NATIVE_RELAY_OFF")
    return 0


HUD_MODE = HOME / 'hud-mode.json'

def select_original_hud():
    """Route the existing top-right hud.py to this desktop transport."""
    write_json(HUD_MODE, {'version': 1, 'transport': 'native-chatgpt-app'})
    note('NATIVE_HUD=ORIGINAL_TOP_RIGHT_SELECTED')

def launch_runner_if_absent():
    if runner_active():
        note('NATIVE_RUNNER=ALREADY_RUNNING')
        return
    flags = getattr(subprocess, 'CREATE_NEW_CONSOLE', 0)
    child = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()), 'run'],
                             cwd=str(ROOT), creationflags=flags)
    note('NATIVE_RUNNER=START_REQUESTED')
    for _ in range(40):
        if runner_active():
            note('NATIVE_RUNNER=LOCK_CONFIRMED')
            return
        if child.poll() is not None:
            raise RuntimeError('NATIVE_RUNNER_EXITED_BEFORE_STARTUP')
        time.sleep(.25)
    raise RuntimeError('NATIVE_RUNNER_STARTUP_NOT_CONFIRMED')

def restart_runner():
    update_control('off')
    for _ in range(80):
        if not runner_active():
            break
        time.sleep(.25)
    else:
        raise RuntimeError('NATIVE_RESTART_TIMEOUT')
    update_control('arm')
    launch_runner_if_absent()
    note('NATIVE_RESTART=REQUESTED')

def kill_runner():
    """Request emergency OFF and verify shutdown without risking a foreign PID."""
    update_control('off')
    for _ in range(40):
        if not runner_active():
            note('NATIVE_KILL=OFF_AND_STOPPED')
            return
        time.sleep(.25)
    # No blind taskkill from a stale runtime-status PID.
    raise RuntimeError('NATIVE_KILL_STILL_RUNNING_REQUIRES_PROCESS_IDENTITY_CHECK')
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="run",
                        choices=("run", "arm", "stop", "off", "restart", "kill",
                                 "auto-send-on", "auto-send-off", "auto-read-on", "auto-read-off",
                                 "smart-scroll-on", "smart-scroll-off", "abort-delivery",
                                 "clear-pending-deliveries",
                                 "hud-mode", "status", "check-running", "retry-delivery", "force-delivery",
                                 "acknowledge-receipt", "queue-confirmed-receipt",
                                 "queue-force-clear-pending"))
    parser.add_argument("action_id", nargs="?")
    parser.add_argument("receipt", nargs="?")

    args = parser.parse_args()
    if args.command == "run":
        return runner()
    if args.command == "acknowledge-receipt":
        if not args.action_id or not args.receipt:
            raise SystemExit("acknowledge-receipt requires action ID and confirmed receipt")
        acknowledge_confirmed_receipt(args.action_id, args.receipt)
        return 0
    if args.command == "queue-confirmed-receipt":
        if not args.action_id or not args.receipt:
            raise SystemExit("queue-confirmed-receipt requires action ID and received result nonce")
        request_confirmed_receipt(args.action_id, args.receipt)
        return 0
    if args.command == "queue-force-clear-pending":
        request_force_clear_pending()
        return 0
    if args.command == "retry-delivery":
        if not args.action_id:
            raise SystemExit("retry-delivery requires an action ID")
        if runner_active():
            request_delivery_control(args.command, args.action_id)
        else:
            release_failed_delivery(wr.State(STATE), args.action_id)
        return 0
    if args.command == "force-delivery":
        if not args.action_id:
            raise SystemExit("force-delivery requires an action ID")
        if runner_active():
            request_delivery_control(args.command, args.action_id)
        else:
            release_failed_delivery(wr.State(STATE), args.action_id, force_clear_composer=True)
        return 0
    if args.command == "abort-delivery":
        if not args.action_id: raise SystemExit("abort-delivery requires an action ID")
        if runner_active():
            request_delivery_control(args.command, args.action_id)
        else:
            abort_failed_delivery(wr.State(STATE), args.action_id)
        return 0
    if args.command == "clear-pending-deliveries":
        if runner_active():
            request_delivery_control(args.command, args.action_id)
        else:
            clear_pending_deliveries(wr.State(STATE))
        return 0
    if args.command == 'hud-mode':
        select_original_hud()
        return 0
    if args.command == 'restart':
        restart_runner()
        return 0
    if args.command == 'kill':
        kill_runner()
        return 0
    if args.command == "status":
        note(json.dumps(get_status(), sort_keys=True))
        return 0
    if args.command == "check-running":
        active = runner_active()
        note("NATIVE_DESKTOP_RUNNER_RUNNING=" + str(active).upper())
        return 10 if active else 0
    cfg = update_control(args.command)
    if args.command == 'arm':
        launch_runner_if_absent()
    note("NATIVE_DESKTOP_ARMED=" + str(cfg["armed"]).upper())
    note("NATIVE_DESKTOP_OFF=" + str(cfg["off"]).upper())
    return 0


if __name__ == "__main__":
    sys.exit(main())
