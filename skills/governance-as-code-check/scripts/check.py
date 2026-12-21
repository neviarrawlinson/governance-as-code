"""Run the pinned Governance as Code engine and write the results.

Usage:
    python scripts/check.py --environment run/environment.json \
        --evaluation-date 2026-12-21 --out run/ [--control controls/ACP-001-03.yaml]

Writes to --out:
    results.csv        one row per account, outcome and reason from the engine
    summary.md         counts, failures, exceptions expiring soon
    run-manifest.json  SHA-256 of every input and output, engine commit

Every PASS, FAIL, APPROVED_EXCEPTION and NOT_APPLICABLE comes from
engine/validator.py. This script only counts and formats.
"""
import argparse
import csv
import io
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    SKILL_ROOT,
    SUPPORTED_ENGINE_CHECKS,
    VALIDATOR_PATH,
    fail,
    load_pinned_engine,
    sha256_bytes,
    sha256_file,
)

STOCK_CONTROL = SKILL_ROOT / "controls" / "ACP-001-03.yaml"
OUTCOME_ORDER = ("FAIL", "APPROVED_EXCEPTION", "PASS", "NOT_APPLICABLE")


def control_is_runnable(control: dict, control_path: Path) -> None:
    if control_path.resolve() == STOCK_CONTROL.resolve():
        return
    check = (control.get("control", {}).get("validation", {}) or {}).get("engine_check")
    if check not in SUPPORTED_ENGINE_CHECKS:
        fail(
            f"Control {control_path.name} has engine_check '{check}'. The pinned engine "
            f"can only evaluate: {', '.join(sorted(SUPPORTED_ENGINE_CHECKS))}. "
            "Keep the control as a draft until the engine supports it."
        )


def render_results_csv(results) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["account_id", "username", "outcome", "reason", "exception_valid"])
    for r in results:
        writer.writerow([r.account_id, r.username, r.outcome, r.reason,
                         "" if r.exception_valid is None else str(r.exception_valid).lower()])
    return buffer.getvalue().encode("utf-8")


def render_summary(control, results, accounts, evaluation_date: date, provenance) -> bytes:
    c = control["control"]
    counts = Counter(r.outcome for r in results)
    lines = [
        f"# {c['id']} {c['title']}: check results",
        "",
        f"Evaluation date: {evaluation_date.isoformat()}",
        f"Accounts evaluated: {len(results)}",
        "",
        "| Outcome | Count |",
        "| --- | --- |",
    ]
    lines += [f"| {o} | {counts.get(o, 0)} |" for o in OUTCOME_ORDER]

    failures = [r for r in results if r.outcome == "FAIL"]
    lines += ["", "## Failures", ""]
    lines += [f"- {r.account_id} ({r.username}): {r.reason}" for r in failures] or ["None."]

    by_id = {a["account_id"]: a for a in accounts}
    watch = []
    for r in results:
        if r.outcome != "APPROVED_EXCEPTION":
            continue
        exp = date.fromisoformat(by_id[r.account_id]["exception"]["expiration_date"])
        days = (exp - evaluation_date).days
        if days <= 90:
            watch.append((days, r, exp))
    lines += ["", "## Approved exceptions expiring within 90 days", ""]
    lines += [
        f"- {r.account_id} ({r.username}): expires {exp.isoformat()}, {d} days from the evaluation date"
        for d, r, exp in sorted(watch, key=lambda w: w[0])
    ] or ["None."]

    if provenance.get("assumptions"):
        lines += ["", "## Assumptions made when preparing the data", ""]
        lines += [f"- {a}" for a in provenance["assumptions"]]

    lines += [
        "",
        "Outcomes were decided by the pinned engine, not by an AI model.",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--environment", type=Path, required=True)
    parser.add_argument("--evaluation-date", type=date.fromisoformat, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--control", type=Path, default=STOCK_CONTROL)
    args = parser.parse_args()

    validator, pin = load_pinned_engine()
    control = validator.load_control(args.control)
    control_is_runnable(control, args.control)
    environment = validator.load_environment(args.environment)

    results = validator.evaluate_environment(control, environment, args.evaluation_date)

    args.out.mkdir(parents=True, exist_ok=True)
    results_bytes = render_results_csv(results)
    summary_bytes = render_summary(control, results, environment["accounts"],
                                   args.evaluation_date, environment.get("provenance", {}))
    (args.out / "results.csv").write_bytes(results_bytes)
    (args.out / "summary.md").write_bytes(summary_bytes)

    manifest = {
        "control_id": control["control"]["id"],
        "control_version": str(control["control"].get("version")),
        "evaluation_date": args.evaluation_date.isoformat(),
        "engine": {
            "source_repository": pin["source_repository"],
            "source_commit": pin["source_commit"],
            "validator_sha256": sha256_file(VALIDATOR_PATH),
        },
        "inputs": {
            "control_file": args.control.name,
            "control_sha256": sha256_file(args.control),
            "environment_file": args.environment.name,
            "environment_sha256": sha256_file(args.environment),
            "source_provenance": environment.get("provenance"),
        },
        "outputs": {
            "results.csv": sha256_bytes(results_bytes),
            "summary.md": sha256_bytes(summary_bytes),
        },
        "outcome_counts": dict(Counter(r.outcome for r in results)),
        "decided_by": "pinned engine (engine/validator.py)",
    }
    (args.out / "run-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print(summary_bytes.decode("utf-8"))
    print(f"Wrote results.csv, summary.md and run-manifest.json to {args.out}")


if __name__ == "__main__":
    main()
