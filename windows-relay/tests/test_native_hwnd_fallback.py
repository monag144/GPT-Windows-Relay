"""Native Win32 Edit fallback guard contracts; functional proof needs live Windows GUI."""
from __future__ import annotations
import os
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT=Path(__file__).resolve().parents[1]
SENDER=(ROOT/"tools"/"Send-Foreground-TextResult.ps1").read_text(encoding="utf-8")
NATIVE=(ROOT/"tools"/"Courier-NativeEditor.ps1").read_text(encoding="utf-8")

class NativeEditorContract(unittest.TestCase):
    def test_fallback_only_after_zero_eligible_uia_fields(self):
        self.assertIn("if($all.Count -eq 0){",SENDER)
        self.assertIn("Resolve-CourierNativeEditor $window $hwnd",SENDER)
        self.assertIn("if($null -ne $native){return $native}",SENDER)
        self.assertIn("EDITOR_MATCH_COUNT_",SENDER)
        self.assertNotIn("ControlType.Pane' -and",SENDER)

    def test_native_access_restricted_to_foreground_writable_edit(self):
        for token in ("GetWindowThreadProcessId","GetAncestor(child,2)",
                      "GetGUIThreadInfo","ES_PASSWORD","ES_READONLY",
                      "IsWindowVisible","IsWindowEnabled","Writable(root,child)",
                      "FocusedChild($root)","GetWindowRect","WM_GETTEXT",
                      "WindowsForms10.EDIT.","RichEdit","WindowsForms10.BUTTON.",
                      "Find-CourierNativeSendButton","Test-CourierNativePostedReceipt",
                      "NATIVE_SEND_CONTROL_CHANGED","truncated"):
            with self.subTest(token=token): self.assertIn(token,NATIVE)
        self.assertNotIn("SendKeys(",NATIVE)
        self.assertNotIn("TypeEnter(",NATIVE)
        self.assertNotIn("SendNumber(hwnd,12",NATIVE)
        self.assertNotIn("SendString(hwnd,12",NATIVE)

    def test_scintilla_support_uses_marshaled_windows_messages(self):
        self.assertIn('Equals("Scintilla",StringComparison.OrdinalIgnoreCase)',NATIVE)
        self.assertIn('SendNumber(child,2140',NATIVE)
        self.assertIn('NATIVE_SCINTILLA_VERIFIED',NATIVE)
        self.assertIn('elseif($FocusedOnly){return $null}',NATIVE)
        self.assertIn('written.ToInt64()!=n',NATIVE)
        self.assertIn('WM_GETTEXT',NATIVE)
        self.assertNotIn('SendNumber(hwnd,2182',NATIVE)
        self.assertNotIn('SendString(hwnd,2182',NATIVE)

    def test_existing_journal_and_one_click_checks_remain(self):
        for token in ("Test-EditorIsCertainlyEmpty $target",
                      "Assert-CurrentTarget $target",
                      "[CourierForegroundInput]::TypeUnicode($chunk)",
                      "UIA_GUARDED_SEND_BUTTON_CLICK_BEGIN",
                      "HEARTBEAT_DELIVERY_UNCERTAIN_DO_NOT_RESEND",
                      "Assert-CourierNativeSendButton $target $send",
                      "Find-CourierNativeSendButton $target",
                      "Test-CourierNativePostedReceipt $target"):
            with self.subTest(token=token): self.assertIn(token,SENDER+NATIVE)
        self.assertIn("return ($null -ne $current -and $current.Length -eq 0)",SENDER)

    @unittest.skipUnless(os.name=="nt" and shutil.which("powershell.exe"),"Windows only")
    def test_both_powershell_scripts_parse(self):
        for path in (ROOT/"tools"/"Send-Foreground-TextResult.ps1",
                     ROOT/"tools"/"Courier-NativeEditor.ps1"):
            with self.subTest(path=path.name):
                safe=str(path).replace("'","''")
                command=("$t=$null;$e=$null;"
                         "[void][System.Management.Automation.Language.Parser]::ParseFile('"+
                         safe+"',[ref]$t,[ref]$e);"
                         "if($e.Count){$e|ForEach-Object{Write-Output $_.Message};exit 1};"
                         "Write-Output 'AST_OK'")
                result=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive",
                                       "-Command",command],capture_output=True,text=True,
                                      encoding="utf-8",errors="replace",timeout=20)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertIn("AST_OK",result.stdout)

if __name__=="__main__":
    unittest.main()
