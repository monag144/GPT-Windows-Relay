import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import desktop_native_relay as native

ROOT = Path(__file__).resolve().parents[1]
PACKET = ('[Windows_Command]\n{"version":1,"platform":"windows","id":"%s","session":"s",'
          '"action":"EXEC","shell":"cmd","command":"echo ok"}\n[/Windows_Command]')


class ForegroundSwitchBaselineTests(unittest.TestCase):
    def test_first_window_is_not_a_switch(self):
        seen=set()
        self.assertFalse(native.foreground_change_rebaselines(None, 100, [("a", "x")], seen))
        self.assertEqual(seen, set())

    def test_same_window_does_not_rebaseline(self):
        seen=set()
        self.assertFalse(native.foreground_change_rebaselines(100, 100, [("a", "x")], seen))
        self.assertEqual(seen, set())

    def test_packet_visible_when_switching_window_is_marked_seen_not_run(self):
        seen=set()
        visible=[("old-1", "x"), ("old-2", "y")]
        self.assertTrue(native.foreground_change_rebaselines(100, 200, visible, seen))
        self.assertEqual(seen, {"old-1", "old-2"})

    def test_new_packet_in_same_window_still_runs(self):
        seen=set()
        native.foreground_change_rebaselines(100, 200, [("old-1", "x")], seen)
        # Same window afterwards: a fresh packet is not in `seen` and is processed.
        self.assertFalse(native.foreground_change_rebaselines(200, 200, [("old-1", "x"), ("new-1", "y")], seen))
        self.assertNotIn("new-1", seen)

    def test_read_scan_with_window_returns_handle_and_candidates(self):
        packet = PACKET % "tag-switch-001"
        import base64
        encoded = base64.b64encode(packet.encode()).decode()
        output = ("FOREGROUND_APP_FOUND=True\nDOCUMENT_READS=1\nFOREGROUND_WINDOW_HANDLE=4242\n"
                  "CANDIDATE_ID=tag-switch-001\nCANDIDATE_PACKET_B64=" + encoded)
        with patch.object(native.shutil, "which", return_value="powershell.exe"), \
             patch.object(native.subprocess, "run", return_value=SimpleNamespace(stdout=output, returncode=0)):
            items, handle = native.read_scan_with_window(require_app=True)
        self.assertEqual(handle, 4242)
        self.assertEqual([aid for aid, _ in items], ["tag-switch-001"])

    def test_read_scan_keeps_its_return_type(self):
        output = "FOREGROUND_APP_FOUND=True\nDOCUMENT_READS=1\nFOREGROUND_WINDOW_HANDLE=7\n"
        with patch.object(native.shutil, "which", return_value="powershell.exe"), \
             patch.object(native.subprocess, "run", return_value=SimpleNamespace(stdout=output, returncode=0)):
            self.assertEqual(native.read_scan(require_app=True), [])

    def test_scanner_reports_its_window_handle(self):
        source = (ROOT / "tools" / "Watch-ChatGPT-ActionCandidates.ps1").read_text(encoding="utf-8")
        self.assertIn("FOREGROUND_WINDOW_HANDLE=", source)
        self.assertIn("NativeWindowHandle", source)

    def test_scanner_and_sender_exclude_the_same_process_names(self):
        import re
        scan = (ROOT / "tools" / "Watch-ChatGPT-ActionCandidates.ps1").read_text(encoding="utf-8")
        send = (ROOT / "tools" / "Send-Foreground-TextResult.ps1").read_text(encoding="utf-8")
        scanner_list = re.search(r"Find-ForegroundCommandWindow \{.*?-match '\^\((?P<l>[^)]*)\)\$'", scan, re.S).group("l")
        sender_list = re.search(r"function Test-ChatAppProcessName.*?-notmatch '\^\(\?i:(?P<l>[^)]*)\)\$'", send, re.S).group("l")
        norm = lambda s: {x.replace("\\", "").lower() for x in s.split("|")}
        self.assertEqual(norm(scanner_list), norm(sender_list))
        for name in ("openconsole", "notepad", "mintty", "windowsterminal"):
            self.assertIn(name, norm(scanner_list))

    def test_not_ready_read_does_not_reset_the_baseline(self):
        source = (ROOT / "desktop_native_relay.py").read_text(encoding="utf-8")
        handler = source.split('if str(exc) in {"NATIVE_FOREGROUND_APP_NOT_READY"', 1)[1].split("pending_phase =", 1)[0]
        self.assertNotIn("baseline_ready = False", handler)

    def test_runner_rebaselines_before_processing_new_packets(self):
        source = (ROOT / "desktop_native_relay.py").read_text(encoding="utf-8")
        switch = source.index("foreground_change_rebaselines(\n")
        process = source.index('runner_stage = "PROCESSING_NEW_INSTRUCTIONS"')
        self.assertLess(switch, process)
        self.assertIn("NATIVE_FOREGROUND_CHANGED_BASELINE=", source)


if __name__ == "__main__":
    unittest.main()
