import unittest
from datetime import date
from pathlib import Path

from validation.access_review import evaluate_account
from validation.registry import ENGINES, engine_for
from validation.validator import load_control


EXAMPLE_ROOT = Path(__file__).resolve().parents[2]
CONTROL = load_control(EXAMPLE_ROOT / "controls" / "ACP-001-04.yaml")
TODAY = date(2027, 1, 4)
GOOD_EXCEPTION = {
    "exception_id": "EXC-9",
    "status": "approved",
    "risk_review_completed": True,
    "security_approval": True,
    "governance_approval": True,
    "expiration_date": "2027-02-01",
}


def account(**fields):
    return {"account_id": "A-1", "username": "a@example.test", **fields}


class AccessReviewTests(unittest.TestCase):
    def outcome(self, **fields):
        return evaluate_account(account(**fields), CONTROL, TODAY)

    def test_recent_review_passes(self):
        result = self.outcome(last_access_review_date="2026-12-01")
        self.assertEqual("PASS", result.outcome)
        self.assertIn("34 days ago", result.reason)

    def test_review_exactly_on_the_limit_passes(self):
        self.assertEqual("PASS", self.outcome(last_access_review_date="2026-10-06").outcome)

    def test_overdue_review_fails(self):
        result = self.outcome(last_access_review_date="2026-10-05")
        self.assertEqual("FAIL", result.outcome)
        self.assertIn("91 days ago", result.reason)

    def test_missing_or_unreadable_review_fails(self):
        self.assertEqual("FAIL", self.outcome().outcome)
        self.assertEqual("FAIL", self.outcome(last_access_review_date="last spring").outcome)

    def test_future_review_date_fails(self):
        result = self.outcome(last_access_review_date="2027-02-01")
        self.assertEqual("FAIL", result.outcome)
        self.assertIn("after the evaluation date", result.reason)

    def test_inactive_account_is_not_applicable(self):
        self.assertEqual("NOT_APPLICABLE", self.outcome(active=False).outcome)

    def test_valid_exception_covers_overdue_review(self):
        result = self.outcome(exception=GOOD_EXCEPTION)
        self.assertEqual("APPROVED_EXCEPTION", result.outcome)
        self.assertTrue(result.exception_valid)

    def test_expired_or_incomplete_exception_fails(self):
        expired = dict(GOOD_EXCEPTION, expiration_date="2026-12-31")
        self.assertEqual("FAIL", self.outcome(exception=expired).outcome)
        unapproved = dict(GOOD_EXCEPTION, governance_approval=False)
        result = self.outcome(exception=unapproved)
        self.assertEqual("FAIL", result.outcome)
        self.assertFalse(result.exception_valid)

    def test_frequency_comes_from_the_control(self):
        monthly = {"control": dict(CONTROL["control"], requirement=dict(
            CONTROL["control"]["requirement"], review_frequency_days=30))}
        result = evaluate_account(account(last_access_review_date="2026-12-01"), monthly, TODAY)
        self.assertEqual("FAIL", result.outcome)

    def test_bad_frequency_or_scope_is_rejected(self):
        for change in ({"review_frequency_days": 0}, {"review_frequency_days": "90"}, {"scope": ["everyone"]}):
            control = {"control": dict(CONTROL["control"], requirement=dict(
                CONTROL["control"]["requirement"], **change))}
            with self.assertRaises(ValueError):
                evaluate_account(account(last_access_review_date="2026-12-01"), control, TODAY)


class RegistryTests(unittest.TestCase):
    def test_each_control_finds_its_engine(self):
        mfa = load_control(EXAMPLE_ROOT / "controls" / "ACP-001-03.yaml")
        self.assertEqual("mfa_enabled", engine_for(mfa).check)
        self.assertEqual("access_review_current", engine_for(CONTROL).check)

    def test_validator_files_exist(self):
        for engine in ENGINES.values():
            self.assertTrue(engine.validator_path.is_file(), engine.validator_path)

    def test_unknown_check_is_refused_with_the_supported_list(self):
        control = {"control": {"id": "X-1", "validation": {"engine_check": "hardware_key_enrolled"}}}
        with self.assertRaisesRegex(ValueError, "access_review_current, mfa_enabled"):
            engine_for(control)


if __name__ == "__main__":
    unittest.main()
