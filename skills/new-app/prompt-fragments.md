# Prompt Fragments

## Access Rule

Missing access blocks validation and publishing. Every package requires verified entries or confirmed no network entry; never use an empty array to disguise missing research.

Use the V3 access section of `docs/app-package-redesign-spec.md` and run `libs app-check --app <app> --gate access`. Replace the scaffold's legacy sample with verified service port groups, transports, default publishing and endpoints. Optional internal service ports declare `public: false` without domain/HTTPS and do not require Compose `ports`/`expose` changes. Confirm no network entry before omitting groups. Validate safe paths and query values; use native port bindings and least-exposure defaults. Do not infer groups from URL helpers or claim proxy support based on metadata alone.

## Exists Check Rule

Before anything else, load the CLI venv (`make install` if `.venv/` missing) and run `.venv/bin/libs list --include-archived --json`. If `<app>` is in the full list (active, archived, or internal), stop and report its key attributes (status, scope, cadence, update_policy), then ask the user to re-input a different name or terminate; existing apps go through the app-update or restore-app skill.

## Issue To Flags Rule

The issue is prose. AI reads it, extracts name, trademark, and official reference URLs, researches the image and version, then calls `.venv/bin/libs app-new` with flags. The CLI never reads GitHub or an issue body; it only validates flags and scaffolds.

## Template Rule

The machine scaffold source is `metadata/templates/new-app/`. Start from repository conventions and only add the minimum app-specific fields required by upstream.

## TODO Placeholder Rule

Omitted version/repo become explicit `TODO` placeholders in the generated files. Never pass fake values such as `latest` or the app name as the image repo.

## Validation Rule

Prove the app can be deployed, not just generated.

Declare verified database providers and native bindings on the owning V3 service, using `metadata/database-types.json`. Run `libs app-check --app <app> --gate database-metadata`; static validation does not prove connectivity.

## Credential Source Rule

Declare verified credentials under `services.<service>.ports[].endpoints[].credentials[]`. Record first-run account creation in the endpoint note when no credential is available to resolve. Use service-level `secrets[]` only for values the package actually initializes.
