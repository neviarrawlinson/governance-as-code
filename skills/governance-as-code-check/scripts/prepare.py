"""Turn an identity export (CSV) into the engine's account format.

Usage:
    python scripts/prepare.py --csv export.csv --mapping mapping.json \
        --out run/environment.json [--exceptions exceptions.csv]

The mapping says which column feeds which engine field. This script only
copies and parses values. It never decides an outcome. If a value is
ambiguous, it stops and lists the values it could not read, so a person
can extend the mapping instead of the script guessing.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import BOOLEAN_FIELDS, fail, sha256_file  # noqa: E402

TRUE_WORDS = {"true", "yes", "y", "1", "enabled", "enrolled", "registered", "active", "on"}
FALSE_WORDS = {"false", "no", "n", "0", "disabled", "not enrolled", "not registered", "off", "none"}

EXCEPTION_COLUMNS = (
    "exception_id",
    "status",
    "risk_review_completed",
    "security_approval",
    "governance_approval",
    "expiration_date",
)


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            fail(f"{path} has no header row.")
        headers = [h.strip() for h in reader.fieldnames]
        rows = []
        for raw in reader:
            rows.append({(k or "").strip(): (v or "").strip() for k, v in raw.items()})
    return headers, rows


def need_column(spec: dict, headers: list[str], field: str) -> str:
    column = spec.get("column")
    if column is None:
        fail(f"Mapping for '{field}' needs a 'column'.")
    if column not in headers:
        fail(
            f"Mapping for '{field}' names column '{column}', which is not in the file. "
            f"Columns found: {', '.join(headers)}"
        )
    return column


def to_bool(value: str, spec: dict) -> bool | None:
    lowered = value.strip().lower()
    true_values = {v.lower() for v in spec.get("true_values", [])} or TRUE_WORDS
    false_values = {v.lower() for v in spec.get("false_values", [])} or FALSE_WORDS
    if lowered == "" and "blank_means" in spec:
        return bool(spec["blank_means"])
    if lowered in true_values:
        return True
    if lowered in false_values:
        return False
    return None


def derive(field: str, spec: dict, headers: list[str], rows: list[dict]) -> list:
    if "constant" in spec:
        if not isinstance(spec["constant"], bool):
            fail(f"'constant' for '{field}' must be true or false.")
        if not spec.get("reason"):
            fail(f"'constant' for '{field}' needs a 'reason' so the assumption is on record.")
        return [spec["constant"]] * len(rows)

    column = need_column(spec, headers, field)
    values = [row.get(column, "") for row in rows]

    if field in ("account_id", "username"):
        if any(v == "" for v in values):
            fail(f"Column '{column}' (used for '{field}') has blank values.")
        return values

    if "equals_any" in spec:
        wanted = {v.lower() for v in spec["equals_any"]}
        return [v.lower() in wanted for v in values]

    if "contains_any" in spec:
        needles = [n.lower() for n in spec["contains_any"]]
        return [any(n in v.lower() for n in needles) for v in values]

    if spec.get("nonblank") is True:
        return [v != "" for v in values]

    if spec.get("boolean") is True:
        parsed = [to_bool(v, spec) for v in values]
        unknown = Counter(v for v, p in zip(values, parsed) if p is None)
        if unknown:
            listed = ", ".join(f"'{v}' x{n}" for v, n in unknown.most_common())
            fail(
                f"Could not read column '{column}' as true or false for '{field}'. "
                f"Unrecognized values: {listed}. Add 'true_values', 'false_values' "
                "or 'blank_means' to the mapping after confirming with the user."
            )
        return parsed

    fail(f"Mapping for '{field}' needs one of: boolean, equals_any, contains_any, nonblank, constant.")
    return []


def load_exceptions(path: Path, key: str) -> dict[str, dict]:
    headers, rows = read_csv(path)
    missing = [c for c in (key, *EXCEPTION_COLUMNS) if c not in headers]
    if missing:
        fail(f"Exceptions file is missing columns: {', '.join(missing)}")
    by_key: dict[str, dict] = {}
    for row in rows:
        k = row[key]
        if k in by_key:
            fail(f"Exceptions file has more than one row for '{k}'.")
        record = {"exception_id": row["exception_id"], "status": row["status"].lower()}
        for flag in ("risk_review_completed", "security_approval", "governance_approval"):
            parsed = to_bool(row[flag], {})
            if parsed is None:
                fail(f"Exception {row['exception_id']}: '{flag}' value '{row[flag]}' is not true or false.")
            record[flag] = parsed
        record["expiration_date"] = row["expiration_date"]
        by_key[k] = record
    return by_key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--exceptions", type=Path)
    args = parser.parse_args()

    mapping = json.loads(args.mapping.read_text(encoding="utf-8"))
    fields = mapping.get("fields", {})
    for field in ("account_id", "username", *BOOLEAN_FIELDS):
        if field not in fields:
            fail(f"Mapping is missing '{field}'.")

    headers, rows = read_csv(args.csv)
    if not rows:
        fail(f"{args.csv} has no data rows.")

    row_filter = mapping.get("include_rows")
    if row_filter:
        column = need_column(row_filter, headers, "include_rows")
        keep = {v.lower() for v in row_filter["equals_any"]}
        rows = [r for r in rows if r[column].lower() in keep]

    columns = {f: derive(f, fields[f], headers, rows) for f in fields if f in ("account_id", "username", *BOOLEAN_FIELDS)}

    ids = columns["account_id"]
    dupes = [k for k, n in Counter(ids).items() if n > 1]
    if dupes:
        fail(f"Duplicate account ids: {', '.join(dupes[:10])}")

    exceptions = {}
    if args.exceptions:
        key = mapping.get("exceptions_key", "account_id")
        if key not in ("account_id", "username"):
            fail("'exceptions_key' must be account_id or username.")
        exceptions = load_exceptions(args.exceptions, key)
        known = set(columns[key])
        orphans = sorted(set(exceptions) - known)
        if orphans:
            print(f"WARNING: exceptions with no matching account: {', '.join(orphans)}", file=sys.stderr)

    accounts = []
    for i in range(len(rows)):
        account = {f: columns[f][i] for f in ("account_id", "username", *BOOLEAN_FIELDS)}
        key_value = account[mapping.get("exceptions_key", "account_id")]
        account["exception"] = exceptions.get(key_value)
        accounts.append(account)

    environment = {
        "environment": {
            "name": mapping.get("name", "user_supplied_identity_export"),
            "source_system": mapping.get("source_system", "unspecified"),
            "data_classification": "user_supplied",
        },
        "provenance": {
            "source_csv": args.csv.name,
            "source_csv_sha256": sha256_file(args.csv),
            "mapping_sha256": sha256_file(args.mapping),
            "exceptions_csv": args.exceptions.name if args.exceptions else None,
            "exceptions_csv_sha256": sha256_file(args.exceptions) if args.exceptions else None,
            "rows_read": len(rows),
            "assumptions": [
                f"{f}: constant {s['constant']} ({s['reason']})"
                for f, s in fields.items()
                if "constant" in s
            ],
        },
        "accounts": accounts,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(environment, indent=2) + "\n", encoding="utf-8")

    print(f"Prepared {len(accounts)} accounts -> {args.out}")
    for field in BOOLEAN_FIELDS:
        print(f"  {field}: {sum(columns[field])} true, {len(accounts) - sum(columns[field])} false")
    print(f"  exceptions attached: {sum(1 for a in accounts if a['exception'])}")
    for note in environment["provenance"]["assumptions"]:
        print(f"  ASSUMPTION {note}")


if __name__ == "__main__":
    main()
