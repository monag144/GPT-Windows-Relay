"""Read-only source contracts for same-window exact-field reacquisition."""
import pathlib
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
S=(ROOT/"tools"/"Send-Foreground-TextResult.ps1").read_text(encoding="utf-8")
H=(ROOT/"hud.py").read_text(encoding="utf-8")
class FocusReacquisitionTests(unittest.TestCase):
    def test_selected_window_and_process_checked_before_focus(self):
        body=S.split("function Get-SelectedOutputEditable {",1)[1].split("function Get-ForegroundEditable(",1)[0]
        focus=body.index("Focus-CandidateEditor")
        for term in ("SELECTED_WINDOW_NOT_FOREGROUND","SELECTED_WINDOW_EXPIRED","SELECTED_FIELD_EXPIRED","$wanted.started","$wanted.pid"):
            self.assertLess(body.index(term),focus)
        self.assertIn("Test-SelectedOutput $target",body)
        self.assertNotIn("SetForegroundWindow",body)
    def test_auto_path_distinguishes_zero_and_multiple(self):
        body=S.split("function Get-ForegroundEditable(",1)[1].split("function Read-EditorText",1)[0]
        self.assertIn("NO_WRITABLE_EDITOR",body)
        self.assertIn("MULTIPLE_WRITABLE_EDITORS",body)
        self.assertIn("Resolve-FocusedNativeOutput $window $hwnd $proc -AllowUnique",body)
    def test_capture_stays_focused_only(self):
        body=S.split("if($CaptureOutputTarget){",1)[1].split("\ntry{",1)[0]
        self.assertIn("Get-ForegroundEditable -FocusedOnly",body)
        self.assertNotIn("Get-SelectedOutputEditable",body)
    def test_no_blind_coordinate_click(self):
        body=S.split("function Focus-CandidateEditor(",1)[1].split("$script:outputTargetPath",1)[0]
        self.assertLess(body.index("TryGetClickablePoint"),body.index("::mouse_event([uint32]2"))
        self.assertLess(body.index("if(-not $hitEditor)"),body.index("::mouse_event([uint32]2"))
    def test_hud_exposes_target_reason(self):
        self.assertIn("OUTPUT PROBE:",H)
        self.assertIn("select one of multiple fields",H)
        compile(H,str(ROOT/"hud.py"),"exec")
if __name__=="__main__":
    unittest.main()
