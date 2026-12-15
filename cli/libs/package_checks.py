from __future__ import annotations

import hashlib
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
from libs.docker_project import has_project_resources
from libs.repo import repo_path


def _compose(directory: Path, filename: str, *args: str, timeout: int = 60, all_profiles: bool = False) -> str:
    files = ["-f", str(directory / "docker-compose.yml")]
    if filename != "docker-compose.yml":
        files.extend(["-f", str(directory / filename)])
    result = subprocess.run(
        ["docker", "compose", "--project-directory", str(directory), "-p", directory.parent.name,
         *files, *(["--profile", "*"] if all_profiles else []), *args],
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


def _ensure_unused_project(project: str) -> None:
    def inspect(command: list[str]) -> str:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True, timeout=60,
        )
        if result.returncode:
            raise ValueError(f"Unable to inspect existing Docker resources for {project}")
        return result.stdout

    if has_project_resources(project, inspect):
        raise ValueError(f"Refusing to use existing Docker resources for {project}")


class _PortOverride(list):
    pass


class _OverrideDumper(yaml.SafeDumper):
    pass


_OverrideDumper.add_representer(_PortOverride, lambda dumper, ports: dumper.represent_sequence("!override", ports))


def _isolation_override(compose: dict, directory: Path, *, instance_id: str | None = None) -> dict:
    for group in ("networks", "volumes", "configs", "secrets"):
        for item in (compose.get(group) or {}).values():
            if (item.get("external") or item.get("driver_opts")
                    or (item.get("name") and not item["name"].startswith(directory.parent.name + "_"))):
                raise ValueError(f"Runtime requires project-local {group}")
    overrides = {}
    for service_name, service in compose["services"].items():
        mode = service.get("network_mode", "")
        name = service.get("container_name")
        if ((name and (instance_id is None or name != f"{instance_id}-{service_name}"))
            or service.get("privileged") or service.get("devices")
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


def package_revision(package: Path) -> str | None:
    entries = []
    excluded = {".git", ".secrets", ".libs-instance.json", "v3-instances", "__pycache__"}
    for path in sorted(package.rglob("*")):
        relative = path.relative_to(package)
        if excluded.intersection(relative.parts):
            continue
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            return None
        if path.is_file():
            entries.append((relative.as_posix(), path.stat().st_mode & 0o777,
                            hashlib.sha256(path.read_bytes()).hexdigest()))
    manifest = json.dumps(entries, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(manifest).hexdigest()


def _root_compose_version(metadata: dict, original: dict, versions: list[str], env: dict) -> str | None:
    bindings = []
    for name, declaration in metadata.get("services", {}).items():
        service = original["services"][name] if declaration.get("image") or declaration.get("versionEnv") else {}
        if image := declaration.get("image"):
            reference = service.get("image") or ""
            repository = reference.split("@", 1)[0].rsplit(":", 1)[0]
            template = repository + ":" + (image.get("template") or "{version}")
            bindings.append((reference, template))
        if key := declaration.get("versionEnv"):
            bindings.append(((service.get("environment") or {}).get(key, env.get(key)), "{version}"))
    if not bindings:
        if sum(services.version_services(metadata, version) is None for version in versions) > 1:
            raise ValueError("Packages without edition image or environment bindings must declare a single version using root services")
        return next((version for version in versions if services.version_services(metadata, version) is None), None)
    for version in sorted(versions):
        if all(value == template.replace("{version}", version) for value, template in bindings):
            return version
    raise ValueError("Root Compose version bindings do not match any declared version")


def _verify_one(target: Path, runtime: bool, wait_timeout: int) -> dict:
    from libs.package_layout import package_app_name

    result = {"app": target.name, "ok": False, "checks": {}}
    checks = result["checks"]
    verification = dict.fromkeys(("static", "startup", "reachability", "core"), "not-verified")
    result["verification"] = verification
    stage = "gate"
    try:
        app_name = package_app_name(target)
        if app_name != target.name:
            result.update(app=app_name, dist=target.name)
            gate = validate.check_package(target, gate="all")
        else:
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
            result["package_revision"] = package_revision(source)
            original = json.loads(_compose(source, "docker-compose.yml", "config", "--format", "json", all_profiles=True))
            checks[stage] = True
            stage = "render"
            rendered = root / "rendered"
            instance_id = f"{root.name.replace('_', '-')}-test"
            metadata = json.loads((source / "variables.json").read_text(encoding="utf-8"))
            versions = list(dict.fromkeys(services.declared_versions(metadata)))
            root_version = _root_compose_version(metadata, original, versions, app_deploy._env_map(source / ".env"))
            primary_version = root_version or min(versions, default=None)
            if primary_version is not None and services.version_services(metadata, primary_version) is not None:
                version_gate = services.validate_services_app(target, version=primary_version)
                if not version_gate["ok"]:
                    raise ValueError(f"Version {primary_version}: " + "; ".join(version_gate["errors"]))
            instance = services.stage_instance(source, rendered, instance_id=instance_id,
                                               version=primary_version, network_name=None if runtime else "websoft9")
            result["version"] = instance.get("version")
            resolved = json.loads(_compose(rendered, "docker-compose.yml", "config", "--format", "json", all_profiles=True))
            if primary_version and resolved["services"].keys() != services.effective_services(source, metadata, primary_version).keys():
                raise ValueError(f"Version {primary_version}: Compose services do not match effective service declarations")
            if len(versions) > 1:
                result["checked_versions"] = [primary_version]
                for index, version in enumerate((item for item in versions if item != primary_version), start=1):
                    result["failed_version"] = version
                    expected_services = metadata["services"]
                    if services.version_services(metadata, version) is not None:
                        version_gate = services.validate_services_app(target, version=version)
                        if not version_gate["ok"]:
                            raise ValueError(f"Version {version}: " + "; ".join(version_gate["errors"]))
                        expected_services = services.effective_services(source, metadata, version)
                    alternate = root / f"alternate-{index}"
                    services.stage_instance(source, alternate, instance_id=instance_id,
                                            version=version, network_name="websoft9")
                    config = json.loads(_compose(alternate, "docker-compose.yml", "config", "--format", "json", all_profiles=True))
                    if config["services"].keys() != expected_services.keys():
                        raise ValueError(f"Version {version}: Compose services do not match effective service declarations")
                    result["checked_versions"].append(version)
                    del result["failed_version"]
            checks[stage] = True
            verification["static"] = "passed"
            if runtime:
                stage = "runtime"
                if any(service.get("profiles") for config in (original, resolved) for service in config["services"].values()):
                    original = json.loads(_compose(source, "docker-compose.yml", "config", "--format", "json"))
                    resolved = json.loads(_compose(rendered, "docker-compose.yml", "config", "--format", "json"))
                _isolation_override(original, source)
                override = _isolation_override(resolved, rendered, instance_id=instance_id)
                filename = "verify.override.yml"
                (rendered / filename).write_text(yaml.dump(override, Dumper=_OverrideDumper), encoding="utf-8")
                _ensure_unused_project(rendered.parent.name)
                try:
                    verification["startup"] = "failed"
                    _compose(rendered, filename, "up", "--build", "--wait", "--wait-timeout", str(wait_timeout),
                             timeout=wait_timeout + 600)
                    verification["startup"] = "passed"
                    base_url = app_deploy._base_url(rendered, app_deploy._env_map(rendered / ".env"), {}, "127.0.0.1")
                    verification["reachability"] = "failed"
                    result["probes"] = _probe(resolved, base_url, wait_timeout)
                    verification["reachability"] = "passed" if result["probes"] else "not-verified"
                    checks[stage] = True
                finally:
                    try:
                        _compose(rendered, filename, "down", "--volumes", "--remove-orphans", timeout=60)
                        checks["cleanup"] = True
                    except (ValueError, OSError, subprocess.TimeoutExpired):
                        checks["cleanup"] = False
                        result["cleanup_project"] = root.name
                if not checks["cleanup"]:
                    stage = "cleanup"
                    raise ValueError("Temporary project cleanup failed")
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as error:
        checks[stage] = False
        if stage in {"gate", "template", "render"}:
            verification["static"] = "failed"
        result["error"] = str(error) if type(error) is ValueError else type(error).__name__
    else:
        result["ok"] = True
    return result


def verify(apps: list[str], runtime: bool = False, wait_timeout: int = 120) -> dict:
    from libs.package_layout import distribution_packages

    app_root = repo_path("apps")
    packages = {}
    for path in sorted(app_root.glob("*/variables.json")):
        target = path.parent
        if apps and target.name not in apps:
            continue
        distributions = distribution_packages(target)
        if distributions:
            packages[target.name] = list(distributions.values())
        elif services.is_services_variables(json.loads(path.read_text(encoding="utf-8"))):
            packages[target.name] = [target]
    unknown = sorted(set(apps) - packages.keys())
    if unknown:
        raise ValueError("Not a service-centric application: " + ", ".join(unknown))
    if not packages:
        raise ValueError("No service-centric packages found")
    selected = dict.fromkeys(apps) if apps else packages
    results = [_verify_one(package, runtime, wait_timeout) for name in selected for package in packages[name]]
    return {"ok": all(item["ok"] for item in results), "runtime": runtime, "results": results}