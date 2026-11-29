"""PCE21 operator FORCE READ: native singleton, UIA receipt and no replay."""
from __future__ import annotations
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import desktop_native_relay as native
import windows_relay as wr

ACTION_ID="PCE21-MANUAL-READ-CANARY-001"
PACKET=('[GPT_WINDOWS_ACTION]\n'
        +json.dumps({"version":1,"platform":"windows","id":ACTION_ID,
                     "session":"katana.native","action":"EXEC","shell":"python",
                     "command":"print('pce21 canary')","timeout":20})
        +'\n[/GPT_WINDOWS_ACTION]')

class ForceReadTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="pce21-force-read-unit-")
        self.addCleanup(self.temp.cleanup)
        home=Path(self.temp.name)
        self.patches=(
            mock.patch.object(native,"CONFIG",home/"desktop-control.json"),
            mock.patch.object(native,"STATUS",home/"runtime-status.json"),
            mock.patch.object(native,"FORCE_READ_REQUESTS",home/"force-read-requests"),
            mock.patch.object(native,"FORCE_READ_RECEIPTS",home/"force-read-receipts"),
            mock.patch.object(native,"runner_active",return_value=True),
            mock.patch.object(native,"current_foreground_hwnd",return_value=42),
        )
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        native.CONFIG.write_text(json.dumps({
            "version":1,"armed":True,"off":False,"auto_send":False,
            "trust_visible_desktop_packets":False
        }),encoding="utf-8")
        self.state=wr.State(home/"state.json")
        self.expected_result={
            "version":1,"platform":"windows","id":ACTION_ID,
            "session":"katana.native","action":"EXEC","shell":"python",
            "status":"OK","exit_code":0,"cwd":str(home),
            "started_at":wr.now(),"finished_at":wr.now(),
            "duration_ms":1,"stdout":"pce21 canary","stderr":""
        }

    def receipt(self,request_id):
        return json.loads((native.FORCE_READ_RECEIPTS/(request_id+".json")).read_text(encoding="utf-8"))

    def test_operator_click_executes_once_then_duplicate_is_suppressed(self):
        with mock.patch.object(native,"scan_foreground_action",return_value=(PACKET,"EXACT_ACTION_PACKET")) as scan,\
             mock.patch.object(native,"execute_with_stop",return_value=self.expected_result) as execute:
            first=native.request_force_read(42)
            self.assertEqual(native.reconcile_force_read_requests(self.state),1)
            self.assertEqual(self.receipt(first)["result"],"EXECUTED")
            self.assertEqual(self.state.outbound_lookup(ACTION_ID)["phase"],"READY")
            second=native.request_force_read(42)
            self.assertEqual(native.reconcile_force_read_requests(self.state),1)
            self.assertEqual(self.receipt(second)["result"],"DUPLICATE_SUPPRESSED")
            scan.assert_called()
            execute.assert_called_once()

    def test_conflicting_action_identity_is_reported_without_execution(self):
        original=self.expected_result.copy()
        original["id"]=ACTION_ID
        with mock.patch.object(native,"scan_foreground_action",return_value=(PACKET,"EXACT_ACTION_PACKET")),\
             mock.patch.object(native,"execute_with_stop",return_value=original) as execute:
            rid=native.request_force_read(42)
            native.reconcile_force_read_requests(self.state)
            self.assertEqual(self.receipt(rid)["result"],"EXECUTED")
            changed=json.loads(PACKET.split("\n")[1])
            changed["command"]="print('different action with same ID')"
            collision="[GPT_WINDOWS_ACTION]\n"+json.dumps(changed)+"\n[/GPT_WINDOWS_ACTION]"
            self.assertEqual(wr.extract(collision).id,ACTION_ID)
            self.assertNotEqual(wr.extract(collision).hash,wr.extract(PACKET).hash)
            with mock.patch.object(native,"scan_foreground_action",return_value=(collision,"EXACT_ACTION_PACKET")):
                second=native.request_force_read(42)
                native.reconcile_force_read_requests(self.state)
            self.assertEqual(self.receipt(second)["result"],"ID_COLLISION")
            execute.assert_called_once()

    def test_no_packet_does_not_invoke_executor(self):
        with mock.patch.object(native,"scan_foreground_action",
                               return_value=(None,"VISIBLE_ACTION_PACKET_NOT_FOUND")),\
             mock.patch.object(native,"execute_with_stop") as execute:
            request=native.request_force_read(42)
            native.reconcile_force_read_requests(self.state)
            self.assertEqual(self.receipt(request)["result"],"NO_PACKET")
            self.assertEqual(self.receipt(request)["reason_code"],
                             "VISIBLE_ACTION_PACKET_NOT_FOUND")
            execute.assert_not_called()

    def test_foreground_change_rejects_without_scanning(self):
        with mock.patch.object(native,"current_foreground_hwnd",return_value=55),\
             mock.patch.object(native,"scan_foreground_action") as scan:
            request=native.request_force_read(42)
            native.reconcile_force_read_requests(self.state)
            self.assertEqual(self.receipt(request)["result"],"FOREGROUND_CHANGED")
            scan.assert_not_called()

    def test_plain_unframed_code_never_executes(self):
        with mock.patch.object(native,"scan_foreground_action",
                               return_value=("print('not framed')","EXACT_ACTION_PACKET")),\
             mock.patch.object(native,"execute_with_stop") as execute:
            request=native.request_force_read(42)
            native.reconcile_force_read_requests(self.state)
            self.assertEqual(self.receipt(request)["result"],"REJECTED")
            execute.assert_not_called()

    def test_request_is_claimed_and_not_reprocessed_after_crash(self):
        with mock.patch.object(native,"scan_foreground_action",
                               return_value=(PACKET,"EXACT_ACTION_PACKET")),\
             mock.patch.object(native,"process_packet",side_effect=RuntimeError("forced crash")) as run:
            request=native.request_force_read(42)
            self.assertEqual(native.reconcile_force_read_requests(self.state),1)
            self.assertEqual(native.reconcile_force_read_requests(self.state),0)
            self.assertEqual(self.receipt(request)["result"],"REJECTED")
            run.assert_called_once()

    def test_button_wiring_and_receiver_have_unique_definitions(self):
        hud=(ROOT/"hud.py").read_text(encoding="utf-8")
        sender=(ROOT/"tools"/"Read-Foreground-Action.ps1").read_text(encoding="utf-8")
        native_source=(ROOT/"desktop_native_relay.py").read_text(encoding="utf-8")
        self.assertIn('text="FORCE READ"',hud)
        self.assertIn('force_read_btn.configure(command=force_read_selected)',hud)
        self.assertIn('native.request_force_read(hwnd)',hud)
        self.assertEqual(native_source.count("def request_force_read("),1)
        self.assertEqual(native_source.count("def reconcile_force_read_requests("),1)
        self.assertIn("process_packet(packet, state)",native_source)
        self.assertIn("IsPassword",sender)
        self.assertIn("GetForegroundWindow()",sender)
        self.assertIn("Courier-NativeEditor.ps1",sender)
        self.assertIn("[CourierNativeEditor]::ReadText",sender)
        self.assertIn("NATIVE_EDIT_WM_GETTEXT",sender)
        self.assertIn("VISIBLE_ACTION_PACKET_NOT_FOUND_NATIVE_",sender)
        gui=(ROOT/"tools"/"qualify_force_read_gui.py").read_text(encoding="utf-8")
        self.assertIn("PostMessageW",gui)
        self.assertIn("process.wait(timeout=7)",gui)
        self.assertIn("final-editor.txt",gui)
        self.assertNotIn("SendInput",sender)
        self.assertNotIn("SetForegroundWindow",sender)

    def test_preview_release_requires_qualification_and_preserves_auto_send_off(self):
        release=(ROOT/"tools"/"Run-PCE21-ForceRead-Live.cmd").read_text(encoding="utf-8")
        activation=(ROOT/"tools"/"Activate-ForceRead-PR35.ps1").read_text(encoding="utf-8")
        self.assertIn("Run-PCE21-ForceRead-Qual.cmd",release)
        qualifying=(ROOT/"tools"/"qualify_force_read_release.py").read_text(encoding="utf-8")
        self.assertIn("write_qualification_proof(ns.expected)",qualifying)
        self.assertIn("PROOF.unlink(missing_ok=True)",qualifying)
        self.assertIn("PCE21_FORCE_READ_GUI=PASS; CASES_PASSED=2/2",qualifying)
        self.assertIn("min_tests=677",qualifying)
        self.assertIn("BLOCKED_ACCEPTANCE_NO_RESTART",release)
        self.assertIn("Activate-ForceRead-PR35.ps1",release)
        self.assertIn("NOT_ISOLATED_PR35_WORKTREE",activation)
        self.assertIn("SOURCE_HEAD_MISMATCH",activation)
        self.assertIn("PCE21_QUALIFICATION_PROOF_MISSING_NO_RESTART",activation)
        self.assertIn("PCE21_QUALIFICATION_PROOF_EXPIRED_NO_RESTART",activation)
        self.assertIn("PCE21_QUALIFICATION_PROOF=CONSUMED",activation)
        self.assertNotIn("verify_universal_courier_release.py",activation)
        self.assertIn("NATIVE_COMMAND_INFLIGHT_REFUSE_RESTART",activation)
        self.assertIn("OLD_NATIVE_STOPPED=TRUE",activation)
        self.assertIn("NEW_NATIVE_SOURCE_HASH=",activation)
        self.assertIn("NEW_CANONICAL_HUD_COUNT=1",activation)
        self.assertIn("AUTO_SEND=OFF",activation)
        self.assertNotIn("[switch]$EnableAutoSend",activation)
        self.assertIn("PCE21_FORCE_READ_PREVIEW=ACTIVATED",activation)

    @unittest.skipUnless(os.name=="nt" and shutil.which("powershell.exe"),
                         "PowerShell AST parse requires Windows")
    def test_foreground_uia_scanner_powershell_ast(self):
        path=str(ROOT/"tools"/"Read-Foreground-Action.ps1").replace("'","''")
        command=("$t=$null;$e=$null;"
                 "[void][System.Management.Automation.Language.Parser]::"
                 "ParseFile('"+path+"',[ref]$t,[ref]$e);"
                 "if($e.Count){$e|ForEach-Object{Write-Output $_.Message};exit 1};"
                 "Write-Output 'PCE21_AST_OK'")
        p=subprocess.run(["powershell.exe","-NoProfile","-Command",command],
                         capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        self.assertIn("PCE21_AST_OK",p.stdout)


if __name__=="__main__":
    unittest.main()
