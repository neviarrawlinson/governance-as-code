# governance-as-code-check (Claude skill prototype)

A Claude skill that checks an identity export against a machine-readable MFA
control. Claude maps the columns and explains the results. The pinned engine in
`engine/` makes every PASS or FAIL decision.

## Install

Claude apps: zip this folder and upload it under Settings > Capabilities > Skills.
The quick check and verify steps work from the zip alone.

Claude Code: open Claude Code in a clone of this repository and copy or link
this folder to `.claude/skills/governance-as-code-check/` (or
`~/.claude/skills/`). Inside the repository the skill can also seal a full
evidence pack with `scripts/seal.py`.

## Test

```
python scripts/selftest.py
```

## Try it

Ask Claude: "Here's our Okta export, check MFA" and attach
`samples/okta-style-users.csv` (and `samples/okta-style-exceptions.csv`).

## Layout

- `SKILL.md`: instructions Claude follows
- `engine/`: validator.py from the governance-as-code repo, unchanged, pinned by hash
- `controls/ACP-001-03.yaml`: the repo's MFA control
- `mappings/`: starting mappings for Okta-, Entra- and AD-style exports
- `scripts/`: prepare, check, verify, seal and lint_control
- `samples/`: synthetic exports for testing (no real people or companies)
- `reference/`: mapping format and two example drafted controls

License: MIT, same as the repository.
