"""Universal Courier deployment and PowerShell syntax contracts.

No runtime reboot or GUI execution: source checks plus PowerShell AST parsing.
"""
from __future__ import annotations
import os
import importlib.util
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT=Path(__file__).resolve().parents[1]
CUTOVER=(ROOT/"tools"/"Activate-UniversalCourier-PR34.ps1").read_text(encoding="utf-8")
SENDER=(ROOT/"tools"/"Send-Foreground-TextResult.ps1").read_text(encoding="utf-8")
RECONCILE=(ROOT/"tools"/"Reconcile-OriginalDesktopHUD.ps1").read_text(encoding="utf-8")


class UniversalCutoverTests(unittest.TestCase):
    def test_release_verifier_resolves_repository_test_roots(self):
        helper=ROOT/"tools"/"verify_universal_courier_release.py"
        spec=importlib.util.spec_from_file_location("courier_release_verifier",helper)
        self.assertIsNotNone(spec)
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.ROOT,ROOT.parent)
        self.assertTrue((module.ROOT/"windows-relay"/"tests").is_dir())
        self.assertTrue((module.ROOT/"consumer"/"tests").is_dir())

    def test_cutover_is_guarded_by_test_pass_and_exact_source_hash(self):
        self.assertIn("SOURCE_HEAD_MISMATCH",CUTOVER)
        self.assertIn("TRACKED_WORKTREE_DIRTY_REFUSE_ACTIVATION",CUTOVER)
        self.assertIn("verify_universal_courier_release.py",CUTOVER)
        self.assertIn("OFFLINE_SUITES_FAILED_NO_RESTART_EXIT=",CUTOVER)
        self.assertIn("OFFLINE_TEST_RECEIPT_MISSING_NO_RESTART",CUTOVER)
        self.assertIn("INFLIGHT_DELIVERY_REFUSE_RESTART",CUTOVER)
        self.assertIn("OLD_NATIVE_STOPPED=TRUE",CUTOVER)
        self.assertIn("NEW_NATIVE_SOURCE_HASH=",CUTOVER)
        self.assertIn("NEW_CANONICAL_HUD_COUNT=1",CUTOVER)
        self.assertIn("NO_MAIN_WORKTREE_MUTATION=TRUE",CUTOVER)
        self.assertIn("AUTO_SEND=OFF_PRIOR_UNSENT_RESULT_REVIEW_REQUIRED_COUNT=",CUTOVER)
        self.assertNotRegex(CUTOVER,r"(?im)^\s*(?:&\s*)?git\s+reset\b")
        self.assertNotRegex(CUTOVER,r"(?im)^\s*(?:&\s*)?git\s+clean\b")
        self.assertNotIn("Remove-Item",CUTOVER)
        self.assertNotIn("taskkill",CUTOVER.lower())

    def test_pce20_one_shot_runs_isolated_notepadpp_before_cutover(self):
        tool=(ROOT/"tools"/"Run-PCE20-OneShot.cmd").read_text(encoding="utf-8")
        gui=(ROOT/"tools"/"qualify_notepadpp_gui.py").read_text(encoding="utf-8")
        self.assertIn("git diff --quiet",tool)
        self.assertIn("git diff --cached --quiet",tool)
        self.assertIn("git merge --ff-only FETCH_HEAD",tool)
        self.assertIn("git rev-parse --abbrev-ref HEAD",tool)
        self.assertIn('if /I not "%BRANCH%"=="HEAD"',tool)
        self.assertIn('if /I not "%BRANCH%"=="fix/pce20-single-send-no-duplicate-20261122"',tool)
        self.assertIn("PCE20_ONESHOT=BLOCKED_CANNOT_PAUSE_AUTO_SEND",tool)
        self.assertLess(tool.index("desktop_native_relay.py auto-send-off"),
                        tool.index("git fetch --quiet origin"))
        self.assertIn("qualify_pr34_from_relay.py",tool)
        self.assertIn("qualify_notepadpp_gui.py",tool)
        self.assertLess(tool.index("qualify_notepadpp_gui.py"),
                        tool.index("Activate-UniversalCourier-PR34.ps1"))
        gui_winforms=(ROOT/"tools"/"qualify_universal_courier_gui.py").read_text(encoding="utf-8")
        self.assertIn("NONEMPTY_AUTO_SEND",gui_winforms)
        self.assertIn("NONEMPTY_AUTO_EDITOR",gui_winforms)
        self.assertIn("exactly_one_insertion(initial,final,payload)",gui_winforms)
        self.assertIn('if manual_force:',gui_winforms)
        self.assertIn("SENDER_STAGE=MANUAL_INSERTION_ONCE_VERIFIED",gui_winforms)
        self.assertIn("RESULT=FOREGROUND_NO_TARGET",gui_winforms)
        self.assertIn("NOTEPADPP_GUI=PASS",gui)
        self.assertIn("NOTEPADPP_DUPLICATE=PASS",gui)
        self.assertIn("NOTEPADPP_NONEMPTY=PASS",gui)
        self.assertIn("-multiInst",gui)
        self.assertIn("-nosession",gui)
        self.assertIn("-settingsDir=",gui)
        self.assertIn("TemporaryDirectory(",gui)
        self.assertIn("SendMessageTimeoutW",gui)
        live=(ROOT/"tools"/"qualify_live_native_force.py").read_text(encoding="utf-8")
        self.assertIn('ACTION = "PCE20-LIVE-E2E-20261128-01"',live)
        self.assertIn('record.get("phase") != "READY"',live)
        self.assertIn('record.get("wire_format") != "plain_text"',live)
        self.assertIn('native.request_force_send(ACTION, hwnd)',live)
        self.assertIn('LIVE_NATIVE_FORCE=PASS',live)
        self.assertIn('native.update_control("auto-send-on")',live)
        self.assertIn('qualify_live_native_force.py --preflight',tool)
        self.assertIn('PCE20_ONESHOT=BLOCKED_LIVE_TEST_PACKET_NOT_READY',tool)
        self.assertNotIn('-EnableAutoSend',tool)
        self.assertLess(tool.index("qualify_live_native_force.py --preflight"),
                        tool.index("Activate-UniversalCourier-PR34.ps1"))
        self.assertLess(tool.index("Activate-UniversalCourier-PR34.ps1"),
                        tool.rindex("qualify_live_native_force.py"))
        self.assertIn('LIVE_NATIVE_PREFLIGHT=PASS',live)
        self.assertIn('LIVE_NATIVE_FORCE=BLOCKED_NO_EXACT_READY_TEST_OUTPUT',live)
        self.assertNotIn("git reset",tool)
        self.assertNotIn("github.com/actions",tool.lower())

    def test_sender_is_based_on_field_category_not_provider_executable(self):
        self.assertIn("function Get-EditorCategory($target)",SENDER)
        self.assertIn("DESTINATION_CATEGORY=",SENDER)
        self.assertIn("MESSAGE_COMPOSER",SENDER)
        self.assertIn("TEXT_EDITOR",SENDER)
        self.assertNotIn("ProcessName -ieq 'ChatGPT'",SENDER)
        self.assertNotIn("ask chatgpt",SENDER.lower())
        self.assertIn("Test-EditorIsCertainlyEmpty $target",SENDER)
        self.assertIn("OPERATOR_AUTO_SEND_NOT_ARMED",SENDER)
        self.assertIn("[switch]$ManualForceSend",SENDER)

    def test_reconcile_identifies_generic_foreground_transport(self):
        self.assertIn("ORIGINAL_HUD_TRANSPORT=NATIVE_FOREGROUND",RECONCILE)
        self.assertNotIn("ORIGINAL_HUD_TRANSPORT=NATIVE_CHATGPT_APP",RECONCILE)

    @unittest.skipUnless(os.name=="nt" and shutil.which("powershell.exe"),
                         "PowerShell AST parsing requires Windows")
    def test_all_changed_powershell_scripts_parse(self):
        for relative in (
            "tools/Activate-UniversalCourier-PR34.ps1",
            "tools/Send-Foreground-TextResult.ps1",
            "tools/Reconcile-OriginalDesktopHUD.ps1",
        ):
            with self.subTest(relative=relative):
                path=str(ROOT/relative).replace("'","''")
                code=("$tok=$null;$err=$null;"
                      "[void][System.Management.Automation.Language.Parser]::"
                      "ParseFile('"+path+"',[ref]$tok,[ref]$err);"
                      "if($err.Count){$err | ForEach-Object {Write-Output $_.Message};"
                      "exit 1};Write-Output 'AST_OK'")
                result=subprocess.run(
                    ["powershell.exe","-NoProfile","-NonInteractive",
                     "-Command",code],capture_output=True,text=True,
                    encoding="utf-8",errors="replace",timeout=20)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertIn("AST_OK",result.stdout)


if __name__=="__main__":
    unittest.main()
