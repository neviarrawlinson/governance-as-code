"""Check an evidence pack someone handed you.

Usage, from examples/machine-readable-control:

    python -m evidence.verify_pack generated-demo/week-2

Exit code 0 means every file matches the sealed manifest and every evidence
record matches its checksum. Exit code 1 means something changed, and the
output lists what.
"""

import argparse
from pathlib import Path

from evidence.pack import PACK_OK, render_verification, verify_pack


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a sealed evidence pack.")
    parser.add_argument("directory", type=Path, help="The evidence pack folder")
    parser.add_argument(
        "--previous-manifest-sha256",
        help="Also confirm the pack links to this earlier manifest hash",
    )
    args = parser.parse_args(argv)
    result = verify_pack(args.directory, args.previous_manifest_sha256)
    print(render_verification(args.directory, result), end="")
    return 0 if result.status == PACK_OK else 1


if __name__ == "__main__":
    raise SystemExit(main())
