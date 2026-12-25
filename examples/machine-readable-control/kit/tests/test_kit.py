import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from kit.__main__ import main
from kit.csv_import import (
    TEMPLATE_COLUMNS,
    CsvImportError,
    load_accounts_csv,
    write_template,
)


EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
SAMPLE = EXAMPLE_ROOT / "sample-data" / "accounts-sample.csv"
MFA = EXAMPLE_ROOT / "controls" / "ACP-001-03.yaml"
REVIEW = EXAMPLE_ROOT / "controls" / "ACP-001-04.yaml"
HEADER = ",".join(TEMPLATE_COLUMNS)


class CsvImportTests(unittest.TestCase):
    def setUp(self):
        self._temporary = TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def write(self, text):
        path = self.root / "accounts.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_sample_imports_and_exceptions_follow_their_control(self):
        mfa = {a["account_id"]: a for a in load_accounts_csv(SAMPLE, "ACP-001-03")["accounts"]}
        review = {a["account_id"]: a for a in load_accounts_csv(SAMPLE, "ACP-001-04")["accounts"]}
        self.assertEqual("EXC-001", mfa["SVC-001"]["exception"]["exception_id"])
        self.assertIsNone(review["SVC-001"]["exception"])
        self.assertEqual("EXC-004", review["USR-004"]["exception"]["exception_id"])
        self.assertIsNone(mfa["USR-004"]["exception"])
        self.assertIs(False, mfa["USR-006"]["active"])
        self.assertTrue(review["USR-001"]["exception"] is None)

    def test_yes_no_spellings_and_default_active(self):
        path = self.write(
            "account_id,username,privileged,remote_access,sensitive_or_regulated_system_access,mfa_enabled\n"
            "A,a@x,YES,n,0,True\n"
        )
        account = load_accounts_csv(path, "ACP-001-03", check="mfa_enabled")["accounts"][0]
        self.assertEqual(
            (True, False, False, True, True),
            (account["privileged"], account["remote_access"],
             account["sensitive_or_regulated_system_access"], account["mfa_enabled"], account["active"]),
        )

    def test_every_problem_is_reported_with_its_row(self):
        path = self.write(
            "account_id,username,privileged,mfa_enabled,last_access_review_date,exception_id,colour\n"
            "A,a@x,maybe,yes,2026-13-01,,\n"
            "A,dup@x,no,no,,,\n"
            "B,b@x,no,,,EXC-1,\n"
        )
        with self.assertRaises(CsvImportError) as raised:
            load_accounts_csv(path, "ACP-001-03")
        text = "\n".join(raised.exception.problems)
        self.assertIn("colour", text)
        self.assertIn("Row 2, column privileged: 'maybe'", text)
        self.assertIn("Row 2, column last_access_review_date", text)
        self.assertIn("Row 3: account_id A appears more than once", text)
        self.assertIn("Row 4, column mfa_enabled: blank", text)
        self.assertIn("Row 4: exception EXC-1 needs exception_control_id", text)

    def test_columns_a_control_needs_must_be_present(self):
        path = self.write("account_id,username,mfa_enabled\nA,a@x,yes\n")
        with self.assertRaisesRegex(CsvImportError, "privileged"):
            load_accounts_csv(path, "ACP-001-03", check="mfa_enabled")
        with self.assertRaisesRegex(CsvImportError, "last_access_review_date"):
            load_accounts_csv(path, "ACP-001-04", check="access_review_current")
        everyone = load_accounts_csv(path, "ACP-001-03", check="mfa_enabled", scope=["all_active_accounts"])
        self.assertEqual(1, len(everyone["accounts"]))

    def test_template_round_trips(self):
        path = write_template(self.root / "template.csv")
        self.assertTrue(path.read_text(encoding="utf-8").startswith(HEADER))
        environment = load_accounts_csv(path, "ACP-001-03", check="mfa_enabled")
        self.assertEqual(2, len(environment["accounts"]))
        blank = write_template(self.root / "blank.csv", include_examples=False)
        self.assertEqual(HEADER + "\n", blank.read_text(encoding="utf-8"))


class KitRunTests(unittest.TestCase):
    def setUp(self):
        self._temporary = TemporaryDirectory()
        self.root = Path(self._temporary.name)

    def tearDown(self):
        self._temporary.cleanup()

    def run_kit(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "kit", *map(str, arguments)],
            cwd=EXAMPLE_ROOT, capture_output=True, text=True,
        )

    def test_both_controls_run_and_seal_verified_packs(self):
        for control, failing in ((MFA, "USR-005"), (REVIEW, "USR-003")):
            output = self.root / control.stem
            completed = self.run_kit(
                "run", "--accounts", SAMPLE, "--control", control,
                "--output-directory", output, "--evaluation-date", "2027-01-04",
                "--classification", "synthetic",
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            self.assertIn(f"Needs attention: {failing}", completed.stdout)
            self.assertIn("(VERIFIED)", completed.stdout)
            record = json.loads(next((output / "evidence").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(control.stem, record["control"]["id"])
            self.assertEqual("synthetic", record["metadata"]["data_classification"])
            self.assertTrue(record["provenance"]["environment_data"].startswith("outside-repository/"))
            self.assertTrue((output / "input" / "environment.json").is_file())

    def test_previous_run_gives_transitions_and_a_chain(self):
        first = self.root / "week-1"
        second = self.root / "week-2"
        self.assertEqual(0, main(["run", "--accounts", str(SAMPLE), "--control", str(REVIEW),
                                  "--output-directory", str(first), "--evaluation-date", "2027-01-04"]))
        fixed = self.root / "fixed.csv"
        fixed.write_text(SAMPLE.read_text(encoding="utf-8").replace("2026-08-14", "2027-01-08"), encoding="utf-8")
        self.assertEqual(0, main(["run", "--accounts", str(fixed), "--control", str(REVIEW),
                                  "--output-directory", str(second), "--evaluation-date", "2027-01-11",
                                  "--previous-run", str(first)]))
        decisions = {d["subject_id"]: d for d in json.loads((second / "assurance-decisions.json").read_text())}
        self.assertEqual("CONTROL_RECOVERY", decisions["USR-003"]["transition"])
        manifest = json.loads((second / "manifest.json").read_text(encoding="utf-8"))
        self.assertIsNotNone(manifest["previous_manifest_sha256"])

    def test_tampered_previous_run_is_refused(self):
        first = self.root / "week-1"
        main(["run", "--accounts", str(SAMPLE), "--control", str(REVIEW),
              "--output-directory", str(first), "--evaluation-date", "2027-01-04"])
        (first / "results.csv").write_text("edited\n", encoding="utf-8")
        completed = self.run_kit("run", "--accounts", SAMPLE, "--control", REVIEW,
                                 "--output-directory", self.root / "week-2", "--previous-run", first)
        self.assertNotEqual(0, completed.returncode)
        self.assertIn("no longer verifies", completed.stderr)

    def test_bad_csv_stops_before_writing_anything(self):
        bad = self.root / "bad.csv"
        bad.write_text("account_id,username,privileged\nA,a@x,yes\n", encoding="utf-8")
        output = self.root / "out"
        completed = self.run_kit("run", "--accounts", bad, "--control", MFA, "--output-directory", output)
        self.assertEqual(2, completed.returncode)
        self.assertIn("needs fixing", completed.stderr)
        self.assertFalse(output.exists())

    def test_unrelated_folder_is_never_cleared(self):
        output = self.root / "mine"
        output.mkdir()
        (output / "keep.txt").write_text("keep", encoding="utf-8")
        completed = self.run_kit("run", "--accounts", SAMPLE, "--control", MFA, "--output-directory", output)
        self.assertNotEqual(0, completed.returncode)
        self.assertTrue((output / "keep.txt").exists())

    def test_template_command_will_not_overwrite(self):
        path = self.root / "accounts.csv"
        self.assertEqual(0, self.run_kit("template", path).returncode)
        again = self.run_kit("template", path)
        self.assertNotEqual(0, again.returncode)

    def test_unsupported_control_is_explained(self):
        draft = EXAMPLE_ROOT.parents[1] / "skills" / "governance-as-code-check" / "reference" / "example-drafts" / "ACP-001-07-hardware-keys.yaml"
        completed = self.run_kit("run", "--accounts", SAMPLE, "--control", draft,
                                 "--output-directory", self.root / "out")
        self.assertEqual(2, completed.returncode)
        self.assertIn("Supported checks", completed.stderr)


if __name__ == "__main__":
    unittest.main()
