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

### Every week: a sealed evidence pack

After each run the demo seals the week's folder as an evidence pack. The pack adds three files:

* `results.csv` has one row per account, ready for a workpaper or spreadsheet.
* `audit-report.html` is a single page you can open in any browser. It shows the results, exceptions that are about to expire, and the hash of every input that was tested.
* `manifest.json` lists every file in the folder with its SHA-256. It also records the hash of the previous week's manifest, so the weekly packs form a chain. `manifest.json.sha256` seals the manifest itself.

Each week also shows an exception watch. `SVC-001` is covered by exception `EXC-001`, which expires on 2026-12-31, so the demo warns 85, 78 and 71 days ahead. If nobody renews it, that account becomes a `FAIL` on January 1.

### After the fact: an edited spreadsheet

Last, the demo copies the sealed week 1 pack and quietly changes one row of its `results.csv` so `USR-004` reads `PASS`. Then it checks all four packs against their manifests:

| Pack | Result | Why |
| --- | --- | --- |
| `week-1` | `VERIFIED` | Every file matches |
| `week-2` | `VERIFIED` | Every file matches |
| `week-3-tampered` | `FAILED` | The `SVC-001` evidence record no longer matches its checksum |
| `week-1-altered-after-sealing` | `FAILED` | `results.csv` changed after the pack was sealed |

## Check a pack yourself

Anyone you hand a pack to can check it with one command. It needs only the pack folder, so it still works after the folder is zipped, emailed or moved:

```text
python -m evidence.verify_pack generated-demo/week-2
```

It prints `Status: VERIFIED` and exits with code 0 when every file matches, or `Status: FAILED` with a list of what changed, went missing or was added, and exits with code 1. To also confirm a pack follows on from an earlier one, add `--previous-manifest-sha256 <hash>`.

To seal a folder from your own pipeline run, use `python -m evidence.pack_cli <folder>`. Add `--previous-manifest <earlier pack>/manifest.json` to link it to last week's pack, and `--expiry-window-days 30` to change how far ahead the exception watch looks (the default is 90 days).

A pack proves the files have not changed since they were sealed. It does not prove who sealed them. For that, store packs somewhere that keeps its own record, such as a write-once bucket or your audit repository.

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
* `results.csv`, `audit-report.html`, `manifest.json` and `manifest.json.sha256` make up the evidence pack described above.

Open the tampered `SVC-001` record in `week-3-tampered/evidence/` and compare it with the same record in `week-2/evidence/`.

## How this differs from the GitHub workflow

The scheduled workflow in `.github/workflows/governance-assurance.yml` runs the same validation, evidence, integrity and decision code. In GitHub it also retrieves and checks trusted history from earlier workflow runs, and live issue changes need a manual run with an explicit confirmation. The demo replaces those GitHub steps with local files so that the whole story can run anywhere.
