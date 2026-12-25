"""Shared helpers for the Governance as Code check scripts.

Nothing in this module decides PASS or FAIL. Outcomes come only from
engine/validator.py, which is pinned by hash in engine/ENGINE_PIN.json.
"""
import hashlib
import json
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = SKILL_ROOT / "engine"
VALIDATOR_PATH = ENGINE_DIR / "validator.py"
PIN_PATH = ENGINE_DIR / "ENGINE_PIN.json"

# Fields the pinned engine reads from each account.
ENGINE_FIELDS = (
    "account_id",
    "username",
    "privileged",
    "remote_access",
    "sensitive_or_regulated_system_access",
    "mfa_enabled",
)
BOOLEAN_FIELDS = ENGINE_FIELDS[2:]

# Checks the pinned engine can actually perform.
SUPPORTED_ENGINE_CHECKS = {"mfa_enabled"}
SUPPORTED_SCOPES = {
    "all_active_accounts",
    "privileged_accounts",
    "remote_access",
    "sensitive_or_regulated_systems",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def fail(message: str, code: int = 2) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(code)


def load_pinned_engine():
    """Import the validator only if it matches the pinned hash."""
    pin = json.loads(PIN_PATH.read_text(encoding="utf-8"))
    actual = sha256_file(VALIDATOR_PATH)
    if actual != pin["validator_sha256"]:
        fail(
            "engine/validator.py does not match its pinned hash. "
            f"Expected {pin['validator_sha256']}, found {actual}. "
            "Refusing to run, because results would not be reproducible."
        )
    if str(SKILL_ROOT) not in sys.path:
        sys.path.insert(0, str(SKILL_ROOT))
    from engine import validator  # noqa: E402

    return validator, pin
