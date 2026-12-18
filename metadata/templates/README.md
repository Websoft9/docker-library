# Template

`new-app/` is the V3 scaffold used by `libs app-new`. Verify its example image, ports, and resources against upstream before publishing a package. Keep Compose service names and metadata in sync, and use native application variables instead of legacy platform aliases.

`upstream.image` is required for version discovery. `upstream.releases` must be a supported version source (GitHub releases, tags, or tree URL); put documentation pages, changelogs, and release notes in `upstream.docs` instead. Run `libs app-check --app <app> --gate upstream` or `libs upstream-check --app <app> --json` to verify declared sources.

See the [package contract](../../docs/app-package-redesign-spec.md) and the [new-app workflow](../../skills/new-app/SKILL.md).