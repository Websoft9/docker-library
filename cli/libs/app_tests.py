from __future__ import annotations

import io
import json
import re
import shlex
import subprocess
import tarfile
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import requests
import yaml

from libs.metadata import app_dir
from libs import remote
from libs.repo import repo_path


VAR_REF_RE = re.compile(r"\$\{?([A-Z0-9_]+)\}?")
ProgressWriter = Callable[[str], None]

DEFAULT_REQUIRED_CASES = (
    {"id": "compose-config", "type": "compose-config"},
    {"id": "container-up", "type": "container-up"},
)


def cases_path(app_name: str) -> Path:
    target = app_dir(app_name)
    if not target:
        raise FileNotFoundError(app_name)
    return target / "tests" / "cases.yml"


def load_cases(app_name: str, package: Path | None = None) -> dict:
    path = package / "tests" / "cases.yml" if package is not None else cases_path(app_name)
    if not path.exists():
        return {}
    label = f"apps/{app_name}/tests/cases.yml"
    try:
        cases = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        location = f":{mark.line + 1}" if mark else ""
        raise ValueError(f"{label}{location}: invalid YAML") from error
    if cases is None:
        return {}
    if not isinstance(cases, dict) or set(cases) - {"skip", "optional", "custom"}:
        raise ValueError(f"{label}: expected a mapping with skip, optional or custom groups")
    builtins = {case["id"] for case in DEFAULT_REQUIRED_CASES} | {"container-healthy", "web-access"}
    ids = {"skip": set(), "declared": set()}
    for group, entries in cases.items():
        if not isinstance(entries, list):
            raise ValueError(f"{label}: {group} must be a list")
        for index, case in enumerate(entries, start=1):
            context = f"{label}: {group}[{index}]"
            if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip():
                raise ValueError(f"{context}: expected a case with a non-empty id")
            seen = ids["skip" if group == "skip" else "declared"]
            if case["id"] in seen:
                raise ValueError(f"{context}: duplicate id {case['id']}")
            seen.add(case["id"])
            if group == "skip":
                if case["id"] not in builtins:
                    raise ValueError(f"{context}: expected a built-in id")
                if "reason" in case and (not isinstance(case["reason"], str) or not case["reason"].strip()):
                    raise ValueError(f"{context}: expected a non-empty skip reason")
                continue
            case_type = case.get("type")
            if case_type not in ("web-access", "http-basic", "script"):
                raise ValueError(f"{context}: unsupported case type")
            if case.get("level", "smoke") not in ("smoke", "core"):
                raise ValueError(f"{context}: level must be smoke or core")
            if case_type == "script":
                name = case.get("script")
                if not isinstance(name, str) or not name:
                    raise ValueError(f"{context}: expected a script path")
                relative = Path(name)
                script = path.parent / relative
                if relative.is_absolute() or ".." in relative.parts or not script.resolve().is_relative_to(path.parent.resolve()) or not script.is_file():
                    raise ValueError(f"{context}: script must be an existing file under tests/")
                if case.get("target", "auto") not in ("auto", "local", "remote"):
                    raise ValueError(f"{context}: invalid script target")
            else:
                url_path = case.get("path", "/")
                if not isinstance(url_path, str) or not url_path.startswith("/"):
                    raise ValueError(f"{context}: HTTP path must start with /")
                statuses = case.get("expect_status", 200)
                statuses = statuses if isinstance(statuses, list) else [statuses]
                if not statuses or any(type(status) is not int or not 100 <= status <= 599 for status in statuses):
                    raise ValueError(f"{context}: expected an HTTP status or non-empty list of statuses")
    return cases


def test_package_for_version(package: Path, version: str | None) -> Path:
    if isinstance(version, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", version):
        from libs import services
        try:
            metadata = json.loads((package / "variables.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            metadata = {}
        variant = package / "versions" / services.version_directory(metadata, version)
        if (variant / "tests").is_dir():
            return variant
    return package


def check_case_definitions(apps: list[str]) -> dict:
    from libs import services
    from libs.package_layout import distribution_packages

    packages = {}
    for path in repo_path("apps").glob("*/variables.json"):
        root = path.parent
        if apps and root.name not in apps:
            continue
        distributions = distribution_packages(root)
        if distributions or (root / "docker-compose.yml").is_file():
            packages[root.name] = distributions or {None: root}
    unknown = sorted(set(apps) - packages.keys())
    if unknown:
        raise ValueError("Unknown application: " + ", ".join(unknown))
    results = []
    for name in dict.fromkeys(apps or sorted(packages)):
        for dist, package in packages[name].items():
            identity = {"app": name, **({"dist": dist} if dist else {})}
            try:
                cases = load_cases(name, package)
                warnings = [f"{case['id']}: skip reason missing" for case in cases.get("skip", []) if "reason" not in case]
                metadata = json.loads((package / "variables.json").read_text(encoding="utf-8"))
                for version in services.declared_versions(metadata):
                    variant = test_package_for_version(package, version)
                    if variant == package:
                        continue
                    try:
                        version_cases = load_cases(name, variant)
                    except (ValueError, OSError) as error:
                        raise ValueError(f"Version {version}: {error}") from error
                    warnings.extend(f"{version}: {case['id']}: skip reason missing"
                                    for case in version_cases.get("skip", []) if "reason" not in case)
                results.append({
                    **identity, "ok": True,
                    "status": "passed" if (package / "tests" / "cases.yml").is_file() else "not-declared",
                    "warnings": warnings,
                })
            except (ValueError, OSError) as error:
                results.append({**identity, "ok": False, "status": "failed", "error": str(error)})
    return {"ok": all(item["ok"] for item in results), "results": results}


def load_compose(app_name: str) -> dict:
    target = app_dir(app_name)
    if not target:
        raise FileNotFoundError(app_name)
    compose_path = target / "docker-compose.yml"
    if not compose_path.exists():
        return {}
    return yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}


def load_env(app_name: str) -> dict:
    target = app_dir(app_name)
    if not target:
        raise FileNotFoundError(app_name)
    env_path = target / ".env"
    if not env_path.exists():
        return {}

    return _parse_env(env_path.read_text(encoding="utf-8"))


def _parse_env(text: str) -> dict:
    raw = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        raw[key] = value

    resolved = dict(raw)
    for _ in range(5):
        changed = False
        for key, value in list(resolved.items()):
            new_value = VAR_REF_RE.sub(lambda m: resolved.get(m.group(1), m.group(0)), value)
            if new_value != value:
                resolved[key] = new_value
                changed = True
        if not changed:
            break
    return resolved


def _target_mode(target: str | None, ssh_host: str | None) -> str:
    if target:
        return target
    if ssh_host:
        return "remote"
    return remote.default_target()


def _declared_public_endpoint(app_name: str, env: dict) -> tuple[str, str] | None:
    """Resolve (scheme, host_port) of the first URL-capable access group."""
    from libs.access import URL_SCHEMES
    from libs.app_deploy import _access_groups, _compose_port_bindings

    target = app_dir(app_name)
    if not target:
        return None
    try:
        groups = _access_groups(target, env)
        bindings = _compose_port_bindings(target, env)
    except (OSError, ValueError):
        return None
    for group in groups:
        url_schemes = [
            endpoint.get("scheme")
            for endpoint in (group.get("endpoints") or [])
            if isinstance(endpoint, dict) and endpoint.get("scheme") in URL_SCHEMES
        ]
        if not url_schemes:
            continue
        for row in bindings:
            if (
                row["service"] == group.get("service")
                and row["target"] == group["resolved_port"]
                and row["protocol"] == group["protocol"]
            ):
                scheme = "https" if url_schemes[0] in {"https", "wss"} else "http"
                return scheme, str(row["published"])
    return None


def _declared_public_port(app_name: str, env: dict) -> str | None:
    endpoint = _declared_public_endpoint(app_name, env)
    return endpoint[1] if endpoint else None


def _base_url(app_name: str, env: dict, explicit: str | None, target: str, ssh_host: str | None) -> str | None:
    if explicit:
        return explicit.rstrip("/")
    declared = _declared_public_endpoint(app_name, env)
    if declared:
        scheme, port = declared
    elif env.get("W9_HTTP_PORT_SET"):
        scheme, port = "http", env["W9_HTTP_PORT_SET"]
    elif env.get("W9_HTTPS_PORT_SET"):
        scheme, port = "https", env["W9_HTTPS_PORT_SET"]
    else:
        return None
    resolved_ssh_host = ssh_host or (remote.ssh_host() if target == "remote" else None)
    if resolved_ssh_host:
        return f"{scheme}://{resolved_ssh_host}:{port}"
    return f"{scheme}://localhost:{port}"


def _run_subprocess(command: list[str]) -> subprocess.CompletedProcess:
    return remote.run_command(command)


def _run_remote(command: list[str]) -> subprocess.CompletedProcess:
    return remote.run_command(command)


def _announce(progress: ProgressWriter | None, index: int, total: int, message: str) -> None:
    if progress:
        progress(f"[{index}/{total}] {message}")


def _request_case(case_id: str, request: Callable[[], requests.Response], expect: int | list[int]) -> dict:
    if isinstance(expect, int):
        expect = [expect]
    try:
        response = request()
    except requests.RequestException as error:
        return {"id": case_id, "ok": False, "error": str(error)}
    return {"id": case_id, "ok": response.status_code in expect, "status": response.status_code, "url": response.url}


def _emit_case_detail(progress: ProgressWriter | None, payload: dict) -> None:
    if not progress:
        return
    if payload.get("stdout") and "health" not in payload:
        progress(str(payload["stdout"]).rstrip())
    if payload.get("stderr"):
        progress(str(payload["stderr"]).rstrip())
    if payload.get("error"):
        progress(str(payload["error"]))
    if "status" in payload or "url" in payload:
        parts = []
        if "status" in payload:
            parts.append(f"status={payload['status']}")
        if payload.get("health"):
            parts.append(f"health={payload['health']}")
        if payload.get("url"):
            parts.append(f"url={payload['url']}")
        if parts:
            progress(" ".join(parts))


def load_variables(app_name: str, package: Path | None = None) -> dict:
    candidates = []
    if package is not None:
        candidates.append(package / "variables.json")
    target = app_dir(app_name)
    if target:
        candidates.append(target / "variables.json")
    for path in candidates:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _is_one_shot_service(service: dict, spec: dict | None) -> bool:
    if isinstance(spec, dict) and spec.get("scope") == "none":
        return True
    restart = str(service.get("restart") or "").strip().lower()
    return restart in {"no", "on-failure"}


def _public_service_names(compose: dict, variables: dict | None) -> list[str]:
    services = compose.get("services") or {}
    declared = (variables or {}).get("services") or {}
    names = []
    for name, service in services.items():
        spec = declared.get(name) if isinstance(declared, dict) else None
        if not isinstance(service, dict) or not isinstance(spec, dict):
            continue
        if any(isinstance(port, dict) and port.get("public") for port in (spec.get("ports") or [])):
            if not _is_one_shot_service(service, spec):
                names.append(name)
    return names


def _main_service_name(app_name: str, compose: dict, env: dict, variables: dict | None = None) -> str | None:
    services = compose.get("services") or {}
    if not services:
        return None
    container_id = env.get("W9_ID", app_name)
    for name, service in services.items():
        container_name = str((service or {}).get("container_name") or "")
        if container_name == "$W9_ID" or container_name == "${W9_ID}" or container_name == container_id:
            return name
    declared = (variables or {}).get("services") or {}
    public = _public_service_names(compose, variables)
    if public:
        return public[0]
    if app_name in services:
        spec = declared.get(app_name) if isinstance(declared, dict) else None
        if not _is_one_shot_service(services[app_name], spec):
            return app_name
    for name, service in services.items():
        spec = declared.get(name) if isinstance(declared, dict) else None
        if not _is_one_shot_service(service, spec) and isinstance(service, dict) and service.get("healthcheck"):
            return name
    for name, service in services.items():
        spec = declared.get(name) if isinstance(declared, dict) else None
        if not _is_one_shot_service(service, spec):
            return name
    return next(iter(services))


def _health_service_name(app_name: str, compose: dict, env: dict, variables: dict | None = None) -> str | None:
    services = compose.get("services") or {}
    main = _main_service_name(app_name, compose, env, variables)
    if main and _service_has_healthcheck(compose, main):
        return main
    declared = (variables or {}).get("services") or {}
    for name, service in services.items():
        spec = declared.get(name) if isinstance(declared, dict) else None
        if not isinstance(service, dict) or _is_one_shot_service(service, spec):
            continue
        if service.get("healthcheck"):
            return name
    return None


def _service_has_healthcheck(compose: dict, service_name: str | None) -> bool:
    if not service_name:
        return False
    service = (compose.get("services") or {}).get(service_name) or {}
    return bool(service.get("healthcheck"))


def _container_name_prefix(env: dict, app_name: str) -> str:
    return env.get("W9_ID", app_name)


def _select_container_line(stdout: str, container_id: str) -> str:
    lines = [line for line in stdout.splitlines() if line.split()]
    exact = next((line for line in lines if line.split()[0] == container_id), "")
    if exact:
        return exact
    return next((line for line in lines if line.split()[0].startswith(container_id)), "")


def _inspect_state(stdout: str) -> tuple[str | None, str | None]:
    try:
        payload = json.loads(stdout or "{}")
    except json.JSONDecodeError:
        return None, None
    if not payload:
        return None, None
    state = payload if isinstance(payload, dict) else (payload[0].get("State") if payload else {})
    return state.get("Status"), state.get("Health", {}).get("Status")


def _wait_for(wait_timeout: int, wait_interval: int, attempt: Callable[[], dict], retry_when: Callable[[dict], bool]) -> dict:
    start = time.monotonic()
    last = attempt()
    while retry_when(last) and (time.monotonic() - start) < wait_timeout:
        time.sleep(wait_interval)
        last = attempt()
    return last


def _remote_context(
    app_name: str,
    target: str,
    ssh_host: str | None,
    ssh_user: str | None,
    ssh_secret_path: str | None,
    deploy_root: str | None,
) -> dict | None:
    resolved_host = ssh_host or (remote.ssh_host() if target == "remote" else None)
    if not resolved_host:
        return None
    secret_path = remote.resolve_secret_path(ssh_secret_path)
    if not secret_path.exists():
        raise FileNotFoundError(f"SSH secret not found: {secret_path}")
    return {
        "host": resolved_host,
        "user": remote.ssh_user(ssh_user),
        "secret_path": secret_path,
        "app_target": f"{remote.deploy_root(deploy_root)}/{app_name}",
    }


def _run_remote_script(remote_ctx: dict, script: str, tests_dir: Path | None = None) -> subprocess.CompletedProcess:
    if tests_dir is None:
        return remote.run_ssh(remote_ctx["host"], remote_ctx["user"], remote_ctx["secret_path"], script)
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as archive:
        archive.add(tests_dir, arcname=".")
    command = remote.ssh_base(remote_ctx["host"], remote_ctx["user"], remote_ctx["secret_path"])
    result = subprocess.run(command + [script], input=payload.getvalue(), capture_output=True, check=False)
    return remote.scrub_completed_process(subprocess.CompletedProcess(
        result.args, result.returncode, result.stdout.decode(errors="replace"), result.stderr.decode(errors="replace")
    ))


def _remote_script_command(remote_ctx: dict, app_name: str, script_name: str, env: dict, base_url: str | None) -> str:
    """Build the command that runs a tests/<script> case on the remote host.

    Tests are streamed from the checkout into a temporary directory. They run
    from the deployed app directory with the deployed .env sourced. BASE_URL
    can use localhost because the script runs on the deployment host.
    """
    app_target = remote_ctx["app_target"]
    remote_base_url = base_url or ""
    declared = _declared_public_endpoint(app_name, env)
    fallback_scheme = (
        declared[0]
        if declared
        else ("https" if not env.get("W9_HTTP_PORT_SET") and env.get("W9_HTTPS_PORT_SET") else "http")
    )
    fallback_port = env.get("W9_HTTP_PORT_SET") or env.get("W9_HTTPS_PORT_SET") or (declared[1] if declared else None)
    if base_url and fallback_port:
        try:
            parsed = urlsplit(base_url)
            scheme = parsed.scheme or fallback_scheme
            port = parsed.port or fallback_port
        except ValueError:
            scheme = fallback_scheme
            port = fallback_port
        remote_base_url = f"{scheme}://localhost:{port}"
    elif not base_url and fallback_port:
        remote_base_url = f"{fallback_scheme}://localhost:{fallback_port}"
    return (
        f"cd {shlex.quote(app_target)} && "
        'stage=$(mktemp -d ./.libs-tests.XXXXXXXX) && '
        'trap \'rm -rf -- "$stage"\' EXIT && tar -xzf - -C "$stage" && '
        f"{{ set -a; [ -f .env ] && . ./.env; set +a; }} && "
        f"BASE_URL={shlex.quote(remote_base_url)} APP_NAME={shlex.quote(app_name)} W9_TARGET=remote "
        f'bash "$stage"/{shlex.quote(script_name)}'
    )


def _instance_case(case: dict, instance: dict, remote_ctx: dict | None) -> dict:
    def run(command):
        return _run_remote_script(remote_ctx, shlex.join(command)) if remote_ctx else _run_subprocess(command)

    path = instance["path"]
    project = instance["project"]
    command = ["docker", "compose", "--project-name", project, "-f", f"{path}/docker-compose.yml", "--env-file", f"{path}/.env"]
    kind = case["type"]
    case_id = case.get("id") or kind
    if kind == "compose-config":
        result = run([*command, "config", "--quiet"])
        return {"id": case_id, "ok": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr}
    service = instance.get("health_service") if kind == "container-healthy" else instance.get("service")
    if not service:
        return {"id": case_id, "ok": False, "error": "No usable service in the saved Compose"}
    filters = ["--filter", f"label=com.docker.compose.project={project}", "--filter", f"label=com.docker.compose.service={service}"]
    containers = run(["docker", "ps", "--quiet", *filters])
    ids = containers.stdout.split() if containers.returncode == 0 else []
    if kind == "container-up" or not ids:
        return {"id": case_id, "ok": bool(ids), "stdout": containers.stdout, "stderr": containers.stderr}
    inspected = run(["docker", "inspect", "--format", "{{json .State}}", *ids])
    states = [_inspect_state(line) for line in inspected.stdout.splitlines()]
    ok = inspected.returncode == 0 and len(states) == len(ids) and all(state == ("running", "healthy") for state in states)
    return {"id": case_id, "ok": ok, "stdout": inspected.stdout, "stderr": inspected.stderr}


def run_case(app_name: str, case: dict, env: dict, base_url: str | None, remote_ctx: dict | None, *, instance: dict | None = None) -> dict:
    target = instance["package"] if instance else app_dir(app_name)
    assert target is not None
    case_id = case.get("id") or case["type"]
    case_type = case["type"]
    if instance and case_type in {"compose-config", "container-up", "container-healthy"}:
        return _instance_case(case, instance, remote_ctx)

    if case_type == "compose-config":
        if remote_ctx:
            result = _run_remote_script(
                remote_ctx,
                f"docker compose -f {remote_ctx['app_target']}/docker-compose.yml --env-file {remote_ctx['app_target']}/.env config --quiet",
            )
        else:
            result = _run_subprocess([
                "docker", "compose", "-f", str(target / "docker-compose.yml"), "--env-file", str(target / ".env"), "config", "--quiet"
            ])
        return {"id": case_id, "ok": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr}

    if case_type == "container-up":
        if remote_ctx:
            result = _run_remote_script(remote_ctx, "docker ps --format '{{.Names}} {{.Status}}'")
        else:
            result = _run_subprocess(["docker", "ps", "--format", "{{.Names}} {{.Status}}"])
        container_id = env.get("W9_ID", app_name)
        line = _select_container_line(result.stdout, container_id)
        return {"id": case_id, "ok": bool(line and "Up" in line), "stdout": line, "stderr": result.stderr}

    if case_type == "container-healthy":
        container_id = _container_name_prefix(env, app_name)
        if remote_ctx:
            result = _run_remote_script(remote_ctx, f"docker inspect {container_id} --format '{{{{json .State}}}}'")
        else:
            result = _run_subprocess(["docker", "inspect", container_id, "--format", "{{json .State}}"])
        status, health = _inspect_state(result.stdout)
        ok = result.returncode == 0 and status == "running" and health == "healthy"
        return {
            "id": case_id,
            "ok": ok,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "status": status,
            "health": health,
        }

    if case_type == "web-access":
        if not base_url:
            raise FileNotFoundError("web access requested but no base URL is available")
        path = case.get("path", "/")
        expect = case.get("expect_status", [200])
        return _request_case(case_id, lambda: requests.get(f"{base_url}{path}", timeout=15, allow_redirects=True), expect)

    if case_type == "http-basic":
        if not base_url:
            raise FileNotFoundError("console login requested but no base URL is available")
        path = case.get("path", "/")
        user = env.get(case.get("username_env", "W9_LOGIN_USER"), "")
        password = env.get(case.get("password_env", "W9_LOGIN_PASSWORD"), "")
        expect = case.get("expect_status", 200)
        return _request_case(
            case_id,
            lambda: requests.get(f"{base_url}{path}", timeout=15, allow_redirects=True, auth=(user, password)),
            expect,
        )

    if case_type == "script":
        script = target / "tests" / case["script"]
        if not script.exists():
            raise FileNotFoundError(f"missing test script: {script.relative_to(repo_path())}")
        # Script cases run on the deployment target by default: locally for a
        # local deploy, over SSH for a remote deploy. Set `target: local` on the
        # case to force runner-side execution.
        if remote_ctx and case.get("target", "auto") != "local":
            result = _run_remote_script(
                remote_ctx, _remote_script_command(remote_ctx, app_name, case["script"], env, base_url), target / "tests"
            )
        else:
            run_env = {**env, "BASE_URL": base_url or "", "APP_NAME": app_name, "W9_TARGET": "local"}
            result = subprocess.run(["bash", str(script)], check=False, capture_output=True, text=True, env=run_env,
                                    **({"cwd": instance["path"]} if instance and not remote_ctx else {}))
        return {"id": case_id, "ok": result.returncode == 0, "stdout": result.stdout, "stderr": result.stderr}

    raise ValueError(f"unsupported test type: {case_type}")


def _default_cases(env: dict, compose: dict, base_url: str | None, app_name: str, variables: dict | None = None) -> list[dict]:
    cases = [dict(item) for item in DEFAULT_REQUIRED_CASES]
    if _service_has_healthcheck(compose, _health_service_name(app_name, compose, env, variables)):
        cases.append({"id": "container-healthy", "type": "container-healthy"})
    if base_url:
        cases.append({"id": "web-access", "type": "web-access", "path": "/", "expect_status": [200, 401, 403]})
    return cases


def _verification(results: list[dict]) -> dict:
    required = {item["id"]: item for item in results if item["group"] == "required"}

    def status(items):
        if not items:
            return "not-verified"
        return "passed" if all(item["ok"] for item in items) else "failed"

    return {
        "compose": status([required["compose-config"]] if "compose-config" in required else []),
        "startup": status([required[key] for key in ("container-up", "container-healthy") if key in required]),
        "core": status([item for item in results if item.get("level") == "core"]),
    }


def _load_named_instance(app_name: str, instance_id: str, remote_ctx: dict | None) -> tuple[dict, dict, dict]:
    from libs import services
    from libs.package_layout import resolve_package

    project = f"v3-{app_name}-{instance_id}"
    if not services.INSTANCE_ID_RE.fullmatch(instance_id) or not services.INSTANCE_ID_RE.fullmatch(project) or len(project) > 63:
        raise ValueError("Invalid --instance-id for the Compose project")
    if remote_ctx:
        parent = remote_ctx["app_target"].rsplit("/", 1)[0]
        path = f"{parent}/v3-instances/{project}"
        remote_ctx["app_target"] = path

        def read(name):
            result = _run_remote_script(remote_ctx, shlex.join(["cat", "--", f"{path}/{name}"]))
            if result.returncode:
                raise FileNotFoundError(f"Cannot read saved instance {project}/{name}")
            return result.stdout
    else:
        directory = repo_path("build", "v3-instances", project)
        path = str(directory)

        def read(name):
            return (directory / name).read_text(encoding="utf-8")

    state = json.loads(read(".libs-instance.json"))
    if state.get("app") != app_name or state.get("instance_id") != instance_id:
        raise ValueError(f"Instance does not belong to {app_name}/{instance_id}")
    package = Path(path) if not remote_ctx else resolve_package(app_dir(app_name), state.get("dist"))
    if remote_ctx:
        from libs.package_checks import package_revision

        revision = state.get("package_revision")
        if not revision or package_revision(package) != revision:
            raise ValueError("Remote instance test package revision is missing or does not match the deployed package")
    package = test_package_for_version(package, state.get("version"))
    env = _parse_env(read(".env"))
    compose = yaml.safe_load(read("docker-compose.yml")) or {}
    variables = load_variables(app_name, package)
    instance = {"path": path, "project": project, "package": package, "state": state,
                "service": _main_service_name(app_name, compose, env, variables),
                "health_service": _health_service_name(app_name, compose, env, variables)}
    return instance, env, compose


def run_app_tests(
    app_name: str,
    base_url: str | None = None,
    target: str | None = None,
    ssh_host: str | None = None,
    ssh_user: str | None = None,
    ssh_secret_path: str | None = None,
    deploy_root: str | None = None,
    wait_timeout: int = 60,
    wait_interval: int = 5,
    progress: ProgressWriter | None = None,
    verbose: bool = False,
    instance_id: str | None = None,
) -> dict:
    mode = _target_mode(target, ssh_host)
    remote_ctx = _remote_context(app_name, mode, ssh_host, ssh_user, ssh_secret_path, deploy_root)
    instance = None
    if instance_id is not None:
        instance, env, compose = _load_named_instance(app_name, instance_id, remote_ctx)
        cases = load_cases(app_name, instance["package"])
        resolved_base_url = base_url or instance["state"].get("base_url")
    else:
        env, cases, compose = load_env(app_name), load_cases(app_name), load_compose(app_name)
        resolved_base_url = _base_url(app_name, env, base_url, mode, ssh_host)
    variables = load_variables(app_name, instance["package"] if instance else None)
    case_options = {"instance": instance} if instance else {}

    skip_ids = {item["id"] for item in (cases.get("skip") or [])}
    results = []
    required_cases = [case for case in _default_cases(env, compose, resolved_base_url, app_name, variables) if case["id"] not in skip_ids]
    optional_cases = []
    for group in ("optional", "custom"):
        for case in cases.get(group) or []:
            optional_cases.append((group, case))
    total = len(required_cases) + len(optional_cases)
    step = 1

    if remote_ctx:
        preflight = remote.preflight_ssh(remote_ctx["host"], remote_ctx["user"], remote_ctx["secret_path"])
        if preflight.returncode != 0:
            results.append(
                {
                    "id": "remote-connect",
                    "ok": False,
                    "stdout": preflight.stdout,
                    "stderr": preflight.stderr,
                    "error": preflight.stderr or preflight.stdout or "remote SSH connection failed",
                    "group": "required",
                }
            )
            if progress:
                _announce(progress, step, total + 1, "checking remote connectivity")
                if verbose:
                    _emit_case_detail(progress, results[-1])
            return {
                "app": app_name,
                "base_url": resolved_base_url,
                "target": "remote",
                "ok": False,
                "results": results,
                "verification": _verification(results),
            }
        if progress:
            _announce(progress, step, total + 1, "checking remote connectivity")
            if verbose:
                _emit_case_detail(progress, {"id": "remote-connect", "ok": True, "stdout": preflight.stdout, "stderr": preflight.stderr})
        step += 1
        total += 1

    for case in required_cases:
        _announce(progress, step, total, f"running {case['id']}")
        if case["id"] in skip_ids:
            step += 1
            continue

        def attempt() -> dict:
            return run_case(app_name, case, env, resolved_base_url, remote_ctx, **case_options)

        should_retry = case["type"] in {"container-up", "container-healthy", "web-access", "http-basic"} or (
            remote_ctx is not None and case["type"] == "compose-config"
        )
        payload = _wait_for(
            wait_timeout,
            wait_interval,
            attempt,
            lambda current: should_retry and not current.get("ok"),
        )
        payload["group"] = "required"
        results.append(payload)
        if progress and verbose:
            _emit_case_detail(progress, payload)
        step += 1
        if not payload.get("ok"):
            break

    if all(item.get("ok") for item in results if item.get("group") == "required"):
        for group, case in optional_cases:
            _announce(progress, step, total, f"running {case.get('id') or case['type']}")
            payload = run_case(app_name, case, env, resolved_base_url, remote_ctx, **case_options)
            payload["group"] = group
            payload["level"] = case.get("level", "smoke")
            results.append(payload)
            if progress and verbose:
                _emit_case_detail(progress, payload)
            step += 1

    if progress and verbose:
        progress(f"target={remote_ctx['host'] if remote_ctx else 'local'} base_url={resolved_base_url or ''}".rstrip())

    return {
        "app": app_name,
        "base_url": resolved_base_url,
        "target": mode,
        **({"instance_id": instance_id, "dist": instance["state"].get("dist"),
            "version": instance["state"].get("version")} if instance else {}),
        "ok": all(item.get("ok") for item in results),
        "results": results,
        "verification": _verification(results),
    }
