import hashlib
import json
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from kit.bundle import build_bundle, bundle_contents


EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
VERSION = "0.1.0"
FOLDER = f"governance-as-code-starter-kit-{VERSION}"


class BundleTests(unittest.TestCase):
    def setUp(self):
        self._temporary = TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def test_same_source_gives_the_same_zip(self):
        first_path, first = build_bundle(VERSION, self.root / "a")
        _, second = build_bundle(VERSION, self.root / "b")
        self.assertEqual(first, second)
        self.assertEqual(first, hashlib.sha256(first_path.read_bytes()).hexdigest())
        sidecar = first_path.with_name(first_path.name + ".sha256").read_text(encoding="utf-8")
        self.assertEqual(f"{first}  {first_path.name}\n", sidecar)

    def test_contents_are_complete_and_checksummed(self):
        files = bundle_contents(VERSION)
        for required in ("README.md", "LICENSE", "STARTER-KIT-VERSION", "requirements.txt",
                         "templates/accounts-template.csv", "github-actions/governance-check.yml",
                         "controls/ACP-001-03.yaml", "controls/ACP-001-04.yaml"):
            self.assertIn(required, files)
        self.assertFalse([path for path in files if "/tests/" in path or path.endswith("bundle.py")])
        self.assertIn(b"MIT License", files["LICENSE"])
        sums = dict(
            reversed(line.split("  ", 1)) for line in files["SHA256SUMS"].decode().splitlines()
        )
        self.assertEqual(set(files) - {"SHA256SUMS"}, set(sums))
        for path, digest in sums.items():
            self.assertEqual(hashlib.sha256(files[path]).hexdigest(), digest, path)

    def test_bad_version_is_refused(self):
        with self.assertRaises(ValueError):
            bundle_contents("latest")

    def test_unzipped_kit_runs_both_controls_on_its_own(self):
        zip_path, _ = build_bundle(VERSION, self.root / "dist")
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(self.root / "clean")
        kit = self.root / "clean" / FOLDER
        for control in ("ACP-001-03", "ACP-001-04"):
            output = kit / "runs" / control
            completed = subprocess.run(
                [sys.executable, "-m", "kit", "run", "--accounts", "sample-data/accounts-sample.csv",
                 "--control", f"controls/{control}.yaml", "--output-directory", str(output),
                 "--evaluation-date", "2027-01-04", "--classification", "synthetic"],
                cwd=kit, capture_output=True, text=True,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            self.assertIn("(VERIFIED)", completed.stdout)
            record = json.loads(next((output / "evidence").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(f"controls/{control}.yaml", record["provenance"]["control_definition"])
            verified = subprocess.run(
                [sys.executable, "-m", "evidence.verify_pack", str(output)],
                cwd=kit, capture_output=True, text=True,
            )
            self.assertEqual(0, verified.returncode, verified.stdout)

    def test_workflow_template_runs_controls_that_exist(self):
        workflow = yaml.safe_load(
            (EXAMPLE_ROOT / "kit" / "github-actions" / "governance-check.yml").read_text(encoding="utf-8")
        )
        controls = workflow["jobs"]["check"]["strategy"]["matrix"]["control"]
        for control in controls:
            self.assertTrue((EXAMPLE_ROOT / "controls" / f"{control}.yaml").is_file(), control)
        self.assertEqual({"actions": "read", "contents": "read"}, workflow["permissions"])


if __name__ == "__main__":
    unittest.main()
