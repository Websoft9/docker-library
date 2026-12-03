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

## Appstore Publishing

- Run `.venv/bin/python -m pytest tests/build/test_library_publish.py tests/build/test_appstore_workflow.py tests/build/test_appstore_contracts.py -q` for publisher, uploader/rollback and workflow changes.
- Cover central contract validation, root/component agreement, historical-index full transitions, same-contract delta updates, schema-only combination fingerprints, publication without consumer approval and exclusion of stale legacy output.
- Verify all channels exclude stale local legacy output, publish successfully without it, and leave existing remote legacy objects unchanged. These tests validate the publisher, not downstream implementations; consumers independently test and enforce their supported contracts. Legacy publication is retired; certifying historical packages for old clients is not a release prerequisite. See [consumer compatibility](appstore-release-spec.md#23-consumer-compatibility).

## App Access

- Run `.venv/bin/python -m pytest cli/tests/test_access.py cli/tests/test_consistency.py cli/tests/test_newapp.py cli/tests/test_appstore_sync.py tests/build/test_library_publish.py tests/skills -q` for access changes, then `make test` for repository delivery.
- Validate dictionary shape and role/protocol cross-references, Schema and documented examples, ID/role ordering, service-scoped container port evidence, `.env`-only variables, duplicate targets, safe paths/query, app-info/report consistency and restore preflight rejection.
- Assert absent access fails the access/full/report/publication gates, while an explicitly justified empty array is valid. Traverse every real active package with the access semantic validator; retain unverified warnings and never infer a live listener from ports/expose. Reject unused old formats without compatibility readers. Check full packages, content-addressed metadata, checksums, dictionary-only increments, corruption rejection, sync preflight and returned rollback commands.
- Deploy changed runtime listeners/protocols/paths only. Instance scoping, ambiguous/inactive targets, actual public URL opening and domain binding belong to downstream tests, not this repository's static validator. See [App Access Spec](app-access-spec.md).

## Installation Secrets

- `app-check --gate secrets` validates random-template formats, comma-separated lists, closed-vocabulary secret rules (`base64`, `fernet`, `jwt:<SECRET_KEY>`), and variable references; it does not generate keys, connect to an app, or rotate credentials.
- Format/reference/rule tests live in `cli/tests/test_validate.py`, and repository-wide consistency assertions live in `cli/tests/test_consistency.py`.
- Validate the generation dictionary's typed options and documented JSON examples. Missing or invalid dictionaries and unknown options must fail, and template validation must consume the declared byte count, encoding, and JWT algorithm. Generic encoding checks do not prove application-specific length requirements; verify those against upstream references.
- Shared-dictionary delivery tests cover full packages, checksums, dictionary-only dataset version changes without rebuilding unchanged apps, rejection of corrupted artifacts, preflight failure before remote writes, and returned rollback commands for the prior or absent dictionary. These are local contract tests, not evidence of real remote publication or automatic transactional rollback.
- Consumer checks run only on copies in temporary directories. Verify initial generation, reference/prefix preservation, retry reuse, and two different instance identities; never print generated values or mutate downstream sources.
- Deploy only changed runtime inputs. Verify generated secrets against an authenticated action and retain the same keys/data across recreation. Old keys require explicit rotation; creating a new instance is not a rotation test.
