import subprocess
import sys
import unittest

from helpers import PLUGIN


class ExampleTest(unittest.TestCase):
    def test_walkthrough(self):
        out = subprocess.run([sys.executable, str(PLUGIN / "examples/tide-clock/walkthrough.py")], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("All steps behaved as expected", out.stdout)


if __name__ == "__main__":
    unittest.main()
