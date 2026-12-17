# Deploy Validation Checklist

- [ ] Treat missing required access as a failed gate, not a passed unknown status; an empty array must be explicitly justified
- [ ] Inspect `access_metadata` with `docs/app-package-redesign-spec.md` and `libs app-check --app <app> --gate access`; static port evidence is not live protocol/path evidence, internal optional ports do not require Compose `ports`/`expose` changes, and declaration-only edits do not require runtime deployment
- [ ] Run `.venv/bin/libs app-check --app <app> --json` locally; stop on the first blocking error
- [ ] Inspect `database_metadata` using `docs/app-database-connection-spec.md`; distinguish declaration validity, lifecycle findings and actual connectivity; declaration-only edits do not require runtime deployment
- [ ] Inspect `secrets` using `docs/app-secret-spec.md`; for runtime secret changes verify Websoft9 generator support, authenticated use, retry reuse, and retained keys/data across recreation without exposing values; declaration-only checks are not runtime evidence
- [ ] Preflight registry/docs reachability and published `_SET` port availability with short timeouts
- [ ] Choose the mode in `SKILL.md`: isolated rendered smoke, fresh default Compose on a dedicated disposable remote host, or checks against an explicitly selected existing deployment
- [ ] For fresh direct Compose, confirm the deployment directory and Docker resources are new and not shared before running `app-deploy`; otherwise report the blocker
- [ ] Run `.venv/bin/libs app-tests --app <app> ... --json`; it derives localhost vs remote base URL and runs default/custom checks
- [ ] Check logs for blocking errors
- [ ] Verify isolated smoke cleanup from its result; direct Compose `--down` deletes volumes and is only for the confirmed project created by this run. Never clean up an existing deployment
- [ ] Return evidence with the first blocking error when failed
