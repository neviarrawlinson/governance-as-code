"""End-to-end self test on the synthetic samples. Run: python scripts/selftest.py"""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def run(*args, ok=True):
    proc = subprocess.run([PY, *map(str, args)], cwd=ROOT, capture_output=True, text=True)
    if ok and proc.returncode != 0:
        raise SystemExit(f"FAILED: {' '.join(map(str, args))}\n{proc.stdout}{proc.stderr}")
    if not ok and proc.returncode == 0:
        raise SystemExit(f"EXPECTED FAILURE but passed: {' '.join(map(str, args))}")
    return proc


def outcomes(path):
    with open(path, newline="", encoding="utf-8") as f:
        return {r["account_id"]: r["outcome"] for r in csv.DictReader(f)}


EXPECTED_OKTA = {
    "00u1a": "PASS", "00u1b": "PASS", "00u1c": "FAIL", "00u1d": "FAIL",
    "00u1e": "NOT_APPLICABLE", "00u1g": "APPROVED_EXCEPTION"}

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    run("scripts/prepare.py", "--csv", "samples/okta-style-users.csv", "--mapping", "mappings/okta-style.json",
        "--exceptions", "samples/okta-style-exceptions.csv", "--out", t / "okta/environment.json")
    run("scripts/check.py", "--environment", t / "okta/environment.json", "--evaluation-date", "2026-12-21", "--out", t / "okta")
    assert outcomes(t / "okta/results.csv") == EXPECTED_OKTA
    run("scripts/verify.py", "--run", t / "okta", "--environment", t / "okta/environment.json")

    # Same exception evaluated after it expires must fail.
    run("scripts/check.py", "--environment", t / "okta/environment.json", "--evaluation-date", "2027-03-01", "--out", t / "later")
    assert outcomes(t / "later/results.csv")["00u1g"] == "FAIL"

    # Tampering is caught.
    rc = t / "okta/results.csv"
    rc.write_text(rc.read_text().replace(",FAIL,", ",PASS,"))
    run("scripts/verify.py", "--run", t / "okta", "--environment", t / "okta/environment.json", ok=False)

    # Ambiguous values stop the run instead of being guessed.
    run("scripts/prepare.py", "--csv", "samples/ad-style-users.csv", "--mapping", "mappings/ad-style.json",
        "--out", t / "ad/environment.json", ok=False)

    # Entra preset runs and records its assumptions.
    run("scripts/prepare.py", "--csv", "samples/entra-style-registration.csv", "--mapping", "mappings/entra-style.json",
        "--out", t / "entra/environment.json")
    run("scripts/check.py", "--environment", t / "entra/environment.json", "--evaluation-date", "2026-12-21", "--out", t / "entra")
    assert "Assumptions" in (t / "entra/summary.md").read_text()

    # Lint: supported draft is runnable, unsupported draft is refused by check.
    assert "RUNNABLE" in run("scripts/lint_control.py", "reference/example-drafts/ACP-001-08-remote-mfa.yaml").stdout
    assert "DRAFT ONLY" in run("scripts/lint_control.py", "reference/example-drafts/ACP-001-07-hardware-keys.yaml").stdout
    run("scripts/check.py", "--control", "reference/example-drafts/ACP-001-07-hardware-keys.yaml",
        "--environment", t / "okta/environment.json", "--evaluation-date", "2026-12-21", "--out", t / "x", ok=False)

    # Sealing uses the repository pipeline, so it runs only inside the repository.
    if (ROOT.parents[1] / "examples" / "machine-readable-control" / "evidence" / "pack.py").exists():
        run("scripts/seal.py", "--environment", t / "okta/environment.json", "--evaluation-date", "2026-12-21",
            "--out", t / "pack")
        with open(t / "pack/results.csv", newline="", encoding="utf-8") as f:
            sealed = {r["account_id"]: r["governance_outcome"] for r in csv.DictReader(f)}
        assert sealed == EXPECTED_OKTA, sealed
        run("scripts/seal.py", "--environment", t / "okta/environment.json", "--evaluation-date", "2026-12-21",
            "--out", t / "pack", ok=False)  # refuses a folder that is not empty
        print("seal: sealed pack matches the quick check")
    else:
        print("seal: skipped (repository pipeline not found)")

print("selftest: all checks passed")
