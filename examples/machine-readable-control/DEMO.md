# Demo: One MFA Control, Three Weeks

This walkthrough runs the full Governance as Code pipeline for control `ACP-001-03` (multifactor authentication) on your own machine. It needs Python 3.12 or later and nothing else: no GitHub account, no saved history and no network access.

All data is synthetic. This is an educational demonstration, not production monitoring.

## Run it

From this folder (`examples/machine-readable-control`):

```text
python -m pip install -r requirements.txt
python -m demo
```

The demo writes its files to `generated-demo/`, which is ignored by Git. Running it again replaces that folder. To write somewhere else, add `--output-directory <folder>`. The demo will not clear a folder it did not create.

## What you will see

### Week 1: a control failure

The first run uses the preserved failing scenario in `test-fixtures/identity-environment-failure.json`. There is no earlier history, so nothing is compared.

`USR-004` is a privileged account with MFA turned off. Its exception expired on 2026-06-30, so it no longer counts. The validator reports `FAIL`, the evidence verifies, and the assurance action is `ESCALATE`.

The run still succeeds. **A control failure is not a pipeline failure.** Finding a problem is the pipeline doing its job. The verified result is saved as trusted history for next week.

### Week 2: the fix

The second run uses the current dataset in `sample-data/identity-environment.json`, where MFA is now on for `USR-004`. This time the pipeline compares against week 1.

`USR-004` passes and is labeled `CONTROL_RECOVERY`. Every other account is stable. The demo also previews what would happen to the GitHub issue opened for the failure: a comment, then a close. That preview uses a simulated issue (#1001). GitHub is never contacted.

### Week 3: tampered evidence

The third run writes its evidence, and then the demo edits one record before the pipeline checks it. The `SVC-001` record is changed to say `PASS` instead of `APPROVED_EXCEPTION`, as if someone tried to make an exception look like a clean pass.

The SHA-256 check no longer matches, so the integrity status is `MISMATCH` and the action is `HALT_TRUST`. The run fails on purpose and no new trusted history is saved. **Good news you can't verify isn't trusted.**

## Decision matrix used in all three weeks

| Governance outcome | Integrity status | Assurance action |
| --- | --- | --- |
| `PASS` or `NOT_APPLICABLE` | `VERIFIED` | `RECORD` |
| `APPROVED_EXCEPTION` | `VERIFIED` | `REVIEW` |
| `FAIL` | `VERIFIED` | `ESCALATE` |
| Any outcome | `MISMATCH` | `HALT_TRUST` |

## Look at the files

Each week has its own folder under `generated-demo/`:

* `evidence/` holds one JSON record per account plus a `.sha256` checksum beside it.
* `assurance-decisions.json` lists the decision for each account.
* `run-summary.md` is the same summary the GitHub workflow publishes.
* `events/` holds the governance events created by changes between weeks.
* `trusted-assurance-state.json` is written only when every record verifies. Week 3 has none.

Open the tampered `SVC-001` record in `week-3-tampered/evidence/` and compare it with the same record in `week-2/evidence/`.

## How this differs from the GitHub workflow

The scheduled workflow in `.github/workflows/governance-assurance.yml` runs the same validation, evidence, integrity and decision code. In GitHub it also retrieves and checks trusted history from earlier workflow runs, and live issue changes need a manual run with an explicit confirmation. The demo replaces those GitHub steps with local files so that the whole story can run anywhere.
