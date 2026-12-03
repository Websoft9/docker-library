from __future__ import annotations

import json
import shutil
import socket
import ssl
import subprocess
import time
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import yaml

from libs import app_deploy, services, validate
from libs.repo import repo_path


def _compose(directory: Path, filename: str, *args: str, timeout: int = 60) -> str:
    files = ["-f", str(directory / "docker-compose.yml")]
    if filename != "docker-compose.yml":
        files.extend(["-f", str(directory / filename)])
    result = subprocess.run(
        ["docker", "compose", "--project-directory", str(directory), "-p", directory.parent.name,
         *files, *args],
        check=False, capture_output=True, text=True, timeout=timeout,
    )
    if result.returncode:
        detail = result.stderr.lower()
        reason = next((message for message in (
            "address already in use", "port is already allocated", "no space left on device",
            "cannot connect to the docker daemon", "unhealthy",
        ) if message in detail), f"exit {result.returncode}")
        raise ValueError(f"Docker Compose {args[0]}: {reason}")
    return result.stdout


class _PortOverride(list):
    pass


class _OverrideDumper(yaml.SafeDumper):
    pass


_OverrideDumper.add_representer(_PortOverride, lambda dumper, ports: dumper.represent_sequence("!override", ports))


def _isolation_override(compose: dict, directory: Path) -> dict:
    for group in ("networks", "volumes", "configs", "secrets"):
        for item in (compose.get(group) or {}).values():
            if (item.get("external") or item.get("driver_opts")
                    or (item.get("name") and not item["name"].startswith(directory.parent.name + "_"))):
                raise ValueError(f"Runtime requires project-local {group}")
    overrides = {}
    for service_name, service in compose["services"].items():
        mode = service.get("network_mode", "")
        if (service.get("container_name") or service.get("privileged") or service.get("devices")
                or service.get("volumes_from") or service.get("pid") == "host" or service.get("ipc") == "host"
                or (mode and mode != "none" and not mode.startswith("service:"))):
            raise ValueError("Runtime requires isolated services without fixed names or host privileges")
        for mount in service.get("volumes", []):
            if mount.get("type") == "bind" and not Path(mount["source"]).resolve().is_relative_to(directory):
                raise ValueError("Runtime refuses bind mounts outside the temporary package")
        if build := service.get("build"):
            context = Path(build["context"])
            dockerfile = context / build.get("dockerfile", "Dockerfile")
            if (service.get("image") or not context.resolve().is_relative_to(directory)
                    or not dockerfile.resolve().is_relative_to(directory)):
                raise ValueError("Runtime requires a project-local build context and an implicit image tag")
        if ports := service.get("ports"):
            overrides[service_name] = {"ports": _PortOverride({**port, "host_ip": "127.0.0.1"} for port in ports)}
    return {"services": overrides}


def _probe(compose: dict, base_url: str | None, timeout: int) -> list[str]:
    probes = []
    deadline = time.monotonic() + timeout
    while True:
        try:
            if base_url:
                addr = urlsplit(base_url)
                if addr.scheme == "https":
                    connection = HTTPSConnection(addr.hostname, addr.port, timeout=2, context=ssl._create_unverified_context())
                else:
                    connection = HTTPConnection(addr.hostname, addr.port, timeout=2)
                try:
                    connection.request("GET", "/")
                    status = connection.getresponse().status
                    if not (200 <= status < 400 or status in {401, 403}):
                        raise OSError(f"HTTP {status}")
                finally:
                    connection.close()
                return [f"http:{status}"]
            for service in compose["services"].values():
                for port in service.get("ports", []):
                    published = str(port.get("published", ""))
                    if port.get("protocol", "tcp") == "tcp" and published.isdigit() and int(published):
                        with socket.create_connection(("127.0.0.1", int(published)), timeout=2):
                            probes.append(f"tcp:{published}")
            return probes
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                raise ValueError("Runtime endpoint did not become reachable") from None
            probes.clear()
            time.sleep(1)


def _verify_one(target: Path, runtime: bool, wait_timeout: int) -> dict:
    result = {"app": target.name, "ok": False, "checks": {}}
    checks = result["checks"]
    stage = "gate"
    try:
        gate = validate.check_app(target.name, gate="all")
        checks[stage] = gate["ok"]
        if not gate["ok"]:
            failed = [key for key, value in gate.items() if isinstance(value, dict) and value.get("ok") is False]
            raise ValueError("Failed gates: " + ", ".join(failed))
        with TemporaryDirectory(prefix="package-check-") as temporary:
            root = Path(temporary)
            source = root / "package"
            stage = "template"
            shutil.copytree(target, source, symlinks=True)
            original = json.loads(_compose(source, "docker-compose.yml", "config", "--format", "json"))
            checks[stage] = True
            stage = "render"
            rendered = root / "rendered"
            shutil.copytree(source, rendered, symlinks=True)
            services.render_instance(source, instance_id=f"{root.name.replace('_', '-')}-test", output_dir=rendered)
            _compose(rendered, "docker-compose.yml", "config", "--quiet")
            checks[stage] = True
            if runtime:
                stage = "runtime"
                override = _isolation_override(original, source)
                filename = "verify.override.yml"
                (source / filename).write_text(yaml.dump(override, Dumper=_OverrideDumper), encoding="utf-8")
                try:
                    _compose(source, filename, "up", "--build", "--wait", "--wait-timeout", str(wait_timeout),
                             timeout=wait_timeout + 600)
                    base_url = app_deploy._base_url(source, app_deploy._env_map(source / ".env"), {}, "127.0.0.1")
                    result["probes"] = _probe(original, base_url, wait_timeout)
                    checks[stage] = True
                finally:
                    try:
                        _compose(source, filename, "down", "--volumes", "--remove-orphans", timeout=60)
                        checks["cleanup"] = True
                    except (ValueError, OSError, subprocess.TimeoutExpired):
                        checks["cleanup"] = False
                        result["cleanup_project"] = root.name
                if not checks["cleanup"]:
                    stage = "cleanup"
                    raise ValueError("Temporary project cleanup failed")
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as error:
        checks[stage] = False
        result["error"] = str(error) if type(error) is ValueError else type(error).__name__
    else:
        result["ok"] = True
    return result


def verify(apps: list[str], runtime: bool = False, wait_timeout: int = 120) -> dict:
    app_root = repo_path("apps")
    packages = {}
    for path in sorted(app_root.glob("*/variables.json")):
        if services.is_services_variables(json.loads(path.read_text(encoding="utf-8"))):
            packages[path.parent.name] = path.parent
    unknown = sorted(set(apps) - packages.keys())
    if unknown:
        raise ValueError("Not a service-centric application: " + ", ".join(unknown))
    if not packages:
        raise ValueError("No service-centric packages found")
    selected = dict.fromkeys(apps) if apps else packages
    results = [_verify_one(packages[name], runtime, wait_timeout) for name in selected]
    return {"ok": all(item["ok"] for item in results), "runtime": runtime, "results": results}