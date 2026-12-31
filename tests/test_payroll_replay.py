import subprocess
import sys
import unittest
from pathlib import Path


class PayrollReplayTests(unittest.TestCase):
    def test_replay_uses_the_saved_vintages(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "scripts/replay_payrolls.py"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("Known on 2008-09-12: 137,473 (released 2008-09-05)", result.stdout)
        self.assertIn("Latest in the snapshot: 137,211 (vintage 2025-02-07)", result.stdout)
        self.assertIn("Revision since 2008-09-12: -262", result.stdout)
