"""Exercise HUD foreground tracking that runs on the first refresh."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import hud


class HudReaderStartupTests(unittest.TestCase):
    def test_first_refresh_can_remember_external_window(self):
        user32=mock.Mock()
        user32.GetForegroundWindow.return_value=42
        user32.IsWindowVisible.return_value=True
        def set_pid(hwnd,pid):
            pid._obj.value=12345
        user32.GetWindowThreadProcessId.side_effect=set_pid
        last={"hwnd":0,"seen":0.0}
        with mock.patch.object(hud.os,"name","nt"), \
             mock.patch.object(hud.os,"getpid",return_value=98765), \
             mock.patch.object(hud.ctypes,"windll",SimpleNamespace(user32=user32),create=True):
            hud.remember_external_foreground(last)
        self.assertEqual(last["hwnd"],42)
        self.assertGreater(last["seen"],0)

    def test_hud_does_not_replace_previous_target_with_its_own_window(self):
        user32=mock.Mock()
        user32.GetForegroundWindow.return_value=42
        user32.IsWindowVisible.return_value=True
        def set_pid(hwnd,pid):
            pid._obj.value=98765
        user32.GetWindowThreadProcessId.side_effect=set_pid
        last={"hwnd":15,"seen":123.0}
        with mock.patch.object(hud.os,"name","nt"), \
             mock.patch.object(hud.os,"getpid",return_value=98765), \
             mock.patch.object(hud.ctypes,"windll",SimpleNamespace(user32=user32),create=True):
            hud.remember_external_foreground(last)
        self.assertEqual(last,{"hwnd":15,"seen":123.0})


if __name__=="__main__":
    unittest.main()
