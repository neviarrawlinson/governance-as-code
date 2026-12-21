"""Run the ACP-001-03 MFA story locally in three short scenes.

The walkthrough reuses the existing pipeline. It does not change the control,
the validator or the sample data, and it never contacts GitHub. Scenes:

1. A failing week, using the preserved failure fixture, with no prior history.
2. The following week, using the remediated dataset, compared to scene 1.
3. A tampered evidence record, which must stop trust in the run.

Each week is also sealed as an evidence pack (CSV, HTML report, SHA-256
manifest linked to the week before). A last scene edits a sealed week 1
spreadsheet to show that the pack check catches changes made after the fact.
"""

import json
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from automation import pipeline
from automation.pipeline import PipelineRun, complete_pipeline, prepare_pipeline
from evidence.pack import (
    CSV_NAME,
    EvidencePack,
    PackVerification,
    build_pack,
    verify_pack,
)
from integrations.github.issues import Issue, IssueOperation, plan_event_operations


FAILURE_ENVIRONMENT = (
    pipeline.EXAMPLE_ROOT / "test-fixtures" / "identity-environment-failure.json"
)
REMEDIATED_ENVIRONMENT = pipeline.EXAMPLE_ROOT / "sample-data" / "identity-environment.json"
DEFAULT_OUTPUT_DIRECTORY = pipeline.EXAMPLE_ROOT / "generated-demo"

WEEK_ONE = date(2026, 10, 7)
WEEK_TWO = date(2026, 10, 14)
WEEK_THREE = date(2026, 10, 21)
SIMULATED_ISSUE_NUMBER = 1001
TAMPERED_SUBJECT = "SVC-001"
ALTERED_PACK_NAME = "week-1-altered-after-sealing"
ALTERED_SUBJECT = "USR-004"


@dataclass(frozen=True)
class DemoResult:
    week_one: PipelineRun
    week_two: PipelineRun
    week_two_issue_plan: list[IssueOperation]
    tampered: PipelineRun
    tampered_evidence_path: Path
    packs: dict[str, EvidencePack]
    verifications: dict[str, PackVerification]


class SimulatedIssueGateway:
    """Offline stand-in for GitHub that holds one open issue for the week 1 failure."""

    def __init__(self, failing_subject_ids: set[str]) -> None:
        self._failing_subject_ids = failing_subject_ids

    def find_open_issue(self, marker: str) -> Issue | None:
        for subject_id in self._failing_subject_ids:
            if f":{subject_id} -->" in marker:
                return Issue(
                    SIMULATED_ISSUE_NUMBER,
                    f"Simulated failure issue for {subject_id}",
                    "",
                )
        return None

    def ensure_labels(self, labels: tuple[str, ...]) -> None:
        return None

    def has_event_marker(self, issue: Issue, marker: str) -> bool:
        return False


@contextmanager
def _environment(path: Path):
    original = pipeline.ENVIRONMENT_PATH
    pipeline.ENVIRONMENT_PATH = path
    try:
        yield
    finally:
        pipeline.ENVIRONMENT_PATH = original


def _generated_at(evaluation_date: date) -> datetime:
    return datetime(
        evaluation_date.year,
        evaluation_date.month,
        evaluation_date.day,
        6,
        0,
        tzinfo=timezone.utc,
    )


def _tamper(evidence_paths: list[Path], subject_id: str) -> Path:
    """Edit one evidence record after it was written, without updating its checksum."""
    for path in evidence_paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["subject"]["account_id"] == subject_id:
            record["result"]["outcome"] = "PASS"
            record["result"]["reason"] = "Edited after generation to look like a clean pass."
            path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
            return path
    raise ValueError(f"No evidence record found for {subject_id}")


def _alter_sealed_csv(source: Path, destination: Path, subject_id: str) -> None:
    """Copy a sealed pack, then quietly change one row of its spreadsheet."""
    shutil.copytree(source, destination)
    csv_path = destination / CSV_NAME
    lines = csv_path.read_text(encoding="utf-8").splitlines(keepends=True)
    for index, line in enumerate(lines):
        if f",{subject_id}," in line:
            lines[index] = line.replace(",FAIL,", ",PASS,", 1).replace(
                ",ESCALATE,", ",RECORD,", 1
            )
            break
    else:
        raise ValueError(f"No CSV row found for {subject_id}")
    csv_path.write_text("".join(lines), encoding="utf-8", newline="")


def run_demo(output_directory: Path = DEFAULT_OUTPUT_DIRECTORY) -> DemoResult:
    output_directory = Path(output_directory)

    with _environment(FAILURE_ENVIRONMENT):
        prepared = prepare_pipeline(
            WEEK_ONE, output_directory / "week-1", _generated_at(WEEK_ONE)
        )
        week_one = complete_pipeline(prepared, previous_state_path=None)
    if week_one.trusted_state_path is None:
        raise RuntimeError("Week 1 did not produce a trusted state")

    with _environment(REMEDIATED_ENVIRONMENT):
        prepared = prepare_pipeline(
            WEEK_TWO, output_directory / "week-2", _generated_at(WEEK_TWO)
        )
        week_two = complete_pipeline(
            prepared, previous_state_path=week_one.trusted_state_path
        )
    if week_two.trusted_state_path is None:
        raise RuntimeError("Week 2 did not produce a trusted state")

    failing = {
        item.subject_id
        for item in week_one.decisions
        if item.governance_outcome == pipeline.FAIL
    }
    gateway = SimulatedIssueGateway(failing)
    issue_plan = [
        operation
        for event in week_two.events
        for operation in plan_event_operations(event, gateway)
    ]

    with _environment(REMEDIATED_ENVIRONMENT):
        prepared = prepare_pipeline(
            WEEK_THREE, output_directory / "week-3-tampered", _generated_at(WEEK_THREE)
        )
        tampered_path = _tamper(prepared.evidence_paths, TAMPERED_SUBJECT)
        tampered = complete_pipeline(
            prepared, previous_state_path=week_two.trusted_state_path
        )

    packs = {}
    previous_manifest = None
    for name, run, evaluation_date in (
        ("week-1", week_one, WEEK_ONE),
        ("week-2", week_two, WEEK_TWO),
        ("week-3-tampered", tampered, WEEK_THREE),
    ):
        packs[name] = build_pack(
            output_directory / name,
            previous_manifest_path=previous_manifest,
            packed_at=_generated_at(evaluation_date),
        )
        previous_manifest = packs[name].manifest_path

    _alter_sealed_csv(
        output_directory / "week-1", output_directory / ALTERED_PACK_NAME, ALTERED_SUBJECT
    )
    verifications = {
        name: verify_pack(output_directory / name)
        for name in (*packs, ALTERED_PACK_NAME)
    }

    return DemoResult(
        week_one=week_one,
        week_two=week_two,
        week_two_issue_plan=issue_plan,
        tampered=tampered,
        tampered_evidence_path=tampered_path,
        packs=packs,
        verifications=verifications,
    )


def unexpected_results(result: DemoResult) -> list[str]:
    """Return any way the demo diverged from the story it is meant to tell."""
    problems = []

    def decision(run: PipelineRun, subject_id: str):
        return next(item for item in run.decisions if item.subject_id == subject_id)

    first = decision(result.week_one, "USR-004")
    if (first.governance_outcome, first.assurance_action) != ("FAIL", "ESCALATE"):
        problems.append("Week 1 should show USR-004 as FAIL and ESCALATE.")
    if not result.week_one.succeeded:
        problems.append("Week 1 should succeed even though a control failed.")
    second = decision(result.week_two, "USR-004")
    if (second.governance_outcome, second.transition) != ("PASS", "CONTROL_RECOVERY"):
        problems.append("Week 2 should show USR-004 as PASS and CONTROL_RECOVERY.")
    if [item.operation for item in result.week_two_issue_plan] != [
        "COMMENT_ISSUE",
        "CLOSE_ISSUE",
    ]:
        problems.append("Week 2 should preview a comment and close on the failure issue.")
    third = decision(result.tampered, TAMPERED_SUBJECT)
    if (third.integrity_status, third.assurance_action) != ("MISMATCH", "HALT_TRUST"):
        problems.append("Week 3 should show the edited record as MISMATCH and HALT_TRUST.")
    if result.tampered.succeeded or result.tampered.trusted_state_path is not None:
        problems.append("Week 3 should fail and save no trusted history.")
    statuses = {name: item.status for name, item in result.verifications.items()}
    if statuses != {
        "week-1": "VERIFIED",
        "week-2": "VERIFIED",
        "week-3-tampered": "FAILED",
        ALTERED_PACK_NAME: "FAILED",
    }:
        problems.append(
            "Pack checks should pass for weeks 1 and 2 and fail for week 3 and the altered copy."
        )
    if result.verifications[ALTERED_PACK_NAME].changed != [CSV_NAME]:
        problems.append("The altered pack check should name results.csv as changed.")
    if [item.account_id for item in result.packs["week-1"].expiring_exceptions] != [
        TAMPERED_SUBJECT
    ]:
        problems.append("Week 1 should warn that the SVC-001 exception expires soon.")
    return problems


def _table(run: PipelineRun) -> list[str]:
    lines = [
        f"  {'Account':<9}{'Outcome':<20}{'Evidence':<10}{'Action':<12}Change",
    ]
    for item in run.decisions:
        lines.append(
            f"  {item.subject_id:<9}{item.governance_outcome:<20}"
            f"{item.integrity_status:<10}{item.assurance_action:<12}"
            f"{item.transition or '-'}"
        )
    return lines


def _verification_note(item: PackVerification) -> str:
    if item.status == "VERIFIED":
        return "every file matches"
    if item.changed:
        return "changed after sealing: " + ", ".join(item.changed)
    if item.evidence_mismatches:
        return "evidence checksum mismatch: " + ", ".join(
            Path(path).name for path in item.evidence_mismatches
        )
    return "; ".join(item.problems + item.missing + item.unexpected)


def _pack_lines(result: DemoResult, name: str) -> list[str]:
    pack = result.packs[name]
    lines = [
        f"  Evidence pack sealed: {pack.file_count} files, manifest "
        f"{pack.manifest_sha256[:12]}, report {pack.report_path.name}",
    ]
    for item in pack.expiring_exceptions:
        lines.append(
            f"  Exception watch: {item.exception_id} for {item.account_id} expires "
            f"{item.expiration_date}, {item.days_remaining} days away"
        )
    return lines


def render(result: DemoResult, output_directory: Path) -> str:
    lines = [
        "Governance as Code demo: control ACP-001-03 (MFA), synthetic data only",
        "",
        f"Week 1 ({WEEK_ONE.isoformat()}): first run, no earlier history",
        *_table(result.week_one),
        "  USR-004 is a privileged account with MFA off and an exception that",
        "  expired on 2026-06-30, so it fails and is escalated. The run itself",
        "  still succeeds: a control failure is not a pipeline failure.",
        "  This run is saved as trusted history.",
        *_pack_lines(result, "week-1"),
        "",
        f"Week 2 ({WEEK_TWO.isoformat()}): MFA enabled for USR-004, compared to week 1",
        *_table(result.week_two),
        "  USR-004 now passes and is recorded as a recovery.",
        "  Issue actions previewed (simulated issue, GitHub is not contacted):",
    ]
    if result.week_two_issue_plan:
        for operation in result.week_two_issue_plan:
            lines.append(
                f"    {operation.operation} on issue #{operation.issue_number}"
            )
    else:
        lines.append("    none")
    lines.extend(_pack_lines(result, "week-2"))
    lines.extend(
        [
            "",
            f"Week 3 ({WEEK_THREE.isoformat()}): evidence edited after it was created",
            f"  After the evidence was written, the {TAMPERED_SUBJECT} file was edited to",
            "  say PASS instead of APPROVED_EXCEPTION. The table shows what the",
            "  validator actually found.",
            *_table(result.tampered),
            "  The hash check catches the edit, so the action is HALT_TRUST. The run",
            "  fails and no new trusted history is saved. Good news you can't verify",
            "  isn't trusted.",
            *_pack_lines(result, "week-3-tampered"),
            "",
            "After the fact: someone edits a sealed spreadsheet",
            f"  A copy of the week 1 pack had its {CSV_NAME} changed so {ALTERED_SUBJECT}",
            "  reads PASS. Checking every pack against its manifest:",
            *[
                f"  {name:<30}{item.status:<10}{_verification_note(item)}"
                for name, item in result.verifications.items()
            ],
            "",
            f"Run result: week 1 {'succeeded' if result.week_one.succeeded else 'failed'}, "
            f"week 2 {'succeeded' if result.week_two.succeeded else 'failed'}, "
            f"week 3 {'succeeded' if result.tampered.succeeded else 'failed (expected)'}",
            f"Files written to: {output_directory}",
        ]
    )
    return "\n".join(lines) + "\n"
