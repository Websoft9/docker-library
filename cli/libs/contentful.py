from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation, ROUND_CEILING

from libs import catalog
from libs.credentials import resolve_secret
from libs.package_layout import distribution_packages
from libs.repo import repo_path

CONTENTFUL_TOKEN_ENV = "CONTENTFUL_ACCESS_TOKEN"
SPACE_ID = "ffrhttfighww"
CONTENT_TYPE = "product"
CATALOG_CONTENT_TYPE = "catalog"
DEFAULT_DRAFTS_DIR = catalog.DEFAULT_CATALOG_DIR
DRAFT_FIELD_KEYS = catalog.CATALOG_FIELD_KEYS
FIELD_ALIASES = {"appStore": "app_store"}


def load_variables(app_name: str) -> dict:
    for root in ("apps", "archive/apps"):
        path = repo_path(root, app_name, "variables.json")
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"variables.json not found for app {app_name}")


def load_draft(app_name: str, drafts_dir: str) -> dict:
    return catalog.load_catalog(app_name, drafts_dir)


def _catalog_memory(value: object, app_name: str) -> int:
    error = f"{app_name}: requirements.memory must be a positive, finite number"
    try:
        memory = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(error) from exc
    if not memory.is_finite() or memory <= 0:
        raise ValueError(error)
    return int(memory.to_integral_value(rounding=ROUND_CEILING))


def build_machine_fields(variables: dict, active: bool = True) -> dict:
    requirements = variables.get("requirements") or {}
    visible = active and variables.get("scope", "public") != "internal"
    return {
        "key": variables.get("name"),
        "title": variables.get("trademark") or variables.get("name"),
        "distribution": [
            {"key": edition.get("dist"), "value": edition.get("version", [])}
            for edition in variables.get("edition", [])
            if edition.get("dist")
        ],
        "vcpu": int(requirements.get("cpu", 1)),
        "memory": _catalog_memory(requirements.get("memory", 1), variables.get("name") or "<unknown app>"),
        "storage": int(requirements.get("disk", 1)),
        "app_store": visible,
        "production": bool(variables.get("release", False)) and visible,
    }


def build_draft_fields(draft: dict) -> dict:
    return {key: draft.get(key) for key in DRAFT_FIELD_KEYS if draft.get(key) is not None}


def localized(fields: dict) -> dict:
    return {key: {"en-US": value} for key, value in fields.items() if value is not None}


def find_existing_entry(client, environment: str, app_name: str):
    try:
        entries = client.entries(SPACE_ID, environment).all(
            {"content_type": CONTENT_TYPE, "fields.key": app_name}
        )
        return entries[0] if entries else None
    except Exception:
        return None


def find_catalog_entry(client, environment: str, category_key: str):
    try:
        entries = client.entries(SPACE_ID, environment).all(
            {"content_type": CATALOG_CONTENT_TYPE, "fields.key": category_key}
        )
        return entries[0] if entries else None
    except Exception:
        return None


def build_catalog_links(client, environment: str, bindings: list[dict]) -> list[dict]:
    links = []
    missing = []
    for binding in bindings:
        child_key = binding["childKey"]
        entry = find_catalog_entry(client, environment, child_key)
        if not entry:
            missing.append(child_key)
            continue
        entry_id = (getattr(entry, "sys", None) or {}).get("id")
        if not entry_id:
            missing.append(child_key)
            continue
        links.append({"sys": {"type": "Link", "linkType": "Entry", "id": entry_id}})
    if missing:
        joined = ", ".join(sorted(set(missing)))
        raise ValueError(f"missing Contentful catalog entries for keys: {joined}")
    return links


def create_entry(client, environment: str, fields: dict):
    attributes = {"fields": fields, "content_type_id": CONTENT_TYPE}
    entry = client.entries(SPACE_ID, environment).create(attributes=attributes)
    entry.publish()
    return entry


def update_machine_fields(entry, machine_fields: dict) -> None:
    for key, value in machine_fields.items():
        if value is not None:
            entry.fields("en-US")[key] = value
    entry.save()
    entry.publish()


def update_entry_fields(entry, machine_fields: dict, draft_fields: dict, catalog_links: list[dict] | None = None) -> None:
    for key, value in {**machine_fields, **draft_fields}.items():
        if value is not None:
            entry.fields("en-US")[key] = value
    if catalog_links is not None:
        entry.fields("en-US")["catalog"] = catalog_links
    entry.save()
    entry.publish()


def _load_client(token: str | None = None, env_file: str | None = None):
    token = resolve_secret(CONTENTFUL_TOKEN_ENV, "contentful", token, env_file)
    if not token:
        raise FileNotFoundError(
            f"missing {CONTENTFUL_TOKEN_ENV}; set the env var, add .secrets/contentful.env, pass --env-file, or pass --token"
        )
    try:
        from contentful_management import Client
    except ImportError as error:
        raise FileNotFoundError("contentful_management is not installed; run: pip install contentful_management") from error
    return Client(token)


def sync_app(
    app_name: str,
    environment: str,
    drafts_dir: str,
    apply: bool,
    update_machine: bool,
    overwrite: bool = False,
    token: str | None = None,
    env_file: str | None = None,
) -> dict:
    """Seed one app's repo catalog fields into Contentful.

    Contentful is the catalog's source of truth. The repo file only seeds an
    entry that does not exist yet; existing entries keep their Contentful-authored
    content and only get derived machine fields refreshed. Rewriting content
    fields requires ``overwrite``.
    """
    if overwrite and update_machine:
        raise ValueError("--overwrite cannot be combined with --update-machine")
    variables = load_variables(app_name)
    draft = load_draft(app_name, drafts_dir)
    app_dir = repo_path("apps", app_name)
    packages = distribution_packages(app_dir) if app_dir.is_dir() else {}
    if packages:
        children = {
            dist: json.loads((path / "variables.json").read_text(encoding="utf-8"))
            for dist, path in packages.items()
        }
        released = [edition for edition in variables["edition"] if children[edition["dist"]].get("release") is True]
        variables = {**variables, "edition": released, "release": bool(released)}
        child_fields = [build_machine_fields(children[edition["dist"]]) for edition in released]
    machine_fields = build_machine_fields(variables, active=app_dir.exists())
    if packages:
        for field in ("vcpu", "memory", "storage"):
            if child_fields:
                machine_fields[field] = max(fields[field] for fields in child_fields)
    draft_fields = build_draft_fields(draft)
    catalog_bindings = catalog.validate_catalog_bindings(draft, catalog.load_taxonomy()) if draft.get("catalogBindings") else []

    payload = {
        "app": app_name,
        "environment": environment,
        "dry_run": not apply,
        "overwrite": overwrite,
        "machine_fields": machine_fields,
        "draft_fields": draft_fields,
        "catalog_bindings": catalog_bindings,
    }
    if not apply:
        try:
            client = _load_client(token, env_file)
        except FileNotFoundError:
            client = None
        if client is None:
            payload["action"] = "create"
            payload["exists_unknown"] = True
            payload["note"] = "missing access token: entry existence was not checked"
        else:
            existing = find_existing_entry(client, environment, app_name)
            if existing:
                payload["action"] = "update" if overwrite else "update-machine"
                if packages:
                    payload["machine_fields"] = {"distribution": machine_fields["distribution"]}
            else:
                payload["action"] = "create"
            payload["exists"] = bool(existing)
        return payload

    client = _load_client(token, env_file)
    existing = find_existing_entry(client, environment, app_name)
    if existing:
        if packages:
            machine_fields = {"distribution": machine_fields["distribution"]}
            payload["machine_fields"] = machine_fields
        if overwrite:
            catalog_links = build_catalog_links(client, environment, catalog_bindings) if catalog_bindings else None
            update_entry_fields(existing, machine_fields, draft_fields, catalog_links)
            payload["action"] = "updated"
        else:
            update_machine_fields(existing, machine_fields)
            payload["action"] = "update-machine"
        payload["dry_run"] = False
        return payload

    catalog_links = build_catalog_links(client, environment, catalog_bindings) if catalog_bindings else None
    fields = localized({**machine_fields, **draft_fields})
    if catalog_links is not None:
        fields["catalog"] = {"en-US": catalog_links}
    create_entry(client, environment, fields)
    payload["action"] = "created"
    payload["dry_run"] = False
    payload["fields"] = sorted(fields)
    return payload


def update_fields(
    app_name: str,
    environment: str,
    fields: dict,
    apply: bool,
    token: str | None = None,
    env_file: str | None = None,
) -> dict:
    fields = {FIELD_ALIASES.get(key, key): value for key, value in fields.items()}
    payload = {
        "app": app_name,
        "environment": environment,
        "dry_run": not apply,
        "fields": {key: value for key, value in fields.items() if value is not None},
    }
    if not apply:
        payload["action"] = "update"
        return payload

    client = _load_client(token, env_file)
    existing = find_existing_entry(client, environment, app_name)
    if not existing:
        payload["action"] = "not-found"
        payload["dry_run"] = False
        return payload

    for key, value in fields.items():
        if value is not None:
            existing.fields("en-US")[key] = value
    existing.save()
    existing.publish()
    payload["action"] = "updated"
    payload["dry_run"] = False
    return payload
