#!/usr/bin/env python3

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "cli"))

from libs.package_layout import distribution_packages

APPS_DIR = ROOT / "apps"
PACKAGE_ROOT_NAME = "library"
CHANNEL_PACKAGE_NAMES = {
    "dev": "library-dev.zip",
    "rc": "library-rc.zip",
    "release": "library-latest.zip",
}
V2_FULL_LATEST_NAME = "latest.zip"
CONTRACT_PATH = "metadata/appstore-schema.json"
DATABASE_TYPES_PATH = "metadata/database-types.json"
SECRET_RULES_PATH = "metadata/secret-rules.json"
ACCESS_TYPES_PATH = "metadata/access-types.json"
CATALOG_FILE_NAMES = (
    "catalog_en.json",
    "catalog_zh.json",
    "product_en.json",
    "product_zh.json",
)


def load_contracts() -> dict:
    path = ROOT / CONTRACT_PATH
    try:
        contracts = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"invalid Appstore contract configuration: {exc}") from exc
    if not isinstance(contracts, dict) or set(contracts) != {"schemaVersion", "catalog", "library"}:
        raise SystemExit("invalid Appstore contract configuration: expected root, catalog and library versions")
    for component in ("catalog", "library"):
        entry = contracts[component]
        if not isinstance(entry, dict) or set(entry) != {"schemaVersion"}:
            raise SystemExit(f"invalid Appstore contract configuration: {component}")
    for entry in (contracts, contracts["catalog"], contracts["library"]):
        if not isinstance(entry["schemaVersion"], str) or not re.fullmatch(r"[1-9][0-9]*", entry["schemaVersion"]):
            raise SystemExit("invalid Appstore contract configuration: versions must be positive integer strings")
    return contracts


def library_schema_version() -> str:
    return load_contracts()["library"]["schemaVersion"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build appstore publish artifacts.")
    parser.add_argument("--channel", required=True, choices=sorted(CHANNEL_PACKAGE_NAMES))
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--catalog-source-dir", required=True)
    parser.add_argument("--from-ref", default=None)
    parser.add_argument("--previous-apps-index", default=None, help="Verified apps index from the last successful publication in this channel")
    parser.add_argument("--library-version", default=None, help="Release tag version; dev/rc default to <channel>-<commit SHA>")
    parser.add_argument("--all-apps", action="store_true", help="Build per-app packages for all apps (first-publish seed)")
    return parser.parse_args()


def run_git(*args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=check,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def git_ref_exists(ref: str) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", ref],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def detect_from_ref(from_ref: str | None) -> str | None:
    if from_ref:
        if not git_ref_exists(from_ref):
            raise SystemExit(f"from-ref does not exist: {from_ref}")
        return from_ref
    if git_ref_exists("HEAD~1"):
        return "HEAD~1"
    return None


def format_dataset_version(dt: datetime) -> str:
    return dt.strftime("%Y.%m.%d.%H%M%S")


def load_previous_apps_index(path: str | None, channel: str) -> dict | None:
    if path is None:
        return None
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"invalid previous apps index: {exc}") from exc
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("schemaVersion"), str)
        or not re.fullmatch(r"[1-9][0-9]*", payload["schemaVersion"])
        or int(payload["schemaVersion"]) > int(library_schema_version())
        or payload.get("channel") != channel
        or not isinstance(payload.get("datasetVersion"), str)
        or not re.fullmatch(r"[a-f0-9]{16}", payload["datasetVersion"])
        or not isinstance(payload.get("apps"), list)
    ):
        raise SystemExit("invalid previous apps index: schema, channel, version or apps")
    names: set[str] = set()
    for app in payload["apps"]:
        if (
            not isinstance(app, dict)
            or not isinstance(app.get("app"), str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", app["app"])
            or app["app"] in names
            or not isinstance(app.get("hash"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", app["hash"])
        ):
            raise SystemExit("invalid previous apps index: application identity or fingerprint")
        names.add(app["app"])
    return payload


def resolve_from_version(previous_apps_index: dict | None) -> str:
    return previous_apps_index["datasetVersion"] if previous_apps_index is not None else "initial"


def build_library_metadata(channel: str, library_version: str | None) -> dict:
    """Generate source traceability metadata for the full library package."""
    if channel == "release":
        if not library_version or not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", library_version):
            raise SystemExit("release requires --library-version with a stable X.Y.Z tag")
    elif library_version is None:
        library_version = f"{channel}-{run_git('rev-parse', '--short=12', 'HEAD')}"
    return {"Version": library_version, "schemaVersion": library_schema_version()}


def write_json(path: Path, payload: object) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def load_variables_json(app_dir: Path) -> dict:
    path = app_dir / "variables.json"
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _load_variables_schema() -> dict:
    path = ROOT / "metadata" / "variables.schema.json"
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"invalid variables schema configuration: {exc}") from exc
    if not isinstance(schema, dict):
        raise SystemExit("invalid variables schema configuration: expected a JSON object")
    return schema


def validate_version_services(
    package_dir: Path,
    variables: dict,
    label: str,
    schema: dict | None = None,
) -> None:
    from libs.services import effective_services, validate_version_dirs

    version_dir_errors = validate_version_dirs(package_dir, variables)
    if version_dir_errors:
        raise SystemExit(f"app {label}: invalid versionDirs: " + "; ".join(version_dir_errors))
    declared = variables.get("versionServices")
    if declared is None:
        return
    if not isinstance(declared, dict):
        raise SystemExit(f"app {label}: versionServices must be an object")
    if not declared:
        return
    versions = summarize_versions(variables.get("edition", []))
    unknown = sorted(str(version) for version in declared if str(version) not in versions)
    if unknown:
        raise SystemExit(
            f"app {label}: versionServices references undeclared versions: {', '.join(unknown)}"
        )
    schema = schema or _load_variables_schema()
    for version in declared:
        try:
            effective_services(package_dir, variables, str(version), schema=schema)
        except (KeyError, TypeError, ValueError) as exc:
            raise SystemExit(f"app {label}: invalid versionServices: {exc}") from exc


def publication_view(app_dir: Path) -> tuple[dict, set[str]]:
    variables = load_variables_json(app_dir)
    distributions = distribution_packages(app_dir) if variables else {}
    if not distributions:
        validate_version_services(app_dir, variables, app_dir.name)
        return variables, set()
    withheld = {dist for dist, path in distributions.items() if load_variables_json(path).get("release") is not True}
    for dist, path in distributions.items():
        if dist in withheld:
            continue
        child_variables = load_variables_json(path)
        if child_variables:
            validate_version_services(path, child_variables, f"{app_dir.name}/{dist}")
    editions = [edition for edition in variables["edition"] if edition["dist"] not in withheld]
    withheld.update(f"docker-compose-{dist}.yml" for dist in distributions)
    if not editions:
        return {}, withheld
    return {**variables, "edition": editions, "release": True}, withheld


def summarize_versions(edition_list: list[dict]) -> list[str]:
    versions: list[str] = []
    for edition in edition_list:
        for version in edition.get("version", []):
            if version not in versions:
                versions.append(version)
    return versions


def build_apps_version_summary() -> list[dict[str, str | list[str]]]:
    apps_versions = []
    for app_dir in sorted(path for path in APPS_DIR.iterdir() if path.is_dir()):
        variables, withheld = publication_view(app_dir)
        if not variables and withheld:
            continue
        versions = summarize_versions(variables.get("edition", []))
        if not versions:
            raise SystemExit(f"app {app_dir.name} has no versions in variables.json")
        apps_versions.append({"id": app_dir.name, "version": versions})
    return apps_versions


APP_PACKAGE_NAME = "latest.zip"


def _hash_content(*contents: str) -> str:
    """Derive a short content-addressed version from one or more strings."""
    digest = hashlib.sha256()
    for c in contents:
        digest.update(c.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksum_file(path: Path) -> str:
    digest = sha256_file(path)
    checksum_path = path.with_name(f"{path.name}.sha256")
    checksum_path.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return checksum_path.name


def to_utc_z(value: str) -> str:
    """Normalize an ISO 8601 timestamp to UTC with a Z suffix."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def compute_catalog_dataset_version(catalog_dir: Path) -> str:
    """Derive catalog datasetVersion from the actual content of the catalog files.

    Must hash file contents, not checksum file names, otherwise the version is a
    constant and consumers can never detect catalog changes.
    """
    parts = [
        f"{file_name}={sha256_file(catalog_dir / file_name)}"
        for file_name in CATALOG_FILE_NAMES
    ]
    return _hash_content(",".join(parts))


def create_zip_from_directory(source_dir: Path, destination_zip: Path) -> None:
    with ZipFile(destination_zip, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(path for path in source_dir.rglob("*") if path.is_file()):
            archive.write(path, arcname=path.relative_to(source_dir.parent))


def _excluded_app_path(parts: tuple[str, ...], withheld: set[str], distributions: set[str]) -> bool:
    if not parts:
        return False
    if parts[0] in withheld or any(part in {".libs-instance.json", "v3-instances", ".secrets"} for part in parts):
        return True
    if parts[0] in distributions:
        parts = parts[1:]
    return bool(parts) and (parts[0] == "tests" or (
        len(parts) >= 3 and parts[0] == "versions" and parts[2] == "tests"
    ))


def copy_app_package(source: Path, destination: Path) -> None:
    variables, withheld = publication_view(source)
    if withheld and not variables:
        return
    distributions = set(distribution_packages(source)) if variables else set()
    def ignored(directory: str, names: list[str]) -> list[str]:
        parent = Path(directory).relative_to(source).parts
        return [name for name in names if _excluded_app_path((*parent, name), withheld, distributions)]

    shutil.copytree(source, destination, ignore=ignored)
    if distributions:
        write_json(destination / "variables.json", variables)


def copy_package_contents(package_dir: Path, packaged_library_json: dict) -> None:
    package_dir.mkdir(parents=True, exist_ok=True)
    source = ROOT / "apps"
    if source.is_dir():
        apps_dir = package_dir / "apps"
        apps_dir.mkdir()
        for path in source.iterdir():
            if path.is_dir():
                copy_app_package(path, apps_dir / path.name)
            else:
                shutil.copy2(path, apps_dir / path.name)
    if (ROOT / "docs").exists():
        shutil.copytree(ROOT / "docs", package_dir / "docs")

    for markdown_file in sorted(ROOT.glob("*.md")):
        shutil.copy2(markdown_file, package_dir / markdown_file.name)

    (package_dir / "metadata").mkdir(exist_ok=True)
    shutil.copy2(ROOT / DATABASE_TYPES_PATH, package_dir / DATABASE_TYPES_PATH)
    shutil.copy2(ROOT / SECRET_RULES_PATH, package_dir / SECRET_RULES_PATH)
    shutil.copy2(ROOT / ACCESS_TYPES_PATH, package_dir / ACCESS_TYPES_PATH)
    write_json(package_dir / "library.json", packaged_library_json)


def copy_legacy_metadata(output_dir: Path, packaged_library_json: dict) -> dict:
    write_json(output_dir / "library.json", packaged_library_json)
    checksum_names = {
        "libraryMetadata": write_checksum_file(output_dir / "library.json"),
    }

    changelog_path = ROOT / "CHANGELOG.md"
    if changelog_path.exists():
        shutil.copy2(changelog_path, output_dir / "CHANGELOG.md")
        checksum_names["changelog"] = write_checksum_file(output_dir / "CHANGELOG.md")

    return checksum_names


def current_app_fingerprint(app_dir: Path) -> str:
    digest = hashlib.sha256()
    variables, withheld = publication_view(app_dir)
    distributions = set(distribution_packages(app_dir)) if variables else set()
    for path in sorted(path for path in app_dir.rglob("*") if path.is_file()):
        parts = path.relative_to(app_dir).parts
        if _excluded_app_path(parts, withheld, distributions):
            continue
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        if distributions and parts == ("variables.json",):
            content = (json.dumps(variables, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            digest.update(hashlib.sha256(content).hexdigest().encode("utf-8"))
        else:
            digest.update(sha256_file(path).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def build_app_package_entry(app_name: str) -> dict:
    return {"latest": f"apps/{app_name}/{APP_PACKAGE_NAME}"}


def build_app_checksum_entry(app_name: str) -> dict:
    return {"latest": f"apps/{app_name}/{APP_PACKAGE_NAME}.sha256"}


def build_app_updated_at_map() -> dict[str, str]:
    """Map each app to the commit date of its last change under apps/.

    git log lists commits newest first, so the first time an app path appears is
    its most recent change. Author date is used because it survives rebases,
    unlike the committer date.
    """
    try:
        output = run_git("log", "--format=@@%aI", "--name-only", "--", "apps")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {}

    updated: dict[str, str] = {}
    current: str | None = None
    for line in output.splitlines():
        if line.startswith("@@"):
            current = line[2:].strip()
            continue
        if not current or not line.startswith("apps/"):
            continue
        parts = line.split("/", 2)
        if len(parts) >= 2 and parts[1] and parts[1] not in updated:
            updated[parts[1]] = to_utc_z(current)
    return updated


def build_shared_metadata() -> dict:
    db_source = ROOT / DATABASE_TYPES_PATH
    if not db_source.is_file():
        raise SystemExit(f"missing shared database dictionary: {DATABASE_TYPES_PATH}")
    secret_source = ROOT / SECRET_RULES_PATH
    if not secret_source.is_file():
        raise SystemExit(f"missing shared secret rules dictionary: {SECRET_RULES_PATH}")
    access_source = ROOT / ACCESS_TYPES_PATH
    if not access_source.is_file():
        raise SystemExit(f"missing shared access dictionary: {ACCESS_TYPES_PATH}")
    db_digest = sha256_file(db_source)
    secret_digest = sha256_file(secret_source)
    access_digest = sha256_file(access_source)
    return {
        "databaseTypes": {"path": f"metadata/database-types-{db_digest}.json", "sha256": db_digest},
        "secretRules": {"path": f"metadata/secret-rules-{secret_digest}.json", "sha256": secret_digest},
        "accessTypes": {"path": f"metadata/access-types-{access_digest}.json", "sha256": access_digest},
    }


def build_apps_index(
    channel: str,
    generated_at: str,
    app_updated_at: dict[str, str] | None = None,
) -> dict:
    updated_map = app_updated_at or {}
    apps = []
    for app_dir in sorted(path for path in APPS_DIR.iterdir() if path.is_dir()):
        variables, withheld = publication_view(app_dir)
        if withheld and not variables:
            continue
        app_name = app_dir.name
        distributions = distribution_packages(app_dir) if variables else {}
        manifests = [load_variables_json(path) for dist, path in distributions.items() if dist not in withheld] if distributions else [variables]
        if any(not isinstance(manifest.get("access"), list) and not isinstance(manifest.get("services"), dict)
               for manifest in manifests):
            raise SystemExit(
                f"app {app_name} requires an access port-group array before publishing; run libs app-check --gate access"
            )
        apps.append(
            {
                "app": app_name,
                "name": variables.get("name", app_name),
                "trademark": variables.get("trademark", variables.get("name", app_name)),
                "release": variables.get("release"),
                "versions": summarize_versions(variables.get("edition", [])),
                **({"edition": variables["edition"]} if distributions else {}),
                "path": f"apps/{app_name}",
                "hash": current_app_fingerprint(app_dir),
                "updatedAt": updated_map.get(app_name, generated_at),
                "package": build_app_package_entry(app_name),
                "checksum": build_app_checksum_entry(app_name),
            }
        )

    return {
        "schemaVersion": library_schema_version(),
        "channel": channel,
        "generatedAt": generated_at,
        "metadata": build_shared_metadata(),
        "appCount": len(apps),
        "apps": apps,
    }


def build_apps_index_with_version(
    channel: str,
    generated_at: str,
    app_updated_at: dict[str, str] | None = None,
) -> tuple[dict, str]:
    """Build the apps index and derive its datasetVersion from its own content.

    The version has to be computed before it is stored, otherwise the file would
    carry a version that does not describe it (for example the catalog version).
    """
    apps_index = build_apps_index(channel, generated_at, app_updated_at)
    versioned_content = {
        key: value for key, value in apps_index.items() if key not in {"generatedAt", "apps"}
    }
    versioned_content["apps"] = [
        {key: value for key, value in app.items() if key != "updatedAt"}
        for app in apps_index["apps"]
    ]
    serialized = json.dumps(versioned_content, sort_keys=True, ensure_ascii=False)
    dataset_version = _hash_content(serialized)
    apps_index["datasetVersion"] = dataset_version
    return apps_index, dataset_version


def apps_in_ref(from_ref: str | None) -> set[str]:
    if not from_ref:
        return set()

    output = run_git("ls-tree", "-r", "--name-only", from_ref, "apps")
    app_names: set[str] = set()
    for line in output.splitlines():
        parts = Path(line).parts
        if len(parts) >= 3 and parts[0] == "apps":
            app_names.add(parts[1])
    return app_names


def changed_apps_since(from_ref: str | None) -> set[str]:
    changed: set[str] = set()
    if from_ref:
        output = run_git("diff", "--name-only", from_ref, "--", "apps")
        for line in output.splitlines():
            parts = Path(line).parts
            if len(parts) >= 2 and parts[0] == "apps":
                changed.add(parts[1])

    status_output = run_git("status", "--porcelain", "--untracked-files=all", "--", "apps")
    for line in status_output.splitlines():
        candidate = line[3:].strip()
        parts = Path(candidate).parts
        if len(parts) >= 2 and parts[0] == "apps":
            changed.add(parts[1])
    return changed


def build_apps_delta(
    apps_index: dict,
    from_ref: str | None,
    from_version: str,
    to_version: str,
    channel: str,
    generated_at: str,
    previous_apps_index: dict | None = None,
) -> dict:
    current_apps = {entry["app"] for entry in apps_index["apps"]}
    if previous_apps_index is not None:
        previous_hashes = {entry["app"]: entry["hash"] for entry in previous_apps_index["apps"]}
        previous_apps = set(previous_hashes)
        changed_apps = sorted(
            entry["app"] for entry in apps_index["apps"]
            if entry["app"] in previous_hashes and entry["hash"] != previous_hashes[entry["app"]]
        )
    else:
        previous_apps = apps_in_ref(from_ref)
        changed_apps = sorted(changed_apps_since(from_ref) - (current_apps - previous_apps) - (previous_apps - current_apps))

    added_apps = sorted(current_apps - previous_apps)
    removed_apps = sorted(previous_apps - current_apps)

    return {
        "schemaVersion": library_schema_version(),
        "channel": channel,
        "fromRef": from_ref,
        "fromVersion": from_version,
        "toVersion": to_version,
        "generatedAt": generated_at,
        "addedApps": added_apps,
        "changedApps": changed_apps,
        "removedApps": removed_apps,
    }


def build_library_manifest(
    dataset_version: str,
    channel: str,
    full_package_names: dict,
    apps_index_name: str,
    apps_delta_name: str,
    checksum_names: dict,
    generated_at: str,
    shared_metadata: dict | None = None,
    supports_partial_update: bool = True,
) -> dict:
    return {
        "schemaVersion": library_schema_version(),
        "datasetVersion": dataset_version,
        "channel": channel,
        "fullPackage": full_package_names,
        "appsIndex": apps_index_name,
        "appsDelta": apps_delta_name,
        "appPackagesBase": "apps/",
        "supportsPartialUpdate": supports_partial_update,
        "metadata": shared_metadata or {},
        "checksum": checksum_names,
        "generatedAt": generated_at,
    }


def build_catalog_manifest(dataset_version: str, checksum_names: dict, generated_at: str, full_package_name: str) -> dict:
    return {
        "schemaVersion": load_contracts()["catalog"]["schemaVersion"],
        "datasetVersion": dataset_version,
        "source": "contentful",
        "fullPackage": full_package_name,
        "files": {
            "catalogEn": "catalog_en.json",
            "catalogZh": "catalog_zh.json",
            "productEn": "product_en.json",
            "productZh": "product_zh.json",
        },
        "checksum": checksum_names,
        "generatedAt": generated_at,
    }


def build_appstore_manifest(
    dataset_version: str, channel: str, generated_at: str,
    catalog_dsv: str, library_dsv: str,
) -> dict:
    return {
        "schemaVersion": load_contracts()["schemaVersion"],
        "datasetVersion": dataset_version,
        "channel": channel,
        "catalog": {
            "schemaVersion": load_contracts()["catalog"]["schemaVersion"],
            "manifest": "catalog/manifest.json",
            "datasetVersion": catalog_dsv,
        },
        "library": {
            "schemaVersion": library_schema_version(),
            "manifest": "library/manifest.json",
            "datasetVersion": library_dsv,
        },
        "generatedAt": generated_at,
    }


def load_json(path: Path) -> object:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def build_distribution_map_from_variables(
    app_variables: Iterable[tuple[str, dict]],
) -> dict[str, list[dict[str, object]]]:
    distribution_map: dict[str, list[dict[str, object]]] = {}
    for app_name, variables in app_variables:
        edition_list = variables.get("edition", [])
        if not edition_list:
            continue
        distribution_map[app_name] = [
            {
                "key": edition.get("dist"),
                "value": edition.get("version", []),
            }
            for edition in edition_list
            if edition.get("dist")
        ]
    return distribution_map


def build_distribution_map() -> dict[str, list[dict[str, object]]]:
    return build_distribution_map_from_variables(
        (app_dir.name, publication_view(app_dir)[0])
        for app_dir in sorted(path for path in APPS_DIR.iterdir() if path.is_dir())
    )


def merge_product_distribution(product_entries: list[dict], distribution_map: dict[str, list[dict[str, object]]]) -> list[dict]:
    merged_entries: list[dict] = []
    for entry in product_entries:
        updated = dict(entry)
        distribution = distribution_map.get(updated.get("key"))
        if distribution:
            updated["distribution"] = distribution
        merged_entries.append(updated)
    return merged_entries


def ensure_catalog_source(source_dir: Path) -> dict[str, Path]:
    file_map: dict[str, Path] = {}
    for name in CATALOG_FILE_NAMES:
        path = source_dir / name
        if not path.exists():
            raise SystemExit(f"missing catalog source file: {path}")
        file_map[name] = path
    return file_map


def validate_legacy_media_artifacts(output_dir: Path, archive_name: str) -> None:
    if not (output_dir / archive_name).exists():
        raise SystemExit(f"missing legacy media archive: {archive_name}")
    if not (output_dir / f"{archive_name}.sha256").exists():
        raise SystemExit(f"missing legacy media checksum: {archive_name}.sha256")


def validate_catalog_artifacts(output_dir: Path, manifest: dict) -> None:
    for file_name in manifest["files"].values():
        if not (output_dir / file_name).exists():
            raise SystemExit(f"missing catalog artifact: {file_name}")
    for checksum_name in manifest["checksum"].values():
        if not (output_dir / checksum_name).exists():
            raise SystemExit(f"missing catalog checksum: {checksum_name}")
    if not (output_dir / "manifest.json").exists():
        raise SystemExit("missing catalog manifest.json")
    full_pkg = manifest.get("fullPackage")
    if full_pkg and not (output_dir / full_pkg).exists():
        raise SystemExit(f"missing catalog full package: {full_pkg}")


def validate_file_checksum(path: Path, checksum: Path) -> None:
    expected = f"{sha256_file(path)}  {path.name}"
    if not checksum.is_file() or checksum.read_text(encoding="utf-8").rstrip("\n") != expected:
        raise SystemExit(f"mismatched library checksum: {path.name}")


def archive_fingerprints(archive: ZipFile, prefix: str) -> dict[str, str]:
    fingerprints = {}
    for member in archive.infolist():
        if member.is_dir() or not member.filename.startswith(prefix):
            continue
        name = member.filename.removeprefix(prefix)
        if name in fingerprints:
            raise SystemExit(f"duplicate library package entry: {member.filename}")
        with archive.open(member) as handle:
            fingerprints[name] = hashlib.file_digest(handle, "sha256").hexdigest()
    return fingerprints


def validate_library_artifacts(output_dir: Path, manifest: dict, changed_app_names: set[str] | None = None) -> None:
    for name in (
        manifest["fullPackage"],
        manifest["appsIndex"],
        manifest["appsDelta"],
        "manifest.json",
    ):
        if not (output_dir / name).exists():
            raise SystemExit(f"missing library artifact: {name}")

    for checksum_name in manifest["checksum"].values():
        if not (output_dir / checksum_name).exists():
            raise SystemExit(f"missing library checksum: {checksum_name}")

    for entry in manifest.get("metadata", {}).values():
        source = output_dir / entry["path"]
        if not source.is_file() or sha256_file(source) != entry["sha256"]:
            raise SystemExit("missing or mismatched shared library metadata")

    for key in ("fullPackage", "appsIndex", "appsDelta"):
        validate_file_checksum(output_dir / manifest[key], output_dir / manifest["checksum"][key])
    validate_file_checksum(output_dir / "manifest.json", output_dir / "manifest.json.sha256")

    apps_delta = json.loads((output_dir / manifest["appsDelta"]).read_text(encoding="utf-8"))
    for key in ("addedApps", "changedApps", "removedApps"):
        if key not in apps_delta or not isinstance(apps_delta[key], list):
            raise SystemExit(f"invalid apps delta structure: {key}")

    apps_index = json.loads((output_dir / manifest["appsIndex"]).read_text(encoding="utf-8"))
    if (
        apps_index.get("schemaVersion") != manifest["schemaVersion"]
        or apps_index.get("datasetVersion") != manifest["datasetVersion"]
        or apps_index.get("channel") != manifest["channel"]
        or apps_delta.get("schemaVersion") != manifest["schemaVersion"]
        or apps_delta.get("toVersion") != manifest["datasetVersion"]
        or apps_delta.get("channel") != manifest["channel"]
    ):
        raise SystemExit("mismatched library index or delta contract")
    # Only validate per-app packages for apps that were actually (re)built
    # in this publish run.  Unchanged apps keep their existing packages on R2.
    validate_set = changed_app_names if changed_app_names is not None else {e["app"] for e in apps_index.get("apps", [])}

    with ZipFile(output_dir / manifest["fullPackage"]) as full_archive:
        validate_app_archives(output_dir, apps_index, validate_set, full_archive)


def validate_app_archives(output_dir: Path, apps_index: dict, validate_set: set[str], full_archive: ZipFile) -> None:
    for entry in apps_index.get("apps", []):
        if entry.get("app") not in validate_set:
            continue
        package = entry.get("package") or {}
        checksum = entry.get("checksum") or {}
        for path in (package.get("latest"), checksum.get("latest")):
            if not path or not (output_dir / path).exists():
                raise SystemExit(f"missing app package artifact: {entry.get('app')} -> {path}")
        app = entry["app"]
        package_path = output_dir / package["latest"]
        validate_file_checksum(package_path, output_dir / checksum["latest"])
        with ZipFile(package_path) as archive:
            files = archive_fingerprints(archive, f"{app}/")
            if len(files) != sum(not member.is_dir() for member in archive.infolist()):
                raise SystemExit(f"invalid library app archive root: {app}")
        if not files or files != archive_fingerprints(full_archive, f"{PACKAGE_ROOT_NAME}/apps/{app}/"):
            raise SystemExit(f"mismatched full and per-app library packages: {app}")


def validate_appstore_artifacts(appstore_dir: Path) -> None:
    required_paths = (
        appstore_dir / "catalog" / "manifest.json",
        appstore_dir / "library" / "manifest.json",
        appstore_dir / "manifests" / "appstore-manifest.json",
    )
    for path in required_paths:
        if not path.exists():
            raise SystemExit(f"missing appstore artifact: {path}")
        checksum = path.with_name(f"{path.name}.sha256")
        if not checksum.is_file():
            raise SystemExit(f"missing appstore manifest checksum: {checksum}")
    root = load_json(required_paths[2])
    contracts = load_contracts()
    if root.get("schemaVersion") != contracts["schemaVersion"] or "minWebsoft9Version" in root:
        raise SystemExit("invalid root Appstore contract")
    for component in ("catalog", "library"):
        manifest = load_json(appstore_dir / component / "manifest.json")
        reference = root.get(component, {})
        if (
            reference.get("manifest") != f"{component}/manifest.json"
            or reference.get("schemaVersion") != contracts[component]["schemaVersion"]
            or manifest.get("schemaVersion") != reference.get("schemaVersion")
            or manifest.get("datasetVersion") != reference.get("datasetVersion")
            or (component == "library" and manifest.get("channel") != root.get("channel"))
        ):
            raise SystemExit(f"mismatched Appstore component: {component}")
    if root.get("datasetVersion") != _hash_content(
        json.dumps(contracts, sort_keys=True),
        root["catalog"]["datasetVersion"], root["library"]["datasetVersion"],
    ):
        raise SystemExit("mismatched Appstore combination fingerprint")


def build_output_paths(base_output_dir: Path, channel: str) -> tuple[Path, Path]:
    legacy_library_dir = base_output_dir / "legacy" / channel / "library"
    v2_appstore_dir = base_output_dir / "appstore" / channel
    return legacy_library_dir, v2_appstore_dir


def build_legacy_library_artifacts(output_dir: Path, package_name: str, packaged_library_json: dict) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp_dir_name:
        tmp_dir = Path(tmp_dir_name)
        package_dir = tmp_dir / PACKAGE_ROOT_NAME
        copy_package_contents(package_dir, packaged_library_json)
        create_zip_from_directory(package_dir, output_dir / package_name)

    checksum_names = {
        "libraryPackage": write_checksum_file(output_dir / package_name),
    }
    checksum_names.update(copy_legacy_metadata(output_dir, packaged_library_json))

    if package_name == "library-latest.zip":
        versioned_name = f"library-{packaged_library_json['Version']}.zip"
        shutil.copy2(output_dir / package_name, output_dir / versioned_name)
        checksum_names["libraryPackageVersioned"] = write_checksum_file(output_dir / versioned_name)
        checksum_names["libraryPackageLatest"] = checksum_names.pop("libraryPackage")

    return {
        "outputDir": str(output_dir),
        "libraryPackage": package_name,
        "version": packaged_library_json["Version"],
        "checksum": checksum_names,
    }


def build_legacy_media_artifacts(output_dir: Path, catalog_source_dir: Path, channel: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_name = "media-dev.zip" if channel == "dev" else "media-latest.zip"
    distribution_map = build_distribution_map()

    with tempfile.TemporaryDirectory() as tmp_dir_name:
        tmp_dir = Path(tmp_dir_name)
        media_root = tmp_dir / "media"
        json_dir = media_root / "json"
        json_dir.mkdir(parents=True, exist_ok=True)

        catalog_sources = ensure_catalog_source(catalog_source_dir)

        for file_name, source_path in catalog_sources.items():
            destination = json_dir / file_name
            if file_name.startswith("product_") and distribution_map:
                product_entries = load_json(source_path)
                write_json(destination, merge_product_distribution(product_entries, distribution_map))
            else:
                shutil.copy2(source_path, destination)

        # Include logos and screenshots if workflow downloaded them
        for asset_dir in ("logos", "screenshots"):
            src = catalog_source_dir / asset_dir
            if src.is_dir():
                shutil.copytree(src, media_root / asset_dir)

        create_zip_from_directory(media_root, output_dir / archive_name)

    checksum_name = write_checksum_file(output_dir / archive_name)
    validate_legacy_media_artifacts(output_dir, archive_name)
    return {
        "outputDir": str(output_dir),
        "archive": archive_name,
        "checksum": checksum_name,
    }


def build_catalog_artifacts(
    catalog_dir: Path,
    catalog_source_dir: Path,
    generated_at: str,
    distribution_map: dict[str, list[dict[str, object]]],
) -> dict:
    catalog_dir.mkdir(parents=True, exist_ok=True)
    catalog_sources = ensure_catalog_source(catalog_source_dir)
    catalog_checksums: dict[str, str] = {}
    for file_name, source_path in catalog_sources.items():
        destination = catalog_dir / file_name
        if file_name.startswith("product_") and distribution_map:
            product_entries = load_json(source_path)
            write_json(destination, merge_product_distribution(product_entries, distribution_map))
        else:
            shutil.copy2(source_path, destination)
        if file_name == "catalog_en.json":
            catalog_checksums["catalogEn"] = write_checksum_file(destination)
        elif file_name == "catalog_zh.json":
            catalog_checksums["catalogZh"] = write_checksum_file(destination)
        elif file_name == "product_en.json":
            catalog_checksums["productEn"] = write_checksum_file(destination)
        elif file_name == "product_zh.json":
            catalog_checksums["productZh"] = write_checksum_file(destination)

    catalog_dsv = compute_catalog_dataset_version(catalog_dir)

    # ── catalog full package ─────────────────────────────────
    catalog_full_dir = catalog_dir / "full"
    catalog_full_dir.mkdir(parents=True, exist_ok=True)
    catalog_zip_latest_name = V2_FULL_LATEST_NAME
    with tempfile.TemporaryDirectory() as tmp_dir_name:
        tmp_dir = Path(tmp_dir_name)
        for file_name in CATALOG_FILE_NAMES:
            shutil.copy2(catalog_dir / file_name, tmp_dir / file_name)
        create_zip_from_directory(tmp_dir, catalog_full_dir / catalog_zip_latest_name)
    catalog_checksums["fullPackage"] = f"full/{write_checksum_file(catalog_full_dir / catalog_zip_latest_name)}"

    catalog_manifest = build_catalog_manifest(
        catalog_dsv,
        catalog_checksums,
        generated_at,
        f"full/{catalog_zip_latest_name}",
    )
    write_json(catalog_dir / "manifest.json", catalog_manifest)
    write_checksum_file(catalog_dir / "manifest.json")
    validate_catalog_artifacts(catalog_dir, catalog_manifest)
    return catalog_manifest


def build_v2_appstore_artifacts(
    output_dir: Path,
    catalog_source_dir: Path,
    package_name: str,
    packaged_library_json: dict,
    dataset_version: str,
    from_ref: str | None,
    from_version: str,
    channel: str,
    generated_at: str,
    all_apps: bool = False,
    previous_apps_index: dict | None = None,
) -> dict:
    if packaged_library_json.get("schemaVersion") != library_schema_version():
        raise SystemExit("mismatched packaged library contract")
    catalog_manifest = build_catalog_artifacts(
        output_dir / "catalog", catalog_source_dir, generated_at, build_distribution_map(),
    )
    catalog_dsv = catalog_manifest["datasetVersion"]
    library_dir = output_dir / "library"
    manifests_dir = output_dir / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)
    if channel == "dev":
        write_json(output_dir / "apps-verson.json", build_apps_version_summary())

    full_dir = library_dir / "full"
    apps_packages_dir = library_dir / "apps"
    full_dir.mkdir(parents=True, exist_ok=True)
    apps_packages_dir.mkdir(parents=True, exist_ok=True)

    # ── library – compute index & delta BEFORE per-app zips ──
    app_updated_at = build_app_updated_at_map()
    apps_index, library_dsv = build_apps_index_with_version(channel, generated_at, app_updated_at)
    if previous_apps_index is not None and previous_apps_index["schemaVersion"] != apps_index["schemaVersion"]:
        previous_apps_index = None
    shared_metadata = apps_index["metadata"]
    dictionary_entry = shared_metadata["databaseTypes"]
    dictionary_output = library_dir / dictionary_entry["path"]
    dictionary_output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / DATABASE_TYPES_PATH, dictionary_output)
    write_checksum_file(dictionary_output)

    secret_rules_entry = shared_metadata["secretRules"]
    secret_rules_output = library_dir / secret_rules_entry["path"]
    secret_rules_output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / SECRET_RULES_PATH, secret_rules_output)
    write_checksum_file(secret_rules_output)
    access_types_entry = shared_metadata["accessTypes"]
    access_types_output = library_dir / access_types_entry["path"]
    access_types_output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / ACCESS_TYPES_PATH, access_types_output)
    write_checksum_file(access_types_output)
    full_latest_name = V2_FULL_LATEST_NAME

    with tempfile.TemporaryDirectory() as tmp_dir_name:
        tmp_dir = Path(tmp_dir_name)
        package_dir = tmp_dir / PACKAGE_ROOT_NAME
        copy_package_contents(package_dir, packaged_library_json)
        create_zip_from_directory(package_dir, full_dir / full_latest_name)

    apps_delta = build_apps_delta(
        apps_index=apps_index,
        from_ref=from_ref if previous_apps_index is not None else None,
        from_version=resolve_from_version(previous_apps_index),
        to_version=library_dsv,
        channel=channel,
        generated_at=generated_at,
        previous_apps_index=previous_apps_index,
    )

    apps_index_name = f"apps-index-{library_dsv}.json"
    apps_delta_name = f"apps-delta-{apps_delta['fromVersion']}-to-{library_dsv}.json"

    # Determine which apps actually need (re)built packages.
    # --all-apps (first-publish seed) or from_ref=None both mean "build everything".
    if all_apps or previous_apps_index is None:
        changed_app_names: set[str] = {entry["app"] for entry in apps_index["apps"]}
    else:
        changed_app_names = set(apps_delta.get("addedApps", [])) | set(apps_delta.get("changedApps", []))

    # ── library – per-app packages (only for changed apps) ───
    for app_dir in sorted(path for path in APPS_DIR.iterdir() if path.is_dir()):
        app_name = app_dir.name
        if app_name not in changed_app_names:
            continue

        app_output_dir = apps_packages_dir / app_name
        app_output_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory() as tmp_dir_name:
            tmp_dir = Path(tmp_dir_name)
            app_package_root = tmp_dir / app_name
            copy_app_package(app_dir, app_package_root)
            create_zip_from_directory(app_package_root, app_output_dir / APP_PACKAGE_NAME)

        write_checksum_file(app_output_dir / APP_PACKAGE_NAME)

    # ── library – write index, delta, manifest ───────────────
    write_json(library_dir / apps_index_name, apps_index)
    write_json(library_dir / apps_delta_name, apps_delta)

    library_checksums = {
        "fullPackage": f"full/{write_checksum_file(full_dir / full_latest_name)}",
        "appsIndex": write_checksum_file(library_dir / apps_index_name),
        "appsDelta": write_checksum_file(library_dir / apps_delta_name),
        "databaseTypes": f"{dictionary_entry['path']}.sha256",
        "secretRules": f"{secret_rules_entry['path']}.sha256",
        "accessTypes": f"{access_types_entry['path']}.sha256",
    }

    library_manifest = build_library_manifest(
        dataset_version=library_dsv,
        channel=channel,
        full_package_names=f"full/{full_latest_name}",
        apps_index_name=apps_index_name,
        apps_delta_name=apps_delta_name,
        checksum_names=library_checksums,
        generated_at=generated_at,
        shared_metadata=shared_metadata,
        supports_partial_update=previous_apps_index is not None,
    )
    write_json(library_dir / "manifest.json", library_manifest)
    write_checksum_file(library_dir / "manifest.json")
    validate_library_artifacts(library_dir, library_manifest, changed_app_names)

    appstore_dsv = _hash_content(
        json.dumps(load_contracts(), sort_keys=True), catalog_dsv, library_dsv,
    )
    appstore_manifest = build_appstore_manifest(appstore_dsv, channel, generated_at, catalog_dsv, library_dsv)
    write_json(manifests_dir / "appstore-manifest.json", appstore_manifest)
    appstore_manifest_checksum = write_checksum_file(manifests_dir / "appstore-manifest.json")
    validate_appstore_artifacts(output_dir)

    return {
        "outputDir": str(output_dir),
        "catalog": {
            "manifest": "catalog/manifest.json",
            "files": list(CATALOG_FILE_NAMES),
            "checksum": catalog_manifest["checksum"],
            "datasetVersion": catalog_dsv,
        },
        "library": {
            "manifest": "library/manifest.json",
            "fullPackage": f"full/{full_latest_name}",
            "appPackagesBase": "apps/",
            "appsIndex": apps_index_name,
            "appsDelta": apps_delta_name,
            "checksum": library_checksums,
            "datasetVersion": library_dsv,
        },
        "appstore": {
            "manifest": "manifests/appstore-manifest.json",
            "checksum": appstore_manifest_checksum,
            "datasetVersion": appstore_dsv,
        },
    }


def main() -> int:
    args = parse_args()
    channel = args.channel
    packaged_library_json = build_library_metadata(channel, args.library_version)
    output_root = Path(args.output_dir).resolve()
    catalog_source_dir = Path(args.catalog_source_dir).resolve()

    now = datetime.now(timezone.utc)
    generated_at = now.isoformat().replace("+00:00", "Z")
    dataset_version = format_dataset_version(now)
    from_ref = detect_from_ref(args.from_ref)
    previous_apps_index = load_previous_apps_index(getattr(args, "previous_apps_index", None), channel)
    if previous_apps_index is not None and previous_apps_index["schemaVersion"] != library_schema_version():
        previous_apps_index = None
    from_version = resolve_from_version(previous_apps_index)
    package_name = CHANNEL_PACKAGE_NAMES[channel]

    _, v2_appstore_output_dir = build_output_paths(output_root, channel)
    v2_appstore_artifacts = build_v2_appstore_artifacts(
        output_dir=v2_appstore_output_dir,
        catalog_source_dir=catalog_source_dir,
        package_name=package_name,
        packaged_library_json=packaged_library_json,
        dataset_version=dataset_version,
        from_ref=from_ref,
        from_version=from_version,
        channel=channel,
        generated_at=generated_at,
        all_apps=args.all_apps,
        previous_apps_index=previous_apps_index,
    )

    print(
        json.dumps(
            {
                "channel": channel,
                "datasetVersion": v2_appstore_artifacts["appstore"]["datasetVersion"],
                "fromRef": from_ref,
                "fromVersion": from_version,
                "v2": v2_appstore_artifacts,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
