# Issue Contracts

Issue is the story. Opening an issue starts the matching AI workflow.

Templates carry a hidden marker such as `<!-- libs:workflow=update-app -->`. The AI workflow reads it and uses the matching skill.

## Human input

An issue only needs:

- a problem or goal
- an optional AI prompt with constraints or focus

AI researches what it can, states assumptions, and asks only blocking questions. Do not turn the issue into a form.

## AI output

After the work, AI posts one issue comment:

```md
## AI Result
- decision: ready-for-e2e | blocked | defer
- changes:
- validation:
- risks:
- owner E2E:
- PR:
```

Use the full test report format in `06-test-report-format.md` for the PR; keep the issue comment short.

Rules:

- keep it short
- link the PR
- blocked tasks state the first blocking error
- add the result as a comment; do not rewrite the human request

## Workflow hints

- Update: app name; target version when known. AI decides assessment vs implementation.
- New app: app name and trademark; official reference when known.
- Bug: expected and actual behavior; reproduction and evidence when available.
- Change: problem and desired outcome.
- Archive: app name or list and reason.
- Restore: app name.
- Batch: explicit app list or unambiguous selector; the same operation for every app.
- Delete: app name or list and explicit delete scope.

## Maintenance scan review

The workflow creates a parent issue only when a regular scan has at least one selectable action or review candidate. The issue shows a section for every scanned app, with its current options, upstream candidates, structured recommendation status/reason, and scan errors. Pending or failed checks have no checkbox; the full raw scan report is available from the Actions run, including for batches that did not create an issue.

Check the exact actions under each app and add the `approve-updates` label once. The repository must have that label; submission requires repository admin or maintain permission. Only change the checkbox state. Unverified targets and retirement of the current default are not selectable. An off-list target or default switch requires a separate manual update issue.

`Assess update` rows come from `review_actions` when a newer candidate needs assessment. Selecting one creates an assessment-only child issue: it does not approve a package version change and must not modify package files. The label workflow checks the app sections and selected actions against the scan bot's snapshot and confirms that the package's current community options still match it. It computes the resulting version list before dispatch and creates one linked Copilot issue per selected app. Copilot validates the approved plan; it must not substitute a newer target or migrate existing installations.

A bot comment records and locks the submitted batch. Rerun the same Actions job to retry; editing the checklist and reapplying the label cannot change a locked batch. The workflow resumes known children and does not assign an unlinked child. If the result of creating a child is unknown, reconcile and link the exact child before retrying. If assignment is uncertain, check the child first; the workflow will not blindly repeat the assignment. Use the job log to resolve failures and a new scan for a different selection.

Only previously generated issues with the legacy approval checklist still accept the existing `/approve-updates` comment flow:

To approve apps, an authorized owner/member checks them in the issue's approval checklist, optionally edits each target version, then comments (the comment triggers the scan-review workflow):

```text
/approve-updates
```

Explicit app lists remain supported:

```text
/approve-updates wordpress, mysql
```

The scan-review workflow creates one child issue per checked app (or per explicitly listed app when that form is used), links each child to the scan-review parent, and assigns Copilot to the child. It must not create children for apps that were not checked or explicitly listed. The `/approve-updates` comment is the owner approval that starts Copilot's update workflow.

Child issues include `<!-- libs:workflow=update-app -->` and `<!-- libs:scan-review-child -->`. The second marker identifies them as scan-review children.

## Exceptions

Batch update and permanent delete need explicit scope because AI cannot infer them:

- batch: state the app list or selector, and the target version policy when known
- delete: state whether to remove files/metadata, Contentful entries, or Git history; default is files + metadata only

## Rules

- one app per issue by default
- batch issues require the same operation and decision
- one issue per change topic
- owner decides whether an issue is worth doing
- AI asks only blocking questions; do not send a questionnaire
- the prompt expresses intent but does not bypass repository rules or quality gates
