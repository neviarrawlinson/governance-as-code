import csv
import json
import shutil
import subprocess
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from automation import pipeline
from automation.pipeline import run_pipeline
from evidence.pack import (
    CSV_NAME,
    MANIFEST_CHECKSUM_NAME,
    MANIFEST_NAME,
    PACK_FAILED,
    PACK_OK,
    REPORT_NAME,
    build_pack,
    verify_pack,
)


EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
FAILURE_ENVIRONMENT = EXAMPLE_ROOT / "test-fixtures" / "identity-environment-failure.json"
EVALUATION_DATE = date(2026, 10, 7)
PACKED_AT = datetime(2026, 10, 7, 6, 0, tzinfo=timezone.utc)


class EvidencePackTests(unittest.TestCase):
    def setUp(self):
        self._temporary = TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self._original_environment = pipeline.ENVIRONMENT_PATH
        pipeline.ENVIRONMENT_PATH = FAILURE_ENVIRONMENT

    def tearDown(self):
        pipeline.ENVIRONMENT_PATH = self._original_environment
        self._temporary.cleanup()

    def _run(self, name="run", evaluation_date=EVALUATION_DATE):
        directory = self.root / name
        run_pipeline(
            evaluation_date=evaluation_date,
            output_directory=directory,
            generated_at=PACKED_AT,
        )
        return directory

    def test_pack_writes_csv_report_and_manifest_that_verify(self):
        directory = self._run()
        pack = build_pack(directory, packed_at=PACKED_AT)

        for name in (CSV_NAME, REPORT_NAME, MANIFEST_NAME, MANIFEST_CHECKSUM_NAME):
            self.assertTrue((directory / name).is_file(), name)
        manifest = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))
        listed = {entry["path"] for entry in manifest["files"]}
        self.assertIn(CSV_NAME, listed)
        self.assertIn(REPORT_NAME, listed)
        self.assertNotIn(MANIFEST_NAME, listed)
        self.assertEqual(pack.file_count, len(listed))
        self.assertTrue(manifest["trusted"])
        self.assertIsNone(manifest["previous_manifest_sha256"])

        result = verify_pack(directory)
        self.assertEqual(PACK_OK, result.status, result)

    def test_csv_has_one_row_per_account_with_evidence_hash(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        with (directory / CSV_NAME).open(encoding="utf-8", newline="") as csv_file:
            rows = {row["account_id"]: row for row in csv.DictReader(csv_file)}
        self.assertEqual({"USR-001", "USR-002", "USR-003", "SVC-001", "USR-004"}, set(rows))
        self.assertEqual("FAIL", rows["USR-004"]["governance_outcome"])
        self.assertEqual("ESCALATE", rows["USR-004"]["assurance_action"])
        self.assertEqual("EXC-001", rows["SVC-001"]["exception_id"])
        self.assertEqual("85", rows["SVC-001"]["days_until_exception_expires"])
        self.assertRegex(rows["USR-001"]["evidence_sha256"], r"^[0-9a-f]{64}$")

    def test_expiring_exceptions_respect_the_window(self):
        directory = self._run()
        within = build_pack(directory, expiry_window_days=90, packed_at=PACKED_AT)
        self.assertEqual(["SVC-001"], [item.account_id for item in within.expiring_exceptions])
        self.assertEqual(85, within.expiring_exceptions[0].days_remaining)

        outside = build_pack(directory, expiry_window_days=30, packed_at=PACKED_AT)
        self.assertEqual([], outside.expiring_exceptions)

    def test_expired_exception_is_not_listed_as_expiring(self):
        directory = self._run()
        pack = build_pack(directory, expiry_window_days=365, packed_at=PACKED_AT)
        self.assertNotIn("USR-004", [item.account_id for item in pack.expiring_exceptions])

    def test_report_is_escaped_and_names_the_control(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        report = (directory / REPORT_NAME).read_text(encoding="utf-8")
        self.assertIn("ACP-001-03", report)
        self.assertIn("Every evidence record matched its checksum", report)
        self.assertIn("SVC-001", report)
        self.assertNotIn("<script", report)

    def test_report_only_claims_synthetic_data_when_it_is(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        report = (directory / REPORT_NAME).read_text(encoding="utf-8")
        self.assertIn("built on synthetic data", report)

        for evidence_path in (directory / "evidence").glob("*.json"):
            record = json.loads(evidence_path.read_text(encoding="utf-8"))
            record["metadata"]["data_classification"] = "confidential"
            evidence_path.write_text(json.dumps(record), encoding="utf-8")
        build_pack(directory, packed_at=PACKED_AT)
        report = (directory / REPORT_NAME).read_text(encoding="utf-8")
        self.assertNotIn("built on synthetic data", report)
        self.assertIn("classified as confidential", report)

    def test_manifests_chain_to_the_previous_pack(self):
        first = self._run("first")
        first_pack = build_pack(first, packed_at=PACKED_AT)
        second = self._run("second", date(2026, 10, 14))
        build_pack(second, previous_manifest_path=first_pack.manifest_path, packed_at=PACKED_AT)

        manifest = json.loads((second / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(first_pack.manifest_sha256, manifest["previous_manifest_sha256"])
        self.assertEqual(PACK_OK, verify_pack(second, first_pack.manifest_sha256).status)
        broken_link = verify_pack(second, "0" * 64)
        self.assertEqual(PACK_FAILED, broken_link.status)

    def test_edit_after_sealing_is_reported(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        csv_path = directory / CSV_NAME
        csv_path.write_text(csv_path.read_text(encoding="utf-8").replace("FAIL", "PASS"), encoding="utf-8")

        result = verify_pack(directory)
        self.assertEqual(PACK_FAILED, result.status)
        self.assertEqual([CSV_NAME], result.changed)

    def test_missing_added_and_manifest_edits_are_reported(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        (directory / "run-summary.md").unlink()
        (directory / "extra.txt").write_text("added later", encoding="utf-8")
        self.assertEqual(["run-summary.md"], verify_pack(directory).missing)
        self.assertEqual(["extra.txt"], verify_pack(directory).unexpected)

        manifest_path = directory / MANIFEST_NAME
        manifest_path.write_text(manifest_path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        result = verify_pack(directory)
        self.assertEqual(PACK_FAILED, result.status)
        self.assertIn("The manifest was changed after the pack was sealed.", result.problems)

    def test_evidence_record_that_no_longer_matches_its_checksum_fails(self):
        directory = self._run()
        evidence = sorted((directory / "evidence").glob("*.json"))[0]
        evidence.write_text(evidence.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        build_pack(directory, packed_at=PACKED_AT)
        result = verify_pack(directory)
        self.assertEqual(PACK_FAILED, result.status)
        self.assertEqual([f"evidence/{evidence.name}"], result.evidence_mismatches)

    def test_manifest_cannot_point_outside_the_pack(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        manifest_path = directory / MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"].append({"path": "../outside.txt", "sha256": "0" * 64, "bytes": 0})
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        result = verify_pack(directory)
        self.assertEqual(PACK_FAILED, result.status)
        self.assertTrue(any("unsafe path" in problem for problem in result.problems))

    def test_missing_manifest_fails(self):
        directory = self._run()
        result = verify_pack(directory)
        self.assertEqual(PACK_FAILED, result.status)

    def test_pack_moved_to_another_folder_still_verifies(self):
        directory = self._run()
        build_pack(directory, packed_at=PACKED_AT)
        moved = self.root / "handed-to-auditor"
        shutil.copytree(directory, moved)
        self.assertEqual(PACK_OK, verify_pack(moved).status)

    def test_command_line_tools(self):
        directory = self._run()
        built = subprocess.run(
            [sys.executable, "-m", "evidence.pack_cli", str(directory)],
            cwd=EXAMPLE_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        self.assertIn("Manifest SHA-256", built.stdout)

        verified = subprocess.run(
            [sys.executable, "-m", "evidence.verify_pack", str(directory)],
            cwd=EXAMPLE_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(0, verified.returncode, verified.stdout + verified.stderr)
        self.assertIn("Status: VERIFIED", verified.stdout)

        (directory / CSV_NAME).write_text("edited\n", encoding="utf-8")
        failed = subprocess.run(
            [sys.executable, "-m", "evidence.verify_pack", str(directory)],
            cwd=EXAMPLE_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(1, failed.returncode)
        self.assertIn("results.csv", failed.stdout)


class SpreadsheetSafetyTests(unittest.TestCase):
    def test_formula_like_values_are_neutralised(self):
        from evidence.pack import _spreadsheet_safe

        self.assertEqual("'=HYPERLINK(1)", _spreadsheet_safe("=HYPERLINK(1)"))
        self.assertEqual("'@cmd", _spreadsheet_safe("@cmd"))
        self.assertEqual("USR-001", _spreadsheet_safe("USR-001"))
        self.assertEqual(85, _spreadsheet_safe(85))


if __name__ == "__main__":
    unittest.main()
