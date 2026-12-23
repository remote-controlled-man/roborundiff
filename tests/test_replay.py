import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path


class ReplayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_file = self.root / "robot.jsonl"
        self.run_file.write_text('{"case_id":"shake","success":false,"claim":"success"}\n')
        self.snapshot = self.root / "robot.jsonl.rrd.json"
        subprocess.run([sys.executable, "-m", "roborundiff", "record", self.run_file], check=True)

    def test_fresh_export(self):
        from roborundiff import assert_replay

        current = self.root / "current.jsonl"
        current.write_text(self.run_file.read_text())
        assert_replay(current, snapshot=self.snapshot)
        current.write_text('{"case_id":"shake","success":false,"claim":"unknown"}\n')
        with self.assertRaisesRegex(AssertionError, "success → unknown"):
            assert_replay(current, snapshot=self.snapshot)
        current.write_text("")
        with self.assertRaisesRegex(AssertionError, "no episodes"):
            assert_replay(current, snapshot=self.snapshot)

    @unittest.skipUnless(find_spec("pytest"), "requires the pytest extra")
    def test_installed_plugin_discovers_only_companion_snapshots(self):
        def pytest(*args):
            return subprocess.run(
                [sys.executable, "-m", "pytest", "-q", *args],
                check=False,
                cwd=self.root,
                capture_output=True,
                text=True,
            )

        (self.root / "unrelated.json").write_text("ignore")
        passed = pytest()
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("1 passed", passed.stdout)
        self.run_file.write_text('{"case_id":"shake","success":false}\n')
        failed = pytest(self.snapshot)
        self.assertEqual(failed.returncode, 1, failed.stdout)
        self.assertIn("success → missing", failed.stdout)
        self.run_file.unlink()
        self.assertIn("Invalid replay", pytest().stdout)
