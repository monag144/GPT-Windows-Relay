"""PCE18 native follower regression contracts; live UIA acceptance is separate."""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLLOW = ROOT / "tools" / "Follow-ChatGPT-DesktopGeneration.ps1"
SOURCE = FOLLOW.read_text(encoding="utf-8")
RUNNER = (ROOT / "desktop_native_relay.py").read_text(encoding="utf-8")
PS = shutil.which("powershell.exe") or shutil.which("pwsh")


class NativeSmartScrollTests(unittest.TestCase):
    def test_generation_follows_until_final_pass(self):
        self.assertIn("$active -or ($previousHwnd -eq $chat.hwnd", SOURCE)
        self.assertIn("$previous=if($pass.active){$pass.hwnd}else{[IntPtr]::Zero}", SOURCE)
        self.assertIn("Start-Sleep -Milliseconds $IntervalMilliseconds", SOURCE)
        self.assertNotIn("WatchSeconds", SOURCE)

    def test_foreground_and_stop_policy_checked_before_ui_actions(self):
        self.assertIn("ProcessName -ine 'ChatGPT'", SOURCE)
        self.assertIn("$cfg.auto_read -ne $false", SOURCE)
        self.assertIn("(Test-SameForeground $chat)", SOURCE)
        self.assertIn("$controls.bottom.Count -eq 1", SOURCE)
        self.assertIn("$eligible.Count -eq 1", SOURCE)
        self.assertIn("$invoke.Invoke()", SOURCE)
        self.assertIn("$scroll.SetScrollPercent(-1,100)", SOURCE)
        for forbidden in ("SetForegroundWindow", "SendKeys", "mouse_event", "SetFocus()", "Get-Clipboard"):
            self.assertNotIn(forbidden, SOURCE)

    def test_worker_independent_and_owner_bound(self):
        self.assertIn("def launch_smart_scroll():", RUNNER)
        self.assertIn("subprocess.Popen(", RUNNER)
        self.assertIn('"1200"', RUNNER)
        self.assertIn("smart_scroll_process.poll() is not None", RUNNER)
        self.assertIn("smart_scroll_process.terminate()", RUNNER)
        self.assertIn("while(-not $owner.HasExited)", SOURCE)
        compile(RUNNER, str(ROOT / "desktop_native_relay.py"), "exec")

    @unittest.skipUnless(PS, "PowerShell required")
    def test_powershell_parser(self):
        path = str(FOLLOW).replace("'", "''")
        code = ("$tokens=$null;$errors=$null;"
                "[void][System.Management.Automation.Language.Parser]::ParseFile('"
                + path + "',[ref]$tokens,[ref]$errors);"
                "if($errors.Count){throw ($errors | Out-String)}")
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
