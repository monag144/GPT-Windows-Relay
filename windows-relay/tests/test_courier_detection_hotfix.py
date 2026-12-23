"""Isolated detection and no-target retry contracts; no live UI or commands."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import desktop_native_relay as native


class CourierDetectionHotfixTests(unittest.TestCase):
    def test_scanner_does_not_open_console_or_prompt(self):
        response=SimpleNamespace(returncode=0,stdout="CHATGPT_APP_FOUND=True\nDOCUMENT_READS=1\n",stderr="")
        with mock.patch.object(native.shutil,"which",return_value="powershell.exe"), \
             mock.patch.object(native.subprocess,"CREATE_NO_WINDOW",0x08000000,create=True), \
             mock.patch.object(native.subprocess,"run",return_value=response) as run:
            self.assertEqual(native.read_scan(require_app=True),[])
        self.assertIn("-NonInteractive",run.call_args.args[0])
        self.assertEqual(run.call_args.kwargs["creationflags"],0x08000000)

    def test_failed_document_read_is_not_accepted_as_baseline(self):
        response=SimpleNamespace(returncode=0,stdout="CHATGPT_APP_FOUND=True\nDOCUMENT_READS=0\n",stderr="")
        with mock.patch.object(native.shutil,"which",return_value="powershell.exe"), \
             mock.patch.object(native.subprocess,"run",return_value=response):
            with self.assertRaisesRegex(RuntimeError,"NATIVE_FOREGROUND_APP_NOT_READY"):
                native.read_scan(require_app=True)
        scanner=(ROOT/"tools"/"Watch-ChatGPT-ActionCandidates.ps1").read_text(encoding="utf-8")
        self.assertLess(scanner.index("$value=[string]$tp.DocumentRange.GetText(-1)"),
                        scanner.index("$counts.documents++"))

    def test_no_target_is_throttled_but_focus_change_wakes_sender(self):
        self.assertFalse(native.foreground_probe_due(10,13,42,42))
        self.assertTrue(native.foreground_probe_due(10,13,42,43))
        self.assertTrue(native.foreground_probe_due(13,13,42,42))
        self.assertFalse(native.foreground_probe_due(10,13,None,43))

    def test_only_verified_no_target_gets_longer_retry_delay(self):
        self.assertEqual(native.foreground_probe_delay(
            {"phase":"READY","last_deferral":"AWAITING_FOREGROUND_TEXT_FIELD"}),3.0)
        for phase in ("SUBMITTED","SUBMIT_UNCERTAIN","SEND_PENDING","PRE_SUBMIT_FAILED"):
            self.assertEqual(native.foreground_probe_delay(
                {"phase":phase,"last_deferral":"AWAITING_FOREGROUND_TEXT_FIELD"}),1.0)
        self.assertEqual(native.foreground_probe_delay(None),1.0)

    def test_ambiguous_submit_not_selected_by_scheduler(self):
        source=(ROOT/"desktop_native_relay.py").read_text(encoding="utf-8")
        self.assertIn('if (state.outbound_lookup(aid) or {}).get("phase") == "SEND_PENDING"',source)
        self.assertIn("state.reserve(action)",source)


if __name__=="__main__":
    unittest.main()
