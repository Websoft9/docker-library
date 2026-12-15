# Restore App Checklist

- [ ] Repair missing required access before restore; missing declarations block movement, and empty entries require confirmed no network entry
- [ ] Review access per `docs/app-package-redesign-spec.md`; when migrating, replace legacy declarations with verified service port groups, then run `libs app-check --app <app> --gate access`; do not infer unknown entry capabilities
- [ ] Verify the app is archived via `.venv/bin/libs list --include-archived --json` (`status: archived`)
- [ ] Confirm cadence and update policy with the user
- [ ] Preview with `.venv/bin/libs app-restore --app <app> --dry-run --json`
- [ ] Inspect `database_metadata`, `blocking_gates` and migration `todo`; migrate the selected archive to V3 using `docs/app-database-connection-spec.md` and verified Compose and native inputs
- [ ] Repeat the preview until `restore_ready` is true; do not move an invalid or legacy package into active maintenance
- [ ] Run `.venv/bin/libs app-restore --app <app>` to move back and update metadata
- [ ] Preview Contentful listing flags: `.venv/bin/libs catalog-update --app <app> --fields '{"app_store": true, "production": true}'`
- [ ] Hand `catalog-update --apply` to the owner
- [ ] Check the default edition version and effective Compose image with `libs app-info --app <app> --json`; route to `app-update` if outdated
- [ ] Run `.venv/bin/libs app-check --app <app>` and produce a short test report
- [ ] Recommend `release-readiness-check`; owner E2E decides
