# Image Tag Spec

| Property | Value |
|---|---|
| Status | Adopted (draft until first E2E) |
| Applies to | app maintainers, AI workers, CI/CD maintainers |
| Purpose | Define where a Dockerfile lives, the single source of truth for image tags, and build/push ownership |

## 1. Dockerfile Location

- A custom image app MUST keep its `Dockerfile` at the app root: `apps/<app>/Dockerfile`.
- Build/runtime support files (entrypoint, config templates, scripts) stay under `apps/<app>/src/`.
- The Dockerfile references them with `COPY src/...`.
- Rationale: the image CI trigger and build context expect the root Dockerfile; keeping support files under `src/` matches the `new-app` template.
- `apps/<app>/src/Dockerfile` is NOT a valid location (no CI trigger, drifts from root copies).
- docker-compose.yml in an app package MUST NOT contain a `build` block (final users are pull-only).

## 2. Version Source Of Truth

- `edition[].version[]` lists supported versions; the first version is the default for V3 rendering.
- Direct Compose mode uses the package's Compose image. Custom-image builds derive the repository and tag from the fixed Compose image of a service with `image.tagFrom: edition`. Where declared, `image.template` maps the selected edition version to the actual tag.
- Do not add legacy environment aliases to active V3 packages. For the replacement of legacy image and version fields, see the [V3 package contract](app-package-redesign-spec.md).

## 3. Tag Rules

Use the repository and build version returned by `libs app-build-plan`.

| Version form | Publish |
|---|---|
| Non-semantic tag (e.g. `v2026.4`, `2026-05-20.143`) | only the exact version tag |
| semantic `x.y.z` (no `-`) | `latest`, `x`, `x.y`, `x.y.z` |

CI passes the build plan's version to the Dockerfile's native `<APP>_VERSION` argument. Keep the argument default aligned with the package's current build version.

Dev / PR candidate images use a separate namespace so they never overwrite stable tags:

- `pr` channel (pull request candidate): `dev-<git-sha>` plus the build-input tag; never `dev-latest`.
- `dev` channel (push to `main`): `dev-<git-sha>`, `dev-latest`, plus the build-input tag.
- build-input tag: `dev-src-<16 hex>`.

Before building, CI inspects the build-input tag. A match is pinned by digest and
re-tagged to the current commit aliases without rebuilding; `main` also updates
`dev-latest`. Only a confirmed missing manifest starts a build. Registry access,
network, and invalid-digest errors fail visibly. Reuse preserves the existing
platform set: an amd64-only PR candidate stays amd64-only after merge.

### Build-input identity

The candidate identity is the set of files that actually feed the build, not the whole app directory:

- the root `Dockerfile`;
- context files referenced by local `COPY` / `ADD` sources (`--from=` stage copies are ignored);
- `.dockerignore` when present;
- the injected `<APP>_VERSION` value from the build plan;
- the image repository and `FROM` image references.

Unresolvable sources (variables, `--exclude`, missing paths) fall back to the whole app directory. A README, `Notes.md`, `tests/`, `variables.json` or catalog edit therefore reuses the existing image. `libs.docker_inputs` is the single implementation; PR detection, `libs app-build-plan`, and release promotion all use it.

Upstream base-image content changes are not detected by path identity; they need an explicit rebuild.

## 4. Build And Push Ownership

- **Final users**: pull-only. No local build required.
- **Developers**: may build locally for verification; MUST NOT push to a shared registry.
- **CI**: the only party that pushes to the shared registry, using CI-managed credentials.
- **Shared build implementation**: `libs app-deploy` delegates any required image build to `libs app-build` (single implementation), so deploy and build never drift. Deploy never pushes images.
- **Shared rules entrypoint**: CI and manual operations derive tags/build-args from `libs app-build-plan`.
- **Controlled backdoor**: `libs app-build --push` is reserved for owner/maintainer use when CI cannot be used. Pushing stable tags outside CI requires explicit confirmation.

Developer local verification (no push required):

```bash
libs app-build --app <app>
libs app-deploy --app <app>
```

### Platform

`libs app-build --platform` selects the target architecture for Dockerfile-backed apps (compose build services are not covered yet):

| Value | Build command | Notes |
|---|---|---|
| `amd64` (default) | `docker build --platform linux/amd64` | two-phase build, then push |
| `arm64` | `docker build --platform linux/arm64` | single-arch; cross-build needs QEMU/binfmt |
| `both` | `docker buildx build --platform linux/amd64,linux/arm64 --push` | multi-arch manifest; requires `--push` |

A multi-arch manifest cannot be stored locally, so `--platform both` pushes during the build and therefore requires `--push`. `libs app-build` defaults to `amd64`; internal deploy builds pass no platform and stay host-native. CI currently publishes `linux/amd64` only.

When the requested platform differs from the build host (local or remote), `libs app-build` automatically installs the missing cross-arch emulation (`tonistiigi/binfmt`) before building, and skips it when the handler already exists or the host is not Linux (Docker Desktop bundles QEMU). Disable with `--no-binfmt`. If the active buildx builder cannot do multi-platform builds, the command fails with the `docker buildx create --name multiarch --driver docker-container --use` hint.

## 5. Maintenance

- This spec is repository-wide. Migration applies to the app being worked on; remaining apps migrate when touched.
- Branch/artifact policy is defined in `docs/git-workflow-spec.md`.
- CI tag channels (same repository, tag differs by event):
  - pull request → PR checks build each app whose build inputs changed and push `dev-<pr-sha>` plus the build-input tag, amd64 only. E2E verifies the staged Compose image and registry digest before syncing the V3 candidate package. The required PR check fails if the build fails; `dev-latest` is never moved.
  - push to `main` → build and push `dev-<git-sha>` (immutable), `dev-latest` (rolling alias), and the build-input tag.
  - published stable GitHub Release → compare build-input hashes against the previous lower published stable Release tag reachable from the release (first release selects all buildable apps; bare tags are not baselines). Appstore-publish calls docker.yml only for changed custom-image apps; no image changes skips the image workflow and allows artifact publication. Only failures for selected apps block publication. Use the build-input tag or a successful main build's `dev-<sha>` only when its build-input hash exactly matches the released context; pin the source manifest digest before promotion. No rebuild or floating `dev-latest` fallback.
  - manual `workflow_dispatch` → target one app: `channel=dev` builds candidate/context tags; `channel=promote` resolves the selected context's candidate or an explicit `source_sha` (`dev-<sha>`) and promotes its digest to stable tags. Optional `target_ref` selects historical app sources while retaining the dispatched workflow's build tooling.
  - historical missing images are repaired by dispatching from `main` with `target_ref=<release tag>` (`dev`, then `promote`), independently of later releases. Failed manual promotes are reported by a default-branch `workflow_run` callback as `bug` issues, deduplicated by app + target ref. Repeated failures append run links; success does not auto-close issues. Builders retain read-only GitHub permissions.
- CI only builds apps whose Dockerfile declares `ARG <APP>_VERSION`; apps without it are not built by CI. Migrate them when touched.
- `main` selection scans changed app directories, then reuses candidates by build-input hash before considering a build. PR builds select apps by comparing the build-input hash at the base and head commits. Detection errors fail the required check; only a confirmed deleted Dockerfile is ignored. Historical candidates without a matching build-input tag need a manual dev build at the release ref; registry authentication/network errors remain visible and are not classified as missing images.
- CI does not delete candidate tags. Public-registry retention is out of scope for this spec.
