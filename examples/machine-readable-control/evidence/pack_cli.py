"""Seal a finished assurance run as an evidence pack.

Usage, from examples/machine-readable-control:

    python -m evidence.pack_cli generated-assurance
    python -m evidence.pack_cli week-2 --previous-manifest week-1/manifest.json
"""

import argparse
from pathlib import Path

from evidence.pack import DEFAULT_EXPIRY_WINDOW_DAYS, build_pack


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Add a CSV, an HTML audit report and a SHA-256 manifest to a run folder."
    )
    parser.add_argument("directory", type=Path, help="Run folder that holds assurance-decisions.json")
    parser.add_argument(
        "--previous-manifest",
        type=Path,
        help="manifest.json from the previous pack, to link the two in a chain",
    )
    parser.add_argument(
        "--expiry-window-days",
        type=int,
        default=DEFAULT_EXPIRY_WINDOW_DAYS,
        help=f"Flag approved exceptions that expire within this many days (default {DEFAULT_EXPIRY_WINDOW_DAYS})",
    )
    args = parser.parse_args(argv)
    pack = build_pack(args.directory, args.previous_manifest, args.expiry_window_days)
    print(f"Sealed {pack.file_count} files in {pack.directory}")
    print(f"Manifest SHA-256: {pack.manifest_sha256}")
    print(f"Report: {pack.report_path}")
    for item in pack.expiring_exceptions:
        print(
            f"Exception {item.exception_id} for {item.account_id} expires "
            f"{item.expiration_date} ({item.days_remaining} days)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
