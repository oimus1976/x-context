"""Drive digest planner. No network and no credential in the output."""
import os
import subprocess
import sys
import unittest


class DrivePlanTests(unittest.TestCase):
    def test_plan_prints_rclone_and_hides_any_token(self):
        env = dict(os.environ)
        env["RCLONE_CONFIG_PASS"] = "synthetic-secret-value"
        result = subprocess.run(
            [sys.executable, "scripts/drive_digest_sync.py", "--plan",
             "--source", "/tmp/bookmark-export", "--dest", "0_Inbox"],
            check=False, capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rclone copy /tmp/bookmark-export ai-knowledge:AI-Knowledge/0_Inbox", result.stdout)
        self.assertIn("network: not called", result.stdout)
        self.assertNotIn("synthetic-secret-value", result.stdout + result.stderr)

    def test_without_plan_refuses(self):
        result = subprocess.run(
            [sys.executable, "scripts/drive_digest_sync.py",
             "--source", "/tmp/bookmark-export", "--dest", "Resources"],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("no apply mode", result.stderr)

    def test_source_with_spaces_is_one_shell_argument(self):
        result = subprocess.run(
            [sys.executable, "scripts/drive_digest_sync.py", "--plan",
             "--source", "/tmp/bookmark export", "--dest", "0_Inbox"],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rclone copy '/tmp/bookmark export' ai-knowledge:AI-Knowledge/0_Inbox", result.stdout)
        self.assertNotIn("rclone copy /tmp/bookmark export ", result.stdout)
