"""Exercise Coder-style execution without the project on Python's search path."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TASK = Path(__file__).resolve().parents[1] / "psychopy_task.py"
CODER_RUN = """
from pathlib import Path
import runpy
import sys
task = Path(sys.argv[1]).resolve()
sys.path = [entry for entry in sys.path if entry and Path(entry).resolve() != task.parent]
sys.argv = [str(task), '--check']
runpy.run_path(str(task), run_name='__main__')
"""


class TaskStartupTests(unittest.TestCase):
    def test_coder_execution_from_another_directory_finds_local_package(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-c", CODER_RUN, str(TASK)],
                                    cwd=directory, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for key in ("TAK_standard", "TAK_deviant", "NIE_standard", "NIE_deviant"):
            self.assertIn(key, result.stdout)

    def test_copying_only_script_explains_that_complete_project_is_required(self):
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / TASK.name
            shutil.copyfile(TASK, copied)
            result = subprocess.run([sys.executable, "-c", CODER_RUN, str(copied)],
                                    cwd=directory, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Brak katalogu p300", result.stderr)
        self.assertNotIn("No module named 'p300'", result.stderr)


if __name__ == "__main__":
    unittest.main()
