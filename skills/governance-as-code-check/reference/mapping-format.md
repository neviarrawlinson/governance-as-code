# Mapping format

A mapping is a JSON file that tells `scripts/prepare.py` which column feeds each
engine field. It only copies and parses values. It never decides an outcome.

```json
{
  "name": "okta_user_export",
  "source_system": "Okta (CSV export)",
  "include_rows": {"column": "Status", "equals_any": ["ACTIVE"]},
  "exceptions_key": "account_id",
  "fields": {
    "account_id": {"column": "Okta ID"},
    "username": {"column": "Username"},
    "privileged": {"column": "Groups", "contains_any": ["Admin"]},
    "remote_access": {"column": "Groups", "contains_any": ["VPN"]},
    "sensitive_or_regulated_system_access": {"constant": false, "reason": "Not in this export."},
    "mfa_enabled": {"column": "MFA Factors Enrolled", "nonblank": true}
  }
}
```

## Rules for the five true/false fields

Use exactly one per field. All text matching ignores case.

| Rule | True when |
| --- | --- |
| `"boolean": true` | the cell reads as true. Defaults: true, yes, y, 1, enabled, enrolled, registered, active, on. False: false, no, n, 0, disabled, not enrolled, not registered, off, none. Override with `true_values` and `false_values`. Any other value stops the run. Add `"blank_means": false` only if the user confirms blanks mean no. |
| `"equals_any": [...]` | the cell equals one of the values |
| `"contains_any": [...]` | the cell contains one of the strings (good for group lists) |
| `"nonblank": true` | the cell is not empty (good for "factors enrolled" lists) |
| `"constant": true/false` + `"reason"` | always that value. Use only when the export lacks the field. The reason is recorded as an assumption in the summary and manifest. |

`account_id` and `username` take only `column`. Blank values or duplicate ids stop the run.

## Optional keys

- `include_rows`: keep only rows whose column equals one of the listed values
  (for example, active users only). Say so in the explanation, since excluded
  accounts were not checked.
- `exceptions_key`: `account_id` (default) or `username`, used to join the
  exceptions CSV.

## The presets are starting points

The files in `mappings/` match the synthetic files in `samples/`. Real exports
differ by tenant, report type and admin settings, so always compare the preset
to the real header row and confirm with the user.

Active Directory has no MFA status of its own. The AD preset expects an MFA
column joined in from the MFA provider. If the user has only AD data, say the
MFA field is missing rather than inventing it.
