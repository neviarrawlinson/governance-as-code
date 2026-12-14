import argparse
import shutil
import sys
from pathlib import Path

from demo.walkthrough import (
    DEFAULT_OUTPUT_DIRECTORY,
    render,
    run_demo,
    unexpected_results,
)

MARKER_NAME = ".gac-demo-output"


def _prepare_output_directory(directory: Path) -> None:
    """Clear earlier demo output, but never a folder the demo did not create."""
    if directory.exists():
        if not (directory / MARKER_NAME).exists():
            sys.exit(
                f"{directory} already exists and was not created by this demo. "
                "Choose an empty or new folder with --output-directory."
            )
        shutil.rmtree(directory)
    directory.mkdir(parents=True)
    (directory / MARKER_NAME).write_text(
        "Created by python -m demo. Safe to delete.\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the three-week ACP-001-03 MFA demo on synthetic data."
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
        help="Where to write demo files. Earlier demo output there is replaced.",
    )
    args = parser.parse_args()
    _prepare_output_directory(args.output_directory)
    result = run_demo(args.output_directory)
    print(render(result, args.output_directory), end="")
    problems = unexpected_results(result)
    if problems:
        print("\nThe demo did not behave as expected:")
        for problem in problems:
            print(f"  - {problem}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
