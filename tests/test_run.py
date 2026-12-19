"""Tests for run.py: it fails loudly on what it cannot run (i7e7.54)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUN_PY = Path(__file__).resolve().parent / "run.py"


class TestRunPy(unittest.TestCase):
    def _run(self, modules):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(RUN_PY, tmp)
            for name, text in modules.items():
                (Path(tmp) / name).write_text(text, encoding="utf-8")
            return subprocess.run([sys.executable, str(Path(tmp) / "run.py")], capture_output=True, text=True,
                                  timeout=60)

    def test_import_error_prints_its_traceback(self):
        result = self._run({"test_broken.py": "import nosuchmod\n"})
        self.assertEqual(result.returncode, 1)
        self.assertIn("No module named 'nosuchmod'", result.stderr)

    def test_no_tests_is_a_failure(self):
        result = self._run({})
        self.assertEqual(result.returncode, 1)
        self.assertIn("no tests discovered", result.stderr)


if __name__ == "__main__":
    unittest.main()
