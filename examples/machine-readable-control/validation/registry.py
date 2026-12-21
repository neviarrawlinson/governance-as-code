"""Pick the validator that tests a control.

Each machine-readable control names its check in ``validation.engine_check``.
Controls written before that field existed fall back to their control ID.
Adding a control type means adding one validator module and one entry here.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from validation import access_review, validator


VALIDATION_ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class ControlEngine:
    check: str
    validator_id: str
    validator_path: Path
    evaluate: Callable[..., list]


ENGINES = {
    "mfa_enabled": ControlEngine(
        "mfa_enabled",
        "acp-001-03-synthetic-validator-v1",
        VALIDATION_ROOT / "validator.py",
        validator.evaluate_environment,
    ),
    "access_review_current": ControlEngine(
        "access_review_current",
        "acp-001-04-access-review-validator-v1",
        VALIDATION_ROOT / "access_review.py",
        access_review.evaluate_environment,
    ),
}

LEGACY_CHECKS = {"ACP-001-03": "mfa_enabled"}


def engine_for(control: dict[str, Any]) -> ControlEngine:
    definition = control["control"]
    check = (definition.get("validation") or {}).get("engine_check") or LEGACY_CHECKS.get(
        definition.get("id")
    )
    if check not in ENGINES:
        supported = ", ".join(sorted(ENGINES))
        raise ValueError(
            f"Control {definition.get('id')} has no automated check this kit can run "
            f"(validation.engine_check is {check!r}). Supported checks: {supported}."
        )
    return ENGINES[check]
