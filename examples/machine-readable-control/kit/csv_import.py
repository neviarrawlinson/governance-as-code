"""Turn a filled-in accounts CSV into the environment file the pipeline reads.

The template has one row per account. Yes/no columns accept yes, no, true,
false, y, n, 1 or 0 in any case. Anything else stops the import with the row
and column named, because guessing would change what the result proves.

An exception in a row only applies to the control named in its
``exception_control_id`` column, so one CSV can feed every control in the kit.
"""

import csv
import json
from datetime import date
from pathlib import Path
from typing import Any


TEMPLATE_COLUMNS = (
    "account_id",
    "username",
    "active",
    "privileged",
    "remote_access",
    "sensitive_or_regulated_system_access",
    "mfa_enabled",
    "last_access_review_date",
    "exception_control_id",
    "exception_id",
    "exception_status",
    "exception_risk_review_completed",
    "exception_security_approval",
    "exception_governance_approval",
    "exception_expiration_date",
)
REQUIRED_COLUMNS = ("account_id", "username")
YES_NO_COLUMNS = (
    "active",
    "privileged",
    "remote_access",
    "sensitive_or_regulated_system_access",
    "mfa_enabled",
)
EXCEPTION_YES_NO = (
    "exception_risk_review_completed",
    "exception_security_approval",
    "exception_governance_approval",
)
ALL_ACTIVE_ACCOUNTS = "all_active_accounts"
DEFAULTS = {"active": True}
COLUMNS_BY_CHECK = {
    "mfa_enabled": (
        "privileged",
        "remote_access",
        "sensitive_or_regulated_system_access",
        "mfa_enabled",
    ),
    "access_review_current": ("last_access_review_date",),
}
TRUE_VALUES = {"yes", "true", "y", "1"}
FALSE_VALUES = {"no", "false", "n", "0"}

TEMPLATE_EXAMPLE_ROWS = (
    ("USR-001", "admin@example.test", "yes", "yes", "no", "no", "yes", "2026-11-15", "", "", "", "", "", "", ""),
    ("SVC-001", "service.account@example.test", "yes", "yes", "no", "no", "no", "2026-10-01",
     "ACP-001-03", "EXC-001", "approved", "yes", "yes", "yes", "2027-03-31"),
)


class CsvImportError(ValueError):
    """Raised with every problem found, so people can fix the file in one pass."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def write_template(path: Path, include_examples: bool = True) -> Path:
    path = Path(path)
    with path.open("w", encoding="utf-8", newline="") as template:
        writer = csv.writer(template, lineterminator="\n")
        writer.writerow(TEMPLATE_COLUMNS)
        if include_examples:
            writer.writerows(TEMPLATE_EXAMPLE_ROWS)
    return path


def _yes_no(value: str, column: str, line: int, problems: list[str]) -> bool | None:
    text = value.strip().lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    problems.append(f"Row {line}, column {column}: {value.strip()!r} is not yes or no.")
    return None


def _iso_date(value: str, column: str, line: int, problems: list[str]) -> str | None:
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        problems.append(f"Row {line}, column {column}: {text!r} is not a date in YYYY-MM-DD form.")
        return None


def load_accounts_csv(
    path: Path,
    control_id: str,
    check: str | None = None,
    scope: list[str] | None = None,
    data_classification: str = "confidential",
    environment_name: str = "imported_accounts",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Read the CSV and return an environment for one control.

    ``scope`` is the control's requirement scope. A control that covers every
    active account doesn't need the columns that narrow an MFA check.
    """
    problems: list[str] = []
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        headers = [header.strip() for header in (reader.fieldnames or [])]
        check_columns = COLUMNS_BY_CHECK.get(check, ())
        if check == "mfa_enabled" and scope and ALL_ACTIVE_ACCOUNTS in scope:
            check_columns = ("mfa_enabled",)
        needed = REQUIRED_COLUMNS + check_columns
        missing = [column for column in needed if column not in headers]
        if missing:
            raise CsvImportError(
                [f"The CSV is missing columns this control needs: {', '.join(missing)}."]
            )
        unknown = [header for header in headers if header and header not in TEMPLATE_COLUMNS]
        if unknown:
            problems.append(
                "Unrecognized columns (check the spelling against the template): "
                + ", ".join(unknown)
                + "."
            )
        rows = [
            {(key or "").strip(): (value or "") for key, value in row.items()}
            for row in reader
        ]

    accounts = []
    seen = set()
    for line, row in enumerate(rows, start=2):
        if not any(value.strip() for value in row.values()):
            continue
        account_id = row.get("account_id", "").strip()
        username = row.get("username", "").strip()
        if not account_id or not username:
            problems.append(f"Row {line}: account_id and username are both required.")
            continue
        if account_id in seen:
            problems.append(f"Row {line}: account_id {account_id} appears more than once.")
            continue
        seen.add(account_id)

        account: dict[str, Any] = {"account_id": account_id, "username": username}
        for column in YES_NO_COLUMNS:
            raw = row.get(column, "")
            if raw.strip():
                account[column] = _yes_no(raw, column, line, problems)
            elif column in DEFAULTS:
                account[column] = DEFAULTS[column]
            elif column in headers:
                problems.append(f"Row {line}, column {column}: blank. Enter yes or no.")
        review = _iso_date(row.get("last_access_review_date", ""), "last_access_review_date", line, problems)
        if review:
            account["last_access_review_date"] = review

        account["exception"] = None
        exception_id = row.get("exception_id", "").strip()
        if exception_id:
            exception_control = row.get("exception_control_id", "").strip()
            if not exception_control:
                problems.append(
                    f"Row {line}: exception {exception_id} needs exception_control_id, "
                    "the control it applies to."
                )
            elif exception_control == control_id:
                exception: dict[str, Any] = {
                    "exception_id": exception_id,
                    "status": row.get("exception_status", "").strip().lower(),
                }
                for column in EXCEPTION_YES_NO:
                    raw = row.get(column, "")
                    exception[column.removeprefix("exception_")] = (
                        _yes_no(raw, column, line, problems) if raw.strip() else False
                    )
                exception["expiration_date"] = _iso_date(
                    row.get("exception_expiration_date", ""), "exception_expiration_date", line, problems
                )
                account["exception"] = exception
        accounts.append(account)

    if not accounts and not problems:
        problems.append("The CSV has no account rows.")
    if problems:
        raise CsvImportError(problems)

    environment: dict[str, Any] = {
        "name": environment_name,
        "data_classification": data_classification,
        "source": f"accounts CSV: {Path(path).name}",
    }
    if generated_at:
        environment["generated_at"] = generated_at
    return {"environment": environment, "accounts": accounts}


def write_environment(environment: dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(environment, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path
