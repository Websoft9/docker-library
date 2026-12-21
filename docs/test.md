# Test Contract

This repository uses five test layers:

1. Unit tests: `cli/libs` pure logic.
2. CLI contract tests: command input, JSON output, and exit code.
3. Metadata and template consistency tests: `metadata/`, templates, publish pipeline smoke, and repository facts.
4. App deploy validation: changed apps only, high cost, not the default local loop.
5. Owner E2E: final human verification.

Rules:

- Layers 1-3 must be runnable locally with `make test`.
- Layer 4 is selective, not full-library by default.
- Layer 5 decides ship or reject.

Manual counterpart: `docs/runbook.md`.

## Migration Acceptance

- PR checks run `libs app-check --batch --json` for all service-centric packages. Repeat `--app` to validate just the current migration batch.
- On a dedicated test host, run `libs app-tests --isolated --app <name> [--app <name> ...] --json` for automated startup and HTTP/TCP smoke checks. It cleans up the temporary projects and their volumes. No per-app manual smoke check is required.
- Run `libs app-tests --app <name> --base-url <url>` against an existing deployment for declared functional cases. Add automated cases when the migration needs evidence beyond startup and reachability.

## Common and App-Specific Cases

- `app-check` is the cheap static gate. For a runtime change, follow it with `app-tests --isolated` on a dedicated test host; it starts a temporary Compose project, checks startup/health and HTTP or TCP reachability where applicable, then removes the project and volumes. Prefer these built-ins over per-app smoke scripts.
- `app-tests` against an existing deployment first checks Compose configuration and container state. It adds a health check when configured and a Web check when a base URL is available. `tests/cases.yml` may use `skip` for a built-in that does not apply; record why next to the entry.
- Put only app-specific behavior in `optional` or `custom`: use `web-access` or `http-basic` for status and login checks, and `script` for behavior such as database writes, browser sessions, or persistence. Both groups run after the built-ins and any failure fails the command; `optional` means the case need not be declared, not that failures are ignored.
- Keep app cases and fixtures in the checkout under `apps/<app>/tests/`. Remote script cases stream that directory to temporary storage beside the deployed files and remove it on exit. Use `target: local` only when the script should run on the runner. App Store packages and previews do not include test files.
- Documentation-only edits do not require a deployment. Validate the specific changed behavior for changes to startup, authentication, initialization, access, or storage; do not treat a successful HTTP/TCP probe as proof of those behaviors.

## Minimum Functional Acceptance

PR CI runs `libs app-tests --check-cases --json` across active packages without Docker. Repeat `--app` to narrow the check. Invalid YAML, unsupported case types, and missing or out-of-tree script paths fail. A missing optional manifest is reported as `not-declared`; an older skip without a reason is reported as a warning.

Choose the core operation based on what a user installs the app to do:

| Application type | Minimum core evidence on a disposable deployment |
| --- | --- |
| Web UI or API | Authenticate when required, then complete a product operation and assert its result. An HTTP status alone is not sufficient. |
| Database, cache, or search | Connect with the declared authentication, write a unique fixture, and read it back. For packages that promise persistence, also recreate the container with the same volume and read it again. |
| Queue or stream | Produce and consume a unique message with an isolated queue or topic; verify the payload. Test durable state across recreation when the package promises it. |
| Browser, runtime, or task service | Start a session or execute a small deterministic workload and verify its output, not merely its health endpoint. |

Reuse the declared HTTP probes for reachability and authentication where appropriate. Use the upstream client or protocol in a script for operations the HTTP probes cannot express. Use disposable fixtures, bound execution time, and clean up on failure. Mark the cases that prove these operations with `level: core`; all other cases default to `smoke`. No case should be marked core merely because it uses a script.

For changed applications, record the static gate first, then run isolated startup checks in bounded batches on a dedicated test host. Run `libs app-tests --app <name> --base-url <url> --require-core --json` against a disposable deployment when reviewing runnable changes. Unmarked or unexecuted core cases are `not-verified`, and `--require-core` fails instead of treating smoke coverage as functional readiness. Isolated smoke reports separate `static`, `startup`, and `reachability` and do not claim core coverage. For install, proxy, or credentials changes that depend on the platform, repeat the relevant use case on an instance installed through App Store; standalone Compose is not equivalent.

For periodic coverage, work through the active inventory in bounded batches, using `--isolated` for service-centric packages and a dedicated test-host deployment for legacy packages. Save the latest report for each app, selected version, and deployment mode. Do not silently drop unsupported or resource-blocked packages: report them as `not-verified`. Only deploy changes on a testing host, not an existing production instance.

## Appstore Publishing

- Exclude the app's top-level `tests/` from full and per-app ZIPs, application content fingerprints, and test-server App Store previews. Keep runtime files and application documentation in the package. Test-only edits should not add an app to the package delta.
- Run `.venv/bin/python -m pytest tests/build/test_library_publish.py tests/build/test_appstore_workflow.py tests/build/test_appstore_contracts.py -q` for publisher, uploader/rollback and workflow changes.
- Cover central contract validation, root/component agreement, historical-index full transitions, same-contract delta updates, schema-only combination fingerprints, publication without consumer approval and exclusion of stale legacy output.
- Verify all channels exclude stale local legacy output, publish successfully without it, and leave existing remote legacy objects unchanged. These tests validate the publisher, not downstream implementations; consumers independently test and enforce their supported contracts. Legacy publication is retired; certifying historical packages for old clients is not a release prerequisite. See [consumer compatibility](appstore-release-spec.md#23-consumer-compatibility).

## App Access

- Run `.venv/bin/python -m pytest cli/tests/test_access.py cli/tests/test_consistency.py cli/tests/test_newapp.py cli/tests/test_appstore_sync.py tests/build/test_library_publish.py tests/skills -q` for access changes, then `make test` for repository delivery.
- Validate dictionary shape and role/protocol cross-references, Schema and documented examples, ID/role ordering, service-scoped container port evidence, `.env`-only variables, duplicate targets, safe paths/query, app-info/report consistency and restore preflight rejection.
- Assert absent access fails the access/full/report/publication gates, while an explicitly justified empty array is valid. Traverse every real active package with the access semantic validator; retain unverified warnings and never infer a live listener from ports/expose. Cover internal-scope port constraints (`public: false`, no domain/HTTPS) and confirm internal declarations do not require Compose `ports`/`expose` evidence while public declarations still do. Reject unused old formats without compatibility readers. Check full packages, content-addressed metadata, checksums, dictionary-only increments, corruption rejection, sync preflight and returned rollback commands.
- Deploy changed runtime listeners/protocols/paths only. Instance scoping, ambiguous/inactive targets, actual public URL opening and domain binding belong to downstream tests, not this repository's static validator. See [V3 access declarations](app-package-redesign-spec.md#v3-访问声明).

## Installation Secrets

- `app-check --gate secrets` validates random-template formats, comma-separated lists, closed-vocabulary secret rules (`base64`, `fernet`, `base64url`, `jwt:<SECRET_KEY>`), and variable references; it does not generate keys, connect to an app, or rotate credentials.
- Format/reference/rule tests live in `cli/tests/test_validate.py`, and repository-wide consistency assertions live in `cli/tests/test_consistency.py`.
- Validate the generation dictionary's typed options and documented JSON examples. Missing or invalid dictionaries and unknown options must fail, and template validation must consume the declared byte count, encoding, padding, and JWT algorithm. Generic encoding checks do not prove application-specific length requirements; verify those against upstream references.
- Shared-dictionary delivery tests cover full packages, checksums, dictionary-only dataset version changes without rebuilding unchanged apps, rejection of corrupted artifacts, preflight failure before remote writes, and returned rollback commands for the prior or absent dictionary. These are local contract tests, not evidence of real remote publication or automatic transactional rollback.
- Consumer checks run only on copies in temporary directories. Verify initial generation, reference/prefix preservation, retry reuse, and two different instance identities; never print generated values or mutate downstream sources.
- Deploy only changed runtime inputs. Verify generated secrets against an authenticated action and retain the same keys/data across recreation. Old keys require explicit rotation; creating a new instance is not a rotation test.
