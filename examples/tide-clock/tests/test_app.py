import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import app


class AppTest(unittest.TestCase):
    def test_next_tide(self):
        self.assertTrue(app.line(4).startswith("Next tide at 09:00, "))


if __name__ == "__main__":
    unittest.main()
