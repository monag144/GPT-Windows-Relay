"""Offline regression checks for the 2026-10-12 no-on-device-backups rule."""
from pathlib import Path
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
WIN = ROOT / "windows-relay"


class NoLocalBackupsPolicyTests(unittest.TestCase):
    def test_operator_policy_is_documented_and_local_backup_is_prohibited(self):
        policy = ROOT / "docs" / "policy" / "WINDOWS_RELAY_NO_ON_DEVICE_BACKUPS_2026-10-12.md"
        content = policy.read_text(encoding="utf-8")
        self.assertIn("NO ON-DEVICE BACKUPS", content)
        self.assertIn("no new local backup", content.lower())
        self.assertIn("GitHub", content)
        self.assertIn("irreplaceable", content.lower())

    def test_legacy_mutating_entrypoints_refuse_to_run(self):
        for filename in ("sync-live.py", "safe_live_cutover.py", "tools/pce7_446_live_cutover.py", "tools/pce7_447_source_repair.py"):
            with self.subTest(filename=filename):
                script = WIN / filename
                completed = subprocess.run(
                    [sys.executable, "-B", str(script), "--help"],
                    cwd=str(WIN), text=True, capture_output=True,
                    timeout=15, check=False,
                )
                self.assertNotEqual(completed.returncode, 0)
                self.assertIn(
                    "RETIRED_NO_LOCAL_BACKUPS",
                    completed.stdout + completed.stderr,
                    completed.stdout + completed.stderr,
                )

    def test_browser_fix_installer_is_retired(self):
        source = (WIN / "install-browser-fix.ps1").read_text(encoding="utf-8")
        self.assertIn("throw 'RETIRED_NO_LOCAL_BACKUPS", source)
        self.assertNotIn("New-Item -ItemType Directory", source)
        self.assertNotIn("Copy-Item", source)
        self.assertNotIn("Move-Item", source)
        self.assertNotIn("Start-Process", source)

    def test_signed_extension_policy_installer_creates_no_backup_copy(self):
        source = (WIN / "install-signed-extension-policy.ps1").read_text(encoding="utf-8")
        self.assertIn("LOCAL_POLICY_BACKUP_CREATED=False", source)
        self.assertNotIn("POLICY_BACKUP=", source)
        self.assertNotIn("$backup=", source)
        self.assertNotIn(".bak-", source)
        self.assertIn("Get-Content -LiteralPath $pol -Raw", source)

    def test_archive_not_tracked_on_current_working_branch(self):
        # Ignore incomplete inherited command-line config pairs, not the
        # actual Git index or its ordinary configuration. Never skip this test.
        env = os.environ.copy()
        try:
            count = int(env.get("GIT_CONFIG_COUNT", "0"))
        except ValueError:
            count = -1
        if count < 0 or any(
            "GIT_CONFIG_KEY_"+str(i) not in env or
            "GIT_CONFIG_VALUE_"+str(i) not in env
            for i in range(count)
        ):
            env["GIT_CONFIG_COUNT"] = "0"
            for key in list(env):
                if key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
                    env.pop(key)
        completed = subprocess.run(
            ["git", "ls-files", "--", "STUPID BACKUPS DO NOT USE"],
            cwd=str(ROOT), text=True, capture_output=True,
            timeout=15, check=False, env=env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertFalse(completed.stdout.strip(), completed.stdout)


if __name__ == "__main__":
    unittest.main()
