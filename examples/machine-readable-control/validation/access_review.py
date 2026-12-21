"""Validator for ACP-001-04: user access must be reviewed periodically.

Each active account needs an access review completed within the number of
days the control sets in ``requirement.review_frequency_days``. An account
with an overdue or missing review fails unless an approved, fully reviewed
and unexpired exception covers it. Inactive accounts are out of scope.
"""

from datetime import date
from typing import Any

from validation.validator import (
    APPROVED_EXCEPTION,
    FAIL,
    NOT_APPLICABLE,
    PASS,
    ValidationResult,
    _exception_failure,
)


SUPPORTED_SCOPES = {"active_accounts"}


def _review_frequency_days(control: dict[str, Any]) -> int:
    requirement = control["control"]["requirement"]
    scope = set(requirement.get("scope") or [])
    if not scope or not scope <= SUPPORTED_SCOPES:
        raise ValueError(f"Unsupported control scope: {sorted(scope - SUPPORTED_SCOPES) or 'none'}")
    frequency = requirement.get("review_frequency_days")
    if not isinstance(frequency, int) or isinstance(frequency, bool) or frequency <= 0:
        raise ValueError("requirement.review_frequency_days must be a positive whole number")
    return frequency


def _result(account, outcome, reason, exception_valid=None) -> ValidationResult:
    return ValidationResult(
        account_id=account["account_id"],
        username=account["username"],
        outcome=outcome,
        reason=reason,
        exception_valid=exception_valid,
    )


def evaluate_account(
    account: dict[str, Any], control: dict[str, Any], evaluation_date: date
) -> ValidationResult:
    frequency = _review_frequency_days(control)

    if account.get("active", True) is not True:
        return _result(account, NOT_APPLICABLE, "The account is not active, so no access review is required.")

    review_text = account.get("last_access_review_date")
    review_date = None
    if isinstance(review_text, str) and review_text:
        try:
            review_date = date.fromisoformat(review_text)
        except ValueError:
            review_date = None

    if review_date is not None and review_date > evaluation_date:
        problem = f"The recorded access review date {review_date.isoformat()} is after the evaluation date."
    elif review_date is None:
        problem = "No completed access review is recorded for the account."
    else:
        age = (evaluation_date - review_date).days
        if age <= frequency:
            return _result(
                account,
                PASS,
                f"Access was last reviewed on {review_date.isoformat()}, {age} days ago, "
                f"within the {frequency}-day requirement.",
            )
        problem = (
            f"Access was last reviewed on {review_date.isoformat()}, {age} days ago, "
            f"which is past the {frequency}-day requirement."
        )

    exception = account.get("exception")
    if not isinstance(exception, dict):
        return _result(account, FAIL, f"{problem} No exception exists.")

    exception_failure = _exception_failure(exception, evaluation_date)
    if exception_failure:
        return _result(account, FAIL, f"{problem} {exception_failure}", exception_valid=False)

    return _result(
        account,
        APPROVED_EXCEPTION,
        f"{problem} An approved, fully reviewed and unexpired exception covers it.",
        exception_valid=True,
    )


def evaluate_environment(
    control: dict[str, Any], environment: dict[str, Any], evaluation_date: date
) -> list[ValidationResult]:
    return [evaluate_account(account, control, evaluation_date) for account in environment["accounts"]]
