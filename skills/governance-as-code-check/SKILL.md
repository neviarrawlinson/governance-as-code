---
name: governance-as-code-check
description: Check an identity export (Okta, Entra ID or Active Directory CSV) against a machine-readable MFA control, explain the results, and draft new control YAML from a plain sentence. Use when someone shares a user export and asks about MFA coverage, control testing or audit evidence, or asks to write a control as code.
---

# Governance as Code check

This skill puts a conversation in front of a small, deterministic control engine.
The engine is `engine/validator.py`, copied unchanged from the MIT-licensed
governance-as-code repository and pinned by SHA-256 in `engine/ENGINE_PIN.json`.

## The one rule

**The engine decides. You draft and explain.**

- Never state or imply that an account passes or fails unless that outcome came
  from `scripts/check.py`. Do not reason your way to an outcome from the CSV.
- Never edit `engine/validator.py`, `results.csv`, `summary.md` or
  `run-manifest.json`. If a result looks wrong, say so and find the cause in the
  data or the mapping, then rerun.
- Anything you write (a column mapping, a control YAML, a framework mapping) is a
  draft until the user confirms it. Say that plainly.

Requires Python 3.10+ and PyYAML (`pip install pyyaml` if the import fails).

## Workflow A: check an export

1. **Look at the file.** Read the header row and about ten rows. Identify the
   source system. Do not print the whole file back to the user; it may hold
   personal data.

2. **Draft a column mapping.** Start from the closest preset in `mappings/`
   (`okta-style.json`, `entra-style.json`, `ad-style.json`) and adjust it to the
   real headers. The format is in `reference/mapping-format.md`. The engine needs:

   | Engine field | Meaning |
   | --- | --- |
   | account_id | unique id for the account |
   | username | login or UPN |
   | privileged | admin or privileged account |
   | remote_access | can connect remotely (VPN, remote desktop, and so on) |
   | sensitive_or_regulated_system_access | can reach systems with sensitive or regulated data |
   | mfa_enabled | MFA is enrolled or enforced |

   The stock control covers every active account, so `mfa_enabled` decides its
   results. The three access fields only matter for a control with a narrower
   scope. Use `include_rows` to leave out disabled accounts.

3. **Confirm the mapping with the user before running.** Show it as a short
   table: engine field, source column, rule. Call out every judgment call, such
   as which groups count as admin, what counts as MFA, and any `constant` used
   because the export lacks a field. A `constant` must carry a `reason`; it is
   written into the run as an assumption.

4. **Prepare the data.**
   ```
   python scripts/prepare.py --csv <export.csv> --mapping <mapping.json> \
       --out <run_dir>/environment.json [--exceptions <exceptions.csv>]
   ```
   If it stops on unrecognized values (for example `Unknown` in an MFA column),
   ask the user how to treat them. Do not pick for them. Treating unknown as
   "not enrolled" is the cautious default to suggest.

   Exceptions are optional. The exceptions CSV needs `account_id` (or `username`
   if the mapping sets `"exceptions_key": "username"`), `exception_id`, `status`,
   `risk_review_completed`, `security_approval`, `governance_approval`,
   `expiration_date` (YYYY-MM-DD).

5. **Run the engine.**
   ```
   python scripts/check.py --environment <run_dir>/environment.json \
       --evaluation-date <YYYY-MM-DD> --out <run_dir> [--control <control.yaml>]
   ```
   Use today's date unless the user asks for another. This writes
   `results.csv`, `summary.md` and `run-manifest.json`.

6. **Explain the results** in plain language, using only what `summary.md` and
   `results.csv` say:
   - Lead with the counts and the failures.
   - For each failure, give the engine's reason and a practical next step
     (enroll MFA, finish the exception approval, remove admin rights).
   - Mention exceptions expiring within 90 days.
   - Repeat any assumptions recorded during preparation, because they limit
     what the result proves.
   - Give the user the three output files.

7. **Verify on request** (or before the user hands the files to an auditor):
   ```
   python scripts/verify.py --run <run_dir> --environment <run_dir>/environment.json \
       [--control <control.yaml>]
   ```
   It confirms the outputs are untouched and the engine reproduces them.

8. **Seal an evidence pack** when the user wants something to hand an auditor
   and the skill is running inside the governance-as-code repository (it lives
   in `skills/` there). This runs the repository's own assurance pipeline and
   evidence pack on the same prepared data:
   ```
   python scripts/seal.py --environment <run_dir>/environment.json \
       --evaluation-date <YYYY-MM-DD> --out <new_pack_dir> \
       [--previous-manifest <last_pack>/manifest.json]
   ```
   It writes `audit-report.html`, `results.csv`, `manifest.json` and the
   evidence records, then verifies the pack. Anyone can recheck it later with
   `python -m evidence.verify_pack <pack_dir>` from
   `examples/machine-readable-control`. Pass `--previous-manifest` for weekly
   runs so the packs form a chain. Sealing supports the stock ACP-001-03
   control only. If the repository is not present, say so and offer steps 5
   to 7 instead.

## Workflow B: draft a control from a sentence

1. Copy the structure of `controls/ACP-001-03.yaml`. Two complete drafts are in
   `reference/example-drafts/`.
2. Fill in the requirement statement, scope, risk, evidence and exception
   requirements from the user's sentence. Set `status: draft` and
   `version: "0.1"`. Put `TBD` where you do not know the policy section or owner.
3. Set `validation.engine_check`:
   - `mfa_enabled` if the control is "MFA must be on" for every active account
     (`all_active_accounts`) or some mix of the narrower scopes
     (`privileged_accounts`, `remote_access`, `sensitive_or_regulated_systems`).
   - Otherwise a descriptive name such as `hardware_key_enrolled`, and
     `automation_status: not_implemented`.
4. Leave `mappings: []` unless the user asks for framework mappings. If they do,
   add `{framework, reference}` entries and say each one needs a person to confirm it.
5. Run `python scripts/lint_control.py <file>`. Fix structure problems. Report
   whether it is RUNNABLE or DRAFT ONLY, and if DRAFT ONLY, say what the engine
   would need (a new field in the export and a new check in the validator). Do
   not try to make an unsupported control run by relabeling columns, such as
   feeding a hardware-key column into `mfa_enabled`.
6. If it is RUNNABLE and the user has an export, offer to run it with `--control`.

## Limits to state when relevant

- The engine is an educational reference implementation that checks one thing:
  whether in-scope accounts have MFA, with time-bound approved exceptions.
- A run is only as good as the export and the mapping. The manifest records both
  by hash so a reviewer can trace them.
- This is not a certification or an audit opinion.
