"""Focused output selection qualification (no actual typing/clicking)."""
import pathlib
import shutil
import subprocess
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
SENDER=ROOT/"tools"/"Send-Foreground-TextResult.ps1"
S=SENDER.read_text(encoding="utf-8")
H=(ROOT/"hud.py").read_text(encoding="utf-8")

class OutputSelectionTests(unittest.TestCase):
    def test_capture_is_read_only_and_focused(self):
        block=S.split("if($CaptureOutputTarget){",1)[1].split("\ntry{",1)[0]
        self.assertIn("Get-ForegroundEditable -FocusedOnly",block)
        self.assertIn("Assert-CurrentTargetForCapture",block)
        self.assertNotIn("TypeUnicode",block)
        self.assertNotIn("mouse_event",block)

    def test_selection_blocks_fallback(self):
        self.assertIn("$target=Get-SelectedOutputEditable",S)
        self.assertIn("SELECTED_WINDOW_NOT_FOREGROUND",S)
        self.assertIn("SELECTED_FIELD_NOT_FOCUSED",S)
        self.assertIn("Assert-OutputPolicyUnchanged",S)
        for term in ("$actual.hwnd","$actual.pid","$actual.started","$actual.field"):
            self.assertIn(term,S)

    def test_native_editor_is_text_only(self):
        block=S.split("    if($target.native){\n        # Generic Win32",1)[1].split("\n    if($SubmitExistingOnly){",1)[0]
        self.assertIn("ReadText",block)
        self.assertIn("Assert-CurrentTarget",block)
        self.assertIn("TEXT_INSERTED_VERIFIED",block)
        self.assertNotIn("mouse_event",block)
        self.assertNotIn("HEARTBEAT_SUBMITTED",block)

    def test_hud_controls_preserved_and_selection_is_atomic(self):
        for name in ("FORCE READ","ABORT SEND","CLEAR QUEUE","FORCE CLEAR","SELECT OUTPUT","AUTO"):
            self.assertIn(name,H)
        self.assertIn('write_output_policy({"version":1,"mode":"selecting"})',H)
        self.assertIn("root.after(4000,launch_capture)",H)
        self.assertIn("os.replace(temp,output_path)",H)
        compile(H,str(ROOT/"hud.py"),"exec")

    @unittest.skipUnless(shutil.which("powershell.exe") or shutil.which("pwsh"),"PowerShell required")
    def test_powershell_parser(self):
        ps=shutil.which("powershell.exe") or shutil.which("pwsh")
        code="$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('"+str(SENDER).replace("'","''")+"',[ref]$t,[ref]$e);if($e.Count){$e|Out-String;exit 1};exit 0"
        p=subprocess.run([ps,"-NoProfile","-NonInteractive","-Command",code],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)

if __name__=="__main__":
    unittest.main()
