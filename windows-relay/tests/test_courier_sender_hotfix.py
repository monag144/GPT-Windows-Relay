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
    def test_fresh_chat_uses_owned_input_and_send_transition(self):
        loop = SOURCE.split("for($i=0;$i -lt 40;$i++){", 1)[1].split(
            "Write-Output 'SENDER_STAGE=TEXT_INSERTION_VERIFIED'", 1)[0]
        chat = loop.split("if($isChatComposer){", 1)[1].split(
            "if(Test-EditorContainsMarker", 1)[0]
        fresh=chat.split("if($freshChatInput){",1)[1].split("if(Test-ExactOwnDraft",1)[0]
        self.assertIn("Assert-CurrentTarget $target",fresh)
        self.assertIn("$null -eq $sendBefore",fresh)
        self.assertIn("$null -ne $send",fresh)
        self.assertIn("EDITOR_SEND_ENABLEMENT_VERIFIED",fresh)
        self.assertNotIn("Test-ExactOwnDraft",fresh)
        self.assertIn("continue", chat)
        self.assertIn("CHAT_SEND_PENDING", loop)

    def test_one_complete_owned_frame_does_not_require_provider_consensus(self):
        verify=SOURCE.split("function Test-ExactOwnDraft(",1)[1].split(
            "function Test-ChatGPTSubmissionTarget(",1)[0]
        self.assertIn("Get-CourierSubmissionState $expected $reads $NativeActionId $marker",verify)
        self.assertIn("'MATCH','RECEIPT_BOUND_FRAME'",verify)
        self.assertNotIn("Get-CourierDraftState $expected $reads",verify)

    def test_background_recovery_is_owned_and_invoke_only(self):
        helper=SOURCE.split("function Get-BackgroundPendingChatTarget(",1)[1].split(
            "function Invoke-ExistingDraftSubmit(",1)[0]
        self.assertIn("$matchesFound.Count -eq 1",helper)
        self.assertIn("Test-ExactOwnDraft $candidate $marker",helper)
        self.assertNotIn("Test-EditorContainsMarker $candidate $marker",helper)
        self.assertIn("background=$true",helper)
        for term in ("SetFocus(", "TypeUnicode(", "mouse_event", "SetForegroundWindow"):
            self.assertNotIn(term,helper)
        invoke=SOURCE.split("function Invoke-ExistingDraftSubmit(",1)[1].split(
            "function Recover-ExistingChatDraft(",1)[0]
        self.assertLess(invoke.index("$invoke.Invoke()"),invoke.index("SUBMIT_ONLY_BACKGROUND_INVOKE_UNAVAILABLE"))
        self.assertLess(invoke.index("SUBMIT_ONLY_BACKGROUND_INVOKE_UNAVAILABLE"),invoke.index("::mouse_event([uint32]2"))
        self.assertIn("$pending=Get-BackgroundPendingChatTarget $NativeReceiptMarker",SOURCE)

    def test_long_text_range_readback_is_bounded_and_non_mutating(self):
        helper=SOURCE.split("function Read-CourierTextRangeInChunks(",1)[1].split(
            "function Test-ExactOwnDraft(",1)[0]
        self.assertIn("MoveEndpointByUnit($end,$unit,2048)",helper)
        self.assertIn("$part.CompareEndpoints($end,$range,$end)",helper)
        self.assertIn("$i -lt 512",helper)
        self.assertIn("Read-CourierTextRangeInChunks $range",SOURCE)
        verify=SOURCE.split("function Test-ExactOwnDraft(",1)[1].split(
            "function Test-ChatGPTSubmissionTarget(",1)[0]
        self.assertNotIn("$range.FindText(",verify)
        self.assertNotIn(".Select()",helper)

    def test_pending_recovery_searches_even_if_other_chat_is_foreground(self):
        self.assertIn("-not (Test-ExactOwnDraft $target $NativeReceiptMarker)",SOURCE.split(
            "if($SubmitExistingOnly -and",1)[1].split("}catch{",1)[0])

    def test_draft_inspection_is_read_only_and_payload_free(self):
        helper=SOURCE.split("function Inspect-PendingChatDraft(",1)[1].split(
            "function Invoke-ExistingDraftSubmit(",1)[0]
        for term in ("ValuePattern","TextPattern","ChunkedTextPattern","send_invoke","outbox_length"):
            self.assertIn(term,helper)
        for forbidden in ("SetFocus(", "TypeUnicode(", "mouse_event", ".Invoke()", "SetForegroundWindow"):
            self.assertNotIn(forbidden,helper)
        self.assertIn("if($InspectPendingDraft){",SOURCE)
        self.assertIn("$directInvoke.Invoke()",SOURCE)

    def test_recovery_prefers_native_invoke(self):
        helper=SOURCE.split("function Invoke-ExistingDraftSubmit(",1)[1].split(
            "function Recover-ExistingChatDraft(",1)[0]
        self.assertIn("InvokePattern]::Pattern",helper)
        self.assertLess(helper.index("$script:submitStarted=$true"),helper.index("$invoke.Invoke()"))
        self.assertLess(helper.index("$invoke.Invoke()"),helper.index("::mouse_event([uint32]2"))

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
foreach($name in @('Test-EmptyOrPlaceholder','ConvertTo-CourierFrameComparison','ConvertTo-CourierChatTransport','Get-CourierDraftState','Get-CourierOwnedFrame','Get-CourierSubmissionState')){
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
if(-not $transport.Contains('a  b')){throw 'literal spaces changed'}
if(-not $transport.Contains([string][char]0x00e9)){throw 'Unicode changed'}
if((Get-CourierDraftState $richExpected @($transport,"`n")) -cne 'MATCH'){throw 'original frame or empty provider rejected'}
$formatted=$transport.Replace('{"id"',('{'+[char]0x00a0+'"id"'))
if((Get-CourierDraftState $richExpected @($formatted)) -cne 'MATCH'){throw 'UIA structural space rejected'}
if((Get-CourierDraftState $richExpected @($transport.Replace('a  b','a b'))) -cne 'MISMATCH'){throw 'changed escaped string accepted'}
if((Get-CourierDraftState $richExpected @($transport.Replace([string][char]0x00a0,' '))) -cne 'MISMATCH'){throw 'NBSP data silently changed'}
$body=$transport.Substring('[GPT_WINDOWS_RESULT]'.Length)
$body=$body.Substring(0,$body.LastIndexOf('[/GPT_WINDOWS_RESULT]'))
$parsed=$body | ConvertFrom-Json
if($parsed.stdout -cne ('a  b '+[char]0x00e9+' '+[char]0x00a0)){throw 'transport changed payload'}
$nonce='NATIVE-RECEIPT-0123456789abcdef0123456789abcdef'
$long='[GPT_WINDOWS_RESULT] {"version":1,"platform":"windows","action":"EXEC","id":"long","stdout":"'+('a b ' * 3000)+'","native_delivery_receipt":"'+$nonce+'"} [/GPT_WINDOWS_RESULT]'
$longExpected=ConvertTo-CourierFrameComparison $long
$longTransport=ConvertTo-CourierChatTransport $long
$shortRead=$longTransport.Substring(0,4096)
if((Get-CourierSubmissionState $longExpected @($shortRead,$longTransport) 'long' $nonce) -cne 'MATCH'){throw 'truncated peer vetoed valid long draft'}
$representation=$longTransport.Replace('a b','a\u0020b')
if((Get-CourierSubmissionState $longExpected @($shortRead,$representation) 'long' $nonce) -cne 'MATCH'){throw 'equivalent formatting blocked'}
$different=$longTransport.Replace('a b','a c')
if((Get-CourierSubmissionState $longExpected @($shortRead,$different) 'long' $nonce) -cne 'RECEIPT_BOUND_FRAME'){throw 'owned complete frame rejected'}
foreach($bad in @($shortRead,('human '+$longTransport),$longTransport.Replace('"long"','"other"'),$longTransport.Replace($nonce,'NATIVE-RECEIPT-ffffffffffffffffffffffffffffffff'),$longTransport.Replace('[/GPT_WINDOWS_RESULT]',''))){
    if((Get-CourierSubmissionState $longExpected @($bad) 'long' $nonce) -cne 'NO_OWN_COMPLETE_FRAME'){throw 'unowned or incomplete frame accepted'}
}
'EXACT_COMPARATOR=PASS'
""".replace("__SENDER__", str(SENDER).replace("'", "''"))
        result = subprocess.run([PS, "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("EXACT_COMPARATOR=PASS", result.stdout)

if __name__ == "__main__":
    unittest.main()
