from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import re
import secrets as csprng
import shutil
import string
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import jsonschema
import yaml
from dotenv import dotenv_values

from libs.access import CONTROL_RE, CREDENTIAL_FIELDS, KIND_ORDER, URL_SCHEMES, load_access_types, safe_access_path
from libs.repo import repo_path


ALPHANUM = string.ascii_letters + string.digits
INSTANCE_ID_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PORT_VAR_RE = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")
W9_ANY_RE = re.compile(r"\bW9_[A-Za-z0-9_]*\b")
PLACEHOLDER_RE = re.compile(r"(?<!\$)\{([^{}]+)\}")
COMPOSE_VARIABLE_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
SERVICE_REF_RE = re.compile(r"^service\.([a-zA-Z0-9._-]+)$")
ZOMBIE_SRC_NAMES = frozenset({"get_version.sh", "filelist", "after_up.sh", "encrypt.sh", "READEME.md"})
PORT_BINDING_SLOTS = frozenset({"url", "host", "port"})
DB_BINDING_SLOTS = frozenset({"host", "port", "database", "user", "password", "url"})


def is_services_variables(variables: dict) -> bool:
    return isinstance(variables, dict) and "services" in variables


def service_profile_enabled(service: dict, env: dict[str, str]) -> bool:
    configured = {profile.strip() for profile in env.get("COMPOSE_PROFILES", "").split(",")}
    required = service.get("profiles") or []
    return not required or "*" in configured or bool(configured.intersection(required))


def load_schema() -> dict:
    return json.loads(repo_path("metadata", "variables.schema.json").read_text(encoding="utf-8"))


def load_database_types(schema: dict | None = None) -> dict[str, dict]:
    schema = schema or load_schema()
    db_path = repo_path("metadata", "database-types.json")
    data = json.loads(db_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/databaseTypes"}).validate(data)
    return data


def load_secret_rules(schema: dict | None = None) -> dict[str, dict]:
    schema = schema or load_schema()
    rules_path = repo_path("metadata", "secret-rules.json")
    data = json.loads(rules_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/secretRules"}).validate(data)
    return data


def _parse_env_lines(text: str) -> tuple[list[str], dict[str, str]]:
    lines = text.splitlines()
    values: dict[str, str] = {}
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw:
            continue
        key, val = raw.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        values[key] = val
    return lines, values


def _service_env_dict(service: dict) -> dict[str, str]:
    raw = service.get("environment")
    if isinstance(raw, dict):
        return {str(k): "" if v is None else str(v) for k, v in raw.items()}
    if isinstance(raw, list):
        out: dict[str, str] = {}
        for item in raw:
            if isinstance(item, str) and "=" in item:
                k, v = item.split("=", 1)
                out[k.strip()] = v
        return out
    return {}


def _all_template_env(env_map: dict[str, str], compose: dict) -> dict[str, str]:
    merged = dict(env_map)
    for svc in (compose.get("services") or {}).values():
        if isinstance(svc, dict):
            for k, v in _service_env_dict(svc).items():
                merged.setdefault(k, v)
    return merged


def _find_w9_residuals(target: Path, env_text: str, compose_text: str) -> list[str]:
    errors: list[str] = []
    env_hits = sorted({
        m
        for line in env_text.splitlines()
        if not line.lstrip().startswith("#")
        for m in W9_ANY_RE.findall(line)
    })
    if env_hits:
        errors.append(f".env: W9_* variables are prohibited in V3 packages ({', '.join(env_hits)})")

    compose_hits = sorted({
        m
        for line in compose_text.splitlines()
        if not line.lstrip().startswith("#")
        for m in W9_ANY_RE.findall(line)
    })
    if compose_hits:
        errors.append(f"docker-compose.yml: W9_* references are prohibited in V3 packages ({', '.join(compose_hits)})")

    for line in compose_text.splitlines():
        if not line.lstrip().startswith("#") and "${DEPLOY_TIME}" in line:
            errors.append("docker-compose.yml: ${DEPLOY_TIME} implicit suffix is prohibited in V3 packages")
            break

    src_dir = target / "src"
    if src_dir.is_dir():
        for path in sorted(src_dir.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(src_dir).parts
            if any(part in {".git", "node_modules", "hrms"} for part in rel_parts):
                continue
            rel = path.relative_to(target).as_posix()
            if path.name in ZOMBIE_SRC_NAMES:
                errors.append(f"{rel}: unreferenced legacy file must be removed")
                continue
            if path.name == "README.md":
                try:
                    readme_body = path.read_text(encoding="utf-8").strip()
                except (OSError, UnicodeError):
                    readme_body = ""
                if "This folder includes files mount to container and used by Websoft9" in readme_body:
                    errors.append(f"{rel}: unreferenced placeholder README.md must be removed")
                continue
            if path.suffix.lower() == ".md":
                continue
            try:
                src_lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeError):
                continue
            hits = sorted({
                m
                for line in src_lines
                if not line.lstrip().startswith(("#", "//"))
                for m in W9_ANY_RE.findall(line)
            })
            if hits:
                errors.append(f"{rel}: W9_* references are prohibited in V3 packages ({', '.join(hits)})")
    return errors


def _extract_placeholders(template: str) -> tuple[list[str], bool]:
    tokens = PLACEHOLDER_RE.findall(template)
    stripped = COMPOSE_VARIABLE_RE.sub("", PLACEHOLDER_RE.sub("", template))
    malformed = "{" in stripped or "}" in stripped
    return tokens, malformed


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padded = segment + "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _resign_hs256_jwt(template_jwt: str, signing_key: str) -> str:
    parts = template_jwt.strip().split(".")
    if len(parts) != 3 or any(not p for p in parts):
        header = {"alg": "HS256", "typ": "JWT"}
        now = int(time.time())
        payload = {"iat": now, "exp": now + 315360000}
    else:
        header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
        now = int(time.time())
        if "iat" in payload and "exp" in payload:
            ttl = max(int(payload["exp"]) - int(payload["iat"]), 31536000)
            payload["iat"] = now
            payload["exp"] = now + ttl
        header["alg"] = "HS256"
    h_seg = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    sig = hmac.new(signing_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url_encode(sig)}"


def generate_secret_value(
    generator: str,
    rules: dict[str, dict],
    *,
    source_value: str | None = None,
    existing_template: str | None = None,
    length: int | None = None,
    num_bytes: int | None = None,
    prefix: str | None = None,
) -> str:
    spec = rules[generator]
    kind = spec["type"]
    pfx = prefix or ""
    if kind == "random":
        target_len = length or int(spec["length"])
        return pfx + "".join(csprng.choice(ALPHANUM) for _ in range(target_len))
    if kind == "random_bytes":
        nbytes = num_bytes or int(spec["bytes"])
        raw = csprng.token_bytes(nbytes)
        enc = spec["encoding"]
        if enc == "hex":
            return pfx + raw.hex()
        if enc in ("base64", "base64url"):
            encoded = (
                base64.b64encode(raw) if enc == "base64" else base64.urlsafe_b64encode(raw)
            ).decode("ascii")
            if spec.get("padding") is False:
                encoded = encoded.rstrip("=")
            return pfx + encoded
        raise ValueError(f"Unsupported encoding: {enc}")
    if kind == "hash":
        if source_value is None:
            raise ValueError(f"{generator} generator requires source_value")
        return hashlib.sha256(source_value.encode("utf-8")).hexdigest()
    if kind == "jwt":
        if source_value is None:
            raise ValueError("jwt generator requires source_value")
        return _resign_hs256_jwt(existing_template or "", source_value)
    raise ValueError(f"Unsupported secret rule type: {kind}")


def validate_services_app(target: Path, *, version: str | None = None) -> dict:
    from libs.package_layout import package_app_name

    errors: list[str] = []
    warnings: list[str] = []
    access_entries: list[dict] = []
    secret_fields: list[str] = []
    parameter_fields: list[str] = []

    variables_path = target / "variables.json"

    try:
        variables = json.loads(variables_path.read_text(encoding="utf-8"))
        if not isinstance(variables, dict):
            raise ValueError("variables.json must be a JSON object")
    except (OSError, ValueError) as exc:
        return {"ok": False, "errors": [f"variables.json: {exc}"], "warnings": [], "access_entries": [], "secret_fields": [], "parameter_fields": []}

    package_dir = target if version is None else version_layout_dir(target, variables, version)
    compose_path = package_dir / "docker-compose.yml"
    env_path = package_dir / ".env"

    try:
        schema = load_schema()
        if version is not None and version_services(variables, version) is not None:
            variables["services"] = effective_services(target, variables, version, schema=schema)
        validator = jsonschema.Draft202012Validator(schema)
        for err in sorted(validator.iter_errors(variables), key=lambda e: list(e.path)):
            loc = "/".join(str(p) for p in err.path) or "<root>"
            errors.append(f"variables.json/{loc}: {err.message}")
        access_dict = load_access_types(schema)
        db_types = load_database_types(schema)
        secret_rules = load_secret_rules(schema)
        if not errors:
            errors.extend(validate_version_dirs(target, variables))
    except (OSError, ValueError, KeyError, jsonschema.ValidationError, jsonschema.SchemaError) as exc:
        return {"ok": False, "errors": [f"metadata schema/dictionary error: {exc}"], "warnings": [], "access_entries": [], "secret_fields": [], "parameter_fields": []}

    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings, "access_entries": [], "secret_fields": [], "parameter_fields": []}

    expected_name = package_app_name(target)
    if variables.get("name") != expected_name:
        errors.append(f"variables.json/name: expected {expected_name!r}, got {variables.get('name')!r}")

    env_text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    compose_text = compose_path.read_text(encoding="utf-8") if compose_path.exists() else ""
    try:
        compose = yaml.safe_load(compose_text) or {} if compose_path.exists() else {}
        compose_services = compose.get("services") or {}
        if not isinstance(compose_services, dict):
            raise ValueError("services must be a mapping")
    except (ValueError, yaml.YAMLError) as exc:
        return {"ok": False, "errors": [f"docker-compose.yml: {exc}"], "warnings": [], "access_entries": [], "secret_fields": [], "parameter_fields": []}

    _, env_map = _parse_env_lines(env_text)
    all_env = _all_template_env(env_map, compose)

    errors.extend(_find_w9_residuals(package_dir, env_text, compose_text))

    declared_services: dict[str, dict] = variables.get("services") or {}
    missing_in_json = sorted(set(compose_services) - set(declared_services))
    extra_in_json = sorted(set(declared_services) - set(compose_services))
    if missing_in_json:
        errors.append(f"services: missing Compose services in variables.json ({', '.join(missing_in_json)})")
    if extra_in_json:
        errors.append(f"services: declared services do not exist in docker-compose.yml ({', '.join(extra_in_json)})")

    edition_versions = [
        str(v)
        for ed in variables.get("edition", [])
        for v in ed.get("version", [])
    ]
    if version is not None:
        current_dir = version_layout_dir(target, variables, version)
        edition_versions = [
            v for v in edition_versions if version_layout_dir(target, variables, v) == current_dir
        ] or [version]
    if not edition_versions:
        errors.append("edition: at least one version is required")

    from libs.access import _service_ports

    seen_port_keys: set[tuple[str, int, str]] = set()
    seen_port_bound_vars: set[str] = set()
    seen_secrets: dict[str, dict] = {}
    roles_dict = access_dict["roles"]
    schemes_dict = access_dict["schemes"]

    for svc_name, svc_spec in declared_services.items():
        c_svc = compose_services.get(svc_name)
        if not isinstance(c_svc, dict):
            continue

        scope = svc_spec["scope"]
        providers = svc_spec.get("providers") or []
        internal_providers = [p for p in providers if p["type"] == "internal"]
        external_providers = [p for p in providers if p["type"] == "external"]

        if scope == "internal":
            for p_idx, port_item in enumerate(svc_spec.get("ports") or []):
                p_prefix = f"services/{svc_name}/ports/{p_idx}"
                if port_item.get("public"):
                    errors.append(f"{p_prefix}: internal service ports must declare public false")
                if port_item.get("requireDomain") or port_item.get("requireHttps"):
                    errors.append(f"{p_prefix}: internal service ports cannot require a domain or HTTPS")

        if len(internal_providers) > 1:
            errors.append(f"services/{svc_name}/providers: at most one internal provider is allowed per service")
        if len(external_providers) > 1:
            errors.append(f"services/{svc_name}/providers: at most one external provider is allowed per service")
        if scope == "none" and internal_providers:
            errors.append(f"services/{svc_name}: database service with internal provider cannot have scope 'none'")

        for p in providers:
            drivers = [p["driver"]] if p["type"] == "internal" else p["drivers"]
            for drv in drivers:
                if drv not in db_types:
                    errors.append(f"services/{svc_name}/providers: unknown database driver {drv!r}")

        # Version mapping check
        img_spec = svc_spec.get("image")
        if img_spec:
            c_img = c_svc.get("image")
            if not isinstance(c_img, str) or ":" not in c_img:
                errors.append(f"services/{svc_name}/image: Compose service must have an explicit image:tag")
            else:
                _, current_tag = c_img.rsplit(":", 1)
                tmpl = img_spec.get("template") or "{version}"
                if "{version}" not in tmpl:
                    errors.append(f"services/{svc_name}/image/template: must contain '{{version}}'")
                else:
                    expected_tags = {tmpl.replace("{version}", v) for v in edition_versions}
                    if current_tag not in expected_tags and current_tag not in {"latest", "main", "stable"}:
                        errors.append(
                            f"services/{svc_name}/image: Compose tag {current_tag!r} does not match edition versions {sorted(expected_tags)}"
                        )

        if "versionEnv" in svc_spec:
            venv = svc_spec["versionEnv"]
            if venv not in all_env:
                errors.append(f"services/{svc_name}/versionEnv: {venv!r} not found in .env or service environment")

        # Profile alignment
        c_profiles = c_svc.get("profiles") or []
        if "profile" in svc_spec and c_profiles and svc_spec["profile"] not in c_profiles:
            errors.append(f"services/{svc_name}/profile: {svc_spec['profile']!r} does not match Compose profiles {c_profiles}")

        # Ports & endpoints validation
        resolved_ports, _, _ = _service_ports(c_svc, all_env)
        for p_idx, port_item in enumerate(svc_spec.get("ports") or []):
            p_prefix = f"services/{svc_name}/ports/{p_idx}"
            protocol = port_item.get("protocol", "tcp")
            raw_port = port_item["port"]
            if isinstance(raw_port, str):
                var_name = PORT_VAR_RE.match(raw_port).group(1)
                raw_val = all_env.get(var_name, "").strip()
                if not raw_val.isdigit() or not (1 <= int(raw_val) <= 65535):
                    errors.append(f"{p_prefix}/port: variable {var_name} must have a valid port default in .env")
                    continue
                c_port = int(raw_val)
            else:
                c_port = int(raw_port)

            key = (svc_name, c_port, protocol)
            if key in seen_port_keys:
                errors.append(f"{p_prefix}: duplicate port declaration {svc_name}:{c_port}/{protocol}")
            seen_port_keys.add(key)

            if (c_port, protocol) not in resolved_ports and not internal_providers and scope != "internal":
                errors.append(f"{p_prefix}: {svc_name} has no listener evidence for {c_port}/{protocol} in Compose ports/expose")

            endpoints = port_item.get("endpoints") or []
            has_url_ep = any(ep.get("scheme") in URL_SCHEMES for ep in endpoints)
            if (port_item.get("requireDomain") or port_item.get("requireHttps")) and not has_url_ep:
                errors.append(f"{p_prefix}: requireDomain/requireHttps require an HTTP(S) or WS(S) endpoint")

            for b_idx, binding in enumerate(port_item.get("bindings") or []):
                b_name = binding["name"]
                if b_name in seen_port_bound_vars:
                    errors.append(f"{p_prefix}/bindings/{b_idx}: variable {b_name!r} bound more than once across ports")
                seen_port_bound_vars.add(b_name)
                if b_name not in all_env:
                    errors.append(f"{p_prefix}/bindings/{b_idx}: variable {b_name!r} not present in .env or service environment")
                tokens, malformed = _extract_placeholders(binding["value"])
                if malformed or not tokens or any(t not in PORT_BINDING_SLOTS for t in tokens):
                    errors.append(f"{p_prefix}/bindings/{b_idx}: port binding value must use {{url}}, {{host}}, or {{port}}")
                if "url" in tokens and not has_url_ep:
                    errors.append(f"{p_prefix}/bindings/{b_idx}: {{url}} binding requires an HTTP(S) or WS(S) endpoint")

            seen_eps: set = set()
            for e_idx, ep in enumerate(endpoints):
                e_prefix = f"{p_prefix}/endpoints/{e_idx}"
                scheme = ep["scheme"]
                roles = ep["roles"]
                if scheme not in schemes_dict:
                    errors.append(f"{e_prefix}/scheme: unknown scheme {scheme!r}")
                    continue
                scheme_meta = schemes_dict[scheme]
                unknown_roles = [r for r in roles if r not in roles_dict]
                if unknown_roles:
                    errors.append(f"{e_prefix}/roles: unknown role(s) {unknown_roles}")
                else:
                    if [KIND_ORDER[roles_dict[r]["kind"]] for r in roles] != sorted(KIND_ORDER[roles_dict[r]["kind"]] for r in roles):
                        errors.append(f"{e_prefix}/roles: order must follow ui -> api -> infra")
                    for r in roles:
                        if scheme not in roles_dict[r]["schemes"]:
                            errors.append(f"{e_prefix}: role {r!r} does not allow scheme {scheme!r}")

                if not scheme_meta["allowPathQuery"] and ("path" in ep or "query" in ep):
                    errors.append(f"{e_prefix}: scheme {scheme!r} does not allow path or query")
                path_val = ep.get("path", "/")
                if "path" in ep and not safe_access_path(path_val):
                    errors.append(f"{e_prefix}/path: unsafe or invalid URL path {path_val!r}")
                query_val = ep.get("query") or {}
                for qk, qv in query_val.items():
                    if qk.lower() in CREDENTIAL_FIELDS or CONTROL_RE.search(qk) or CONTROL_RE.search(qv):
                        errors.append(f"{e_prefix}/query: unsafe or credential query parameter {qk!r}")

                ep_sig = (scheme, path_val if scheme_meta["allowPathQuery"] else None, tuple(sorted(query_val.items())))
                if ep_sig in seen_eps:
                    errors.append(f"{e_prefix}: duplicate endpoint target in port {c_port}/{protocol}")
                seen_eps.add(ep_sig)

                for c_idx, cred in enumerate(ep.get("credentials") or []):
                    c_prefix = f"{e_prefix}/credentials/{c_idx}"
                    needs_note = False
                    for slot in ("username", "password", "token"):
                        src_obj = cred.get(slot)
                        if not src_obj:
                            continue
                        if src_obj["source"] == "env" and src_obj["value"] not in all_env:
                            errors.append(f"{c_prefix}/{slot}: env {src_obj['value']!r} not found in template")
                        if src_obj["source"] in {"log", "file"}:
                            needs_note = True
                    if needs_note and not (cred.get("note") or ep.get("note")):
                        errors.append(f"{c_prefix}: runtime log/file credential requires a note")

            kinds = sorted(
                {roles_dict[r]["kind"] for ep in endpoints for r in ep.get("roles", []) if r in roles_dict},
                key=KIND_ORDER.get,
            )
            access_entries.append({
                "service": svc_name,
                "container_port": c_port,
                "protocol": protocol,
                "public": port_item["public"],
                "usage": port_item["usage"],
                "kinds": kinds,
                "endpoints": endpoints,
            })

        # Service-level bindings validation
        for b_idx, binding in enumerate(svc_spec.get("bindings") or []):
            b_prefix = f"services/{svc_name}/bindings/{b_idx}"
            tokens, malformed = _extract_placeholders(binding["value"])
            if malformed or not tokens:
                errors.append(f"{b_prefix}: malformed or empty placeholder expression {binding['value']!r}")
                continue
            for tok in tokens:
                if tok in DB_BINDING_SLOTS:
                    if not providers:
                        errors.append(f"{b_prefix}: database placeholder {{{tok}}} used on service without providers")
                elif tok == "instanceId":
                    pass
                elif m := SERVICE_REF_RE.match(tok):
                    ref_svc = m.group(1)
                    if ref_svc not in compose_services:
                        errors.append(f"{b_prefix}: referenced service {ref_svc!r} does not exist in docker-compose.yml")
                else:
                    errors.append(f"{b_prefix}: unknown placeholder {{{tok}}}")

        # Secrets validation
        for s_idx, sec in enumerate(svc_spec.get("secrets") or []):
            s_prefix = f"services/{svc_name}/secrets/{s_idx}"
            s_name = sec["name"]
            if s_name in seen_secrets:
                errors.append(f"{s_prefix}: duplicate secret declaration {s_name!r}")
            seen_secrets[s_name] = sec
            secret_fields.append(s_name)
            if s_name not in all_env:
                errors.append(f"{s_prefix}: secret {s_name!r} must have a default template value in .env or service environment")
            elif not all_env[s_name].strip():
                errors.append(f"{s_prefix}: secret {s_name!r} default template value must not be empty")
            if sec["generator"] not in secret_rules:
                errors.append(f"{s_prefix}: unknown generator {sec['generator']!r}")
            spec = secret_rules.get(sec["generator"])
            if isinstance(spec, dict) and spec.get("padding") is False and all_env.get(s_name, "").strip():
                from libs.secret_audit import template_issue

                issue = template_issue(all_env[s_name].strip(), sec["generator"], secret_rules)
                if issue:
                    errors.append(f"{s_prefix}: {issue}")

        # Parameters validation
        for param_idx, param in enumerate(svc_spec.get("parameters") or []):
            p_name = param["name"]
            parameter_fields.append(p_name)
            if p_name not in all_env:
                errors.append(f"services/{svc_name}/parameters/{param_idx}: parameter {p_name!r} must exist in .env or service environment")

    # Cross-check derived secrets (from)
    for s_name, sec in seen_secrets.items():
        if "from" in sec:
            src_var = sec["from"]
            if src_var == s_name:
                errors.append(f"secrets/{s_name}: cannot derive from itself")
            elif src_var not in seen_secrets and src_var not in all_env:
                errors.append(f"secrets/{s_name}: source variable {src_var!r} does not exist")
            elif src_var in seen_secrets and "from" in seen_secrets[src_var]:
                errors.append(f"secrets/{s_name}: chained derived secrets are not allowed ({src_var!r})")
        if sec["generator"] == "jwt" and s_name in all_env:
            parts = all_env[s_name].strip().split(".")
            if len(parts) != 3 or any(not p for p in parts):
                errors.append(f"secrets/{s_name}: jwt secret requires a valid 3-segment JWT template in .env")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "access_entries": access_entries,
        "secret_fields": secret_fields,
        "parameter_fields": parameter_fields,
    }


def _deep_merge_compose(base: dict, override: dict) -> dict:
    merged = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge_compose(merged[k], v)
        else:
            merged[k] = copy.deepcopy(v)
    return merged


def _format_host_for_url(host: str) -> str:
    if ":" in host and not (host.startswith("[") and host.endswith("]")):
        return f"[{host}]"
    return host


def _update_service_env_var(service: dict, key: str, value: str) -> bool:
    raw = service.get("environment")
    if isinstance(raw, dict):
        if key in raw:
            raw[key] = value
            return True
        return False
    if isinstance(raw, list):
        updated = False
        for i, item in enumerate(raw):
            if isinstance(item, str) and (item.startswith(f"{key}=") or item == key):
                raw[i] = f"{key}={value}"
                updated = True
        return updated
    return False


def _render_env_text(original_text: str, updates: dict[str, str], uncomment_keys: set[str] | None = None) -> str:
    uncomment_keys = uncomment_keys or set()
    lines = original_text.splitlines()
    applied: set[str] = set()
    out_lines: list[str] = []

    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("#"):
            body = stripped.lstrip("#").strip()
            if "=" in body:
                k, _ = body.split("=", 1)
                k = k.strip()
                if k in updates and k in uncomment_keys and k not in applied:
                    out_lines.append(f"{k}={updates[k]}")
                    applied.add(k)
                    continue
            out_lines.append(line)
            continue
        if "=" in line:
            k, orig_rhs = line.split("=", 1)
            k_clean = k.strip()
            if k_clean in updates:
                new_val = updates[k_clean]
                raw_rhs = orig_rhs.strip()
                if len(raw_rhs) >= 2 and raw_rhs[0] == raw_rhs[-1] and raw_rhs[0] in ('"', "'") and raw_rhs[0] not in new_val:
                    q = raw_rhs[0]
                    out_lines.append(f"{k_clean}={q}{new_val}{q}")
                else:
                    out_lines.append(f"{k_clean}={new_val}")
                applied.add(k_clean)
                continue
        out_lines.append(line)

    remaining = [k for k in updates if k not in applied]
    if remaining:
        if out_lines and out_lines[-1].strip() != "":
            out_lines.append("")
        for k in remaining:
            out_lines.append(f"{k}={updates[k]}")

    return "\n".join(out_lines) + ("\n" if out_lines or original_text.endswith("\n") else "")


def _named_volume_of(entry) -> str | None:
    if isinstance(entry, dict):
        if entry.get("type") == "volume" and entry.get("source"):
            return str(entry["source"])
        return None
    if isinstance(entry, str) and ":" in entry:
        src = entry.split(":", 1)[0].strip()
        if src and not src.startswith((".", "/", "~", "$")):
            return src
    return None


def _service_networks_of(service: dict) -> set[str]:
    nets = service.get("networks")
    if isinstance(nets, list):
        return {str(n) for n in nets}
    if isinstance(nets, dict):
        return {str(n) for n in nets.keys()}
    return set()


def declared_versions(variables: dict) -> list[str]:
    return [str(tag) for edition in variables.get("edition", []) for tag in edition.get("version", [])]


def default_version(variables: dict) -> str | None:
    versions = declared_versions(variables)
    return versions[0] if versions else None


def version_services(variables: dict, version: str) -> dict | None:
    """Return the `versionServices` declaration for `version`, if any."""
    declared = variables.get("versionServices") or {}
    entry = declared.get(version) if isinstance(declared, dict) else None
    return entry if isinstance(entry, dict) else None


def version_directory(variables: dict, version: str) -> str:
    """Return the `versions/<directory>` name used by `version`.

    A version listed in a `versionDirs` entry shares the entry's directory.
    The directory version itself resolves to the same name. Unlisted versions
    use their own name so existing `versions/<version>/` assets still apply.
    """
    entries = variables.get("versionDirs")
    if not isinstance(entries, list):
        return version
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        directory = entry.get("directory")
        versions = entry.get("versions")
        if not isinstance(directory, str) or not directory or not isinstance(versions, list):
            continue
        if version == directory or version in versions:
            return directory
    return version


def version_layout_dir(target: Path, variables: dict, version: str) -> Path:
    """Return the directory supplying Compose/env assets, or `target` for root layout."""
    candidate = target / "versions" / version_directory(variables, version)
    if any((candidate / name).is_file() for name in ("docker-compose.yml", "compose.override.yml", ".env")):
        return candidate
    return target


def validate_version_dirs(target: Path, variables: dict) -> list[str]:
    """Validate the `versionDirs` shared-layout mapping and its assets."""
    entries = variables.get("versionDirs")
    if entries is None:
        return []
    if not isinstance(entries, list) or not entries:
        return ["variables.json/versionDirs: must be a non-empty array"]
    declared = set(declared_versions(variables))
    errors: list[str] = []
    directories: set[str] = set()
    aliases: dict[str, str] = {}
    for index, entry in enumerate(entries):
        prefix = f"variables.json/versionDirs/{index}"
        if not isinstance(entry, dict):
            errors.append(f"{prefix}: must be an object")
            continue
        if set(entry) != {"directory", "versions"}:
            errors.append(f"{prefix}: must contain only directory and versions")
            continue
        directory = entry.get("directory")
        versions = entry.get("versions")
        if not isinstance(directory, str) or not directory:
            errors.append(f"{prefix}/directory: must be a non-empty string")
            continue
        if directory not in declared:
            errors.append(f"{prefix}/directory: {directory!r} is not declared in edition")
        if directory in directories:
            errors.append(f"{prefix}/directory: duplicate directory {directory!r}")
        directories.add(directory)
        if not isinstance(versions, list) or not versions:
            errors.append(f"{prefix}/versions: must be a non-empty array")
            continue
        seen: set[str] = set()
        for version in versions:
            if not isinstance(version, str) or not version:
                errors.append(f"{prefix}/versions: every version must be a non-empty string")
                continue
            if version not in declared:
                errors.append(f"{prefix}/versions: version {version!r} is not declared in edition")
            if version == directory:
                errors.append(f"{prefix}/versions: must not include directory version {directory!r}")
            if version in seen:
                errors.append(f"{prefix}/versions: duplicate version {version!r}")
            seen.add(version)
            if version in aliases:
                errors.append(f"{prefix}/versions: version {version!r} is already mapped to directory {aliases[version]!r}")
            else:
                aliases[version] = directory
    for version, directory in aliases.items():
        if version in directories:
            errors.append(f"variables.json/versionDirs: version {version!r} is both a directory and mapped to {directory!r}")
        if directory in aliases:
            errors.append(f"variables.json/versionDirs: chained mapping for {version!r}: directory {directory!r} is also mapped")
    for directory in directories:
        version_dir = target / "versions" / directory
        group_versions = [directory] + [version for version, target_dir in aliases.items() if target_dir == directory]
        numeric_keys = []
        for version in group_versions:
            match = re.match(r"^(\d+(?:\.\d+)*)", version)
            numeric_keys.append(tuple(int(part) for part in match.group(1).split(".")) if match else None)
        numeric_group = [
            (key, version) for key, version in zip(numeric_keys, group_versions) if key is not None
        ]
        if numeric_keys[0] is not None and numeric_group:
            directory_key = numeric_keys[0]
            highest_key = max(key for key, _ in numeric_group)
            if directory_key < highest_key:
                highest_version = next(version for key, version in numeric_group if key == highest_key)
                errors.append(
                    f"variables.json/versionDirs: directory {directory!r} must be the highest version in its group "
                    f"(found {highest_version!r})"
                )
        if not (version_dir / "docker-compose.yml").is_file():
            errors.append(f"variables.json/versionDirs: directory {directory!r} requires versions/{directory}/docker-compose.yml")
            continue
        if any(version_services(variables, version) is not None for version in group_versions):
            if not (version_dir / ".env").is_file():
                errors.append(f"variables.json/versionDirs: directory {directory!r} requires versions/{directory}/.env for versionServices")
    return errors


def effective_services(target: Path, variables: dict, version: str, *, schema: dict | None = None) -> dict:
    """Resolve the service declarations that describe `version`.

    The root `services` describe the root Compose. A declared version may supply
    its own complete map in `versionServices[<version>]`; it must then ship the
    Compose and `.env` in its resolved version directory (`versionDirs` shared
    directory or `versions/<version>/`). Declarations replace the root map
    wholesale; there is no merge or fallback.
    """
    versions = declared_versions(variables)
    if versions and version not in versions:
        raise ValueError(f"Unsupported version {version!r}; allowed: {versions}")
    declared = version_services(variables, version)
    if declared is None:
        return variables["services"]
    directory = version_directory(variables, version)
    version_dir = target / "versions" / directory
    missing = [name for name in ("docker-compose.yml", ".env") if not (version_dir / name).is_file()]
    if missing:
        raise ValueError(f"versionServices[{version!r}] requires versions/{directory}/ with "
                         + " and ".join(missing))
    schema = schema or load_schema()
    try:
        jsonschema.Draft202012Validator({"$defs": schema["$defs"], **schema["properties"]["services"]}).validate(declared)
    except jsonschema.ValidationError as exc:
        raise ValueError(f"versionServices[{version!r}]: {exc.message}") from exc
    return declared


def render_instance(
    target: Path,
    *,
    instance_id: str,
    version: str | None = None,
    domain: str | None = None,
    port_domains: dict[tuple[str, int, str], str] | None = None,
    port_overrides: dict[tuple[str, int, str], int | bool] | None = None,
    external_db: dict[str, dict] | None = None,
    parameters: dict[str, str] | None = None,
    profiles: list[str] | None = None,
    existing_secrets: dict[str, str] | None = None,
    host_ip: str = "localhost",
    network_name: str | None = "websoft9",
    output_dir: Path | None = None,
) -> dict:
    """Render instance-specific docker-compose.yml and .env from a V3 app template."""
    if not INSTANCE_ID_RE.fullmatch(instance_id) or "_" in instance_id:
        raise ValueError(
            f"Invalid instance_id {instance_id!r}: must be RFC 1123 lowercase alphanumeric and hyphens only (no underscores)"
        )

    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    if not is_services_variables(variables):
        raise ValueError(f"{target.name}: render_instance requires a services-based variables.json")

    schema = load_schema()
    db_types = load_database_types(schema)
    secret_rules = load_secret_rules(schema)
    access_dict = load_access_types(schema)

    edition_versions = [
        str(v)
        for ed in variables.get("edition", [])
        for v in ed.get("version", [])
    ]
    selected_version = version or (edition_versions[0] if edition_versions else "latest")
    if edition_versions and selected_version not in edition_versions:
        raise ValueError(f"Unsupported version {selected_version!r}; allowed: {edition_versions}")

    version_dir_errors = validate_version_dirs(target, variables)
    if version_dir_errors:
        raise ValueError("; ".join(version_dir_errors))

    # 1. Load base compose & optional version-specific override / replacement
    version_dir = version_layout_dir(target, variables, selected_version)
    if (version_dir / "docker-compose.yml").is_file():
        compose = yaml.safe_load((version_dir / "docker-compose.yml").read_text(encoding="utf-8")) or {}
    else:
        compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8")) or {}
        if (version_dir / "compose.override.yml").is_file():
            override = yaml.safe_load((version_dir / "compose.override.yml").read_text(encoding="utf-8")) or {}
            compose = _deep_merge_compose(compose, override)

    env_source_path = version_dir / ".env" if (version_dir / ".env").is_file() else target / ".env"
    env_text = env_source_path.read_text(encoding="utf-8") if env_source_path.exists() else ""
    _, env_map = _parse_env_lines(env_text)
    all_env = _all_template_env(env_map, compose)

    services_spec = effective_services(target, variables, selected_version, schema=schema)
    package_dir = version_dir
    compose_services: dict[str, dict] = compose.setdefault("services", {})
    external_db = external_db or {}
    port_domains = dict(port_domains or {})
    port_overrides = dict(port_overrides or {})
    parameters = dict(parameters or {})
    persisted_secrets: dict[str, str] = dict(existing_secrets or {})

    env_file_updates: dict[str, str] = {}
    uncomment_env_keys: set[str] = set()

    # 2. Prune bundled DB services when external_db is chosen for them
    pruned_services: set[str] = set()
    pruned_volumes: set[str] = set()
    pruned_networks: set[str] = set()

    for svc_name, ext_cfg in external_db.items():
        if svc_name not in services_spec:
            raise ValueError(f"Unknown database service in external_db: {svc_name!r}")
        providers = services_spec[svc_name].get("providers") or []
        ext_prov = next((p for p in providers if p["type"] == "external"), None)
        if not ext_prov:
            raise ValueError(f"Service {svc_name!r} does not support external database providers")
        drv = ext_cfg.get("driver")
        if drv not in ext_prov["drivers"]:
            raise ValueError(f"Driver {drv!r} not allowed for {svc_name!r}; supported: {ext_prov['drivers']}")
        has_internal = any(p["type"] == "internal" for p in providers)
        if has_internal and svc_name in compose_services:
            pruned_svc_obj = compose_services.pop(svc_name)
            pruned_services.add(svc_name)
            for vol_entry in pruned_svc_obj.get("volumes") or []:
                if vname := _named_volume_of(vol_entry):
                    pruned_volumes.add(vname)
            pruned_networks.update(_service_networks_of(pruned_svc_obj))

    if pruned_services:
        still_used_volumes: set[str] = set()
        still_used_networks: set[str] = set()
        for svc_obj in compose_services.values():
            if not isinstance(svc_obj, dict):
                continue
            deps = svc_obj.get("depends_on")
            if isinstance(deps, list):
                new_deps = [d for d in deps if d not in pruned_services]
                if new_deps:
                    svc_obj["depends_on"] = new_deps
                else:
                    svc_obj.pop("depends_on", None)
            elif isinstance(deps, dict):
                for p_svc in pruned_services:
                    deps.pop(p_svc, None)
                if not deps:
                    svc_obj.pop("depends_on", None)
            for vol_entry in svc_obj.get("volumes") or []:
                if vname := _named_volume_of(vol_entry):
                    still_used_volumes.add(vname)
            still_used_networks.update(_service_networks_of(svc_obj))

        if isinstance(compose.get("volumes"), dict):
            for vname in pruned_volumes - still_used_volumes:
                compose["volumes"].pop(vname, None)
            if not compose["volumes"]:
                compose.pop("volumes", None)
        if isinstance(compose.get("networks"), dict):
            for nname in pruned_networks - still_used_networks - {"default"}:
                compose["networks"].pop(nname, None)

    # 3. Generate / reuse secrets (1st pass: DB internal passwords & primary random secrets; 2nd pass: derived secrets)
    for svc_name, svc_spec in services_spec.items():
        if svc_name in pruned_services:
            continue
        providers = svc_spec.get("providers") or []
        int_prov = next((p for p in providers if p["type"] == "internal"), None)
        if int_prov:
            drv_meta = db_types[int_prov["driver"]]
            eff_users = svc_spec["users"] if "users" in svc_spec else drv_meta["users"]
            c_svc = compose_services.get(svc_name, {})
            for u_obj in eff_users:
                pwd_src = u_obj.get("password")
                if pwd_src and pwd_src["source"] == "env":
                    pwd_var = pwd_src["value"]
                    if pwd_var not in persisted_secrets:
                        persisted_secrets[pwd_var] = generate_secret_value("password", secret_rules)
                    val = persisted_secrets[pwd_var]
                    if not _update_service_env_var(c_svc, pwd_var, val) or pwd_var in env_map:
                        if pwd_var in env_map:
                            env_file_updates[pwd_var] = val

    derived_queue: list[tuple[str, dict]] = []
    for svc_name, svc_spec in services_spec.items():
        if svc_name in pruned_services:
            continue
        for sec in svc_spec.get("secrets") or []:
            if "from" in sec:
                derived_queue.append((svc_name, sec))
                continue
            s_name = sec["name"]
            if s_name not in persisted_secrets:
                persisted_secrets[s_name] = generate_secret_value(
                    sec["generator"],
                    secret_rules,
                    existing_template=all_env.get(s_name),
                    length=sec.get("length"),
                    num_bytes=sec.get("bytes"),
                    prefix=sec.get("prefix"),
                )
            val = persisted_secrets[s_name]
            if s_name in env_map or not _update_service_env_var(compose_services.get(svc_name, {}), s_name, val):
                env_file_updates[s_name] = val
            else:
                _update_service_env_var(compose_services[svc_name], s_name, val)

    for svc_name, sec in derived_queue:
        s_name = sec["name"]
        src_var = sec["from"]
        src_val = persisted_secrets.get(src_var) or env_file_updates.get(src_var) or all_env.get(src_var, "")
        if s_name not in persisted_secrets:
            persisted_secrets[s_name] = generate_secret_value(
                sec["generator"],
                secret_rules,
                source_value=src_val,
                existing_template=all_env.get(s_name),
            )
        val = persisted_secrets[s_name]
        if s_name in env_map or not _update_service_env_var(compose_services.get(svc_name, {}), s_name, val):
            env_file_updates[s_name] = val

    # 4. Version updates, container_name & network injection
    has_networkable_service = False
    for svc_name, c_svc in compose_services.items():
        if not isinstance(c_svc, dict):
            continue
        svc_spec = services_spec.get(svc_name) or {}

        # Image version tag update
        if img_spec := svc_spec.get("image"):
            c_img = c_svc.get("image")
            if isinstance(c_img, str) and ":" in c_img:
                repo_part, _ = c_img.split("@", 1)[0].rsplit(":", 1)
                tmpl = img_spec.get("template") or "{version}"
                new_tag = tmpl.replace("{version}", selected_version)
                c_svc["image"] = f"{repo_part}:{new_tag}"

        if venv := svc_spec.get("versionEnv"):
            env_file_updates[venv] = selected_version
            _update_service_env_var(c_svc, venv, selected_version)

        c_svc["container_name"] = f"{instance_id}-{svc_name}"
        if "network_mode" not in c_svc:
            has_networkable_service = True

    if has_networkable_service and network_name is not None:
        nets = compose.setdefault("networks", {})
        if nets is None:
            nets = {}
            compose["networks"] = nets
        nets["default"] = {"name": network_name, "external": True}

    # 5. Primary domain selection & port publishing / bindings
    if domain:
        primary_key = _select_primary_domain_port(services_spec, access_dict, all_env, pruned_services)
        if primary_key and primary_key not in port_domains:
            port_domains[primary_key] = domain

    proxy_targets: list[dict] = []
    for svc_name, svc_spec in services_spec.items():
        if svc_name in pruned_services or svc_name not in compose_services:
            continue
        c_svc = compose_services[svc_name]
        declared_ports = svc_spec.get("ports") or []
        if not declared_ports:
            continue

        new_compose_ports = []
        existing_compose_ports = list(c_svc.get("ports") or [])

        # Map existing host ports from template
        from libs.validate import _container_port
        from libs.access import _protocol_of

        template_host_ports: dict[tuple[int, str], tuple[int, object]] = {}
        for item in existing_compose_ports:
            cp = _container_port(item, all_env)
            proto = _protocol_of(item)
            if cp is not None:
                hp = _extract_host_port(item, all_env) or cp
                template_host_ports[(cp, proto)] = (hp, item)

        # Keep unmanaged ports if any
        declared_cp_set: set[tuple[int, str]] = set()
        for p_item in declared_ports:
            proto = p_item.get("protocol", "tcp")
            raw_p = p_item["port"]
            var_port_name = None
            if isinstance(raw_p, str) and (m := PORT_VAR_RE.match(raw_p)):
                var_port_name = m.group(1)
                cp = int(all_env[var_port_name])
            else:
                cp = int(raw_p)
            declared_cp_set.add((cp, proto))

            pkey = (svc_name, cp, proto)
            override = port_overrides.get(pkey)
            if isinstance(override, bool):
                enabled = override
                eff_host_port = template_host_ports.get((cp, proto), (cp, None))[0]
            elif isinstance(override, int):
                enabled = True
                eff_host_port = override
            else:
                enabled = bool(p_item["public"])
                eff_host_port = template_host_ports.get((cp, proto), (cp, None))[0]

            if enabled:
                _, template_port = template_host_ports.get((cp, proto), (cp, None))
                overrides_host = isinstance(override, int) and not isinstance(override, bool)
                if template_port is None:
                    proto_suffix = f"/{proto}" if proto != "tcp" else ""
                    new_compose_ports.append(f"{eff_host_port}:{raw_p}{proto_suffix}")
                elif not overrides_host:
                    new_compose_ports.append(template_port)
                elif var_port_name and _published_port_token(template_port) == raw_p:
                    env_file_updates[var_port_name] = str(eff_host_port)
                    uncomment_env_keys.add(var_port_name)
                    cp = eff_host_port
                    new_compose_ports.append(template_port)
                elif isinstance(template_port, dict):
                    new_compose_ports.append({**template_port, "published": str(eff_host_port)})
                else:
                    parts = _short_port_parts(str(template_port))
                    if len(parts) == 1:
                        parts.insert(0, str(eff_host_port))
                    else:
                        parts[-2] = str(eff_host_port)
                    new_compose_ports.append(":".join(parts))

            # Resolve public URL / host / port for port bindings
            bound_domain_url = port_domains.get(pkey)
            endpoints = p_item.get("endpoints") or []
            first_scheme = endpoints[0]["scheme"] if endpoints else "http"
            is_http_like = any(ep["scheme"] in URL_SCHEMES for ep in endpoints)

            if bound_domain_url:
                if "://" not in bound_domain_url:
                    scheme = "https" if p_item.get("requireHttps") or first_scheme in {"https", "wss"} else "http"
                    eff_url = f"{scheme}://{bound_domain_url.rstrip('/')}"
                else:
                    eff_url = bound_domain_url.rstrip("/")
                parsed = urlsplit(eff_url)
                eff_host = parsed.netloc or parsed.path
                proxy_targets.append({
                    "service": svc_name,
                    "forward_host": f"{instance_id}-{svc_name}",
                    "forward_port": cp,
                    "scheme": "https" if first_scheme in {"https", "wss"} else "http",
                    "domain": eff_url,
                    "require_https": bool(p_item.get("requireHttps") or first_scheme in {"https", "wss"}),
                    "proxy_config": "src/nginx-proxy.conf" if (package_dir / "src" / "nginx-proxy.conf").is_file() else None,
                })
            else:
                fmt_ip = _format_host_for_url(host_ip)
                scheme = "https" if first_scheme in {"https", "wss"} else "http"
                default_port = 443 if scheme == "https" else 80
                port_part = "" if eff_host_port == default_port else f":{eff_host_port}"
                eff_url = f"{scheme}://{fmt_ip}{port_part}"
                eff_host = f"{fmt_ip}{port_part}" if is_http_like else host_ip

            slot_values = {
                "url": eff_url,
                "host": eff_host,
                "port": str(eff_host_port),
            }
            for binding in p_item.get("bindings") or []:
                rendered_val = PLACEHOLDER_RE.sub(lambda m: slot_values.get(m.group(1), m.group(0)), binding["value"])
                b_name = binding["name"]
                if b_name in env_map or not _update_service_env_var(c_svc, b_name, rendered_val):
                    env_file_updates[b_name] = rendered_val
                for other_svc in compose_services.values():
                    if isinstance(other_svc, dict):
                        _update_service_env_var(other_svc, b_name, rendered_val)

        # Preserve any unmanaged ports from original compose
        for item in existing_compose_ports:
            cp = _container_port(item, all_env)
            proto = _protocol_of(item)
            if cp is not None and (cp, proto) not in declared_cp_set:
                new_compose_ports.append(item)

        if new_compose_ports:
            c_svc["ports"] = new_compose_ports
        else:
            c_svc.pop("ports", None)

    # 6. Service-level bindings (database + {service.<key>} + {instanceId})
    current_env = {**all_env, **persisted_secrets, **env_file_updates}
    for svc_name, svc_spec in services_spec.items():
        svc_bindings = svc_spec.get("bindings") or []
        if not svc_bindings:
            continue

        providers = svc_spec.get("providers") or []
        db_context_by_usage: dict[str, dict[str, str]] = {}

        if svc_name in external_db:
            ext = external_db[svc_name]
            drv = ext["driver"]
            drv_meta = db_types[drv]
            raw_host = str(ext["host"])
            fmt_host = _format_host_for_url(raw_host)
            port_str = str(ext.get("port") or drv_meta["port"])
            db_name = str(ext.get("database") or "")
            user_str = str(ext.get("user") or "")
            pwd_str = str(ext.get("password") or "")
            url_val = _render_db_url(drv_meta["url"], fmt_host, port_str, db_name, user_str, pwd_str)
            ctx = {
                "host": fmt_host,
                "port": port_str,
                "database": db_name,
                "user": user_str,
                "password": pwd_str,
                "url": url_val,
            }
            for role in ("application", "administration", "initialization"):
                db_context_by_usage[role] = ctx
        elif any(p["type"] == "internal" for p in providers):
            int_prov = next(p for p in providers if p["type"] == "internal")
            drv_meta = db_types[int_prov["driver"]]
            c_svc = compose_services.get(svc_name, {})
            svc_env = dict(current_env)
            for name, value in _service_env_dict(c_svc).items():
                reference = PORT_VAR_RE.fullmatch(value)
                svc_env[name] = current_env.get(reference[1], "") if reference else value
            eff_dbs = svc_spec["databases"] if "databases" in svc_spec else drv_meta["databases"]
            eff_users = svc_spec["users"] if "users" in svc_spec else drv_meta["users"]

            db_name = _resolve_value_source(eff_dbs[0], svc_env) if eff_dbs else ""
            host_str = f"{instance_id}-{svc_name}"
            port_str = str(drv_meta["port"])

            for role in ("application", "administration", "initialization"):
                u_entry = _select_db_user(eff_users, role)
                user_str = _resolve_value_source(u_entry["user"], svc_env) if u_entry else ""
                pwd_str = _resolve_value_source(u_entry["password"], svc_env) if u_entry and "password" in u_entry else ""
                url_val = _render_db_url(drv_meta["url"], host_str, port_str, db_name, user_str, pwd_str)
                db_context_by_usage[role] = {
                    "host": host_str,
                    "port": port_str,
                    "database": db_name,
                    "user": user_str,
                    "password": pwd_str,
                    "url": url_val,
                }

        # Note: external-only service (e.g. Django) with NO external_db chosen skips DB-only bindings cleanly!
        has_internal = any(p["type"] == "internal" for p in providers)
        if providers and not has_internal and svc_name not in external_db:
            db_bindings_active = False
        else:
            db_bindings_active = True

        for binding in svc_bindings:
            tokens, _ = _extract_placeholders(binding["value"])
            if any(t in DB_BINDING_SLOTS for t in tokens) and not db_bindings_active:
                continue
            role = binding.get("usage") or "application"
            db_ctx = db_context_by_usage.get(role, {})

            def _sub(match: re.Match) -> str:
                tok = match.group(1)
                if tok in db_ctx:
                    return db_ctx[tok]
                if tok == "instanceId":
                    return instance_id
                if m_ref := SERVICE_REF_RE.match(tok):
                    return f"{instance_id}-{m_ref.group(1)}"
                return match.group(0)

            rendered_val = PLACEHOLDER_RE.sub(_sub, binding["value"])
            b_name = binding["name"]
            uncomment_env_keys.add(b_name)
            updated_inline = False
            for other_svc in compose_services.values():
                if isinstance(other_svc, dict) and _update_service_env_var(other_svc, b_name, rendered_val):
                    updated_inline = True
            if b_name in env_map or not updated_inline:
                env_file_updates[b_name] = rendered_val

    # 7. User-supplied parameters & COMPOSE_PROFILES
    for svc_name, svc_spec in services_spec.items():
        for param in svc_spec.get("parameters") or []:
            p_name = param["name"]
            if p_name in parameters:
                env_file_updates[p_name] = parameters[p_name]
                uncomment_env_keys.add(p_name)
            elif param["required"] and not all_env.get(p_name):
                raise ValueError(f"Required parameter {p_name!r} must be provided")

    if profiles is not None:
        env_file_updates["COMPOSE_PROFILES"] = ",".join(profiles)

    rendered_env_text = _render_env_text(env_text, env_file_updates, uncomment_env_keys)
    _, rendered_env_map = _parse_env_lines(rendered_env_text)
    rendered_compose_yaml = yaml.safe_dump(compose, sort_keys=False, allow_unicode=True)

    # Compute active images (for prewarm parity!)
    active_images: list[str] = []
    for svc_name, c_svc in compose_services.items():
        if not isinstance(c_svc, dict):
            continue
        if not service_profile_enabled(c_svc, rendered_env_map):
            continue
        img = c_svc.get("image")
        if isinstance(img, str) and img not in active_images:
            active_images.append(img)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "docker-compose.yml").write_text(rendered_compose_yaml, encoding="utf-8")
        (output_dir / ".env").write_text(rendered_env_text, encoding="utf-8")

    return {
        "instance_id": instance_id,
        "version": selected_version,
        "compose": compose,
        "compose_yaml": rendered_compose_yaml,
        "env_text": rendered_env_text,
        "env_map": rendered_env_map,
        "secrets": persisted_secrets,
        "images": active_images,
        "pruned_services": sorted(pruned_services),
        "proxy_targets": proxy_targets,
    }


def stage_instance(
    source: Path,
    destination: Path,
    *,
    instance_id: str,
    version: str | None = None,
    host_ip: str = "localhost",
    port_overrides: dict[tuple[str, int, str], int | bool] | None = None,
    existing_secrets: dict[str, str] | None = None,
    network_name: str | None = None,
) -> dict:
    shutil.copytree(source, destination, symlinks=True, dirs_exist_ok=True)
    for filename in ("docker-compose.yml", ".env"):
        (destination / filename).unlink(missing_ok=True)
    rendered = render_instance(source, instance_id=instance_id, version=version, host_ip=host_ip,
                               port_overrides=port_overrides, existing_secrets=existing_secrets,
                               network_name=network_name, output_dir=destination)
    metadata_path = destination / "variables.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    version_dir = (source / "versions" / version_directory(metadata, version)
                   if version is not None else None)
    has_version_metadata = version is not None and version_services(metadata, version) is not None
    if has_version_metadata:
        metadata["services"] = effective_services(source, metadata, version)
        metadata.pop("versionServices", None)
        metadata_path.unlink()
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if has_version_metadata or (version_dir is not None and (version_dir / "src").is_dir()):
        instance_src = destination / "src"
        if instance_src.is_symlink():
            instance_src.unlink()
        elif instance_src.is_dir():
            shutil.rmtree(instance_src)
        if (version_dir / "src").is_dir():
            shutil.copytree(version_dir / "src", instance_src, symlinks=True)
    (destination / ".env").chmod(0o600)
    (destination / "docker-compose.yml").chmod(0o600)
    return rendered


def _resolve_value_source(source_obj: dict, env: dict[str, str]) -> str:
    if source_obj["source"] == "literal":
        return source_obj["value"]
    if source_obj["source"] == "env":
        return env.get(source_obj["value"], "")
    return ""


def _select_db_user(users: list[dict], role: str) -> dict | None:
    if not users:
        return None
    for u in users:
        if role in (u.get("usage") or []):
            return u
    return users[0]


def _render_db_url(url_template: str, host: str, port: str, database: str, user: str, password: str) -> str:
    mapping = {
        "host": _format_host_for_url(host),
        "port": port,
        "database": quote(database, safe=""),
        "user": quote(user, safe=""),
        "password": quote(password, safe=""),
    }
    return PLACEHOLDER_RE.sub(lambda m: mapping.get(m.group(1), m.group(0)), url_template)


def _short_port_parts(entry: str) -> list[str]:
    return re.split(r":(?![^{}]*\})", entry.strip().strip("'\""))


def _published_port_token(entry) -> str:
    if isinstance(entry, dict):
        return str(entry.get("published", ""))
    if isinstance(entry, str):
        parts = _short_port_parts(entry)
        if len(parts) >= 2:
            return parts[-2]
    return ""


def _extract_host_port(entry, env: dict[str, str]) -> int | None:
    token = _published_port_token(entry)
    if match := PORT_VAR_RE.fullmatch(token):
        token = env.get(match.group(1), "")
    return int(token) if token.isdigit() else None


def _select_primary_domain_port(
    services_spec: dict[str, dict],
    access_dict: dict,
    env: dict[str, str],
    pruned_services: set[str],
) -> tuple[str, int, str] | None:
    roles_dict = access_dict["roles"]
    fallback: tuple[str, int, str] | None = None
    for svc_name, svc_spec in services_spec.items():
        if svc_name in pruned_services:
            continue
        for p_item in svc_spec.get("ports") or []:
            if p_item.get("requireDomain") is False:
                continue
            if not p_item["public"] and not p_item.get("requireDomain"):
                continue
            endpoints = p_item.get("endpoints") or []
            if not any(ep["scheme"] in URL_SCHEMES for ep in endpoints):
                continue
            proto = p_item.get("protocol", "tcp")
            raw_p = p_item["port"]
            cp = int(env[PORT_VAR_RE.match(raw_p).group(1)]) if isinstance(raw_p, str) else int(raw_p)
            key = (svc_name, cp, proto)
            if any(roles_dict.get(r, {}).get("kind") == "ui" for ep in endpoints for r in ep["roles"]):
                return key
            if fallback is None:
                fallback = key
    return fallback


def import_compose(
    compose_path: Path,
    *,
    name: str,
    trademark: str,
    env_path: Path | None = None,
) -> dict:
    """Auto-generate a services-based variables.json draft from an upstream docker-compose.yml."""
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}
    env_text = env_path.read_text(encoding="utf-8") if env_path and env_path.exists() else ""
    _, env_map = _parse_env_lines(env_text)
    all_env = _all_template_env(env_map, compose)
    db_types = load_database_types()

    # Map image family -> driver
    image_to_driver: list[tuple[str, str]] = []
    for drv, meta in db_types.items():
        for img in meta["images"]:
            image_to_driver.append((img, drv))

    services_out: dict[str, dict] = {}
    detected_versions: list[str] = []
    compose_services = compose.get("services") or {}

    from libs.access import _service_ports

    for svc_name, c_svc in compose_services.items():
        if not isinstance(c_svc, dict):
            continue
        img_str = str(c_svc.get("image") or "")
        repo_part, tag_part = (img_str.rsplit(":", 1) if ":" in img_str else (img_str, "latest"))
        repo_short = repo_part.split("/")[-1]

        matched_driver = None
        for prefix, drv in image_to_driver:
            if repo_part == prefix or repo_part.endswith(f"/{prefix}") or repo_short == prefix:
                matched_driver = drv
                break

        resolved_ports, published_ports, _ = _service_ports(c_svc, all_env)
        c_profiles = c_svc.get("profiles") or []

        if matched_driver and len(compose_services) > 1:
            svc_entry: dict = {
                "scope": "internal",
                "providers": [{"type": "internal", "driver": matched_driver}],
            }
            if c_profiles:
                svc_entry["profile"] = str(c_profiles[0])
            services_out[str(svc_name)] = svc_entry
            continue

        if published_ports or resolved_ports:
            ports_list = []
            for cp, proto in sorted(resolved_ports):
                is_pub = (cp, proto) in published_ports
                p_obj: dict = {"port": cp}
                if proto != "tcp":
                    p_obj["protocol"] = proto
                p_obj["public"] = is_pub
                p_obj["usage"] = "web-access" if proto == "tcp" else "unclassified"
                if proto == "tcp":
                    scheme = "https" if cp in {443, 8443, 9443} else "http"
                    p_obj["endpoints"] = [{"roles": ["web"], "scheme": scheme, "path": "/"}]
                ports_list.append(p_obj)
            svc_entry = {
                "scope": "public" if published_ports else "internal",
                "ports": ports_list,
            }
        else:
            svc_entry = {"scope": "none"}

        if c_profiles:
            svc_entry["profile"] = str(c_profiles[0])

        if tag_part and not detected_versions and not matched_driver and str( c_svc.get("restart") or "" ) not in {"no", "none"}:
            detected_versions.append(tag_part)
            svc_entry["image"] = {"tagFrom": "edition"}

        services_out[str(svc_name)] = svc_entry

    if not detected_versions:
        detected_versions = ["latest"]

    return {
        "name": name,
        "trademark": trademark,
        "release": True,
        "upstream": {
            "image": f"https://hub.docker.com/search?q={name}",
        },
        "requirements": {
            "cpu": 1,
            "memory": 2,
            "disk": 5,
        },
        "edition": [
            {
                "dist": "community",
                "version": detected_versions,
            }
        ],
        "services": services_out,
    }
