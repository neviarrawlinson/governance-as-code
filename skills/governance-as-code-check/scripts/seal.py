"""Seal a check as a full evidence pack, using the repository's own pipeline.

Usage:
    python scripts/seal.py --environment run/environment.json \
        --evaluation-date 2026-12-21 --out pack/ [--previous-manifest last/manifest.json]

This needs the governance-as-code repository, not just this skill folder. By
default it looks for examples/machine-readable-control two levels above the
skill. Pass --repo-example to point somewhere else.

It runs the repository's assurance pipeline on the prepared environment, then
seals the folder with evidence.pack (results.csv, audit-report.html,
manifest.json) and verifies the pack straight away. It supports the stock
ACP-001-03 control only, because that is the control the pipeline evaluates.
"""
import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import PIN_PATH, SKILL_ROOT, fail, sha256_file  # noqa: E402

import json  # noqa: E402

DEFAULT_REPO_EXAMPLE = SKILL_ROOT.parents[1] / "examples" / "machine-readable-control"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--environment", type=Path, required=True)
    parser.add_argument("--evaluation-date", type=date.fromisoformat, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--previous-manifest", type=Path)
    parser.add_argument("--repo-example", type=Path, default=DEFAULT_REPO_EXAMPLE)
    args = parser.parse_args()

    example = args.repo_example.resolve()
    if not (example / "evidence" / "pack.py").exists():
        fail(
            f"Could not find the repository pipeline at {example}. Sealing needs the "
            "governance-as-code repository. Pass --repo-example, or use scripts/check.py "
            "and scripts/verify.py on their own."
        )
    pinned = json.loads(PIN_PATH.read_text(encoding="utf-8"))["validator_sha256"]
    repo_validator = sha256_file(example / "validation" / "validator.py")
    if repo_validator != pinned:
        fail(
            "The repository's validator.py differs from the engine pinned in this skill "
            f"({repo_validator} vs {pinned}). Update engine/ before sealing, so the "
            "quick check and the sealed pack use the same engine."
        )
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        fail(f"{out} is not empty. Seal each run into a new folder.")

    sys.path.insert(0, str(example))
    from automation import pipeline  # noqa: E402
    from evidence.pack import PACK_OK, build_pack, render_verification, verify_pack  # noqa: E402

    pipeline.ENVIRONMENT_PATH = args.environment.resolve()
    generated_at = datetime.now(timezone.utc)
    prepared = pipeline.prepare_pipeline(args.evaluation_date, out, generated_at)
    pipeline.complete_pipeline(prepared, previous_state_path=None, historical_comparison_allowed=False)

    pack = build_pack(out, args.previous_manifest.resolve() if args.previous_manifest else None)
    result = verify_pack(out)
    print(f"Sealed {pack.file_count} files in {out}")
    print(f"Report: {pack.report_path}")
    print(f"Manifest SHA-256: {pack.manifest_sha256}")
    print(render_verification(out, result), end="")
    sys.exit(0 if result.status == PACK_OK else 1)


if __name__ == "__main__":
    main()
