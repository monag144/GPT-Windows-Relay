"""Canonical operator FORCE READ: native singleton, UIA receipt and no replay."""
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
            "trust_visible_desktop_packets":True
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

    def test_retained_outbound_blocks_replay_after_processed_cache_pruned(self):
        action=wr.extract(PACKET)
        with mock.patch.object(native,"execute_with_stop",return_value=self.expected_result) as execute:
            native.process_packet(PACKET,self.state)
            self.state.data["processed"].pop(ACTION_ID)
            self.state.save()
            restarted=wr.State(self.state.path)
            self.assertIsNone(restarted.lookup(ACTION_ID))
            self.assertEqual(native.action_replay_status(restarted,action),"DUPLICATE_SUPPRESSED")
            native.process_packet(PACKET,restarted)
            with mock.patch.object(native,"scan_foreground_action",return_value=(PACKET,"EXACT_ACTION_PACKET")):
                rid=native.request_force_read(42)
                native.reconcile_force_read_requests(restarted)
                self.assertEqual(self.receipt(rid)["result"],"DUPLICATE_SUPPRESSED")
            execute.assert_called_once()

    def test_saved_result_blocks_replay_even_without_recent_or_outbound_record(self):
        wr.save_full_result(self.state,self.expected_result)
        restarted=wr.State(self.state.path)
        self.assertEqual(native.action_replay_status(restarted,wr.extract(PACKET)),"ALREADY_EXECUTED")
        with mock.patch.object(native,"execute_with_stop") as execute:
            native.process_packet(PACKET,restarted)
            execute.assert_not_called()

    def test_new_action_id_is_not_blocked_by_previous_command_text(self):
        action=wr.extract(PACKET)
        self.state.reserve(action)
        changed=json.loads(PACKET.split("\n")[1])
        changed["id"]="PCE21-MANUAL-READ-CANARY-NEW"
        new_packet="[GPT_WINDOWS_ACTION]\n"+json.dumps(changed)+"\n[/GPT_WINDOWS_ACTION]"
        self.assertIsNone(native.action_replay_status(self.state,wr.extract(new_packet)))

    def test_auto_read_switch_preserves_existing_auto_send_and_arm_policy(self):
        self.assertTrue(native.configuration().get("auto_read",True))
        native.update_control("auto-read-off")
        self.assertFalse(native.configuration()["auto_read"])
        self.assertFalse(native.configuration()["auto_send"])
        self.assertTrue(native.configuration()["armed"])
        native.update_control("auto-read-on")
        self.assertTrue(native.configuration()["auto_read"])

    def test_single_pass_retains_original_parser_and_baseline(self):
        scanner=(ROOT/"tools"/"Watch-ChatGPT-ActionCandidates.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$SinglePass",scanner)
        self.assertIn("if($SinglePass){break}",scanner)
        self.assertIn("Test-RelayCandidate",scanner)
        source=(ROOT/"desktop_native_relay.py").read_text(encoding="utf-8")
        self.assertIn('"-SinglePass", "-EmitPackets"',source)
        self.assertIn("NATIVE_BASELINE_COMMANDS_SUPPRESSED",source)
        self.assertIn("state.reserve(action)",source)
        self.assertIn('next_submit_only_probe = time.monotonic() + 5.0',source)
        self.assertIn('FOREGROUND_DELIVERY_INTERVAL = 1.0',source)

if __name__=="__main__":
    unittest.main()
