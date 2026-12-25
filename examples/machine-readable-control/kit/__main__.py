"""Run a Governance as Code control against your own account list.

    python -m kit template my-accounts.csv
    python -m kit run --accounts my-accounts.csv --control controls/ACP-001-04.yaml \\
        --output-directory my-run-2027-01-04

See KIT.md for the full walkthrough.
"""

import argparse
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from automation.pipeline import complete_pipeline, prepare_pipeline
from evidence.pack import PACK_OK, build_pack, verify_pack
from kit.csv_import import CsvImportError, load_accounts_csv, write_environment, write_template
from validation.registry import engine_for


MARKER_NAME = ".gac-kit-output"
TRUSTED_STATE_NAME = "trusted-assurance-state.json"


def _prepare_output_directory(directory: Path) -> None:
    if directory.exists() and any(directory.iterdir()):
        if not (directory / MARKER_NAME).exists():
            sys.exit(
                f"{directory} already has files that this kit did not create. "
                "Choose a new folder for each run."
            )
        shutil.rmtree(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / MARKER_NAME).write_text("Created by python -m kit run.\n", encoding="utf-8")


def _template(args: argparse.Namespace) -> int:
    if args.path.exists():
        sys.exit(f"{args.path} already exists. Pick a new file name.")
    write_template(args.path, include_examples=not args.blank)
    print(f"Wrote {args.path}. Fill in one row per account, then run python -m kit run.")
    return 0


def _run(args: argparse.Namespace) -> int:
    control_path = args.control.resolve()
    control = yaml.safe_load(control_path.read_text(encoding="utf-8"))
    engine = engine_for(control)
    control_id = control["control"]["id"]
    evaluation_date = args.evaluation_date or datetime.now(timezone.utc).date()
    generated_at = datetime.now(timezone.utc)

    try:
        environment = load_accounts_csv(
            args.accounts,
            control_id,
            check=engine.check,
            scope=control["control"]["requirement"].get("scope"),
            data_classification=args.classification,
            generated_at=generated_at.isoformat().replace("+00:00", "Z"),
        )
    except CsvImportError as error:
        print(f"{args.accounts} needs fixing before it can be checked:", file=sys.stderr)
        for problem in error.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 2

    output = args.output_directory
    _prepare_output_directory(output)
    environment_path = write_environment(environment, output / "input" / "environment.json")

    previous_state = previous_manifest = None
    if args.previous_run is not None:
        previous_manifest = args.previous_run / "manifest.json"
        candidate = args.previous_run / TRUSTED_STATE_NAME
        if not previous_manifest.is_file():
            sys.exit(f"{args.previous_run} has no manifest.json, so it is not a sealed run.")
        if verify_pack(args.previous_run).status != PACK_OK:
            sys.exit(f"{args.previous_run} no longer verifies, so it cannot be used as history.")
        previous_state = candidate if candidate.is_file() else None

    prepared = prepare_pipeline(
        evaluation_date,
        output,
        generated_at,
        control_path=control_path,
        environment_path=environment_path,
    )
    run = complete_pipeline(prepared, previous_state_path=previous_state)
    pack = build_pack(
        output,
        previous_manifest_path=previous_manifest,
        expiry_window_days=args.expiry_window_days,
        packed_at=generated_at,
    )
    check = verify_pack(output)

    counts: dict[str, int] = {}
    for decision in run.decisions:
        counts[decision.governance_outcome] = counts.get(decision.governance_outcome, 0) + 1
    print(f"{control_id} {control['control']['title']}, evaluated {evaluation_date.isoformat()}")
    print(f"  Accounts checked: {len(run.decisions)}")
    for outcome in ("PASS", "FAIL", "APPROVED_EXCEPTION", "NOT_APPLICABLE"):
        print(f"  {outcome}: {counts.get(outcome, 0)}")
    for decision in run.decisions:
        if decision.governance_outcome == "FAIL":
            print(f"  Needs attention: {decision.subject_id}")
    for item in pack.expiring_exceptions:
        print(
            f"  Exception {item.exception_id} for {item.account_id} expires "
            f"{item.expiration_date}, {item.days_remaining} days away"
        )
    if previous_state is None and args.previous_run is not None:
        print("  The previous run had no trusted history, so nothing was compared.")
    print(f"  Evidence pack: {output} ({check.status})")
    print(f"  Open {pack.report_path} in a browser to read the report.")
    return 0 if run.succeeded and check.status == PACK_OK else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m kit", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    template = commands.add_parser("template", help="Write a CSV template to fill in")
    template.add_argument("path", type=Path)
    template.add_argument("--blank", action="store_true", help="Leave out the two example rows")
    template.set_defaults(handler=_template)

    run = commands.add_parser("run", help="Check a filled-in CSV against a control and seal the result")
    run.add_argument("--accounts", type=Path, required=True, help="Your filled-in accounts CSV")
    run.add_argument("--control", type=Path, required=True, help="Control YAML, for example controls/ACP-001-04.yaml")
    run.add_argument("--output-directory", type=Path, required=True, help="A new folder for this run")
    run.add_argument("--evaluation-date", type=date.fromisoformat, help="YYYY-MM-DD, default today (UTC)")
    run.add_argument("--previous-run", type=Path, help="Last run's folder, to compare and chain the packs")
    run.add_argument("--classification", default="confidential",
                     help="Data classification recorded in the evidence (default confidential)")
    run.add_argument("--expiry-window-days", type=int, default=90)
    run.set_defaults(handler=_run)

    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
