import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from assurance.decision import (
    ESCALATE,
    HALT_TRUST,
    RECORD,
    REVIEW,
    AssuranceDecision,
    decide_assurance,
)
from evidence.generator import generate_evidence_records, write_evidence_records
from evidence.integrity import (
    IntegrityVerification,
    VERIFIED,
    build_source_integrity,
    build_source_integrity_from_bytes,
    get_repository_commit,
    verify_evidence,
)
from events.generator import GovernanceEvent, generate_events, write_events
from automation.state import (
    build_trusted_state,
    load_trusted_state,
    previous_outcomes,
    write_trusted_state,
)
from validation.registry import engine_for
from validation.validator import (
    APPROVED_EXCEPTION,
    FAIL,
    NOT_APPLICABLE,
    PASS,
    ValidationResult,
)


EXAMPLE_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = EXAMPLE_ROOT.parents[1]
# A downloaded starter kit has no repository around it, so its own folder is
# the root that provenance paths are written relative to.
STARTER_KIT_MARKER = "STARTER-KIT-VERSION"
PROVENANCE_ROOT = (
    EXAMPLE_ROOT if (EXAMPLE_ROOT / STARTER_KIT_MARKER).is_file() else REPOSITORY_ROOT
)
CONTROL_PATH = EXAMPLE_ROOT / "controls" / "ACP-001-03.yaml"
ENVIRONMENT_PATH = EXAMPLE_ROOT / "sample-data" / "identity-environment.json"
VALIDATOR_PATH = EXAMPLE_ROOT / "validation" / "validator.py"
DEFAULT_OUTPUT_DIRECTORY = EXAMPLE_ROOT / "generated-assurance"

GOVERNANCE_OUTCOMES = (PASS, FAIL, APPROVED_EXCEPTION, NOT_APPLICABLE)
ASSURANCE_ACTIONS = (RECORD, REVIEW, ESCALATE, HALT_TRUST)


@dataclass(frozen=True)
class PreparedPipelineRun:
    control: dict[str, Any]
    environment: dict[str, Any]
    evaluation_date: date
    validation_results: list[ValidationResult]
    evidence_records: list[dict[str, Any]]
    evidence_paths: list[Path]
    output_directory: Path
    control_path: Path | None = None
    environment_path: Path | None = None
    validator_path: Path | None = None


@dataclass(frozen=True)
class PipelineRun:
    evaluation_date: str
    decisions: list[AssuranceDecision]
    integrity_results: list[IntegrityVerification]
    evidence_paths: list[Path]
    decisions_path: Path
    summary_path: Path
    summary: str
    succeeded: bool
    trusted_state_path: Path | None
    missing_subject_ids: list[str]
    events: list[GovernanceEvent]
    event_paths: list[Path]
    historical_comparison_allowed: bool


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _evaluation_date(explicit_date: date | None, generated_at: datetime) -> date:
    if explicit_date is not None:
        return explicit_date
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise ValueError("generated_at must include timezone information")
    return generated_at.astimezone(timezone.utc).date()


def _provenance_path(path: Path) -> str:
    """Repository files keep their repository path. Outside files keep only a name."""
    try:
        return Path(path).resolve().relative_to(PROVENANCE_ROOT.resolve()).as_posix()
    except ValueError:
        return f"outside-repository/{Path(path).name}"


def prepare_pipeline(
    evaluation_date: date,
    output_directory: Path = DEFAULT_OUTPUT_DIRECTORY,
    generated_at: datetime | None = None,
    control_path: Path | None = None,
    environment_path: Path | None = None,
) -> PreparedPipelineRun:
    """Validate, write evidence and checksums. Paths default to the module settings."""
    generated_at = generated_at or _utc_now()
    control_path = Path(control_path or CONTROL_PATH)
    environment_path = Path(environment_path or ENVIRONMENT_PATH)
    control_bytes = control_path.read_bytes()
    control = yaml.safe_load(control_bytes)
    engine = engine_for(control)
    validator_path = VALIDATOR_PATH if engine.check == "mfa_enabled" else engine.validator_path
    environment_bytes = environment_path.read_bytes()
    validator_bytes = validator_path.read_bytes()
    integrity = build_source_integrity_from_bytes(
        control_bytes, environment_bytes, validator_bytes
    )
    environment = json.loads(environment_bytes)
    validation_results = engine.evaluate(control, environment, evaluation_date)

    if integrity != build_source_integrity(
        control_path, environment_path, validator_path
    ):
        raise RuntimeError("Referenced source files changed during pipeline preparation")

    evidence_records = generate_evidence_records(
        control,
        environment,
        validation_results,
        evaluation_date,
        generated_at,
        integrity,
        get_repository_commit(PROVENANCE_ROOT),
        validator_id=engine.validator_id,
        provenance={
            "control_definition": _provenance_path(control_path),
            "environment_data": _provenance_path(environment_path),
            "validator_implementation": _provenance_path(validator_path),
        },
    )
    evidence_directory = output_directory / "evidence"
    evidence_paths = write_evidence_records(evidence_records, evidence_directory)
    return PreparedPipelineRun(
        control=control,
        environment=environment,
        evaluation_date=evaluation_date,
        validation_results=validation_results,
        evidence_records=evidence_records,
        evidence_paths=evidence_paths,
        output_directory=output_directory,
        control_path=control_path,
        environment_path=environment_path,
        validator_path=validator_path,
    )


def _summary(
    control_id: str,
    evaluation_date: date,
    decisions: list[AssuranceDecision],
    missing_subject_ids: list[str],
) -> str:
    governance_counts = Counter(item.governance_outcome for item in decisions)
    action_counts = Counter(item.assurance_action for item in decisions)
    lines = [
        "# Governance Assurance Run Summary",
        "",
        f"- Control ID: `{control_id}`",
        f"- Evaluation date: `{evaluation_date.isoformat()}`",
        "",
        "| Subject | Governance outcome | Integrity status | Assurance action | Transition | Reason |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in decisions:
        transition = item.transition or "None"
        lines.append(
            f"| {item.subject_id} | {item.governance_outcome} | "
            f"{item.integrity_status} | {item.assurance_action} | "
            f"{transition} | {item.reason} |"
        )
    lines.extend(
        [
            "",
            "## Aggregate Counts",
            "",
            "| Classification | Count |",
            "| --- | ---: |",
        ]
    )
    for outcome in GOVERNANCE_OUTCOMES:
        lines.append(f"| {outcome} | {governance_counts[outcome]} |")
    for action in ASSURANCE_ACTIONS:
        lines.append(f"| {action} | {action_counts[action]} |")
    if missing_subject_ids:
        lines.extend(
            [
                "",
                "## Subjects Missing from Current Environment",
                "",
                "These subjects existed in the prior trusted state but are absent "
                "from the current environment. No governance outcome was assigned:",
                "",
            ]
        )
        lines.extend(f"- `{subject_id}`" for subject_id in missing_subject_ids)
    return "\n".join(lines) + "\n"


def build_assurance_decision(
    control_id: str,
    evidence_record: dict[str, Any],
    integrity_result: IntegrityVerification,
    evaluation_date: date,
    previous_governance_outcome: str | None = None,
) -> AssuranceDecision:
    """Delegate existing evidence and integrity results to the decision engine."""
    return decide_assurance(
        control_id=control_id,
        subject_id=evidence_record["subject"]["account_id"],
        governance_outcome=evidence_record["result"]["outcome"],
        integrity_status=integrity_result.status,
        evaluation_date=evaluation_date,
        previous_governance_outcome=previous_governance_outcome,
    )


def complete_pipeline(
    prepared: PreparedPipelineRun,
    previous_state_path: Path | None = None,
    historical_comparison_allowed: bool = True,
    candidate_state_allowed: bool = True,
) -> PipelineRun:
    integrity_results = []
    decisions = []
    control_id = prepared.control["control"]["id"]
    prior_outcomes = {}
    if previous_state_path is not None and not historical_comparison_allowed:
        raise ValueError(
            "A prior trusted state cannot be used when historical comparison is prohibited"
        )
    if previous_state_path is not None:
        prior_outcomes = previous_outcomes(
            load_trusted_state(
                previous_state_path,
                control_id,
                current_evaluation_date=prepared.evaluation_date,
            )
        )

    for record, evidence_path in zip(
        prepared.evidence_records, prepared.evidence_paths, strict=True
    ):
        verification = verify_evidence(
            evidence_path,
            evidence_path.with_suffix(".json.sha256"),
            prepared.control_path or CONTROL_PATH,
            prepared.environment_path or ENVIRONMENT_PATH,
            prepared.validator_path or VALIDATOR_PATH,
        )
        integrity_results.append(verification)
        decisions.append(
            build_assurance_decision(
                control_id,
                record,
                verification,
                prepared.evaluation_date,
                previous_governance_outcome=prior_outcomes.get(
                    record["subject"]["account_id"]
                ),
            )
        )

    current_subject_ids = {item.subject_id for item in decisions}
    missing_subject_ids = sorted(set(prior_outcomes) - current_subject_ids)
    summary = _summary(
        control_id, prepared.evaluation_date, decisions, missing_subject_ids
    )
    prepared.output_directory.mkdir(parents=True, exist_ok=True)
    decisions_path = prepared.output_directory / "assurance-decisions.json"
    decisions_path.write_text(
        json.dumps([asdict(item) for item in decisions], indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    summary_path = prepared.output_directory / "run-summary.md"
    summary_path.write_text(summary, encoding="utf-8", newline="\n")

    events = generate_events(decisions)
    event_paths = write_events(
        events, prepared.output_directory / "events"
    )

    succeeded = all(item.status == VERIFIED for item in integrity_results)
    trusted_state_path = None
    if succeeded and candidate_state_allowed:
        trusted_state_path = write_trusted_state(
            build_trusted_state(control_id, prepared.evaluation_date, decisions),
            prepared.output_directory / "trusted-assurance-state.json",
        )

    return PipelineRun(
        evaluation_date=prepared.evaluation_date.isoformat(),
        decisions=decisions,
        integrity_results=integrity_results,
        evidence_paths=prepared.evidence_paths,
        decisions_path=decisions_path,
        summary_path=summary_path,
        summary=summary,
        succeeded=succeeded,
        trusted_state_path=trusted_state_path,
        missing_subject_ids=missing_subject_ids,
        events=events,
        event_paths=event_paths,
        historical_comparison_allowed=historical_comparison_allowed,
    )


def run_pipeline(
    evaluation_date: date | None = None,
    output_directory: Path = DEFAULT_OUTPUT_DIRECTORY,
    generated_at: datetime | None = None,
    previous_state_path: Path | None = None,
    historical_comparison_allowed: bool = True,
    candidate_state_allowed: bool = True,
) -> PipelineRun:
    generated_at = generated_at or _utc_now()
    resolved_date = _evaluation_date(evaluation_date, generated_at)
    prepared = prepare_pipeline(resolved_date, output_directory, generated_at)
    return complete_pipeline(
        prepared,
        previous_state_path,
        historical_comparison_allowed=historical_comparison_allowed,
        candidate_state_allowed=candidate_state_allowed,
    )
