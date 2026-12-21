"""Confirm a run has not been edited and that the engine reproduces it.

Usage:
    python scripts/verify.py --run run/ --environment run/environment.json \
        [--control controls/ACP-001-03.yaml]

Checks, in order:
  1. results.csv and summary.md still match the hashes in run-manifest.json
  2. the control, environment and engine files match their recorded hashes
  3. running the pinned engine again gives byte-identical results.csv
Prints VERIFIED or MISMATCH with the reason. Exit code 0 only on VERIFIED.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import VALIDATOR_PATH, load_pinned_engine, sha256_file  # noqa: E402
from check import STOCK_CONTROL, render_results_csv  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--environment", type=Path, required=True)
    parser.add_argument("--control", type=Path, default=STOCK_CONTROL)
    args = parser.parse_args()

    manifest = json.loads((args.run / "run-manifest.json").read_text(encoding="utf-8"))
    problems = []

    for name, expected in manifest["outputs"].items():
        path = args.run / name
        if not path.exists():
            problems.append(f"{name} is missing")
        elif sha256_file(path) != expected:
            problems.append(f"{name} was changed after the run")

    if sha256_file(args.control) != manifest["inputs"]["control_sha256"]:
        problems.append("control file differs from the one used in the run")
    if sha256_file(args.environment) != manifest["inputs"]["environment_sha256"]:
        problems.append("environment file differs from the one used in the run")
    if sha256_file(VALIDATOR_PATH) != manifest["engine"]["validator_sha256"]:
        problems.append("engine differs from the one used in the run")

    if not problems:
        validator, _ = load_pinned_engine()
        control = validator.load_control(args.control)
        environment = validator.load_environment(args.environment)
        rerun = render_results_csv(validator.evaluate_environment(
            control, environment, date.fromisoformat(manifest["evaluation_date"])))
        if rerun != (args.run / "results.csv").read_bytes():
            problems.append("re-running the engine gave different results")

    if problems:
        print("MISMATCH")
        for p in problems:
            print(f"  - {p}")
        sys.exit(1)
    print("VERIFIED: outputs untouched, inputs unchanged, engine reproduces the results.")


if __name__ == "__main__":
    main()
