# Starter Kit: Test Your Own Accounts

The [three-week demo](DEMO.md) runs on built-in sample data. This kit runs the same pipeline on an account list you supply, and seals the result as an evidence pack you can hand to an auditor.

Download the latest `governance-as-code-starter-kit-<version>.zip` from the repository's [releases page](https://github.com/neviarrawlinson/governance-as-code/releases), check it against the `.sha256` file beside it, and unzip it. You can also work from `examples/machine-readable-control` in a clone of the repository. The commands below are the same either way.

It needs Python 3.12 or later and PyYAML. Nothing leaves your machine: no account, network access or GitHub connection is used.

This is an educational example. Treat its results as a second opinion next to your normal control testing, not a replacement for it.

## Two controls you can run

| Control | What it checks | Columns it needs |
| --- | --- | --- |
| `controls/ACP-001-03.yaml` Multifactor Authentication | MFA is on for every active account | `mfa_enabled` |
| `controls/ACP-001-04.yaml` Periodic Access Reviews | Every active account had an access review in the last 90 days | `last_access_review_date` |

Both come from the [Access Control Policy](https://github.com/neviarrawlinson/governance-as-code/blob/main/examples/version-controlled-policy/access-control-policy.md). To check MFA for some accounts only, replace `all_active_accounts` in the YAML scope with any of `privileged_accounts`, `remote_access` and `sensitive_or_regulated_systems`, and fill in the matching columns. To make reviews monthly, change `review_frequency_days: 90` to `30` in the YAML. The test changes with the policy, and the evidence records the hash of the YAML you used.

## 1. Get the template

From the kit folder:

```text
python -m pip install -r requirements.txt
python -m kit template my-accounts.csv
```

The file has one header row and two example rows. Delete the examples, or use `--blank` to leave them out.

## 2. Fill it in

One row per account. You only need the columns for the control you are running, plus `account_id` and `username`.

| Column | What to enter |
| --- | --- |
| `account_id` | Any unique ID, such as the identity provider's object ID |
| `username` | Login or email |
| `active` | `no` for disabled accounts. Blank means `yes` |
| `privileged` | `yes` for admin or privileged accounts |
| `remote_access` | `yes` if the account can connect remotely (VPN, remote desktop) |
| `sensitive_or_regulated_system_access` | `yes` if it can reach systems with sensitive or regulated data |
| `mfa_enabled` | `yes` if MFA is enrolled or enforced |
| `last_access_review_date` | Date the account's access was last reviewed, `YYYY-MM-DD`. Blank means no review on record |
| `exception_control_id` | The control an exception covers, such as `ACP-001-03` |
| `exception_id`, `exception_status` | Your exception reference and its status (`approved` to count) |
| `exception_risk_review_completed`, `exception_security_approval`, `exception_governance_approval` | `yes` or `no` |
| `exception_expiration_date` | `YYYY-MM-DD` |

Yes and no columns also accept `true`, `false`, `y`, `n`, `1` and `0`. Anything else, such as `Unknown`, stops the run and names the row and column. That is on purpose: deciding what "Unknown" means is a judgment call the tool should not make for you.

An exception only counts if it is approved, has all three approvals and has not expired. It applies only to the control named in `exception_control_id`, so one CSV can feed both controls.

**Starting from an Okta, Entra ID or Active Directory export?** The Claude skill in [`skills/governance-as-code-check`](https://github.com/neviarrawlinson/governance-as-code/tree/main/skills/governance-as-code-check) has column mappings for all three, and its `prepare.py` script works without Claude.

## 3. Run it

```text
python -m kit run --accounts my-accounts.csv --control controls/ACP-001-04.yaml --output-directory runs/2027-01-04-access-review
```

You get a short summary on screen, and the output folder holds a sealed evidence pack:

* `audit-report.html` for people to read
* `results.csv` for workpapers
* `evidence/` with one JSON record and checksum per account
* `input/environment.json`, the exact data that was tested
* `manifest.json`, which hashes every file in the folder

Options:

* `--evaluation-date 2027-01-04` tests as of a given date. The default is today in UTC.
* `--classification internal` sets the label recorded in the evidence. The default is `confidential`. The report only calls the data synthetic when you say it is.
* `--expiry-window-days 30` changes how far ahead the report warns about expiring exceptions.

Use a new folder for each run. The kit will not clear a folder it did not create.

## 4. Run it again next quarter

Point the next run at the last one:

```text
python -m kit run --accounts my-accounts-q2.csv --control controls/ACP-001-04.yaml --output-directory runs/2027-04-05-access-review --previous-run runs/2027-01-04-access-review
```

The kit first checks that the previous pack still verifies, and refuses to continue if it does not. Then it labels each account's change since last time, such as `CONTROL_RECOVERY` or `NEW_CONTROL_FAILURE`, and links the two packs so a reviewer can follow the chain.

## 5. Hand it over

Zip the output folder and send it. The person receiving it can check it with:

```text
python -m evidence.verify_pack runs/2027-01-04-access-review
```

The pack contains your account list, so store and share it the way you would any other access listing.

## Run it every week on GitHub

`github-actions/governance-check.yml` (in the repository: `kit/github-actions/governance-check.yml`) is a workflow you can copy into your own repository as `.github/workflows/governance-check.yml`. Put the unzipped kit in a `governance-kit` folder and your filled-in CSV at `governance-data/accounts.csv`, or change the two paths at the top of the workflow.

Every Monday, and whenever you start it by hand, it runs both controls, shows the summary on the run page, and keeps each sealed pack as a workflow artifact for 90 days. Each run links to the last trusted pack for the same control, so the chain continues week to week. If the evidence does not verify, the job fails and the pack is kept separately for investigation instead of becoming the new baseline.

Keep that repository private. The packs and the CSV list your accounts. If you would rather not commit the CSV at all, add a step before the check that writes it from your identity provider's export.

## Try it on sample data first

`sample-data/accounts-sample.csv` is synthetic data that exercises both controls:

```text
python -m kit run --accounts sample-data/accounts-sample.csv --control controls/ACP-001-03.yaml --output-directory runs/sample-mfa --evaluation-date 2027-01-04 --classification synthetic
python -m kit run --accounts sample-data/accounts-sample.csv --control controls/ACP-001-04.yaml --output-directory runs/sample-review --evaluation-date 2027-01-04 --classification synthetic
```

For MFA, `USR-005` fails: it is active, has no MFA and has no approved exception. For access reviews, `USR-003` fails because its last review was 143 days earlier, and `USR-004` has no review on record but is covered by an approved exception that expires in 27 days.

## Add your own control

A control the kit can run needs a validator and one line in `validation/registry.py`. Copy `validation/access_review.py`, which is about 100 lines, as a starting point, and set `validation.engine_check` in your control YAML to the new check name. A control with a check the kit does not know is refused with a list of the checks it does support.
