"""Check a drafted control YAML against the repo's control structure.

Usage:
    python scripts/lint_control.py path/to/CONTROL.yaml

Reports:
  STRUCTURE OK / STRUCTURE PROBLEMS   the YAML has the fields the repo uses
  RUNNABLE / DRAFT ONLY               whether the pinned engine can evaluate it

A control is RUNNABLE only if validation.engine_check names a check the
pinned engine performs and every scope value is one it understands.
Everything else stays a draft for a person to review.
"""
import re
import sys
from datetime import date
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import SKILL_ROOT, SUPPORTED_ENGINE_CHECKS, SUPPORTED_SCOPES, sha256_file  # noqa: E402

STOCK_CONTROL = SKILL_ROOT / "controls" / "ACP-001-03.yaml"

REQUIRED = {
    "id": str,
    "title": str,
    "version": str,
    "status": str,
    "source": dict,
    "ownership": dict,
    "requirement": dict,
    "risk": dict,
    "validation": dict,
    "evidence": dict,
    "exceptions": dict,
    "mappings": list,
}
STATUSES = {"draft", "proposed", "approved", "retired"}


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    path = Path(sys.argv[1])
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        print(f"STRUCTURE PROBLEMS\n  - YAML does not parse: {error}")
        sys.exit(1)

    problems, notes = [], []
    control = (doc or {}).get("control") if isinstance(doc, dict) else None
    if not isinstance(control, dict):
        print("STRUCTURE PROBLEMS\n  - top level must be a 'control:' mapping")
        sys.exit(1)

    for key, kind in REQUIRED.items():
        if key not in control:
            problems.append(f"missing control.{key}")
        elif not isinstance(control[key], kind):
            problems.append(f"control.{key} should be a {kind.__name__}")

    if isinstance(control.get("id"), str) and not re.fullmatch(r"[A-Z]{2,5}-\d{3}-\d{2}", control["id"]):
        problems.append("control.id should look like ACP-001-03")
    if control.get("status") not in STATUSES:
        problems.append(f"control.status should be one of {', '.join(sorted(STATUSES))}")
    is_stock = sha256_file(path) == sha256_file(STOCK_CONTROL)
    if control.get("status") == "approved" and not is_stock:
        notes.append("status is 'approved'. A drafted control should stay 'draft' until a person approves it.")

    req = control.get("requirement") or {}
    if not str(req.get("statement", "")).strip():
        problems.append("requirement.statement is empty")
    scope = req.get("scope")
    if not isinstance(scope, list) or not scope:
        problems.append("requirement.scope should be a non-empty list")
        scope = []

    exc = control.get("exceptions") or {}
    if exc.get("allowed") is True and not exc.get("requirements"):
        problems.append("exceptions.allowed is true but exceptions.requirements is empty")

    for m in control.get("mappings") or []:
        if not isinstance(m, dict) or not {"framework", "reference"} <= set(m):
            problems.append("each mapping needs 'framework' and 'reference'")
            break
    if control.get("mappings"):
        notes.append("framework mappings were drafted by a model. Have a person confirm each reference.")

    validation = control.get("validation") or {}
    check = validation.get("engine_check")
    unknown_scopes = [s for s in scope if s not in SUPPORTED_SCOPES]
    runnable = is_stock or (check in SUPPORTED_ENGINE_CHECKS and not unknown_scopes)

    print("STRUCTURE OK" if not problems else "STRUCTURE PROBLEMS")
    for p in problems:
        print(f"  - {p}")
    if runnable:
        label = "the repo's stock MFA control" if is_stock else check
        print(f"RUNNABLE: the pinned engine can evaluate this control ({label}).")
    else:
        print("DRAFT ONLY: the pinned engine cannot evaluate this control yet.")
        if check not in SUPPORTED_ENGINE_CHECKS:
            print(f"  - engine_check is '{check}'; supported: {', '.join(sorted(SUPPORTED_ENGINE_CHECKS))}")
        for s in unknown_scopes:
            print(f"  - scope '{s}' is not one the engine reads; supported: {', '.join(sorted(SUPPORTED_SCOPES))}")
    for n in notes:
        print(f"NOTE: {n}")
    print(f"Checked {path.name} on {date.today().isoformat()}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
