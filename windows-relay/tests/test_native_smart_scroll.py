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
        self.assertIn("$active -or ($previousHwnd -eq $chat.hwnd)", SOURCE)
        self.assertIn("$controls.bottom.Count -gt 0", SOURCE)
        self.assertIn("Test-TranscriptActivity $chat", SOURCE)
        self.assertIn("AddSeconds(8)", SOURCE)
        self.assertIn("smart-scroll-status.json", SOURCE)
        self.assertIn("$previous=if($pass.active){$pass.hwnd}else{[IntPtr]::Zero}", SOURCE)
        self.assertIn("Start-Sleep -Milliseconds $IntervalMilliseconds", SOURCE)
        self.assertNotIn("WatchSeconds", SOURCE)

    def test_foreground_and_stop_policy_checked_before_ui_actions(self):
        self.assertIn("ProcessName -ine 'ChatGPT'", SOURCE)
        self.assertIn("$cfg.auto_read -ne $false", SOURCE)
        self.assertIn("$runtime.phase -eq 'DELIVERING'", SOURCE)
        self.assertIn("$runtime.delivery_active -eq $true", SOURCE)
        self.assertIn("(Test-SameForeground $chat)", SOURCE)
        self.assertIn("$controls.bottom.Count -eq 1", SOURCE)
        self.assertIn("$eligible.Count -eq 1", SOURCE)
        self.assertIn("$invoke.Invoke()", SOURCE)
        self.assertIn("$scroll.SetScrollPercent(-1,100)", SOURCE)
        self.assertIn("$tail.ScrollIntoView($false)", SOURCE)
        self.assertIn("$controls.generation.Count -gt 0", SOURCE)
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
    def test_generation_state_machine(self):
        code = r"""
$ErrorActionPreference='Stop'
$tokens=$null;$errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile('__FOLLOW__',[ref]$tokens,[ref]$errors)
if($errors.Count){throw ($errors | Out-String)}
$node=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Invoke-FollowPass'},$true)
. ([scriptblock]::Create($node.Extent.Text))
$script:window=[IntPtr]42
$script:generating=1
$script:arrow=1
$script:changed=$false
$script:lastTailHwnd=[IntPtr]42
$script:followUntil=[DateTime]::MinValue
$script:actions=0
function Get-ForegroundChat {
    if($script:window -eq [IntPtr]::Zero){return $null}
    return @{hwnd=$script:window}
}
function Get-VisibleChatControls($chat){
    return @{generation=@(1..$script:generating | Where-Object {$_ -gt 0 -and $_ -le $script:generating});bottom=@(1..$script:arrow | Where-Object {$_ -gt 0 -and $_ -le $script:arrow})}
}
function Test-TranscriptActivity($chat){return $script:changed}
function Invoke-VerifiedBottom($chat,$controls){
    $script:actions++
    return 'BOTTOM_BUTTON'
}
$p=Invoke-FollowPass ([IntPtr]::Zero)
if(-not $p.active -or $script:actions -ne 1){throw 'generation did not follow'}
$script:generating=2
$p=Invoke-FollowPass $p.hwnd
if(-not $p.active -or $script:actions -ne 2){throw 'generation with multiple controls did not follow'}
$script:generating=0
$p=Invoke-FollowPass $p.hwnd
if($p.active -or $script:actions -ne 3){throw 'final pass missing'}
$p=Invoke-FollowPass ([IntPtr]::Zero)
if($script:actions -ne 4){throw 'visible bottom arrow was ignored without stop control'}
$script:arrow=0
$script:followUntil=[DateTime]::MinValue
$p=Invoke-FollowPass ([IntPtr]::Zero)
if($script:actions -ne 4){throw 'idle chat without arrow scrolled'}
$script:changed=$true
$p=Invoke-FollowPass ([IntPtr]::Zero)
if($script:actions -ne 5){throw 'streaming text without controls was ignored'}
$script:changed=$false
$p=Invoke-FollowPass ([IntPtr]::Zero)
if($script:actions -ne 6){throw 'tail settling window was not followed'}
$script:window=[IntPtr]::Zero
$p=Invoke-FollowPass ([IntPtr]42)
if($script:actions -ne 6){throw 'background app scrolled'}
$script:window=[IntPtr]42
$script:generating=1
$p=Invoke-FollowPass ([IntPtr]::Zero) -Inspect
if($script:actions -ne 6 -or -not $p.active){throw 'probe was not read-only'}
'SCROLL_STATE_MACHINE=PASS'
""".replace("__FOLLOW__", str(FOLLOW).replace("'", "''"))
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("SCROLL_STATE_MACHINE=PASS", result.stdout)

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
