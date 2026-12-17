from __future__ import annotations

import shlex
import hashlib
import json
import re
import shutil
import tempfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import jsonschema
import yaml

from libs import catalog
from libs import remote
from libs.remote import resolve_secret_path as default_resolve_secret_path
from libs.remote import scp_base, ssh_base
from libs.remote import ssh_host as default_ssh_host
from libs.remote import ssh_user as default_ssh_user
from libs.repo import repo_path

DEFAULT_CONTAINER = "websoft9"
DEFAULT_APP_DEPLOY_DIR = "/websoft9/library/apps"
DEFAULT_CONTAINER_CATALOG_DIR = "/websoft9/library/metadata/catalog"
DEFAULT_METADATA_DIR = "/websoft9/library/metadata"
DEFAULT_KEY = ".secrets/ssh/default.pem"

ProgressWriter = Callable[[str], None]


def resolve_secret_path(secret_path: str | None) -> Path:
    return default_resolve_secret_path(secret_path)


def _ssh_shell_prefix(secret_path: Path) -> str:
    opts = " -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15"
    if remote.secret_mode(secret_path) == "key":
        return f"ssh -i {secret_path}{opts}"
    if not shutil.which("sshpass"):
        raise FileNotFoundError("sshpass is required for password-based SSH; provide a key file or install sshpass")
    return f"sshpass -f {secret_path} ssh{opts}"


def _announce(progress: ProgressWriter | None, index: int, total: int, message: str) -> None:
    if progress:
        progress(f"[{index}/{total}] {message}")


def _run(command: list[str], *, progress: ProgressWriter | None = None, verbose: bool = False) -> str:
    if progress and verbose:
        progress(f"$ {shlex.join(command)}")
    result = remote.run_command(command)
    if progress and verbose:
        if result.stdout.strip():
            progress(result.stdout.rstrip())
        if result.stderr.strip():
            progress(result.stderr.rstrip())
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "command failed")
    return result.stdout.strip()


def _stage_app_dir(app_name: str, version: str | None) -> tuple[Path, Path | None]:
    """Return the app directory to upload and an optional temp root to clean up.

    A version override is applied only to a temporary copy.
    """
    source = repo_path("apps", app_name)
    if not source.is_dir():
        raise FileNotFoundError(f"repo app directory not found: apps/{app_name}")
    temp_root = Path(tempfile.mkdtemp(prefix=f"libs-appstore-sync-{app_name}-"))
    staged = temp_root / app_name
    try:
        instance_files = shutil.ignore_patterns(".libs-instance.json", "v3-instances", ".secrets")
        shutil.copytree(source, staged, ignore=lambda directory, names: set(instance_files(directory, names))
                        | ({"tests"} if Path(directory) == source else set()))
        if version and _stage_services_version(staged, version):
            return staged, temp_root
    except Exception:
        shutil.rmtree(temp_root, ignore_errors=True)
        raise
    if not version:
        return staged, temp_root
    env_path = staged / ".env"
    if not env_path.is_file():
        shutil.rmtree(temp_root, ignore_errors=True)
        raise FileNotFoundError(f"repo app .env not found: apps/{app_name}/.env")
    lines = env_path.read_text(encoding="utf-8").splitlines()
    replaced = False
    updated = []
    for line in lines:
        if line.startswith("W9_VERSION="):
            updated.append(f"W9_VERSION={version}")
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append(f"W9_VERSION={version}")
    env_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
    return staged, temp_root


def _stage_services_version(staged: Path, version: str) -> bool:
    variables_path = staged / "variables.json"
    if not variables_path.is_file():
        return False
    variables = json.loads(variables_path.read_text(encoding="utf-8"))
    if "services" not in variables:
        return False
    if version in (variables.get("versionServices") or {}):
        raise ValueError(
            f"--version {version!r} selects a versionServices install version; "
            "direct appstore-sync --version only overrides an image tag"
        )
    version_dirs = variables.get("versionDirs")
    if isinstance(version_dirs, list) and any(
        isinstance(entry, dict) and (
            version == entry.get("directory")
            or (isinstance(entry.get("versions"), list) and version in entry["versions"])
        )
        for entry in version_dirs
    ):
        raise ValueError(
            f"--version {version!r} selects a versionDirs install version; "
            "direct appstore-sync --version only overrides an image tag"
        )
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", version):
        raise ValueError(f"invalid image tag for --version: {version!r}")
    compose_path = staged / "docker-compose.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    updated = False
    for service, spec in variables["services"].items():
        image_spec = spec.get("image", {})
        if image_spec.get("tagFrom") != "edition":
            continue
        config = compose["services"][service]
        image = config.get("image", "").split("@", 1)[0]
        repo, separator, _ = image.rpartition(":")
        if not separator or ":" not in image.rsplit("/", 1)[-1] or "${" in image:
            raise ValueError(f"{service}: candidate sync requires a fixed Compose image tag")
        tag = image_spec.get("template", "{version}").replace("{version}", version)
        config["image"] = f"{repo}:{tag}"
        updated = True
    if not updated or not variables.get("edition"):
        raise ValueError("V3 candidate sync requires an edition and an edition-driven Compose image")
    supported = variables["edition"][0]["version"]
    variables["edition"][0]["version"] = [version, *(tag for tag in supported if tag != version)]
    compose_path.write_text(yaml.safe_dump(compose, sort_keys=False), encoding="utf-8")
    variables_path.write_text(json.dumps(variables, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def _sync_app_dir(
    app_name: str,
    host: str,
    user: str,
    secret_path: Path,
    container: str,
    deploy_dir: str,
    backup_dir: str,
    *,
    version: str | None = None,
    progress: ProgressWriter | None = None,
    verbose: bool = False,
) -> None:
    staging_dir = f"/tmp/websoft9-appstore-staging-{app_name}"
    remote_host = f"{user}@{host}"
    staged_dir, cleanup = _stage_app_dir(app_name, version)

    try:
        _run(
            ssh_base(host, user, secret_path)
            + [
                (
                    f"rm -rf {staging_dir} && mkdir -p {staging_dir} && mkdir -p {backup_dir} && "
                    f"if docker exec {container} sh -c 'test -d {deploy_dir}/{app_name}'; then "
                    f"docker exec {container} sh -c 'tar czf - -C {deploy_dir} {app_name}' > {backup_dir}/{app_name}.tgz; fi"
                )
            ],
            progress=progress,
            verbose=verbose,
        )

        _run(
            scp_base(host, user, secret_path)
            + ["-r", str(staged_dir), f"{remote_host}:{staging_dir}/"],
            progress=progress,
            verbose=verbose,
        )

        _run(
            ssh_base(host, user, secret_path)
            + [
                (
                    f"docker exec {container} sh -c 'rm -rf {deploy_dir}/{app_name}' && "
                    f"docker cp {staging_dir}/{app_name} {container}:{deploy_dir} && "
                    f"rm -rf {staging_dir}"
                )
            ],
            progress=progress,
            verbose=verbose,
        )
        # A successful copy is insufficient: bootstrap can replace the library
        # concurrently. Read back the exact staged bytes before reporting ready.
        checksums = "\n".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  ./{path.relative_to(staged_dir).as_posix()}"
            for path in sorted(staged_dir.rglob("*")) if path.is_file()
        ) + "\n"
        verify = (
            f"cd {shlex.quote(f'{deploy_dir}/{app_name}')} && "
            f"printf %s {shlex.quote(checksums)} | sha256sum -c -"
        )
        _run(
            ssh_base(host, user, secret_path)
            + [shlex.join(["docker", "exec", container, "sh", "-c", verify])],
            progress=progress,
            verbose=verbose,
        )
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup, ignore_errors=True)


def _sync_catalog_file(
    app_name: str,
    host: str,
    user: str,
    secret_path: Path,
    container: str,
    catalog_dir: str,
    backup_dir: str,
    *,
    progress: ProgressWriter | None = None,
    verbose: bool = False,
) -> str:
    source = repo_path(catalog.DEFAULT_CATALOG_DIR, f"{app_name}.json")
    if not source.exists():
        raise FileNotFoundError(f"catalog working copy not found: {catalog.DEFAULT_CATALOG_DIR}/{app_name}.json")
    catalog.load_catalog(app_name)

    staging_dir = f"/tmp/websoft9-appstore-staging-{app_name}"
    remote_host = f"{user}@{host}"
    backup_name = f"catalog-{app_name}.json.bak"

    _run(
        ssh_base(host, user, secret_path)
        + [
            (
                f"rm -rf {staging_dir} && mkdir -p {staging_dir} && mkdir -p {backup_dir} && "
                f"if docker exec {container} sh -c 'test -f {catalog_dir}/{app_name}.json'; then "
                f"docker cp {container}:{catalog_dir}/{app_name}.json {backup_dir}/{backup_name}; fi"
            )
        ],
        progress=progress,
        verbose=verbose,
    )

    _run(
        scp_base(host, user, secret_path)
        + [str(source), f"{remote_host}:{staging_dir}/"],
        progress=progress,
        verbose=verbose,
    )

    _run(
        ssh_base(host, user, secret_path)
        + [
            (
                f"docker exec {container} sh -c 'mkdir -p {catalog_dir}' && "
                f"docker cp {staging_dir}/{app_name}.json {container}:{catalog_dir}/{app_name}.json && "
                f"rm -rf {staging_dir}"
            )
        ],
        progress=progress,
        verbose=verbose,
    )
    return str(source.relative_to(repo_path()))


def _sync_database_types(
    app_name: str,
    host: str,
    user: str,
    secret_path: Path,
    container: str,
    backup_dir: str,
    *,
    progress: ProgressWriter | None = None,
    verbose: bool = False,
) -> str:
    source = repo_path("metadata", "database-types.json")
    try:
        definitions = json.loads(source.read_text(encoding="utf-8"))
        schema = json.loads(repo_path("metadata", "variables.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/databaseTypes"}).validate(definitions)
    except (ValueError, KeyError, jsonschema.ValidationError) as error:
        raise ValueError("Invalid shared database dictionary; repair it before syncing.") from error
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    staging = f"/tmp/websoft9-appstore-staging-{app_name}-database-types"
    target = f"{DEFAULT_METADATA_DIR}/database-types.json"
    temporary = f"{DEFAULT_METADATA_DIR}/.database-types-{digest}.tmp"
    backup = f"{backup_dir}/database-types.json.bak"
    _run(
        ssh_base(host, user, secret_path) + [
            f"mkdir -p {shlex.quote(staging)} {shlex.quote(backup_dir)} && "
            f"if {shlex.join(['docker', 'exec', container, 'test', '-f', target])}; then "
            f"{shlex.join(['docker', 'cp', f'{container}:{target}', backup])}; "
            f"else touch {shlex.quote(backup + '.missing')}; fi"
        ], progress=progress, verbose=verbose,
    )
    _run(
        scp_base(host, user, secret_path) + [str(source), f"{user}@{host}:{staging}/"],
        progress=progress, verbose=verbose,
    )
    verify_and_replace = (
        f"printf %s {shlex.quote(f'{digest}  {temporary}' + chr(10))} | sha256sum -c - && "
        f"mv {shlex.quote(temporary)} {shlex.quote(target)}"
    )
    command = " && ".join([
        shlex.join(["docker", "exec", container, "mkdir", "-p", DEFAULT_METADATA_DIR]),
        shlex.join(["docker", "cp", f"{staging}/database-types.json", f"{container}:{temporary}"]),
        shlex.join(["docker", "exec", container, "sh", "-c", verify_and_replace]),
        f"rm -rf {shlex.quote(staging)}",
    ])
    _run(ssh_base(host, user, secret_path) + [command], progress=progress, verbose=verbose)
    return digest


def _sync_shared_dictionary(
    app_name: str,
    host: str,
    user: str,
    secret_path: Path,
    container: str,
    backup_dir: str,
    *,
    filename: str = "secret-rules.json",
    definition: str = "secretRules",
    label: str = "secret rules",
    progress: ProgressWriter | None = None,
    verbose: bool = False,
) -> str:
    source = repo_path("metadata", filename)
    try:
        definitions = json.loads(source.read_text(encoding="utf-8"))
        schema = json.loads(repo_path("metadata", "variables.schema.json").read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": f"#/$defs/{definition}"}).validate(definitions)
    except (ValueError, KeyError, jsonschema.ValidationError) as error:
        raise ValueError(f"Invalid shared {label} dictionary; repair it before syncing.") from error
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    stem = Path(filename).stem
    staging = f"/tmp/websoft9-appstore-staging-{app_name}-{stem}"
    target = f"{DEFAULT_METADATA_DIR}/{filename}"
    temporary = f"{DEFAULT_METADATA_DIR}/.{stem}-{digest}.tmp"
    backup = f"{backup_dir}/{filename}.bak"
    _run(
        ssh_base(host, user, secret_path) + [
            f"mkdir -p {shlex.quote(staging)} {shlex.quote(backup_dir)} && "
            f"if {shlex.join(['docker', 'exec', container, 'test', '-f', target])}; then "
            f"{shlex.join(['docker', 'cp', f'{container}:{target}', backup])}; "
            f"else touch {shlex.quote(backup + '.missing')}; fi"
        ], progress=progress, verbose=verbose,
    )
    _run(
        scp_base(host, user, secret_path) + [str(source), f"{user}@{host}:{staging}/"],
        progress=progress, verbose=verbose,
    )
    verify_and_replace = (
        f"printf %s {shlex.quote(f'{digest}  {temporary}' + chr(10))} | sha256sum -c - && "
        f"mv {shlex.quote(temporary)} {shlex.quote(target)}"
    )
    command = " && ".join([
        shlex.join(["docker", "exec", container, "mkdir", "-p", DEFAULT_METADATA_DIR]),
        shlex.join(["docker", "cp", f"{staging}/{filename}", f"{container}:{temporary}"]),
        shlex.join(["docker", "exec", container, "sh", "-c", verify_and_replace]),
        f"rm -rf {shlex.quote(staging)}",
    ])
    _run(ssh_base(host, user, secret_path) + [command], progress=progress, verbose=verbose)
    return digest


def _sync_secret_rules(*args, **kwargs) -> str:
    return _sync_shared_dictionary(*args, **kwargs)


def _sync_access_types(*args, **kwargs) -> str:
    from libs.access import load_access_types

    schema = json.loads(repo_path("metadata", "variables.schema.json").read_text(encoding="utf-8"))
    try:
        load_access_types(schema)
    except (ValueError, KeyError) as error:
        raise ValueError("Invalid shared access dictionary; repair it before syncing.") from error
    return _sync_shared_dictionary(*args, filename="access-types.json", definition="accessTypes", label="access", **kwargs)


def prepare_preview(
    app_name: str,
    host: str | None = None,
    user: str | None = None,
    secret_path: str | None = None,
    container: str = DEFAULT_CONTAINER,
    catalog_dir: str = DEFAULT_CONTAINER_CATALOG_DIR,
    version: str | None = None,
    progress: ProgressWriter | None = None,
    verbose: bool = False,
) -> dict:
    host = default_ssh_host(host)
    if not host:
        raise FileNotFoundError("missing SSH host; pass --ssh-host or set SSH_HOST in .secrets/remote.env")
    user = default_ssh_user(user)
    container = remote.appstore_container(container)
    key_path = resolve_secret_path(secret_path)
    if not key_path.exists():
        raise FileNotFoundError(f"SSH secret not found: {key_path}")

    target_catalog_dir = catalog_dir.rstrip("/")
    deploy_dir = DEFAULT_APP_DEPLOY_DIR
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    backup_dir = f"/tmp/websoft9-appstore-sync-{app_name}-{timestamp}"

    from libs.secret_audit import check_secret_templates
    from libs.access import access_metadata, load_access_types
    from libs.package_layout import distribution_packages
    from libs.validate import _database_metadata_result

    app_target_dir = repo_path("apps", app_name)
    if (app_target_dir / "variables.json").is_file() and distribution_packages(app_target_dir):
        raise ValueError("Direct appstore-sync does not support distribution indexes; validate the filtered library artifact first.")
    metadata_check = _database_metadata_result(app_target_dir)
    if not metadata_check["ok"]:
        raise ValueError("Invalid database declaration; run libs app-check before appstore-sync.")
    if not repo_path("metadata", "database-types.json").is_file():
        raise FileNotFoundError("missing metadata/database-types.json")
    if not repo_path("metadata", "secret-rules.json").is_file():
        raise FileNotFoundError("missing metadata/secret-rules.json")
    if not repo_path("metadata", "access-types.json").is_file():
        raise FileNotFoundError("missing metadata/access-types.json")
    try:
        schema = json.loads(repo_path("metadata", "variables.schema.json").read_text(encoding="utf-8"))
        load_access_types(schema)
    except (ValueError, KeyError) as error:
        raise ValueError("Invalid shared access dictionary; repair it before syncing.") from error
    if (app_target_dir / "variables.json").is_file() and not access_metadata(app_target_dir)["ok"]:
        raise ValueError("Invalid access declaration; run libs app-check --gate access before appstore-sync.")
    if (app_target_dir / "variables.json").is_file() and (app_target_dir / ".env").is_file():
        secret_check = check_secret_templates(app_target_dir)
        if not secret_check["ok"]:
            raise ValueError("Invalid secret declaration; run libs app-check --gate secrets before appstore-sync.")
    catalog_source = repo_path(catalog.DEFAULT_CATALOG_DIR, f"{app_name}.json")
    has_catalog = catalog_source.exists()
    if has_catalog:
        catalog.load_catalog(app_name)

    total = 4 if has_catalog else 3

    _announce(progress, 1, total, "syncing shared metadata dictionaries")
    database_types_sha256 = _sync_database_types(
        app_name, host, user, key_path, container, backup_dir, progress=progress, verbose=verbose,
    )
    secret_rules_sha256 = _sync_secret_rules(
        app_name, host, user, key_path, container, backup_dir, progress=progress, verbose=verbose,
    )
    access_types_sha256 = _sync_access_types(
        app_name, host, user, key_path, container, backup_dir, progress=progress, verbose=verbose,
    )

    _announce(progress, 2, total, "syncing app directory")
    _sync_app_dir(
        app_name,
        host,
        user,
        key_path,
        container,
        deploy_dir,
        backup_dir,
        version=version,
        progress=progress,
        verbose=verbose,
    )

    catalog_rel = None
    if has_catalog:
        _announce(progress, 3, total, "syncing catalog commercial data")
        catalog_rel = _sync_catalog_file(
            app_name, host, user, key_path, container, target_catalog_dir, backup_dir, progress=progress, verbose=verbose
        )

    _announce(progress, total, total, "refreshing app store catalogs")
    _run(
        ssh_base(host, user, key_path)
        + [shlex.join(["docker", "exec", container, "websoft9", "appstore", "reload", "--local", "--json"])],
        progress=progress,
        verbose=verbose,
    )

    rollback = [
        f"{_ssh_shell_prefix(key_path)} {user}@{host} 'if test -f {backup_dir}/{app_name}.tgz; then docker exec {container} sh -c \"rm -rf {deploy_dir}/{app_name}\" && docker exec -i {container} sh -c \"tar xzf - -C {deploy_dir}\" < {backup_dir}/{app_name}.tgz; fi'",
        f"{_ssh_shell_prefix(key_path)} {user}@{host} 'if test -f {backup_dir}/database-types.json.bak; then docker cp {backup_dir}/database-types.json.bak {container}:{DEFAULT_METADATA_DIR}/database-types.json; elif test -f {backup_dir}/database-types.json.bak.missing; then docker exec {container} rm -f {DEFAULT_METADATA_DIR}/database-types.json; fi'",
        f"{_ssh_shell_prefix(key_path)} {user}@{host} 'if test -f {backup_dir}/secret-rules.json.bak; then docker cp {backup_dir}/secret-rules.json.bak {container}:{DEFAULT_METADATA_DIR}/secret-rules.json; elif test -f {backup_dir}/secret-rules.json.bak.missing; then docker exec {container} rm -f {DEFAULT_METADATA_DIR}/secret-rules.json; fi'",
        f"{_ssh_shell_prefix(key_path)} {user}@{host} 'if test -f {backup_dir}/access-types.json.bak; then docker cp {backup_dir}/access-types.json.bak {container}:{DEFAULT_METADATA_DIR}/access-types.json; elif test -f {backup_dir}/access-types.json.bak.missing; then docker exec {container} rm -f {DEFAULT_METADATA_DIR}/access-types.json; fi'",
    ]
    if has_catalog:
        rollback.append(
            f"{_ssh_shell_prefix(key_path)} {user}@{host} 'if test -f {backup_dir}/catalog-{app_name}.json.bak; then docker cp {backup_dir}/catalog-{app_name}.json.bak {container}:{target_catalog_dir}/{app_name}.json; fi'"
        )

    return {
        "app": app_name,
        "host": host,
        "user": user,
        "ssh_secret_path": str(key_path),
        "container": container,
        "deploy_dir": deploy_dir,
        "catalog_dir": target_catalog_dir,
        "app_target": f"{deploy_dir}/{app_name}",
        "catalog_source": catalog_rel,
        "catalog_synced": has_catalog,
        "catalog_refreshed": True,
        "database_types_synced": True,
        "database_types_sha256": database_types_sha256,
        "database_types_target": f"{DEFAULT_METADATA_DIR}/database-types.json",
        "secret_rules_synced": True,
        "secret_rules_sha256": secret_rules_sha256,
        "secret_rules_target": f"{DEFAULT_METADATA_DIR}/secret-rules.json",
        "access_types_synced": True,
        "access_types_sha256": access_types_sha256,
        "access_types_target": f"{DEFAULT_METADATA_DIR}/access-types.json",
        "catalog_target": f"{target_catalog_dir}/{app_name}.json",
        "backup_dir": backup_dir,
        "version_override": version,
        "rollback": rollback,
    }
