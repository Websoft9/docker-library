# New App Pipeline

Trigger:
- owner opens a new app issue

Steps:
1. Issue provides `name` and `trademark`; an official reference URL (`docs.github`, `docs.image`, or `docs.install`) when known. AI researches missing upstream facts.
2. AI researches the real image, version, official install, and compose patterns.
3. AI creates the app from the machine template under `metadata/templates/new-app/`.
4. AI completes the V3 scaffold per `docs/app-package-redesign-spec.md`. Verify the scaffold's upstream sources and run `libs app-check --app <app> --gate upstream`: `upstream.image` is required for version discovery, and `upstream.releases` must be a supported GitHub releases/tags/tree URL, not a documentation page. Verify the scaffold's example port groups against upstream, update them together with Compose, and run `libs app-check --app <app> --gate access`. Use port-level `bindings` for native variables and `endpoints[].path` for shortcut paths. Keep databases, credentials, and secrets on their owning service or endpoint; do not add legacy top-level metadata or platform environment aliases.
5. AI registers any new translatable env key in `i18n/translation.json`.
6. AI runs automated validation.
7. AI publishes the test report.
8. Owner runs final E2E.
9. Owner decides merge and release.

After merge:
- assign a maintenance cadence
- assign an update policy
- ensure Contentful metadata is ready for publish

Rule:
- new app flow uses the same quality gates as update flow
- update flow and new app flow both align the touched app to current repository gates, but update work should keep the smallest correct app-local change set
