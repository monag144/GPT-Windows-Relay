"""Qualification of strict frame comparison and one-click submission."""
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SENDER = ROOT / "tools" / "Send-Foreground-TextResult.ps1"
SOURCE = SENDER.read_text(encoding="utf-8")
PS = shutil.which("powershell.exe") or shutil.which("pwsh")

class SenderHotfixTests(unittest.TestCase):
    def test_chat_waits_for_complete_frame(self):
        loop = SOURCE.split("for($i=0;$i -lt 40;$i++){", 1)[1].split(
            "Write-Output 'SENDER_STAGE=TEXT_INSERTION_VERIFIED'", 1)[0]
        chat = loop.split("if($isChatComposer){", 1)[1].split(
            "if(Test-EditorContainsMarker", 1)[0]
        self.assertIn("Test-ExactOwnDraft", chat)
        self.assertIn("continue", chat)
        self.assertIn("CHAT_SEND_PENDING", loop)

    def test_rich_chat_transport_flattened(self):
        self.assertIn("if($isChatComposer -or [string]", SOURCE)
        self.assertIn("$inputText=$inputText -replace '[\\r\\n]+',' '", SOURCE)

    def test_post_click_does_not_retry_or_abort_on_first_clear(self):
        recovery = SOURCE.split("function Recover-ExistingChatDraft(", 1)[1].split(
            "$script:autoFocused=$false", 1)[0]
        self.assertIn("for($attempt=1;$attempt -le 1;$attempt++)", recovery)
        self.assertEqual(recovery.count("Invoke-ExistingDraftSubmit $target $send"), 1)
        poll = recovery.split("for($tick=0;$tick -lt 45;$tick++){", 1)[1].split(
            "if($draftCleared){", 1)[0]
        self.assertIn("Test-ConversationReceiptNotComposer", poll)
        self.assertNotIn("HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND", poll)
        self.assertNotIn("TypeEnter", SOURCE)

    def test_click_latch_precedes_recovery_mouse_down(self):
        helper = SOURCE.split("function Invoke-ExistingDraftSubmit(", 1)[1].split(
            "function Recover-ExistingChatDraft(", 1)[0]
        self.assertLess(helper.index("$script:submitStarted=$true"),
                        helper.index("::mouse_event([uint32]2"))
        catch = SOURCE.split("Write-Output ('HEARTBEAT_ERROR='+$reason)", 1)[1]
        self.assertLess(catch.index("if($submitStarted)"), catch.index("if(-not $inputStarted)"))

    @unittest.skipUnless(PS, "PowerShell required")
    def test_comparator_and_parser(self):
        code = r"""
$ErrorActionPreference='Stop'
$tokens=$null; $errors=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile(
    '__SENDER__',[ref]$tokens,[ref]$errors)
if($errors.Count -ne 0){throw ($errors | Out-String)}
foreach($name in @('Test-EmptyOrPlaceholder','ConvertTo-CourierFrameComparison','ConvertTo-CourierChatTransport','Get-CourierDraftState')){
    $node=$ast.Find({param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name},$true)
    if($null -eq $node){throw ('Missing '+$name)}
    . ([scriptblock]::Create($node.Extent.Text))
}
$wire='[GPT_WINDOWS_RESULT] {"id":"canary","stdout":"a  b","n":12} [/GPT_WINDOWS_RESULT]'
$wrapped='[GPT_WINDOWS_RESULT] { "id" : "canary", "stdout" : "a  b", "n":12 } [/GPT_WINDOWS_RESULT]'
$expected=ConvertTo-CourierFrameComparison $wire
if([string]::IsNullOrEmpty($expected)){throw 'empty expected'}
if((Get-CourierDraftState $expected @('',$wrapped)) -cne 'MATCH'){throw 'format/empty peer rejected'}
if((Get-CourierDraftState $expected @($wire,$wire.Replace('a  b','a b'))) -cne 'CONFLICT'){throw 'conflict accepted'}
if((Get-CourierDraftState $expected @($wire.Replace('a  b','a b'))) -cne 'MISMATCH'){throw 'changed string accepted'}
if((Get-CourierDraftState $expected @($wire.Replace('12','1 2'))) -cne 'MISMATCH'){throw 'split numeric token accepted'}
if((Get-CourierDraftState $expected @('human draft '+$wire)) -cne 'MISMATCH'){throw 'mixed draft accepted'}
if((Get-CourierDraftState $expected @($wire.Replace('[/GPT_WINDOWS_RESULT]',''))) -cne 'MISMATCH'){throw 'partial frame accepted'}
if((Get-CourierDraftState $expected @('','')) -cne 'NO_READ'){throw 'empty read accepted'}
$rich='[GPT_WINDOWS_RESULT] {"id":"canary","stdout":"a  b '+[char]0x00e9+' '+[char]0x00a0+'","n":12} [/GPT_WINDOWS_RESULT]'
$richExpected=ConvertTo-CourierFrameComparison $rich
$transport=ConvertTo-CourierChatTransport $rich
if($transport -match '[^\x20-\x7e]'){throw 'non-ASCII transport'}
if(-not $transport.Contains('a\u0020\u0020b')){throw 'spaces not escaped'}
if((Get-CourierDraftState $richExpected @($transport,"`n")) -cne 'MATCH'){throw 'ASCII frame or empty provider rejected'}
$formatted=$transport.Replace('{"id"',('{'+[char]0x00a0+'"id"'))
if((Get-CourierDraftState $richExpected @($formatted)) -cne 'MATCH'){throw 'UIA structural space rejected'}
if((Get-CourierDraftState $richExpected @($transport.Replace('\u0020\u0020','\u0020'))) -cne 'MISMATCH'){throw 'changed escaped string accepted'}
if((Get-CourierDraftState $richExpected @($transport.Replace('\u00a0','\u0020'))) -cne 'MISMATCH'){throw 'NBSP data silently changed'}
$body=$transport.Substring('[GPT_WINDOWS_RESULT]'.Length)
$body=$body.Substring(0,$body.LastIndexOf('[/GPT_WINDOWS_RESULT]'))
$parsed=$body | ConvertFrom-Json
if($parsed.stdout -cne ('a  b '+[char]0x00e9+' '+[char]0x00a0)){throw 'transport changed payload'}
'EXACT_COMPARATOR=PASS'
""".replace("__SENDER__", str(SENDER).replace("'", "''"))
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("EXACT_COMPARATOR=PASS", result.stdout)

if __name__ == "__main__":
    unittest.main()
