import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from automation import pipeline
from demo.walkthrough import render, run_demo, unexpected_results


EXAMPLE_ROOT = Path(__file__).resolve().parents[2]


class WebinarDemoTests(unittest.TestCase):
    def test_demo_tells_the_failure_recovery_and_tampering_story(self):
        original_environment = pipeline.ENVIRONMENT_PATH
        with TemporaryDirectory() as temporary:
            result = run_demo(Path(temporary))
            self.assertEqual([], unexpected_results(result))
            self.assertTrue(result.tampered_evidence_path.exists())
            self.assertIn("CONTROL_RECOVERY", render(result, Path(temporary)))
        self.assertEqual(original_environment, pipeline.ENVIRONMENT_PATH)

    def test_command_runs_and_refuses_to_clear_an_unrelated_folder(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "demo-output"
            command = [sys.executable, "-m", "demo", "--output-directory", str(output)]
            first = subprocess.run(command, cwd=EXAMPLE_ROOT, capture_output=True, text=True)
            self.assertEqual(0, first.returncode, first.stdout + first.stderr)
            second = subprocess.run(command, cwd=EXAMPLE_ROOT, capture_output=True, text=True)
            self.assertEqual(0, second.returncode, second.stdout + second.stderr)

            unrelated = Path(temporary) / "unrelated"
            unrelated.mkdir()
            (unrelated / "keep.txt").write_text("keep", encoding="utf-8")
            refused = subprocess.run(
                [sys.executable, "-m", "demo", "--output-directory", str(unrelated)],
                cwd=EXAMPLE_ROOT,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(0, refused.returncode)
            self.assertTrue((unrelated / "keep.txt").exists())


if __name__ == "__main__":
    unittest.main()
