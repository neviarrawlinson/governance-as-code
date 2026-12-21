"""Build the downloadable starter kit zip.

    python -m kit.bundle --version 0.1.0 --output-directory dist

The zip holds only what the kit needs to run on its own: the controls, the
validators, the pipeline, the evidence pack code, the kit commands, a CSV
template, synthetic sample data, a GitHub Actions workflow and the license.
Entries are sorted and stamped with a fixed time, so the same source always
produces the same zip and the same SHA-256.
"""

import argparse
import hashlib
import io
import re
import tempfile
import zipfile
from pathlib import Path

from kit.csv_import import write_template


EXAMPLE_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = EXAMPLE_ROOT.parents[1]
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")

SOURCE_FILES = (
    "requirements.txt",
    "controls/ACP-001-03.yaml",
    "controls/ACP-001-04.yaml",
    "validation/__init__.py",
    "validation/validator.py",
    "validation/access_review.py",
    "validation/registry.py",
    "evidence/__init__.py",
    "evidence/generator.py",
    "evidence/integrity.py",
    "evidence/pack.py",
    "evidence/pack_cli.py",
    "evidence/verify_pack.py",
    "assurance/__init__.py",
    "assurance/decision.py",
    "automation/__init__.py",
    "automation/pipeline.py",
    "automation/state.py",
    "events/__init__.py",
    "events/generator.py",
    "kit/__init__.py",
    "kit/__main__.py",
    "kit/csv_import.py",
    "sample-data/accounts-sample.csv",
)
RENAMED_FILES = {
    "KIT.md": "README.md",
    "kit/github-actions/governance-check.yml": "github-actions/governance-check.yml",
}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def bundle_contents(version: str) -> dict[str, bytes]:
    """Map each path inside the kit folder to its bytes."""
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("version must look like 1.2.3")
    files = {path: (EXAMPLE_ROOT / path).read_bytes() for path in SOURCE_FILES}
    for source, target in RENAMED_FILES.items():
        files[target] = (EXAMPLE_ROOT / source).read_bytes()
    files["LICENSE"] = (REPOSITORY_ROOT / "LICENSE").read_bytes()

    files["templates/accounts-template.csv"] = _template_bytes()
    files["STARTER-KIT-VERSION"] = f"{version}\n".encode("utf-8")

    checksums = "".join(
        f"{_sha256(files[path])}  {path}\n" for path in sorted(files)
    )
    files["SHA256SUMS"] = checksums.encode("utf-8")
    return files


def _template_bytes() -> bytes:
    with tempfile.TemporaryDirectory() as temporary:
        path = write_template(Path(temporary) / "accounts-template.csv")
        return path.read_bytes()


def build_bundle(version: str, output_directory: Path) -> tuple[Path, str]:
    files = bundle_contents(version)
    folder = f"governance-as-code-starter-kit-{version}"
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    zip_path = output_directory / f"{folder}.zip"

    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            info = zipfile.ZipInfo(f"{folder}/{path}", date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[path])
    data = stream.getvalue()
    zip_path.write_bytes(data)
    digest = _sha256(data)
    zip_path.with_name(zip_path.name + ".sha256").write_text(
        f"{digest}  {zip_path.name}\n", encoding="utf-8", newline="\n"
    )
    return zip_path, digest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the starter kit zip.")
    parser.add_argument("--version", required=True, help="For example 0.1.0")
    parser.add_argument("--output-directory", type=Path, default=EXAMPLE_ROOT / "dist")
    args = parser.parse_args(argv)
    zip_path, digest = build_bundle(args.version, args.output_directory)
    print(f"Built {zip_path}")
    print(f"SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
