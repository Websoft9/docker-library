from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import typer
import yaml
import jsonschema
from dotenv import dotenv_values

from libs.access import access_metadata, is_deprecated_w9_access_key
from libs.metadata import app_dir
from libs.output import print_output
from libs.repo import repo_path
from libs.sources import IMAGE_SOURCE_TYPES, RELEASE_SOURCE_TYPES, detect_source_type


app = typer.Typer(
    invoke_without_command=True,
    help="Validate one app",
    context_settings={"help_option_names": ["-h", "--help"]},
)

REQUIRED_FILES = [".env", "docker-compose.yml", "variables.json", "README.md", "CHANGELOG.md"]
TRANSLATABLE_ENV_RE = re.compile(r"^(W9_.*_SET|W9_LOGIN.*)$")
HELP_KEYS = frozenset({"db", "init", "login", "url", "runner"})
RUNTIME_CREDENTIAL_SOURCES = frozenset({"container-log", "container-file"})
URL_CONFIG_REF_RE = re.compile(r"\$(?:\{)?W9_URL(?:\})?")
URL_AWARE_KEY_RE = re.compile(
    r"(^|_)(ROOT_URL|BASE_URL|SITE_URL|APP_URL|PUBLIC_URL|WEBAPP_URL|HOMEPAGE_URL|EXTERNAL_URL|"
    r"HOST|DOMAIN|SERVER_URL|PUBLISHEDSERVERURL|EXTERNALDOMAIN|EXTERNAL_HOST|PUBLIC_URI|WEBHOOK_URL)(_|$)",
    re.IGNORECASE,
)
DEPENDENCY_IMAGE_RE = re.compile(r"^(?P<repo>[^:@]+(?:/[^:@]+)*):(?P<tag>[^@\s]+)(?:@(?P<digest>sha256:[a-f0-9]+))?$")
PATCH_TAG_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-_][A-Za-z0-9._-]+)?$")
PGVECTOR_REPOS = {"pgvector/pgvector", "docker.io/pgvector/pgvector", "registry-1.docker.io/pgvector/pgvector"}
PGVECTOR_TAG_RE = re.compile(r"\d+\.\d+\.\d+-pg(?P<major>[1-9]\d*)")
DEPENDENCY_TAG_HINT_RE = re.compile(r"(redis|postgres|postgresql|mysql|mariadb|pgvector)", re.IGNORECASE)
ENV_REF_RE = re.compile(r"\$\{?([A-Z0-9_]+)\}?")
IMAGE_ENGINES = {
    "mariadb": "mariadb",
    "mysql": "mysql",
    "pgvector": "postgresql",
    "postgres": "postgresql",
    "postgresql": "postgresql",
    "zulip-postgresql": "postgresql",
    "redis": "redis",
    "mongo": "mongodb",
    "mongodb": "mongodb",
    "clickhouse": "clickhouse",
    "clickhouse-server": "clickhouse",
}


def _read_compose(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def _container_port(entry, env: dict | None = None) -> int | None:
    if isinstance(entry, bool):
        return None
    if isinstance(entry, int):
        return entry
    if isinstance(entry, dict):
        return _container_port(entry.get("target"), env)
    if isinstance(entry, str):
        def resolve(reference):
            name = reference.group(1) or reference.group(4)
            value = (env or {}).get(name)
            modifier = reference.group(2)
            if modifier and (value is None or modifier == ":-" and value == ""):
                return reference.group(3)
            return value if value is not None else reference.group(0)

        token = re.sub(
            r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:(:-|-)([^{}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)",
            resolve, entry.strip().strip("'\""),
        ).rsplit(":", 1)[-1].split("/", 1)[0]
        try:
            return int(token)
        except ValueError:
            return None
    return None


def _structure_result(target: Path) -> dict:
    missing = [name for name in REQUIRED_FILES if not (target / name).exists()]
    missing_src = []
    compose_path = target / "docker-compose.yml"
    if compose_path.exists():
        compose = _read_compose(compose_path)
        services = compose.get("services") or {}
        for service in services.values():
            for volume in service.get("volumes", []) or []:
                if not isinstance(volume, str) or not volume.startswith("./src/"):
                    continue
                source = volume.split(":", 1)[0].replace("./", "")
                if not (target / source).exists():
                    missing_src.append(source)

    ok = not missing and not missing_src
    return {
        "ok": ok,
        "missing_files": missing,
        "missing_src": sorted(set(missing_src)),
    }


def _upstream_result(target: Path) -> dict:
    """Validate declared upstream image/release URLs against supported parsers."""
    result = {"ok": True, "status": "not_applicable", "issues": []}
    variables_path = target / "variables.json"
    if not variables_path.exists():
        return result
    try:
        variables = json.loads(variables_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {**result, "ok": False, "status": "invalid",
                "issues": [{"field": "variables.json", "code": "invalid-json",
                            "message": "variables.json could not be parsed"}]}
    if not isinstance(variables, dict):
        return {**result, "ok": False, "status": "invalid",
                "issues": [{"field": "variables.json", "code": "invalid-json",
                            "message": "variables.json must be an object"}]}
    upstream = variables.get("upstream")
    if not isinstance(upstream, dict):
        return result
    image = upstream.get("image")
    releases = upstream.get("releases")
    image_source = detect_source_type(str(image)) if image else None
    release_source = detect_source_type(str(releases)) if releases else None
    issues = []
    if not image:
        issues.append({"field": "upstream.image", "code": "missing",
                       "message": "upstream.image is not declared"})
    elif image_source not in IMAGE_SOURCE_TYPES:
        issues.append({"field": "upstream.image", "code": "unsupported-source",
                       "message": "upstream.image source is not supported by the scanner"})
    if releases and release_source not in RELEASE_SOURCE_TYPES:
        issues.append({"field": "upstream.releases", "code": "unsupported-source",
                       "message": "upstream.releases is not a supported version source; move documentation URLs to upstream.docs"})
    return {
        "ok": not issues,
        "status": "ok" if not issues else "invalid",
        "upstream_image": image,
        "image_source": image_source,
        "releases": releases,
        "release_source": release_source,
        "issues": issues,
    }


def _policy_result(target: Path) -> dict:
    env_path = target / ".env"
    compose_path = target / "docker-compose.yml"

    env_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    env_keys = []
    env_map = {}
    for line in env_lines:
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env_keys.append(key)
        env_map[key] = value

    compose_text = compose_path.read_text(encoding="utf-8") if compose_path.exists() else ""
    compose = _read_compose(compose_path) if compose_path.exists() else {}
    login_keys = [key for key in ("W9_LOGIN_USER", "W9_LOGIN_PASSWORD") if key in env_map]
    login_pair_ok = len(login_keys) in (0, 2)
    dependency_patch_tags = []
    for service_name, service in (compose.get("services") or {}).items():
        image = service.get("image")
        if not isinstance(image, str) or "$" in image:
            continue
        match = DEPENDENCY_IMAGE_RE.match(image.strip())
        if not match:
            continue
        repo = match.group("repo")
        tag = match.group("tag")
        if not DEPENDENCY_TAG_HINT_RE.search(repo):
            continue
        if repo in PGVECTOR_REPOS and PGVECTOR_TAG_RE.fullmatch(tag):
            continue
        if PATCH_TAG_RE.match(tag):
            dependency_patch_tags.append({"service": service_name, "image": image})
    dependency_tag_policy_ok = not dependency_patch_tags

    secrets_declared: list[str] = []
    secrets_missing: list[str] = []
    secrets_empty: list[str] = []
    variables: dict = {}
    variables_path = target / "variables.json"
    if variables_path.exists():
        try:
            loaded = json.loads(variables_path.read_text(encoding="utf-8"))
            variables = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            variables = {}
        if "services" in variables:
            from libs.services import validate_services_app

            svc_res = validate_services_app(target)
            ok = svc_res["ok"] and dependency_tag_policy_ok
            return {
                "ok": ok,
                "missing_translation_keys": [],
                "login_pair_ok": True,
                "dependency_patch_tags": dependency_patch_tags,
                "dependency_tag_policy_ok": dependency_tag_policy_ok,
                "secrets_ok": not any("/secrets" in e or e.startswith("secrets/") for e in svc_res["errors"]),
                "secrets_declared": svc_res["secret_fields"],
                "secrets_missing": [],
                "secrets_empty": [],
                "deprecated_access_env_keys": [],
                "unknown_help_keys": [],
                "help_init_ok": True,
                "runtime_credential_fields": [],
                "errors": svc_res["errors"],
                "warnings": svc_res["warnings"],
            }
        for item in (variables.get("env") or {}).get("secrets") or []:
            name = (
                item
                if isinstance(item, str)
                else next(iter(item.keys()))
                if isinstance(item, dict) and len(item) == 1
                else None
            )
            if not isinstance(name, str):
                continue
            secrets_declared.append(name)
            if name not in env_map:
                secrets_missing.append(name)
            elif env_map[name].strip().strip("'\"").strip() == "":
                secrets_empty.append(name)
    secrets_ok = not secrets_missing and not secrets_empty
    deprecated_access_env_keys = [key for key in env_keys if is_deprecated_w9_access_key(key)]

    help_block = variables.get("help") if isinstance(variables, dict) else None
    help_block = help_block if isinstance(help_block, dict) else {}
    unknown_help_keys = sorted(key for key in help_block if key not in HELP_KEYS)
    runtime_credential_fields: list[str] = []
    credentials = variables.get("credentials") if isinstance(variables, dict) else None
    if isinstance(credentials, dict):
        rules: list[tuple[str, dict]] = []
        for stage in ("initial", "login"):
            block = credentials.get(stage)
            if isinstance(block, dict):
                rules.extend(
                    (f"{stage}.{field}", rule) for field, rule in block.items() if isinstance(rule, dict)
                )
        for slot in ("username", "password", "token"):
            rule = credentials.get(slot)
            if isinstance(rule, dict):
                rules.append((slot, rule))
        runtime_credential_fields = sorted(
            name for name, rule in rules if rule.get("source") in RUNTIME_CREDENTIAL_SOURCES
        )
    help_init_ok = not runtime_credential_fields or bool(str(help_block.get("init") or "").strip())

    ok = (
        login_pair_ok
        and dependency_tag_policy_ok
        and secrets_ok
        and not deprecated_access_env_keys
        and not unknown_help_keys
        and help_init_ok
    )
    return {
        "ok": ok,
        "missing_translation_keys": [],
        "login_pair_ok": login_pair_ok,
        "dependency_patch_tags": dependency_patch_tags,
        "dependency_tag_policy_ok": dependency_tag_policy_ok,
        "secrets_ok": secrets_ok,
        "secrets_declared": secrets_declared,
        "secrets_missing": secrets_missing,
        "secrets_empty": secrets_empty,
        "deprecated_access_env_keys": deprecated_access_env_keys,
        "unknown_help_keys": unknown_help_keys,
        "help_init_ok": help_init_ok,
        "runtime_credential_fields": runtime_credential_fields,
    }


def _database_metadata_result(target: Path) -> dict:
    result = {"ok": True, "status": "not_applicable", "errors": [], "warnings": []}
    variables_path = target / "variables.json"
    if not variables_path.exists():
        return result
    try:
        variables = json.loads(variables_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {**result, "ok": False, "status": "invalid", "errors": ["variables.json: invalid JSON"]}
    if not isinstance(variables, dict):
        return {**result, "ok": False, "status": "invalid", "errors": ["variables.json: expected object"]}
    if "services" in variables:
        from libs.services import validate_services_app

        svc_res = validate_services_app(target)
        db_errors = [e for e in svc_res["errors"] if "providers" in e or "bindings" in e or "database" in e]
        has_db = any("providers" in svc for svc in (variables.get("services") or {}).values() if isinstance(svc, dict))
        return {
            **result,
            "ok": not db_errors,
            "status": "invalid" if db_errors else ("ok" if has_db else "not_applicable"),
            "errors": db_errors,
        }
    if "database" not in variables:
        return result

    errors = result["errors"]
    database = variables["database"]
    try:
        schema = json.loads(repo_path("metadata", "variables.schema.json").read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], **schema["properties"]["database"]})
        for error in validator.iter_errors(database):
            path = "/".join(str(part) for part in error.path)
            errors.append(f"database/{path}: violates {error.validator}")
    except (OSError, ValueError, KeyError):
        errors.append("metadata/variables.schema.json: missing or invalid database schema")
    if errors:
        return {**result, "ok": False, "status": "invalid"}
    if isinstance(database, dict):
        return {**result, "status": "legacy", "warnings": ["Migrate legacy database object to database[] before publishing this app."]}
    if not database:
        return {**result, "status": "ok"}

    try:
        database_types = json.loads(repo_path("metadata", "database-types.json").read_text(encoding="utf-8"))
        dictionary_validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/databaseTypes"})
        if not dictionary_validator.is_valid(database_types):
            errors.append("metadata/database-types.json: invalid type definitions")
            database_types = {}
    except (OSError, ValueError):
        errors.append("metadata/database-types.json: missing or invalid JSON")
        database_types = {}
    compose_path = target / "docker-compose.yml"
    compose = _read_compose(compose_path) if compose_path.exists() else {}
    services = compose.get("services") or {}
    component_ids: set[str] = set()
    internal_services: set[str] = set()
    labels = {"host", "port", "name", "url", "users[*].user", "users[*].password"}
    for index, component in enumerate(database):
        prefix = f"database/{index}"
        if component["id"] in component_ids:
            errors.append(f"{prefix}/id: duplicate component id")
        component_ids.add(component["id"])
        for provider in component["providers"]:
            if provider["type"] == "internal":
                service = provider["service"]
                if service not in services:
                    errors.append(f"{prefix}/providers: internal service does not exist")
                if service in internal_services:
                    errors.append(f"{prefix}/providers: internal service declared more than once")
                internal_services.add(service)
                drivers = [provider["driver"]]
            else:
                drivers = provider["drivers"]
            if any(driver not in database_types for driver in drivers):
                errors.append(f"{prefix}/providers: unknown database driver")
        for variable, expression in component.get("datasource", {}).items():
            if any(label not in labels for label in re.findall(r"\$\{([^{}]*)\}", expression)):
                errors.append(f"{prefix}/datasource/{variable}: unknown connection attribute")
            elif "${" in re.sub(r"\$\{[^{}]*\}", "", expression):
                errors.append(f"{prefix}/datasource/{variable}: malformed connection attribute")
    return {**result, "ok": not errors, "status": "invalid" if errors else "ok"}


def _version_result(target: Path) -> dict:
    """W9_VERSION (.env) must be declared in variables.json edition (community).

    Rule source: docs/image-tag-spec.md.
    Apps without variables.json, without W9_VERSION, or whose W9_VERSION is a
    floating alias (latest) are reported as not_applicable rather than failing.
    """
    env_path = target / ".env"
    variables_path = target / "variables.json"
    if not env_path.exists() or not variables_path.exists():
        return {"ok": True, "status": "not_applicable", "note": "missing .env or variables.json"}

    variables = json.loads(variables_path.read_text(encoding="utf-8"))
    declared = [
        str(v)
        for edition in variables.get("edition", [])
        if edition.get("dist") == "community"
        for v in edition.get("version", [])
    ]

    w9_version = None
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or not line.startswith("W9_VERSION="):
            continue
        w9_version = line.split("=", 1)[1].strip().strip("'\"")
        break

    if not w9_version:
        return {"ok": True, "status": "not_applicable", "note": "W9_VERSION not found in .env"}

    if w9_version.lower() in ("latest", "main", "stable"):
        return {"ok": True, "status": "not_applicable", "note": f"W9_VERSION is a floating alias: {w9_version}"}

    found = w9_version in declared
    return {
        "ok": found,
        "status": "ok" if found else "mismatch",
        "w9_version": w9_version,
        "declared": sorted(declared),
    }


def _resolve_env_refs(value: str, env_map: dict[str, str]) -> str:
    def replace(match: re.Match) -> str:
        return env_map.get(match.group(1), match.group(0))

    return ENV_REF_RE.sub(replace, value)


def _db_engine(repository: str) -> str | None:
    return IMAGE_ENGINES.get(repository.rsplit("/", 1)[-1].lower())


def _db_track(engine: str, tag: str, tracks: list[dict]) -> dict | None:
    cleaned = tag.strip().lstrip("v")
    if engine == "postgresql" and cleaned.startswith("pg"):
        cleaned = cleaned[2:]
    for track in tracks:
        candidate = str(track.get("version") or "")
        if cleaned == candidate or cleaned.startswith(candidate + "."):
            return track
    return None


def _database_result(target: Path) -> dict:
    """Check bundled database images against metadata/db-lifecycle.json."""
    compose_path = target / "docker-compose.yml"
    env_path = target / ".env"
    compose = _read_compose(compose_path) if compose_path.exists() else {}
    env_map: dict[str, str] = {}
    if env_path.exists():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env_map[key.strip()] = value.strip().strip("'").strip('"')

    lifecycle_path = repo_path("metadata", "db-lifecycle.json")
    lifecycle = json.loads(lifecycle_path.read_text(encoding="utf-8")) if lifecycle_path.exists() else {}
    engines = lifecycle.get("engines") or {}
    today = date.today()
    findings = []
    for service_name, service in (compose.get("services") or {}).items():
        if not isinstance(service, dict):
            continue
        image = service.get("image")
        if not isinstance(image, str):
            continue
        resolved = _resolve_env_refs(image.strip(), env_map)
        resolved = resolved.split("@", 1)[0]
        if ":" not in resolved:
            continue
        repository, tag = resolved.rsplit(":", 1)
        engine = _db_engine(repository)
        if not engine or engine not in engines:
            continue
        tracks = engines[engine].get("tracks") or []
        pgvector_tag = PGVECTOR_TAG_RE.fullmatch(tag) if repository in PGVECTOR_REPOS else None
        track = _db_track(engine, pgvector_tag["major"] if pgvector_tag else tag, tracks)
        finding = {
            "service": str(service_name),
            "engine": engine,
            "image": resolved,
            "current": tag,
        }
        if not track:
            finding.update({"status": "unknown", "eol": None, "track": None})
            findings.append(finding)
            continue
        eol = track.get("eol")
        status = "ok"
        if eol:
            try:
                if date.fromisoformat(str(eol)[:10]) < today:
                    status = "eol"
            except ValueError:
                status = "unknown"
        finding.update({"status": status, "eol": eol, "track": track.get("track")})
        findings.append(finding)

    if not findings:
        return {"ok": True, "status": "not_applicable", "databases": []}
    eol_findings = [item for item in findings if item["status"] == "eol"]
    return {
        "ok": True,
        "status": "eol" if eol_findings else "ok",
        "databases": findings,
    }


def _resolve_app_or_exit(app_name: str) -> Path:
    target = app_dir(app_name)
    if not target:
        raise typer.Exit(code=4)
    return target


def check_app(app_name: str, gate: str = "all") -> dict:
    from libs.package_layout import distribution_packages

    target = _resolve_app_or_exit(app_name)
    try:
        packages = distribution_packages(target) if (target / "variables.json").is_file() else {}
    except (OSError, ValueError) as error:
        return {"app": app_name, "gate": gate, "ok": False, "error": str(error)}
    if not packages:
        return check_package(target, gate)
    results = {dist: check_package(package, gate) for dist, package in packages.items()}
    return {"app": app_name, "gate": gate, "distributions": results, "ok": all(result["ok"] for result in results.values())}


def check_package(target: Path, gate: str = "all") -> dict:
    from libs.package_layout import package_app_name
    from libs.secret_audit import check_secret_templates

    app_name = package_app_name(target)
    if gate == "access":
        result = access_metadata(target)
        return {"app": app_name, "gate": gate, "result": result, "ok": result["ok"]}
    if gate == "secrets":
        result = check_secret_templates(target)
        return {"app": app_name, "gate": gate, "result": result, "ok": result["ok"]}
    structure = _structure_result(target)
    policy = _policy_result(target)
    upstream = _upstream_result(target)
    version = _version_result(target)
    database = _database_result(target)
    database_metadata = _database_metadata_result(target)
    access = access_metadata(target)
    secrets = check_secret_templates(target)

    if gate == "structure":
        return {"app": app_name, "gate": gate, "result": structure, "ok": structure["ok"]}
    if gate == "policy":
        return {"app": app_name, "gate": gate, "result": policy, "ok": policy["ok"]}
    if gate == "upstream":
        return {"app": app_name, "gate": gate, "result": upstream, "ok": upstream["ok"]}
    if gate == "version":
        return {"app": app_name, "gate": gate, "result": version, "ok": version["ok"]}
    if gate in ("database", "db"):
        return {"app": app_name, "gate": "database", "result": database, "ok": database["ok"]}
    if gate == "database-metadata":
        return {"app": app_name, "gate": gate, "result": database_metadata, "ok": database_metadata["ok"]}

    return {
        "app": app_name,
        "structure": structure,
        "policy": policy,
        "upstream": upstream,
        "version": version,
        "database": database,
        "database_metadata": database_metadata,
        "access_metadata": access,
        "secrets": secrets,
        "ok": (structure["ok"] and policy["ok"] and upstream["ok"] and database_metadata["ok"]
               and access["ok"] and secrets["ok"]),
    }


@app.callback()
def validate_all(
    ctx: typer.Context,
    app_name: str | None = typer.Option(None, "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    if ctx.invoked_subcommand:
        return
    if not app_name:
        typer.echo("Missing option '--app'.", err=True)
        raise typer.Exit(code=2)
    payload = check_app(app_name, gate="all")
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)


@app.command()
def structure(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    payload = check_app(app_name, gate="structure")
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)


@app.command()
def policy(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    payload = check_app(app_name, gate="policy")
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)


@app.command()
def upstream(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    payload = check_app(app_name, gate="upstream")
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)


@app.command()
def version(
    app_name: str = typer.Option(..., "--app", help="App name"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    payload = check_app(app_name, gate="version")
    print_output(payload, as_json)
    if not payload["ok"]:
        raise typer.Exit(code=1)
