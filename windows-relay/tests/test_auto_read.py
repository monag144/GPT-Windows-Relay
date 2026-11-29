"""PCE22 AUTO READ: persistent opt-in, exactly-once, and independent output delivery."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import desktop_native_relay as native
import windows_relay as wr

ACTION_ID="PCE22-AUTO-READ-UNIT-001"
ACTION={
    "version":1,"platform":"windows","id":ACTION_ID,
    "session":"katana.native","action":"EXEC","shell":"python",
    "timeout":20,"command":"print('auto read unit canary')"
}
PACKET="[GPT_WINDOWS_ACTION]\n"+json.dumps(ACTION)+"\n[/GPT_WINDOWS_ACTION]"


class AutoReadTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="pce22-auto-read-test-")
        self.addCleanup(self.tmp.cleanup)
        home=Path(self.tmp.name)
        self.config=home/"desktop-control.json"
        self.config.write_text(json.dumps({
            "version":1,"armed":True,"off":False,
            "auto_send":False,"trust_visible_desktop_packets":False,
        }),encoding="utf-8")
        self.patches=(
            mock.patch.object(native,"CONFIG",self.config),
            mock.patch.object(native,"STATUS",home/"runtime-status.json"),
            mock.patch.object(native,"current_foreground_hwnd",return_value=39),
        )
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.state=wr.State(home/"state.json")
        self.expected_result={
            "version":1,"platform":"windows","id":ACTION_ID,
            "session":"katana.native","action":"EXEC","shell":"python",
            "status":"OK","exit_code":0,"cwd":str(home),
            "started_at":wr.now(),"finished_at":wr.now(),
            "duration_ms":1,"stdout":"auto read unit canary","stderr":""
        }

    def test_missing_configuration_flag_migrates_to_off_without_auto_send_change(self):
        config=native.configuration()
        self.assertIs(config["auto_read"],False)
        self.assertIs(config["auto_send"],False)
        with mock.patch.object(native,"scan_foreground_action") as scan:
            self.assertEqual(native.auto_read_foreground_once(self.state),"DISABLED")
        scan.assert_not_called()

    def test_auto_read_on_executes_once_and_never_turns_auto_send_on(self):
        native.update_control("auto-read-on")
        with mock.patch.object(native,"scan_foreground_action",
                               return_value=(PACKET,"EXACT_ACTION_PACKET")) as scan, \
             mock.patch.object(native,"execute_with_stop",
                               return_value=self.expected_result) as execute:
            self.assertEqual(native.auto_read_foreground_once(self.state),"EXECUTED")
            self.assertEqual(native.auto_read_foreground_once(self.state),"DUPLICATE_SUPPRESSED")
            self.assertEqual(self.state.outbound_lookup(ACTION_ID)["phase"],"READY")
            self.assertEqual(native.configuration()["auto_send"],False)
            self.assertTrue(native.configuration()["auto_read"])
            execute.assert_called_once()
            self.assertEqual(scan.call_count,2)

    def test_toggle_off_during_scan_prevents_execution(self):
        native.update_control("auto-read-on")
        def disable_during_scan(hwnd):
            native.update_control("auto-read-off")
            return PACKET,"EXACT_ACTION_PACKET"
        with mock.patch.object(native,"scan_foreground_action",
                               side_effect=disable_during_scan), \
             mock.patch.object(native,"execute_with_stop") as execute:
            self.assertEqual(native.auto_read_foreground_once(self.state),"FOREGROUND_CHANGED")
            execute.assert_not_called()
            self.assertIsNone(self.state.lookup(ACTION_ID))

    def test_foreground_change_during_scan_does_not_execute(self):
        native.update_control("auto-read-on")
        with mock.patch.object(native,"current_foreground_hwnd",
                               side_effect=[39,40]), \
             mock.patch.object(native,"scan_foreground_action",
                               return_value=(PACKET,"EXACT_ACTION_PACKET")), \
             mock.patch.object(native,"execute_with_stop") as execute:
            self.assertEqual(native.auto_read_foreground_once(self.state),"FOREGROUND_CHANGED")
            execute.assert_not_called()

    def test_unframed_content_rejected_without_execution(self):
        native.update_control("auto-read-on")
        with mock.patch.object(native,"scan_foreground_action",
                               return_value=("print('ordinary code')","EXACT_ACTION_PACKET")), \
             mock.patch.object(native,"execute_with_stop") as execute:
            self.assertEqual(native.auto_read_foreground_once(self.state),"REJECTED")
            execute.assert_not_called()

    def test_disarm_blocks_auto_read_while_auto_send_remains_off(self):
        native.update_control("auto-read-on")
        native.update_control("stop")
        with mock.patch.object(native,"scan_foreground_action") as scan:
            self.assertEqual(native.auto_read_foreground_once(self.state),"DISABLED")
        scan.assert_not_called()
        self.assertFalse(native.configuration()["auto_send"])

    def test_release_requires_real_auto_read_gui_smoke(self):
        release=(ROOT/"tools"/"qualify_auto_read_release.py").read_text(encoding="utf-8")
        self.assertIn("qualify_auto_read_gui.py",release)
        self.assertIn("PCE22_AUTO_READ_GUI=PASS; REAL_UI_CAPTURE=TRUE",release)
        self.assertIn("PCE21_FORCE_READ_GUI=PASS; CASES_PASSED=2/2",release)

    def test_successful_new_read_clears_old_sender_failure_status(self):
        native.update_control("auto-read-on")
        native.status_update(phase="DELIVERY_BLOCKED",
                             delivery_blocked=True,
                             last_delivery_error="FOREGROUND_INSERTION_NOT_VERIFIED")
        with mock.patch.object(native,"scan_foreground_action",
                               return_value=(PACKET,"EXACT_ACTION_PACKET")), \
             mock.patch.object(native,"execute_with_stop",
                               return_value=self.expected_result):
            self.assertEqual(native.auto_read_foreground_once(self.state),"EXECUTED")
        report=native.get_status()
        self.assertFalse(report["delivery_blocked"])
        self.assertIsNone(report["last_delivery_error"])
        self.assertEqual(report["last_action"],ACTION_ID)

    def test_fast_resume_reuses_existing_worktree_without_duplicate_tests(self):
        run=(ROOT/"tools"/"Run-PCE22-AutoRead-Resume.cmd").read_text(encoding="utf-8")
        activation=(ROOT/"tools"/"Activate-AutoRead-Fast-PR36.ps1").read_text(encoding="utf-8")
        self.assertIn("EXISTING_DIRECTORY_IS_NOT_A_GIT_WORKTREE",run)
        self.assertNotIn("git fetch",run)
        self.assertNotIn("git worktree add",run)
        self.assertIn("test_auto_read.py",run)
        self.assertIn("qualify_auto_read_gui.py",run)
        self.assertNotIn("Run-PCE22-AutoRead-Qual.cmd",run)
        self.assertIn("Activate-AutoRead-Fast-PR36.ps1",run)
        self.assertNotIn("qualification-pr36.json",activation)
        self.assertIn("SOURCE_HEAD_MISMATCH",activation)
        self.assertIn("NEW_NATIVE_SOURCE_HASH=",activation)
        self.assertIn("auto-read-off",activation)
        self.assertIn("auto-send-off",activation)
        self.assertIn("NATIVE_COMMAND_INFLIGHT_REFUSE_RESTART",activation)

    def test_hud_auto_read_is_stacked_above_auto_send(self):
        hud=(ROOT/"hud.py").read_text(encoding="utf-8")
        source=(ROOT/"desktop_native_relay.py").read_text(encoding="utf-8")
        self.assertLess(hud.index('auto_read_btn.pack(side="top"'),
                        hud.index('auto_send_btn.pack(side="top"'))
        self.assertIn("auto_read_btn.configure(command=toggle_auto_read)",hud)
        self.assertIn("'auto_read':bool(report.get('auto_read'))",hud)
        self.assertIn("def native_auto_read(enabled):",hud)
        self.assertIn('"auto-read-on", "auto-read-off"',source)
        self.assertIn("next_auto_read_probe = time.monotonic() + 4.0",source)
        self.assertEqual(source.count("def auto_read_foreground_once("),1)
        self.assertIn("process_packet(packet, state)",source)

if __name__=="__main__":
    unittest.main()
