from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich import box
from rich.console import Console
from rich.table import Table

from libs import app as app_ops
from libs import app_build, app_deploy, app_tests, appstore_sync, catalog, contentful, dblifecycle, drift, http, imagestats, maintenance, newapp, readme, remote, scan_state, validate, versions
from libs.metadata import app_dir
from libs.output import print_output


HELP_OPTIONS = {"help_option_names": ["-h", "--help"]}

app = typer.Typer(name="libs", help="docker-library automation interface", context_settings=HELP_OPTIONS)


@app.callback()
def main_callback(
    proxy: str | None = typer.Option(None, "--proxy", help="Proxy URL for network calls, e.g. socks5h://127.0.0.1:1089"),
) -> None:
    http.normalize_proxy_env(proxy)


@app.command("proxy")
def proxy_command(
    set_url: str | None = typer.Option(None, "--set", help="Save a proxy URL to local config"),
    clear: bool = typer.Option(False, "--clear", help="Remove the saved proxy"),
) -> None:
    """Show, save, or clear the proxy used when the environment has none."""
    if set_url:
        http.save_proxy(set_url)
        typer.echo(f"saved proxy: {set_url}")
        return
    if clear:
        http.clear_proxy()
        typer.echo("saved proxy removed")
        return
    current = http.detect_proxy()
    typer.echo(current or "no proxy configured")


@app.command("help")
def help_command(ctx: typer.Context) -> None:
    """Show help for libs. Same as libs --help."""
    typer.echo(ctx.parent.get_help())
    typer.echo("\nLocal by default; remote-aware commands read defaults from .secrets/remote.env (TARGET, SSH_HOST, SSH_USER, SSH_SECRET_PATH, DEPLOY_ROOT, CONTAINER). Current remote-aware commands: app-deploy, app-build, app-down, app-tests, appstore-sync, appstore-deploy.")


@app.command("list")
def list_command(
    include_archived: bool = typer.Option(False, "--include-archived", help="Include archived apps"),
    scope: str | None = typer.Option(None, "--scope", help="Filter by scope: public | internal"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """List active apps with maintenance metadata."""
    output = app_ops.collect_apps(include_archived=include_archived, scope=scope)
    if not as_json:
        active = app_ops.collect_apps(include_archived=False)
        all_apps = app_ops.collect_apps(include_archived=True)
        internal = sum(1 for item in active if item["scope"] == "internal")
        public = len(active) - internal
        dockerfile = sum(1 for item in active if item["dockerfile"])
        archived = len(all_apps) - len(active)
        Console().print(
            f"[dim]total {len(all_apps)} | active {len(active)} (public {public}, internal {internal}, dockerfile {dockerfile}) | archived {archived}[/dim]"
        )
        if not include_archived:
            Console().print("[dim]use --include-archived to show archived apps[/dim]")
        table = Table("name", "status", "cadence", "update policy", "scope", "dockerfile", header_style="dim", box=box.SIMPLE)
        for item in output:
            table.add_row(
                item["name"],
                item["status"],
                item["cadence"],
                item["update_policy"],
                item["scope"],
                "yes" if item["dockerfile"] else "no",
            )
        Console().print(table)
        return
    print_output(output, as_json)


@app.command("app-info")
def info_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Show one app's details and maintenance metadata."""
    try:
        payload = app_ops.collect_app_info(app_name)
    except FileNotFoundError:
        raise typer.Exit(code=4)
    print_output(payload, as_json)


@app.command(
    "image-stats",
    epilog=(
        "Examples:\n"
        "  libs image-stats\n"
        "  libs image-stats --json\n"
        "  libs image-stats --app wordpress\n"
        "  libs image-stats --include-archived"
    ),
)
def image_stats_command(
    app_name: str | None = typer.Option(None, "--app", help="Restrict the scan to one app"),
    include_archived: bool = typer.Option(False, "--include-archived", help="Include archived apps"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Summarize Docker official vs non-official images across all apps."""
    try:
        payload = imagestats.compute_stats(app_filter=app_name, include_archived=include_archived)
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)

    if as_json:
        print_output(payload, as_json)
        return

    console = Console()
    console.print(f"scanned apps: {len(payload['scanned_apps'])}")
    if payload["skipped_apps"]:
        console.print(f"skipped apps: {len(payload['skipped_apps'])}")
        for item in payload["skipped_apps"]:
            console.print(f"  - {item['app']}: {item['reason']}")
    if payload["unresolved"]:
        console.print(f"unresolved refs: {len(payload['unresolved'])}")
        for item in payload["unresolved"]:
            console.print(f"  - {item['app']}: {item['image']}")
    console.print(
        f"pull image references: {payload['references']} (excludes {payload['locally_built_excluded']} locally built)"
    )
    console.print(f"total unique images: {payload['unique_images']}")
    console.print(f"docker.io images: {payload['dockerio_images']}")
    console.print(
        f"  docker official: {payload['docker_official_images']} "
        f"({payload['docker_official_percent']}% of docker.io)"
    )
    console.print(
        f"  docker.io non-official: {payload['dockerio_non_official_images']}"
    )
    console.print(f"other registries images: {payload['non_dockerio_images']}")
    console.print("registries:")
    for item in payload["registries"]:
        console.print(f"  {item['registry']}: {item['images']}")


@app.command(
    "scan",
    epilog=(
        "Examples:\n"
        "  libs scan --selection due --state-file state.json --limit 10\n"
        "  libs scan --selection due --state-file state.json --state-out next.json --json\n"
        "  libs scan --app wordpress\n"
        "  libs scan --app wordpress --major-ahead 5 --json"
    ),
)
def scan_command(
    selection: str = typer.Option("all-active", help="all-active | due | weekly | monthly | quarterly"),
    target_date: str | None = typer.Option(None, "--date", help="Date used for due selection in YYYY-MM-DD format"),
    plan_only: bool = typer.Option(False, "--plan-only", help="Only list selected apps without remote version checks"),
    page_size: int = typer.Option(100, help="Number of tags per Docker Hub page"),
    major_ahead: int = typer.Option(3, help="How many future majors to probe"),
    app_name: str | None = typer.Option(None, "--app", help="Scan only this app"),
    network_timeout: float = typer.Option(15.0, "--network-timeout", min=1.0, max=3600.0, help="Total seconds for upstream network checks"),
    state_file: str | None = typer.Option(None, "--state-file", help="Scan state JSON required by --selection due"),
    state_out: str | None = typer.Option(None, "--state-out", help="Write the updated scan state to this path"),
    limit: int | None = typer.Option(None, "--limit", min=1, help="Maximum number of apps to scan in this run"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Scan upstream versions for selected apps."""
    state = None
    if state_file:
        try:
            state = scan_state.load_state(Path(state_file))
        except scan_state.ScanStateError as error:
            typer.echo(f"scan state error: {error}", err=True)
            raise typer.Exit(code=2)

    try:
        payload = versions.scan_apps(
            selection=selection,
            target_date=target_date,
            plan_only=plan_only,
            page_size=page_size,
            major_ahead=major_ahead,
            app_filter=app_name,
            network_timeout=network_timeout,
            state=state,
            limit=limit,
        )
    except ValueError as error:
        typer.echo(f"scan error: {error}", err=True)
        raise typer.Exit(code=2)

    if state_out:
        if state is None:
            typer.echo("scan error: --state-out requires --state-file", err=True)
            raise typer.Exit(code=2)
        if plan_only:
            typer.echo("scan error: --state-out is not written in --plan-only mode", err=True)
            raise typer.Exit(code=2)
        results = {}
        for item in payload:
            if item.get("version_status") == "not-released":
                continue
            latest = item.get("latest_version")
            app = item["name"]
            result = results.setdefault(app, {"app": app, "ok": True, "latest": None})
            result["ok"] = result["ok"] and "error" not in item
            if isinstance(latest, dict) and result["latest"] is None:
                result["latest"] = latest.get("version")
        scan_state.apply_results(state, list(results.values()), scan_state.utc_now_iso())
        scan_state.save_state(Path(state_out), state)

    print_output(payload, as_json)


@app.command("app-check")
def check_command(
    apps: list[str] = typer.Option([], "--app", help="App name; repeat with --batch"),
    gate: str = typer.Option("all", "--gate", help="all | structure | policy | upstream | version | database | database-metadata | access | secrets"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
    batch: bool = typer.Option(False, "--batch", help="Check selected or all service-centric packages, including Compose"),
) -> None:
    """Run package quality gates and optional batch Compose validation."""
    if batch:
        if gate != "all":
            raise typer.BadParameter("--batch requires --gate all")
        payload = _check_package_batch(apps)
    else:
        if len(apps) != 1:
            raise typer.BadParameter("Provide one --app, or use --batch")
        payload = validate.check_app(apps[0], gate=gate)
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)


@app.command("app-report")
def report_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Generate a short readiness report for owner E2E."""
    check = validate.check_app(app_name, gate="all")
    payload = {
        "app": app_name,
        "decision": "ready-for-e2e" if check["ok"] else "blocked",
        "automated_checks": {
            "structure": check["structure"],
            "policy": check["policy"],
            "upstream": check.get("upstream", {}),
            "version": check["version"],
            "database": check["database"],
            "database_metadata": check["database_metadata"],
            "access_metadata": check["access_metadata"],
            "secrets": check["secrets"],
        },
        "advisories": [
            item for item in check["database"].get("databases", []) if item.get("status") == "eol"
        ],
        "owner_e2e_focus": [],
    }
    print_output(payload, as_json)
    if payload["decision"] != "ready-for-e2e":
        raise typer.Exit(code=1)


@app.command("app-archive")
def archive_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    reason: str = typer.Option("owner-retired", help="Archive reason"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview archive actions"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Archive one app out of active maintenance."""
    try:
        payload = app_ops.archive_app(app_name, reason=reason, dry_run=dry_run)
    except FileNotFoundError:
        raise typer.Exit(code=4)
    print_output(payload, as_json)


@app.command("app-restore")
def restore_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    cadence: str = typer.Option("monthly", help="Maintenance cadence after restore"),
    update_policy: str = typer.Option("patch-minor", help="Update policy after restore"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview restore actions"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Restore one archived app back to active maintenance."""
    try:
        payload = app_ops.restore_app(app_name, cadence=cadence, update_policy=update_policy, dry_run=dry_run)
    except FileNotFoundError:
        raise typer.Exit(code=4)
    except FileExistsError:
        raise typer.BadParameter(f"apps/{app_name} already exists; use app-update instead")
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1) from error
    print_output(payload, as_json)


@app.command("app-drift")
def drift_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """List dependency images and compare upstream compose drift."""
    target = app_dir(app_name)
    if not target:
        raise typer.Exit(code=4)

    compose_path = target / "docker-compose.yml"
    if not compose_path.exists():
        raise typer.Exit(code=4)

    compose = drift.parse_compose(compose_path)
    payload = {
        "app": app_name,
        "dependency_images": drift.dependency_images(compose),
        "package_images": drift.package_images([
            {"service": str(name), "image": service["image"]}
            for name, service in (compose.get("services") or {}).items()
            if isinstance(service, dict) and isinstance(service.get("image"), str)
        ], target / ".env"),
        "compose_source": {
            "declared": False,
            "type": None,
            "url": None,
        },
        "config_source": {
            "declared": False,
            "type": None,
            "url": None,
        },
        "compose_drift": {
            "status": "not-declared",
            "diff": None,
            "error": None,
        },
        "config_drift": {
            "status": "not-declared",
            "diff": None,
            "error": None,
        },
    }

    variables_path = target / "variables.json"
    if variables_path.exists():
        variables = json.loads(variables_path.read_text(encoding="utf-8"))
        upstream = variables.get("upstream") or {}
        compose_group = upstream.get("compose") or {}
        compose_url = compose_group.get("compose")
        compose_source = {"type": "raw-compose", "url": compose_url} if compose_url else (upstream.get("compose_source") or {})
        config_url = compose_group.get("env")
        config_source = {"type": "raw-env", "url": config_url} if config_url else (upstream.get("config_source") or {})
        payload["compose_source"] = {
            "declared": bool(compose_source.get("type") and compose_source.get("url")),
            "type": compose_source.get("type"),
            "url": compose_source.get("url"),
        }
        payload["config_source"] = {
            "declared": bool(config_source.get("type") and config_source.get("url")),
            "type": config_source.get("type"),
            "url": config_source.get("url"),
        }
        if compose_source.get("type") == "raw-compose" and compose_source.get("url"):
            upstream_compose, error = drift.fetch_upstream_compose(compose_source["url"])
            if error:
                payload["compose_drift"] = {
                    "status": "source-error",
                    "diff": None,
                    "error": error,
                }
            else:
                payload["compose_drift"] = {
                    "status": "ok",
                    "diff": drift.diff_services(compose, upstream_compose),
                    "error": None,
                }

        if config_source.get("type") in ("raw-env", "raw-yaml") and config_source.get("url"):
            upstream_text, error = drift.fetch_upstream_text(config_source["url"])
            if error:
                payload["config_drift"] = {
                    "status": "source-error",
                    "diff": None,
                    "error": error,
                }
            else:
                local_env = drift.parse_env_file(target / ".env")
                upstream_env = drift.parse_env_text(upstream_text)
                payload["config_drift"] = {
                    "status": "ok",
                    "diff": drift.diff_config(local_env, upstream_env),
                    "error": None,
                }

    print_output(payload, as_json)


@app.command("db-refresh")
def db_refresh_command(
    engine: str | None = typer.Option(None, "--engine", help="Refresh only one engine"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Refresh the DB lifecycle snapshot from endoflife.date."""
    try:
        payload = dblifecycle.refresh_lifecycle(engine=engine)
    except ValueError as error:
        raise typer.BadParameter(str(error))
    except Exception as error:
        typer.echo(f"refresh failed: {error}", err=True)
        raise typer.Exit(code=1)
    print_output(payload, as_json)


@app.command("maintenance-check")
def check_maintenance_command() -> None:
    """Validate maintenance/archive metadata against the app tree."""
    try:
        maintenance.load_maintenance_metadata()
    except Exception as error:
        typer.echo(f"maintenance metadata invalid: {error}", err=True)
        raise typer.Exit(code=1)
    typer.echo("maintenance metadata valid")


@app.command("upstream-check")
def check_upstreams_command(
    app_name: str | None = typer.Option(None, "--app", help="Check only this app"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Validate upstream image and release sources."""
    results = versions.check_upstreams(app_name)
    failures = [item for item in results if not item["ok"]]
    if as_json:
        print_output(results, True)
    else:
        for item in failures:
            scope = f"{item['name']}/{item.get('dist')}" if item.get("dist") else item["name"]
            for issue in item["issues"]:
                typer.echo(f"{scope}: {issue['field']}: {issue['message']}")
        typer.echo(f"upstream sources valid: {len(results) - len(failures)}/{len(results)}")
    if failures:
        raise typer.Exit(code=1)


@app.command("app-new")
def new_app_command(
    name: str = typer.Option(..., "--name", help="App name, lowercase directory name"),
    trademark: str = typer.Option(..., "--trademark", help="Brand display name, e.g. WordPress"),
    version: str | None = typer.Option(None, "--version", help="Image version, e.g. 7.0; TODO placeholder when omitted"),
    repo: str | None = typer.Option(None, "--repo", help="Image reference, e.g. wordpress or ghcr.io/ns/img; TODO placeholder when omitted"),
    docs_github: str | None = typer.Option(None, "--docs-github", help="Project repository URL"),
    docs_image: str | None = typer.Option(None, "--docs-image", help="Official image registry URL"),
    docs_install: str | None = typer.Option(None, "--docs-install", help="Official install reference URL"),
    upstream_releases: str | None = typer.Option(None, "--upstream-releases", help="Project releases or tags URL"),
    upstream_compose: str | None = typer.Option(None, "--upstream-compose", help="Official compose file URL"),
    upstream_env: str | None = typer.Option(None, "--upstream-env", help="Official env example URL"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview files without writing"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Validate a new app request and scaffold the app package skeleton."""
    docs = {}
    for key, value in (("github", docs_github), ("image", docs_image), ("install", docs_install)):
        if value:
            docs[key] = value
    upstream = {}
    for key, value in (("releases", upstream_releases), ("compose", upstream_compose), ("env", upstream_env)):
        if value:
            upstream[key] = value

    try:
        payload = newapp.scaffold(
            name=name,
            trademark=trademark,
            version=version or "",
            repo=repo or "",
            docs=docs,
            upstream=upstream,
            dry_run=dry_run,
        )
    except ValueError as error:
        raise typer.BadParameter(str(error))
    except FileExistsError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    print_output(payload, as_json)


@app.command("app-gen-readme")
def gen_readme_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
    dist: str | None = typer.Option(None, "--dist", help="Application distribution"),
) -> None:
    """Generate one app's README.md from variables.json."""
    try:
        payload = readme.render_readme(app_name, dist)
    except (FileNotFoundError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    print_output(payload, as_json)


@app.command("catalog-refresh")
def catalog_refresh_command(
    url: str = typer.Option(catalog.DEFAULT_CATALOG_URL, "--url", help="Published catalog artifact URL"),
    output: str = typer.Option(catalog.DEFAULT_TAXONOMY_OUTPUT, "--output", help="Repo-relative taxonomy snapshot path"),
    check_product_schema: bool = typer.Option(False, "--check-product-schema", help="Also validate the published product artifact shape"),
    product_url: str = typer.Option(catalog.DEFAULT_PRODUCT_URL, "--product-url", help="Published product artifact URL used by --check-product-schema"),
    apply: bool = typer.Option(False, "--apply", help="Write the snapshot instead of previewing"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Refresh the repo catalog taxonomy snapshot from a published catalog artifact."""
    try:
        payload = catalog.refresh_catalog(
            url=url,
            output=output,
            apply=apply,
            check_product_schema=check_product_schema,
            product_url=product_url,
        )
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    print_output(payload, as_json)


@app.command("catalog-pull")
def catalog_pull_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    source: str = typer.Option("contentful", "--from", help="Data source: contentful (live) or artifact (published snapshot)"),
    locale: str = typer.Option("en-US", "--locale", help="Contentful locale used by --from contentful"),
    product_url: str = typer.Option(catalog.DEFAULT_PRODUCT_URL, "--product-url", help="Published product artifact URL used by --from artifact"),
    catalog_dir: str = typer.Option(catalog.DEFAULT_CATALOG_DIR, "--catalog-dir", help="Catalog working-copy directory"),
    token: str | None = typer.Option(None, "--token", help="Contentful GraphQL token; highest-priority override"),
    env_file: str | None = typer.Option(None, "--env-file", help="Contentful env file; overrides default .secrets/contentful.env"),
    only_diff: bool = typer.Option(False, "--only-diff", help="Show differences only; do not include incoming payload"),
    apply: bool = typer.Option(False, "--apply", help="Write the pulled catalog data instead of previewing"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Pull one app's commercial data from Contentful into the local catalog working copy."""
    try:
        payload = catalog.pull_catalog(
            app_name=app_name,
            source=source,
            locale=locale,
            product_url=product_url,
            token=token,
            env_file=env_file,
            catalog_dir=catalog_dir,
            apply=apply,
            only_diff=only_diff,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    print_output(payload, as_json)


@app.command("catalog-push")
def catalog_push_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    environment: str = typer.Option("master", "--environment", help="Contentful environment"),
    catalog_dir: str = typer.Option(catalog.DEFAULT_CATALOG_DIR, "--catalog-dir", help="Catalog working-copy directory"),
    token: str | None = typer.Option(None, "--token", help="Contentful access token; highest-priority override"),
    env_file: str | None = typer.Option(None, "--env-file", help="Contentful env file; overrides default .secrets/contentful.env"),
    apply: bool = typer.Option(False, "--apply", help="Write to Contentful instead of previewing"),
    update_machine: bool = typer.Option(False, "--update-machine", help="Deprecated alias: existing entries already refresh machine fields only"),
    overwrite: bool = typer.Option(False, "--overwrite", help="Rewrite content fields of an existing entry from the working copy"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Seed one app's working-copy catalog data into Contentful; previews by default."""
    try:
        payload = contentful.sync_app(
            app_name=app_name,
            environment=environment,
            drafts_dir=catalog_dir,
            apply=apply,
            update_machine=update_machine,
            overwrite=overwrite,
            token=token,
            env_file=env_file,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    print_output(payload, as_json)


@app.command("catalog-update")
def catalog_update_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    fields_json: str = typer.Option(
        ...,
        "--fields",
        help='JSON object of fields to update, e.g. \'{"app_store": false, "production": false}\'; camelCase aliases such as appStore are accepted',
    ),
    environment: str = typer.Option("master", "--environment", help="Contentful environment"),
    token: str | None = typer.Option(None, "--token", help="Contentful access token; highest-priority override"),
    env_file: str | None = typer.Option(None, "--env-file", help="Contentful env file; overrides default .secrets/contentful.env"),
    apply: bool = typer.Option(False, "--apply", help="Write to Contentful instead of previewing"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Update fields on an existing catalog/product entry in Contentful; previews by default."""
    try:
        fields = json.loads(fields_json)
        if not isinstance(fields, dict):
            raise ValueError("--fields must be a JSON object")
    except json.JSONDecodeError as error:
        typer.echo(f"invalid --fields JSON: {error}", err=True)
        raise typer.Exit(code=2)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    try:
        payload = contentful.update_fields(
            app_name=app_name,
            environment=environment,
            fields=fields,
            apply=apply,
            token=token,
            env_file=env_file,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    print_output(payload, as_json)


@app.command("appstore-sync")
def appstore_sync_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    ssh_host: str | None = typer.Option(None, "--ssh-host", help="Remote host IP or name"),
    ssh_user: str | None = typer.Option(None, "--ssh-user", help="Remote SSH user (default root)"),
    ssh_secret_path: str | None = typer.Option(None, "--ssh-secret-path", help="SSH secret path (key or password file)"),
    container: str | None = typer.Option(None, "--container", help="Remote websoft9 container name (default: CONTAINER in .secrets/remote.env, else websoft9)"),
    catalog_dir: str = typer.Option(appstore_sync.DEFAULT_CONTAINER_CATALOG_DIR, "--catalog-dir", help="Catalog metadata directory inside the container"),
    version: str | None = typer.Option(None, "--version", help="Override the synced copy's image tag (e.g. dev-abc1234); not a versionServices/versionDirs selector; the repo .env is untouched"),
    progress: bool = typer.Option(False, "--progress", help="Show step progress on stderr"),
    verbose: bool = typer.Option(False, "--verbose", help="Show step progress and raw subprocess output on stderr"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Sync one app directory and its repo catalog commercial data into the remote websoft9 container."""
    try:
        progress_writer = (lambda message: typer.echo(message, err=True)) if (progress or verbose) else None
        payload = appstore_sync.prepare_preview(
            app_name=app_name,
            host=ssh_host,
            user=ssh_user,
            secret_path=ssh_secret_path,
            container=container,
            catalog_dir=catalog_dir,
            version=version,
            progress=progress_writer,
            verbose=verbose,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except Exception as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1)
    print_output(payload, as_json)


@app.command("app-deploy")
def app_deploy_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    target: str | None = typer.Option(None, "--target", help="local | remote"),
    ssh_host: str | None = typer.Option(None, "--ssh-host", help="Remote host IP or name"),
    ssh_user: str | None = typer.Option(None, "--ssh-user", help="Remote SSH user (default root)"),
    ssh_secret_path: str | None = typer.Option(None, "--ssh-secret-path", help="SSH secret path (key or password file)"),
    deploy_root: str | None = typer.Option(None, "--deploy-root", help="Remote deploy root"),
    version: str | None = typer.Option(None, "--version", help="Select a V3 version with --instance-id, or override legacy W9_VERSION"),
    down: bool = typer.Option(False, "--down", help="Run down -v in direct mode; with --instance-id, keep the saved configuration and volumes"),
    auto_port: bool = typer.Option(True, "--auto-port/--no-auto-port", help="Automatically use a free 9000-9999 host port when a published port is occupied"),
    pull_policy: str = typer.Option("always", "--pull-policy", help="always | missing | never"),
    progress: bool = typer.Option(False, "--progress", help="Show step progress on stderr"),
    verbose: bool = typer.Option(False, "--verbose", help="Show step progress and raw subprocess output on stderr"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
    instance_id: Annotated[str | None, typer.Option("--instance-id", help="Deploy or reuse a named V3 instance")] = None,
    dist: Annotated[str | None, typer.Option("--dist", help="Selected distribution")] = None,
) -> None:
    """Run docker compose deploy/teardown for one app."""
    try:
        progress_writer = (lambda message: typer.echo(message, err=True)) if (progress or verbose) else None
        payload = app_deploy.deploy(
            app_name=app_name,
            target=target,
            ssh_host=ssh_host,
            ssh_user=ssh_user,
            ssh_secret_path=ssh_secret_path,
            deploy_root=deploy_root,
            version=version,
            down=down,
            auto_port=auto_port,
            pull_policy=pull_policy,
            progress=progress_writer,
            verbose=verbose,
            instance_id=instance_id,
            **({"dist": dist} if dist is not None else {}),
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except Exception as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1)
    print_output(payload, as_json)


@app.command("app-build")
def app_build_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    push: bool = typer.Option(False, "--push", help="Push built image tags after a successful build"),
    confirm_stable: bool = typer.Option(False, "--confirm-stable", help="Allow pushing stable tags outside CI (controlled backdoor)"),
    target: str | None = typer.Option(None, "--target", help="local | remote"),
    ssh_host: str | None = typer.Option(None, "--ssh-host", help="Remote host IP or name"),
    ssh_user: str | None = typer.Option(None, "--ssh-user", help="Remote SSH user (default root)"),
    ssh_secret_path: str | None = typer.Option(None, "--ssh-secret-path", help="SSH secret path (key or password file)"),
    deploy_root: str | None = typer.Option(None, "--deploy-root", help="Remote deploy root"),
    registry: str | None = typer.Option(None, "--registry", help="Optional registry hostname for docker login"),
    username: str | None = typer.Option(None, "--username", help="Registry username; overrides connector/env value"),
    password: str | None = typer.Option(None, "--password", help="Registry password; overrides connector/env value"),
    token: str | None = typer.Option(None, "--token", help="Registry token; highest-priority secret override"),
    org: str | None = typer.Option(None, "--org", help="Docker Hub org namespace for a bare repository name; overrides DOCKERHUB_ORG"),
    platform: str = typer.Option(app_build.DEFAULT_PLATFORM, "--platform", help="Target platform: amd64 | arm64 | both (both = multi-arch manifest, requires --push)"),
    binfmt: bool = typer.Option(True, "--binfmt/--no-binfmt", help="Auto-install cross-arch emulation (binfmt/QEMU) when the target platform differs from the build host"),
    env_file: str | None = typer.Option(None, "--env-file", help="Docker Hub env file; overrides default .secrets/dockerhub.env"),
    progress: bool = typer.Option(False, "--progress", help="Show build/push progress on stderr"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Build one app's Dockerfile-backed services on local or remote host, and optionally push tagged images."""
    try:
        payload = app_build.build_app(
            app_name=app_name,
            push=push,
            confirm_stable=confirm_stable,
            target=target,
            ssh_host=ssh_host,
            ssh_user=ssh_user,
            ssh_secret_path=ssh_secret_path,
            deploy_root=deploy_root,
            env_file=env_file,
            username=username,
            password=password,
            token=token,
            org=org,
            platform=platform,
            binfmt=binfmt,
            registry=registry,
            progress=(lambda message: typer.echo(message, err=True)) if progress else None,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    except Exception as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1)
    print_output(payload, as_json)


@app.command("app-build-plan")
def app_build_plan_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    channel: str = typer.Option("stable", "--channel", help="stable | dev | pr | promote"),
    git_sha: str | None = typer.Option(None, "--git-sha", help="Git SHA used for dev image tags"),
    source_sha: str | None = typer.Option(None, "--source-sha", help="Validated dev SHA to promote from (channel=promote)"),
    org: str | None = typer.Option(None, "--org", help="Docker Hub org namespace for a bare repository name; overrides DOCKERHUB_ORG"),
    env_file: str | None = typer.Option(None, "--env-file", help="Docker Hub env file; overrides default .secrets/dockerhub.env"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Emit the canonical build/tag plan for one app. Shared by CI and controlled manual push."""
    try:
        payload = app_build.build_plan(
            app_name=app_name,
            channel=channel,
            git_sha=git_sha,
            source_sha=source_sha,
            org=org,
            env_file=env_file,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    print_output(payload, as_json)


@app.command("app-down")
def app_down_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    target: str | None = typer.Option(None, "--target", help="local | remote"),
    ssh_host: str | None = typer.Option(None, "--ssh-host", help="Remote host IP or name"),
    ssh_user: str | None = typer.Option(None, "--ssh-user", help="Remote SSH user (default root)"),
    ssh_secret_path: str | None = typer.Option(None, "--ssh-secret-path", help="SSH secret path (key or password file)"),
    deploy_root: str | None = typer.Option(None, "--deploy-root", help="Remote deploy root"),
    progress: bool = typer.Option(False, "--progress", help="Show step progress on stderr"),
    verbose: bool = typer.Option(False, "--verbose", help="Show step progress and raw subprocess output on stderr"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Tear one app down with docker compose down -v."""
    try:
        progress_writer = (lambda message: typer.echo(message, err=True)) if (progress or verbose) else None
        payload = app_deploy.deploy(
            app_name=app_name,
            target=target,
            ssh_host=ssh_host,
            ssh_user=ssh_user,
            ssh_secret_path=ssh_secret_path,
            deploy_root=deploy_root,
            down=True,
            progress=progress_writer,
            verbose=verbose,
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except Exception as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=1)
    print_output(payload, as_json)


@app.command("appstore-deploy")
def appstore_deploy_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    ssh_host: str | None = typer.Option(None, "--ssh-host", help="Remote host IP or name"),
    ssh_user: str | None = typer.Option(None, "--ssh-user", help="Remote SSH user (default root)"),
    ssh_secret_path: str | None = typer.Option(None, "--ssh-secret-path", help="SSH secret path (key or password file)"),
    deploy_root: str | None = typer.Option(None, "--deploy-root", help="Remote appstore root"),
    progress: bool = typer.Option(False, "--progress", help="Show step progress on stderr"),
    verbose: bool = typer.Option(False, "--verbose", help="Show step progress and raw subprocess output on stderr"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Deploy one app into a websoft9 container appstore. Not implemented yet; pending the websoft9 container CLI."""
    if progress or verbose:
        typer.echo("[1/1] appstore-deploy is not implemented yet", err=True)
    typer.echo(
        f"appstore-deploy is not implemented yet; it will be added when the websoft9 container provides the corresponding CLI (app: {app_name}, deploy_root: {deploy_root or '/websoft9/library/apps'}).",
        err=True,
    )
    raise typer.Exit(code=1)


@app.command("app-acceptance")
def app_acceptance_command() -> None:
    """Report the static and recorded runtime acceptance of every active app as JSON."""
    from libs.app_acceptance import build_report

    payload = build_report()
    print_output(payload, True)
    if not payload["ok"]:
        raise typer.Exit(1)


@app.command("app-evidence-record")
def app_evidence_record_command(
    app_name: str = typer.Option(..., "--app"),
    report_path: Path = typer.Option(..., "--report"),
    apply: bool = typer.Option(False, "--apply"),
    dist: str | None = typer.Option(None, "--dist"),
) -> None:
    """Preview or record isolated smoke evidence for the current package revision as JSON."""
    from libs.app_acceptance import record_isolated_report

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        payload = record_isolated_report(app_name, report, dist=dist, apply=apply)
    except (OSError, ValueError) as error:
        print_output({"ok": False, "error": str(error)}, True)
        raise typer.Exit(1) from error
    print_output({"ok": True, **payload}, True)


@app.command("app-tests")
def app_tests_command(
    apps: list[str] = typer.Option([], "--app", help="App name; repeat with --isolated or --check-cases"),
    base_url: str | None = typer.Option(None, "--base-url", help="Override the base URL used by web checks"),
    target: str | None = typer.Option(None, "--target", help="local | remote"),
    ssh_host: str | None = typer.Option(None, "--ssh-host", help="Remote host IP or name"),
    ssh_user: str | None = typer.Option(None, "--ssh-user", help="Remote SSH user (default root)"),
    ssh_secret_path: str | None = typer.Option(None, "--ssh-secret-path", help="SSH secret path (key or password file)"),
    deploy_root: str | None = typer.Option(None, "--deploy-root", help="Remote deploy root"),
    wait_timeout: int = typer.Option(60, "--wait-timeout", min=0, help="Total seconds to wait/retry readiness checks"),
    wait_interval: int = typer.Option(5, "--wait-interval", min=1, help="Seconds between readiness retries"),
    progress: bool = typer.Option(False, "--progress", help="Show step progress on stderr"),
    verbose: bool = typer.Option(False, "--verbose", help="Show step progress and raw subprocess output on stderr"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
    isolated: bool = typer.Option(False, "--isolated", help="Start and clean up temporary projects on a dedicated local Docker host"),
    check_cases: bool = typer.Option(False, "--check-cases", help="Validate test definitions without Docker; defaults to all apps"),
    require_core: bool = typer.Option(False, "--require-core", help="Fail if an existing deployment has no passing core verification"),
    instance_id: str | None = typer.Option(None, "--instance-id", help="Test a saved named instance"),
) -> None:
    """Test an existing deployment or smoke-test temporary Compose projects."""
    if instance_id is not None and (isolated or check_cases):
        raise typer.BadParameter("--instance-id requires an existing deployment")
    if check_cases:
        if isolated or require_core or any(value is not None for value in (base_url, target, ssh_host, ssh_user, ssh_secret_path, deploy_root)):
            raise typer.BadParameter("--check-cases cannot be combined with deployment options or --require-core")
        try:
            payload = app_tests.check_case_definitions(apps)
        except ValueError as error:
            raise typer.BadParameter(str(error)) from error
        print_output(payload, as_json)
        if not payload["ok"]:
            raise typer.Exit(1)
        return
    if isolated:
        if require_core:
            raise typer.BadParameter("--require-core requires an existing deployment")
        if not apps or wait_timeout < 1:
            raise typer.BadParameter("--isolated requires --app and a positive --wait-timeout")
        if any(value is not None for value in (base_url, ssh_host, ssh_user, ssh_secret_path, deploy_root)) or target not in (None, "local"):
            raise typer.BadParameter("--isolated uses the current Docker host, not existing deployment options")
        payload = _check_package_batch(apps, runtime=True, wait_timeout=wait_timeout)
        print_output(payload, as_json)
        if not payload["ok"]:
            raise typer.Exit(1)
        return
    if len(apps) != 1:
        raise typer.BadParameter("Provide one --app, or use --isolated to test multiple apps")
    try:
        payload = app_tests.run_app_tests(
            apps[0],
            base_url=base_url,
            target=target,
            ssh_host=ssh_host,
            ssh_user=ssh_user,
            ssh_secret_path=ssh_secret_path,
            deploy_root=deploy_root,
            wait_timeout=wait_timeout,
            wait_interval=wait_interval,
            progress=(lambda message: typer.echo(message, err=True)) if (progress or verbose) else None,
            verbose=verbose,
            **({"instance_id": instance_id} if instance_id is not None else {}),
        )
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=4)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    if require_core and payload["verification"]["core"] != "passed":
        payload["ok"] = False
        payload["error"] = "Core functionality was not verified successfully"
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)


def _check_package_batch(apps: list[str], runtime: bool = False, wait_timeout: int = 60) -> dict:
    from libs import package_checks

    try:
        return package_checks.verify(apps, runtime=runtime, wait_timeout=wait_timeout)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error


@app.command("app-render")
def app_render_command(
    app_name: str = typer.Option(..., "--app", help="App name"),
    instance_id: str = typer.Option(..., "--instance-id", help="RFC 1123 instance ID (lowercase alphanumeric and hyphens, no underscores)"),
    dist: str | None = typer.Option(None, "--dist", help="Selected distribution"),
    version: str | None = typer.Option(None, "--version", help="Selected edition version"),
    domain: str | None = typer.Option(None, "--domain", help="Primary domain or external URL to bind"),
    external_db_json: str | None = typer.Option(None, "--external-db", help="JSON mapping of DB service -> {driver, host, port, database, user, password}"),
    parameters_json: str | None = typer.Option(None, "--parameters", help="JSON mapping of user-supplied install parameters"),
    profiles: str | None = typer.Option(None, "--profiles", help="Comma-separated Compose profiles to activate"),
    host_ip: str = typer.Option("localhost", "--host-ip", help="Host IP for non-domain URL bindings"),
    output_dir: str | None = typer.Option(None, "--output-dir", help="Optional directory to write rendered docker-compose.yml and .env"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Render an instance-specific docker-compose.yml and .env from an app package."""
    from libs import services
    from libs.package_layout import require_instance_version, resolve_package

    target = app_dir(app_name)
    if not target:
        raise typer.Exit(code=4)
    try:
        target = resolve_package(target, dist)
        require_instance_version(target, version)
        ext_db = json.loads(external_db_json) if external_db_json else None
        params = json.loads(parameters_json) if parameters_json else None
        prof_list = [p.strip() for p in profiles.split(",") if p.strip()] if profiles is not None else None
        out_path = Path(output_dir) if output_dir else None
        payload = services.render_instance(
            target,
            instance_id=instance_id,
            version=version,
            domain=domain,
            external_db=ext_db,
            parameters=params,
            profiles=prof_list,
            host_ip=host_ip,
            output_dir=out_path,
        )
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    print_output(payload, as_json)


@app.command("app-import")
def app_import_command(
    compose_file: str = typer.Option(..., "--from", help="Path to upstream docker-compose.yml"),
    name: str = typer.Option(..., "--name", help="App directory name"),
    trademark: str = typer.Option(..., "--trademark", help="Display trademark name"),
    env_file: str | None = typer.Option(None, "--env-file", help="Optional path to upstream .env file"),
    output_file: str | None = typer.Option(None, "--output", help="Optional path to write generated variables.json"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    """Generate a services-based variables.json draft from an upstream docker-compose.yml."""
    from libs import services

    cpath = Path(compose_file)
    if not cpath.is_file():
        typer.echo(f"Compose file not found: {compose_file}", err=True)
        raise typer.Exit(code=4)
    epath = Path(env_file) if env_file else None
    try:
        draft = services.import_compose(cpath, name=name, trademark=trademark, env_path=epath)
        if output_file:
            Path(output_file).write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2)
    print_output(draft, as_json)


def run() -> int | None:
    app.registered_commands.sort(key=lambda item: item.name)
    try:
        app()
    except FileNotFoundError as error:
        typer.echo(str(error), err=True)
        return 4
