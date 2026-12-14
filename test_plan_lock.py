"""Exercise the planner lock CLI in an isolated copy of the workspace."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class PlanLockTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        script = shutil.copy(Path(__file__).with_name("plan_lock.py"), self.folder)
        self.cli = [sys.executable, script]

    def call(self, *args):
        return subprocess.run(self.cli + list(args), cwd=self.folder, capture_output=True,
                              text=True, timeout=10)

    def test_owner_only_and_reacquire(self):
        first = self.call("acquire", "manual")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertRegex(first.stdout, r"^[0-9a-f]{32}\n\Z")
        self.assertNotEqual(self.call("release", "wrong").returncode, 0)
        for mode in ("manual", "daily"):
            result = self.call("acquire", mode)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("BUSY", result.stderr)
        token = first.stdout.strip()
        self.assertEqual(self.call("release", token).returncode, 0)
        self.assertNotEqual(self.call("release", token).returncode, 0)
        second = self.call("acquire", "daily")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertNotEqual(first.stdout, second.stdout)

    def test_race_to_take_expired_lease(self):
        old = self.call("acquire", "daily").stdout.strip()
        lease = self.folder / ".plan_lock.json"
        state = json.loads(lease.read_text())
        state["expires"] = 0
        lease.write_text(json.dumps(state))
        contenders = [subprocess.Popen(self.cli + ["acquire", mode], cwd=self.folder,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                      for mode in ("manual", "daily") * 3]
        winners = []
        for proc in contenders:
            out, err = proc.communicate(timeout=10)
            if proc.returncode == 0:
                winners.append(out.strip())
            else:
                self.assertIn("BUSY", err)
        self.assertEqual(len(winners), 1)
        self.assertNotEqual(self.call("release", old).returncode, 0)
        self.assertEqual(self.call("release", winners[0]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
