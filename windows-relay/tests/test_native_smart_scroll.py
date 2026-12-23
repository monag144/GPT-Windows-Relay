"""PCE18 native follower regression contracts; live UIA acceptance is separate."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FOLLOW = ROOT / "tools" / "Follow-ChatGPT-DesktopGeneration.ps1"
SOURCE = FOLLOW.read_text(encoding="utf-8")
RUNNER = (ROOT / "desktop_native_relay.py").read_text(encoding="utf-8")
PS = shutil.which("powershell.exe") or shutil.which("pwsh")


class NativeSmartScrollTests(unittest.TestCase):
    def test_generation_follows_until_final_pass(self):
        self.assertIn("$active -or $activity.changed -or $now -lt $script:followUntil", SOURCE)
        self.assertIn("Test-TranscriptActivity $chat", SOURCE)
        self.assertIn("AddMilliseconds(2400)", SOURCE)
        self.assertIn("COMMAND_COMPLETE", SOURCE)
        self.assertIn("COMMAND_FOLLOW_STOPPED", SOURCE)
        self.assertIn("Test-NewAcceptedCommand", SOURCE)
        self.assertIn("$cfg.smart_scroll -ne $false", SOURCE)
        self.assertNotIn("$controls.bottom.Count -gt 0", SOURCE)
        self.assertIn("smart-scroll-status.json", SOURCE)
        self.assertIn("$previous=if($pass.active){$pass.hwnd}else{[IntPtr]::Zero}", SOURCE)
        self.assertIn("Start-Sleep -Milliseconds $IntervalMilliseconds", SOURCE)
        self.assertNotIn("WatchSeconds", SOURCE)

    def test_foreground_and_stop_policy_checked_before_ui_actions(self):
        # Follows any chat-capable foreground app, never a shell or terminal.
        self.assertIn("-not (Test-ChatAppProcessName $proc.ProcessName)", SOURCE)
        self.assertNotIn("ProcessName -ine 'ChatGPT'", SOURCE)
        self.assertIn("$cfg.auto_read -ne $false", SOURCE)
        self.assertIn("$runtime.phase -eq 'DELIVERING'", SOURCE)
        self.assertIn("$runtime.delivery_active -eq $true", SOURCE)
        self.assertIn("$null -eq $runtime.delivery_active", SOURCE)
        self.assertIn("function Select-TranscriptTail", SOURCE)
        self.assertIn("tail_candidates=$script:tailCandidateCount", SOURCE)
        self.assertIn("tail_mode=$script:tailReadMode", SOURCE)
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

    def test_persistent_toggle_is_independent_of_read_and_send(self):
        hud=(ROOT/"hud.py").read_text(encoding="utf-8")
        self.assertIn("smart_scroll_btn.pack",hud)
        self.assertIn("command=toggle_smart_scroll",hud)
        self.assertIn("Scroll: ON",hud)
        self.assertIn("Scroll: OFF",hud)
        self.assertIn('control["smart_scroll"] = True',RUNNER)
        self.assertIn('control["smart_scroll"] = False',RUNNER)
        self.assertIn("scroll_command_token=uuid.uuid4().hex",RUNNER)
        paused=SOURCE.split("# Consume a command accepted during a delivery pause now,",1)[1]
        self.assertIn("if(Test-NewAcceptedCommand)",paused)
        self.assertIn("$script:lastGenerating=$false",paused)
        compile(hud,str(ROOT/"hud.py"),"exec")

    @unittest.skipUnless(PS, "PowerShell required")
    def test_generation_state_machine(self):
        code = r"""
$ErrorActionPreference='Stop'
$tokens=$null;$errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile('__FOLLOW__',[ref]$tokens,[ref]$errors)
if($errors.Count){throw ($errors | Out-String)}
foreach($name in @('Invoke-FollowPass','Reset-FollowActivity','Get-AppendedTranscriptText','Select-TranscriptTail')){
    $node=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name},$true)
    . ([scriptblock]::Create($node.Extent.Text))
}
$script:window=[IntPtr]42
$script:generating=0
$script:arrow=1
$script:changed=$false
$script:completed=$false
$script:accepted=$false
$script:actions=0
Reset-FollowActivity
function Get-ForegroundChat {
    if($script:window -eq [IntPtr]::Zero){return $null}
    return @{hwnd=$script:window}
}
function Get-VisibleChatControls($chat){
    return @{generation=@(1..$script:generating | Where-Object {$_ -gt 0 -and $_ -le $script:generating});bottom=@(1..$script:arrow | Where-Object {$_ -gt 0 -and $_ -le $script:arrow})}
}
function Test-TranscriptActivity($chat){
    $script:lastTailHwnd=$chat.hwnd
    return @{changed=$script:changed;completed=$script:completed}
}
function Test-NewAcceptedCommand {return $script:accepted}
function Invoke-VerifiedBottom($chat,$controls){
    $script:actions++
    return 'BOTTOM_BUTTON'
}
$p=Invoke-FollowPass ([IntPtr]::Zero)
if($script:actions -ne 0){throw 'idle arrow stole manual scrolling'}
$script:generating=1
$p=Invoke-FollowPass ([IntPtr]::Zero)
if(-not $p.active -or $script:actions -ne 1){throw 'generation did not follow'}
$script:completed=$true
$p=Invoke-FollowPass $p.hwnd
if($p.action -ne 'COMMAND_COMPLETE' -or $script:actions -ne 2){throw 'missing final command pass'}
$script:completed=$false
$script:changed=$true
$p=Invoke-FollowPass $p.hwnd
if($script:actions -ne 2){throw 'continued scrolling after complete command'}
$script:generating=0
$script:changed=$false
$p=Invoke-FollowPass $p.hwnd
if($script:actions -ne 2){throw 'idle scroll after command'}
$script:generating=1
$p=Invoke-FollowPass $p.hwnd
if($script:actions -ne 3){throw 'next generation did not rearm'}
$script:accepted=$true
$p=Invoke-FollowPass $p.hwnd
if($script:actions -ne 4 -or $p.action -ne 'COMMAND_COMPLETE'){throw 'scanner stop signal ignored'}
$script:accepted=$false
$script:generating=0
$p=Invoke-FollowPass $p.hwnd
$script:quietUntil=[DateTime]::MinValue
$p=Invoke-FollowPass $p.hwnd
$script:changed=$true
$p=Invoke-FollowPass $p.hwnd
if($script:actions -ne 5){throw 'append-only generation fallback did not rearm'}
$script:changed=$false
$script:followUntil=[DateTime]::MinValue
$p=Invoke-FollowPass $p.hwnd
if($script:actions -ne 5){throw 'idle arrow prolonged follow'}
$script:window=[IntPtr]::Zero
$p=Invoke-FollowPass ([IntPtr]42)
if($script:actions -ne 5){throw 'background app scrolled'}
$script:window=[IntPtr]42
$script:generating=1
$p=Invoke-FollowPass ([IntPtr]::Zero) -Inspect
if($script:actions -ne 5 -or -not $p.active){throw 'probe was not read-only'}
if((Get-AppendedTranscriptText 'old' 'old plus') -cne ' plus'){throw 'append missing'}
if((Get-AppendedTranscriptText 'old' 'different document') -cne ''){throw 'navigation mistaken for generation'}
$anchor='abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ!?'
if((Get-AppendedTranscriptText ('old'+$anchor) ($anchor+' new')) -cne ' new'){throw 'sliding tail append missing'}
if((Get-AppendedTranscriptText "existing text`n" "existing text added`n") -cne ' added'){throw 'paragraph sentinel blocked appended text'}
$one=@{text='conversation transcript';rank=0}
$two=@{text='conversation transcript';rank=0}
$short=@{text='short';rank=1}
if((Select-TranscriptTail @($one,$two,$short)) -cne $one.text){throw 'duplicate document providers blocked transcript'}
$conflict=@{text=('x' * $one.text.Length);rank=0}
if((Select-TranscriptTail @($one,$conflict)) -cne ''){throw 'conflicting equal-length providers accepted'}
$preferred=@{text=$one.text;rank=1}
if((Select-TranscriptTail @($conflict,$preferred)) -cne $preferred.text){throw 'read-only tie preference failed'}
'SCROLL_STATE_MACHINE=PASS'
""".replace("__FOLLOW__", str(FOLLOW).replace("'", "''"))
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("SCROLL_STATE_MACHINE=PASS", result.stdout)

    @unittest.skipUnless(PS, "PowerShell required")
    def test_status_replaces_existing_file_retries_and_heartbeats(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = r"""
$ErrorActionPreference='Stop'
$tokens=$null;$errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile('__FOLLOW__',[ref]$tokens,[ref]$errors)
if($errors.Count){throw ($errors | Out-String)}
$node=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Write-FollowDiagnostic'},$true)
. ([scriptblock]::Create($node.Extent.Text))
$scrollStatusPath=Join-Path '__TMP__' 'status.json'
$OwnerPid=123
$script:lastScrollDiagnostic=''
$script:lastScrollWrite=[DateTime]::MinValue
$script:scrollPassCount=0
$script:tailReadMode='TRANSCRIPT_READ'
$script:tailCandidateCount=1
$script:lastTail='synthetic transcript'
# Existing status from a previous worker.
[IO.File]::WriteAllText($scrollStatusPath,'{"action":"NO_FOREGROUND_CHAT"}')
$p=@{action='IDLE';generation=0;bottom=1;active=$false}
Write-FollowDiagnostic $p
$a=Get-Content -LiteralPath $scrollStatusPath -Raw | ConvertFrom-Json
if($a.action -ne 'IDLE' -or $a.worker_pid -ne $PID -or $a.owner_pid -ne 123){throw 'existing status not replaced'}
$script:lastScrollWrite=[DateTime]::UtcNow.AddSeconds(-6)
Write-FollowDiagnostic $p
$b=Get-Content -LiteralPath $scrollStatusPath -Raw | ConvertFrom-Json
if($b.pass_count -le $a.pass_count){throw 'steady-state heartbeat did not advance'}
# Cause a temporary publication failure without modifying a real relay.
$held=[IO.File]::Open($scrollStatusPath,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None)
try{
    $p.action='BOTTOM_BUTTON'
    Write-FollowDiagnostic $p
    if($script:lastScrollDiagnostic -match '^BOTTOM_BUTTON:'){throw 'failed write cached as successful'}
}finally{$held.Dispose()}
Write-FollowDiagnostic $p
$c=Get-Content -LiteralPath $scrollStatusPath -Raw | ConvertFrom-Json
if($c.action -ne 'BOTTOM_BUTTON'){throw 'publication did not recover'}
'SCROLL_STATUS_PUBLICATION=PASS'
""".replace("__FOLLOW__", str(FOLLOW).replace("'", "''")).replace(
                "__TMP__", str(tmp).replace("'", "''"))
            result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", code],
                                    capture_output=True, text=True, timeout=25)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("SCROLL_STATUS_PUBLICATION=PASS", result.stdout)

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
