"""Turn one finished assurance run into an evidence pack an auditor can check.

A run directory already holds evidence records, their checksums and the
assurance decisions. Packing it adds three things a reviewer can use without
reading code:

* ``results.csv``: one row per account, for workpapers or a spreadsheet.
* ``audit-report.html``: a single page that explains the run in plain words.
* ``manifest.json``: the SHA-256 of every file in the pack, plus the hash of the
  previous week's manifest, so weekly packs form a chain.

``verify_pack`` checks a pack someone hands you. It needs only the pack folder,
not this repository, and it reports every file that is missing, added or
changed since the pack was sealed.
"""

import csv
import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from evidence.integrity import sha256_file


MANIFEST_NAME = "manifest.json"
MANIFEST_CHECKSUM_NAME = "manifest.json.sha256"
REPORT_NAME = "audit-report.html"
CSV_NAME = "results.csv"
DECISIONS_NAME = "assurance-decisions.json"
DEFAULT_EXPIRY_WINDOW_DAYS = 90
MANIFEST_FORMAT = "gac-evidence-pack/1"

CSV_COLUMNS = (
    "control_id",
    "evaluation_date",
    "account_id",
    "username",
    "governance_outcome",
    "integrity_status",
    "assurance_action",
    "previous_outcome",
    "transition",
    "exception_id",
    "exception_expiration_date",
    "days_until_exception_expires",
    "evidence_file",
    "evidence_sha256",
    "reason",
)

PACK_OK = "VERIFIED"
PACK_FAILED = "FAILED"


@dataclass(frozen=True)
class ExpiringException:
    account_id: str
    exception_id: str
    expiration_date: str
    days_remaining: int


@dataclass(frozen=True)
class EvidencePack:
    directory: Path
    manifest_path: Path
    manifest_sha256: str
    report_path: Path
    csv_path: Path
    expiring_exceptions: list[ExpiringException]
    file_count: int


@dataclass
class PackVerification:
    status: str
    manifest_sha256: str | None
    checked_files: int = 0
    changed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unexpected: list[str] = field(default_factory=list)
    evidence_mismatches: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _evidence_by_subject(directory: Path) -> dict[str, tuple[Path, dict[str, Any]]]:
    records = {}
    for path in sorted((directory / "evidence").glob("*.json")):
        try:
            record = _read_json(path)
            subject_id = record["subject"]["account_id"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        records[subject_id] = (path, record)
    return records


def _days_until(expiration: str | None, evaluation_date: date) -> int | None:
    if not expiration:
        return None
    try:
        return (date.fromisoformat(expiration) - evaluation_date).days
    except ValueError:
        return None


def _rows(directory: Path) -> list[dict[str, Any]]:
    decisions = _read_json(directory / DECISIONS_NAME)
    evidence = _evidence_by_subject(directory)
    rows = []
    for decision in decisions:
        subject_id = decision["subject_id"]
        evaluation_date = date.fromisoformat(decision["evaluation_date"])
        path, record = evidence.get(subject_id, (None, {}))
        exception = record.get("exception") or {}
        expiration = exception.get("expiration_date")
        rows.append(
            {
                "control_id": decision["control_id"],
                "evaluation_date": decision["evaluation_date"],
                "account_id": subject_id,
                "username": (record.get("subject") or {}).get("username", ""),
                "governance_outcome": decision["governance_outcome"],
                "integrity_status": decision["integrity_status"],
                "assurance_action": decision["assurance_action"],
                "previous_outcome": decision.get("previous_governance_outcome") or "",
                "transition": decision.get("transition") or "",
                "exception_id": exception.get("exception_id", ""),
                "exception_expiration_date": expiration or "",
                "days_until_exception_expires": _days_until(expiration, evaluation_date),
                "evidence_file": path.relative_to(directory).as_posix() if path else "",
                "evidence_sha256": sha256_file(path) if path else "",
                "reason": decision["reason"],
                "_record": record,
            }
        )
    return rows


def find_expiring_exceptions(
    rows: list[dict[str, Any]], window_days: int
) -> list[ExpiringException]:
    """Approved exceptions that still count today but run out inside the window."""
    expiring = []
    for row in rows:
        days = row["days_until_exception_expires"]
        if (
            row["governance_outcome"] == "APPROVED_EXCEPTION"
            and days is not None
            and 0 <= days <= window_days
        ):
            expiring.append(
                ExpiringException(
                    account_id=row["account_id"],
                    exception_id=row["exception_id"],
                    expiration_date=row["exception_expiration_date"],
                    days_remaining=days,
                )
            )
    return sorted(expiring, key=lambda item: item.days_remaining)


def _spreadsheet_safe(value: Any) -> Any:
    """Stop a cell from running as a formula when the CSV is opened in Excel."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    column: "" if row[column] is None else _spreadsheet_safe(row[column])
                    for column in CSV_COLUMNS
                }
            )


_OUTCOME_CLASS = {
    "PASS": "ok",
    "NOT_APPLICABLE": "muted",
    "APPROVED_EXCEPTION": "warn",
    "FAIL": "bad",
    "VERIFIED": "ok",
    "MISMATCH": "bad",
    "RECORD": "ok",
    "REVIEW": "warn",
    "ESCALATE": "bad",
    "HALT_TRUST": "bad",
}

_STYLE = """
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:2rem auto;max-width:1100px;padding:0 1rem;color:#1d2433;line-height:1.5}
h1{font-size:1.6rem;margin-bottom:.2rem}h2{font-size:1.15rem;margin-top:2rem;border-bottom:1px solid #d8dde6;padding-bottom:.3rem}
.sub{color:#5a6478;margin-top:0}.banner{padding:.8rem 1rem;border-radius:6px;font-weight:600;margin:1.2rem 0}
.banner.ok{background:#e7f6ec;color:#17643a}.banner.bad{background:#fdecec;color:#9b1c1c}
table{border-collapse:collapse;width:100%;font-size:.9rem}th,td{border:1px solid #d8dde6;padding:.4rem .55rem;text-align:left;vertical-align:top}
td:first-child{white-space:nowrap}th{background:#f3f5f9}code{font-size:.82rem;word-break:break-all}
.tag{display:inline-block;padding:0 .45rem;border-radius:4px;font-size:.8rem;font-weight:600}
.tag.ok{background:#e7f6ec;color:#17643a}.tag.warn{background:#fff4dc;color:#7a4b00}.tag.bad{background:#fdecec;color:#9b1c1c}.tag.muted{background:#eef0f4;color:#4a5263}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.6rem}.card{border:1px solid #d8dde6;border-radius:6px;padding:.6rem .8rem}
.card b{display:block;font-size:1.4rem}.note{color:#5a6478;font-size:.85rem}
"""


def _tag(value: str) -> str:
    css = _OUTCOME_CLASS.get(value, "muted")
    return f'<span class="tag {css}">{html.escape(value)}</span>'


def _cell(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _data_note(record: dict[str, Any]) -> str:
    classification = (record.get("metadata") or {}).get("data_classification")
    if classification == "synthetic":
        return "Educational example built on synthetic data."
    return (
        "Built from data classified as "
        f"{_cell(classification or 'unknown')}. Handle this pack to match."
    )


def _render_report(
    rows: list[dict[str, Any]],
    expiring: list[ExpiringException],
    window_days: int,
    previous_manifest_sha256: str | None,
    packed_at: str,
) -> str:
    first_record = rows[0]["_record"] if rows else {}
    control = first_record.get("control") or {}
    provenance = first_record.get("provenance") or {}
    integrity = first_record.get("integrity") or {}
    evaluation = first_record.get("evaluation") or {}
    control_id = rows[0]["control_id"] if rows else "unknown"
    evaluation_date = rows[0]["evaluation_date"] if rows else "unknown"
    trusted = all(row["integrity_status"] == "VERIFIED" for row in rows) and bool(rows)

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["governance_outcome"]] = counts.get(row["governance_outcome"], 0) + 1
        counts[row["assurance_action"]] = counts.get(row["assurance_action"], 0) + 1

    if trusted:
        banner = (
            '<div class="banner ok">Every evidence record matched its checksum. '
            "These results can be relied on as recorded.</div>"
        )
    else:
        broken = ", ".join(
            row["account_id"] for row in rows if row["integrity_status"] != "VERIFIED"
        )
        banner = (
            '<div class="banner bad">Trust halted. Evidence for '
            f"{html.escape(broken) or 'this run'} no longer matches its checksum, "
            "so this run was not saved as trusted history.</div>"
        )

    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>Evidence pack {_cell(control_id)} {_cell(evaluation_date)}</title>",
        f"<style>{_STYLE}</style></head><body>",
        f"<h1>Evidence pack: {_cell(control_id)} {_cell(control.get('title', ''))}</h1>",
        f'<p class="sub">Evaluation date {_cell(evaluation_date)}. '
        f"Packed {_cell(packed_at)}. "
        f"Data classification: {_cell((first_record.get('metadata') or {}).get('data_classification', 'unknown'))}.</p>",
        banner,
        "<h2>At a glance</h2>",
        '<div class="grid">',
        f'<div class="card">Accounts tested<b>{len(rows)}</b></div>',
    ]
    for label in ("PASS", "FAIL", "APPROVED_EXCEPTION", "NOT_APPLICABLE"):
        parts.append(
            f'<div class="card">{_tag(label)}<b>{counts.get(label, 0)}</b></div>'
        )
    parts.append("</div>")

    parts.append(f"<h2>Exceptions expiring within {window_days} days</h2>")
    if expiring:
        parts.append(
            "<table><tr><th>Account</th><th>Exception</th><th>Expires</th>"
            "<th>Days left</th></tr>"
        )
        for item in expiring:
            parts.append(
                f"<tr><td>{_cell(item.account_id)}</td><td>{_cell(item.exception_id)}</td>"
                f"<td>{_cell(item.expiration_date)}</td><td>{item.days_remaining}</td></tr>"
            )
        parts.append(
            '</table><p class="note">Renew or close these before they lapse. '
            "An expired exception turns the account into a FAIL.</p>"
        )
    else:
        parts.append("<p>None.</p>")

    parts.append("<h2>Results by account</h2>")
    parts.append(
        "<table><tr><th>Account</th><th>Username</th><th>Outcome</th><th>Evidence</th>"
        "<th>Action</th><th>Change since last run</th><th>Reason</th></tr>"
    )
    for row in rows:
        parts.append(
            f"<tr><td>{_cell(row['account_id'])}</td><td>{_cell(row['username'])}</td>"
            f"<td>{_tag(row['governance_outcome'])}</td>"
            f"<td>{_tag(row['integrity_status'])}</td>"
            f"<td>{_tag(row['assurance_action'])}</td>"
            f"<td>{_cell(row['transition'] or 'First run')}</td>"
            f"<td>{_cell(row['reason'])}</td></tr>"
        )
    parts.append("</table>")

    parts.append("<h2>What was tested</h2><table>")
    for label, value in (
        ("Control", f"{control.get('id', '')} version {control.get('version', '')}"),
        (
            "Source policy",
            f"{control.get('source_policy', '')} version {control.get('source_policy_version', '')}",
        ),
        ("Validation method", evaluation.get("validation_method", "")),
        ("Validator", evaluation.get("validator_id", "")),
    ):
        parts.append(f"<tr><th>{_cell(label)}</th><td>{_cell(value)}</td></tr>")
    parts.append("</table>")

    parts.append("<h2>Chain of custody</h2><table>")
    custody = (
        ("Control definition", provenance.get("control_definition"), integrity.get("control_sha256")),
        ("Environment data", provenance.get("environment_data"), integrity.get("environment_sha256")),
        ("Validator code", provenance.get("validator_implementation"), integrity.get("validator_sha256")),
    )
    parts.append("<tr><th>Input</th><th>File</th><th>SHA-256 at test time</th></tr>")
    for label, path, digest in custody:
        parts.append(
            f"<tr><td>{_cell(label)}</td><td><code>{_cell(path)}</code></td>"
            f"<td><code>{_cell(digest)}</code></td></tr>"
        )
    parts.append(
        f"<tr><td>Repository commit</td><td colspan=\"2\"><code>"
        f"{_cell(provenance.get('repository_commit') or 'not recorded')}</code></td></tr>"
    )
    parts.append(
        f"<tr><td>Previous pack manifest</td><td colspan=\"2\"><code>"
        f"{_cell(previous_manifest_sha256 or 'none, this is the first pack in the chain')}"
        "</code></td></tr></table>"
    )
    parts.append(
        '<p class="note">Every file in this folder, including this page, is listed '
        f"with its SHA-256 in <code>{MANIFEST_NAME}</code>. To check the pack, run "
        "<code>python -m evidence.verify_pack &lt;folder&gt;</code>. "
        f"{_data_note(first_record)}</p>"
    )
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def _pack_files(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file()
        and path.name not in (MANIFEST_NAME, MANIFEST_CHECKSUM_NAME)
        and not path.name.startswith(".")
    )


def build_pack(
    directory: Path,
    previous_manifest_path: Path | None = None,
    expiry_window_days: int = DEFAULT_EXPIRY_WINDOW_DAYS,
    packed_at: datetime | None = None,
) -> EvidencePack:
    """Write the CSV, report and manifest into a finished run directory."""
    directory = Path(directory)
    if not (directory / DECISIONS_NAME).is_file():
        raise FileNotFoundError(f"{directory} has no {DECISIONS_NAME}; run the pipeline first")
    packed_at = packed_at or datetime.now(timezone.utc)
    packed_at_text = packed_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

    previous_manifest_sha256 = None
    if previous_manifest_path is not None:
        previous_manifest_sha256 = sha256_file(Path(previous_manifest_path))

    rows = _rows(directory)
    expiring = find_expiring_exceptions(rows, expiry_window_days)
    csv_path = directory / CSV_NAME
    _write_csv(rows, csv_path)
    report_path = directory / REPORT_NAME
    report_path.write_text(
        _render_report(
            rows, expiring, expiry_window_days,
            previous_manifest_sha256, packed_at_text,
        ),
        encoding="utf-8",
        newline="\n",
    )

    files = _pack_files(directory)
    manifest = {
        "format": MANIFEST_FORMAT,
        "control_id": rows[0]["control_id"] if rows else None,
        "evaluation_date": rows[0]["evaluation_date"] if rows else None,
        "packed_at": packed_at_text,
        "trusted": bool(rows) and all(row["integrity_status"] == "VERIFIED" for row in rows),
        "previous_manifest_sha256": previous_manifest_sha256,
        "expiring_exceptions": [
            {
                "account_id": item.account_id,
                "exception_id": item.exception_id,
                "expiration_date": item.expiration_date,
                "days_remaining": item.days_remaining,
            }
            for item in expiring
        ],
        "files": [
            {
                "path": path.relative_to(directory).as_posix(),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for path in files
        ],
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    manifest_path = directory / MANIFEST_NAME
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha256 = _sha256_bytes(manifest_bytes)
    (directory / MANIFEST_CHECKSUM_NAME).write_text(
        f"{manifest_sha256}  {MANIFEST_NAME}\n", encoding="utf-8", newline="\n"
    )
    return EvidencePack(
        directory=directory,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        report_path=report_path,
        csv_path=csv_path,
        expiring_exceptions=expiring,
        file_count=len(files),
    )


def _safe_relative(directory: Path, relative: str) -> Path | None:
    if not isinstance(relative, str) or relative.startswith("/") or "\\" in relative:
        return None
    candidate = (directory / relative).resolve()
    try:
        candidate.relative_to(directory.resolve())
    except ValueError:
        return None
    return candidate


def verify_pack(
    directory: Path, expected_previous_manifest_sha256: str | None = None
) -> PackVerification:
    """Check every file against the sealed manifest and every evidence checksum."""
    directory = Path(directory)
    manifest_path = directory / MANIFEST_NAME
    checksum_path = directory / MANIFEST_CHECKSUM_NAME
    try:
        manifest_bytes = manifest_path.read_bytes()
    except OSError:
        return PackVerification(PACK_FAILED, None, problems=[f"{MANIFEST_NAME} is missing."])
    manifest_sha256 = _sha256_bytes(manifest_bytes)
    result = PackVerification(PACK_OK, manifest_sha256)

    try:
        sealed = checksum_path.read_text(encoding="utf-8")
    except OSError:
        sealed = ""
    match = re.fullmatch(rf"([0-9a-f]{{64}})  {re.escape(MANIFEST_NAME)}\n", sealed)
    if not match:
        result.problems.append(f"{MANIFEST_CHECKSUM_NAME} is missing or unreadable.")
    elif match.group(1) != manifest_sha256:
        result.problems.append("The manifest was changed after the pack was sealed.")

    try:
        manifest = json.loads(manifest_bytes)
        entries = manifest["files"]
        if manifest.get("format") != MANIFEST_FORMAT or not isinstance(entries, list):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        result.problems.append("The manifest is not a readable evidence pack manifest.")
        result.status = PACK_FAILED
        return result

    if (
        expected_previous_manifest_sha256 is not None
        and manifest.get("previous_manifest_sha256") != expected_previous_manifest_sha256
    ):
        result.problems.append(
            "This pack does not link to the previous pack you supplied."
        )

    listed = set()
    for entry in entries:
        relative = entry.get("path") if isinstance(entry, dict) else None
        path = _safe_relative(directory, relative)
        if path is None:
            result.problems.append(f"The manifest lists an unsafe path: {relative!r}.")
            continue
        listed.add(relative)
        result.checked_files += 1
        if not path.is_file():
            result.missing.append(relative)
        elif sha256_file(path) != entry.get("sha256"):
            result.changed.append(relative)

    for path in _pack_files(directory):
        relative = path.relative_to(directory).as_posix()
        if relative not in listed:
            result.unexpected.append(relative)

    for evidence_path in sorted((directory / "evidence").glob("*.json")):
        sidecar = evidence_path.with_suffix(".json.sha256")
        try:
            expected = sidecar.read_text(encoding="utf-8").split()[0]
        except (OSError, IndexError):
            expected = None
        if expected != sha256_file(evidence_path):
            result.evidence_mismatches.append(
                evidence_path.relative_to(directory).as_posix()
            )

    if (
        result.problems
        or result.changed
        or result.missing
        or result.unexpected
        or result.evidence_mismatches
    ):
        result.status = PACK_FAILED
    return result


def render_verification(directory: Path, result: PackVerification) -> str:
    lines = [f"Evidence pack: {directory}", f"Status: {result.status}"]
    if result.manifest_sha256:
        lines.append(f"Manifest SHA-256: {result.manifest_sha256}")
    lines.append(f"Files checked against the manifest: {result.checked_files}")
    for label, items in (
        ("Changed since the pack was sealed", result.changed),
        ("Missing", result.missing),
        ("Not listed in the manifest", result.unexpected),
        ("Evidence records that no longer match their checksum", result.evidence_mismatches),
        ("Other problems", result.problems),
    ):
        if items:
            lines.append(f"{label}:")
            lines.extend(f"  - {item}" for item in items)
    return "\n".join(lines) + "\n"
