# Test Report Format

Every AI delivery must include:

```md
## Summary
- app:
- task type: update | new-app
- current version:
- target version:
- decision: ready-for-e2e | blocked | defer

## Changes
- files changed:
- upstream references:

## Automated Checks
- structure:
- policy:
- deploy:
- reachability:
- core functionality: passed | failed | not-verified (cases and evidence)
- deployment mode: standalone Compose | rendered instance | App Store installation | not-verified
- logs:

## Risks
- breaking risk:
- migration risk:
- manual attention points:

## Owner E2E Focus
- check 1:
- check 2:
- check 3:
```

Rules:
- keep it short
- include only the latest result
- blocked tasks must state the first blocking error

For multi-version updates, add the following table under **Automated Checks**. Use one row per declared version, identify the default, and state why each retained version is affected or unaffected.

| Declared version | Scope and reason | Static Compose | Startup | Main entry | Affected functionality | Effective version and evidence |
| --- | --- | --- | --- | --- | --- | --- |
| `<version>` (default, if applicable) | new / affected / unaffected | status | status | status | status and cases | image tag or digest, framework version, and test evidence as applicable |

- Use `passed`, `failed`, or `not-verified` for each check. For an unaffected version not rerun, record `not-verified` for runtime and explain that it was out of scope for this update.
- Do not copy the default version's runtime result to another version or count static checks as runtime evidence. State how floating tags resolved at test time.
- A new or affected retained version with failed or missing required evidence prevents `ready-for-e2e`. Record what failed or what evidence is still needed.
