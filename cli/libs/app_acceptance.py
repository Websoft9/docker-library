from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml

from libs import app_tests, package_checks, services
from libs.app import _metadata_lock
from libs.package_layout import distribution_packages, resolve_package
from libs.repo import repo_path


RUNTIME_CHECKS = ("startup", "reachability", "authentication", "database", "persistence", "core", "cleanup")
EVIDENCE_STATES = {"passed", "failed", "blocked"}


def _evidence_key(app: str, dist: str | None, version: str, versions: list[str]) -> str:
    if not dist and len(versions) == 1:
        return app
    return f"{app}/{dist}:{version}" if dist else f"{app}:{version}"


def record_isolated_report(app: str, report: dict, *, dist: str | None = None, apply: bool = False) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", app):
        raise ValueError("Invalid application name")
    if not isinstance(report, dict) or report.get("runtime") is not True or not isinstance(report.get("results"), list):
        raise ValueError("Expected an app-tests --isolated JSON report")
    rows = [row for row in report["results"] if isinstance(row, dict) and row.get("app") == app
            and (dist is None or row.get("dist") == dist)]
    if len(rows) != 1:
        raise ValueError("Expected exactly one isolated result for the selected app; use --dist if needed")
    row = rows[0]
    dist = row.get("dist")
    if dist is not None and not isinstance(dist, str):
        raise ValueError("Invalid distribution in isolated report")
    verification, checks = row.get("verification"), row.get("checks")
    if not isinstance(verification, dict) or not isinstance(checks, dict) or verification.get("static") != "passed":
        raise ValueError("Isolated report must have passed static checks")
    startup, reachability = (verification.get(name) for name in ("startup", "reachability"))
    cleanup = checks.get("cleanup")
    if (startup not in ("passed", "failed") or reachability not in ("passed", "failed", "not-verified")
            or not isinstance(cleanup, bool) or (startup != "passed" and reachability != "not-verified")):
        raise ValueError("Invalid or missing isolated runtime results")

    outcomes = {
        "startup": (startup, "Isolated Compose startup/health wait"),
        "reachability": (reachability, "Isolated HTTP/TCP probe"),
        "cleanup": ("passed" if cleanup else "failed", "Isolated Compose teardown"),
    }
    evidence = {name: {"status": status, "evidence": f"{label}: {status}."}
                for name, (status, label) in outcomes.items() if status != "not-verified"}
    package = resolve_package(repo_path("apps", app), dist)
    evidence_path = repo_path("metadata", "app-runtime-evidence.json")

    def plan() -> tuple[dict, dict]:
        metadata = json.loads((package / "variables.json").read_text(encoding="utf-8"))
        versions = services.declared_versions(metadata)
        version = row.get("version")
        revision = package_checks.package_revision(package)
        if version not in versions or not revision or row.get("package_revision") != revision:
            raise ValueError("Isolated report does not match a declared version and the current package revision")
        records = json.loads(evidence_path.read_text(encoding="utf-8"))
        key = _evidence_key(app, dist, version, versions)
        previous = records.get(key)
        if previous and previous.get("version") == version and previous.get("package_revision") == revision:
            proposed = {**previous, "checks": {**previous["checks"], **evidence}}
        else:
            proposed = {"version": version, "package_revision": revision, "checks": evidence}
            if previous:
                proposed["history"] = [*previous.get("history", []),
                                       {key: value for key, value in previous.items() if key != "history"}]
        records[key] = proposed
        return records, {"app": app, "dist": dist, "applied": apply, "before": previous, "after": proposed}

    if not apply:
        return plan()[1]
    with _metadata_lock():
        records, result = plan()
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=evidence_path.parent, delete=False) as staged:
            temporary = Path(staged.name)
            try:
                json.dump(records, staged, indent=4, ensure_ascii=False)
                staged.write("\n")
                staged.close()
                temporary.chmod(evidence_path.stat().st_mode & 0o777)
                os.replace(temporary, evidence_path)
            finally:
                temporary.unlink(missing_ok=True)
        return result


def _package_inventory(package: Path, version: str, cases: dict) -> tuple[list[str], list[str]]:
    metadata = json.loads((package / "variables.json").read_text(encoding="utf-8"))
    compose_path = package / "docker-compose.yml"
    version_dir = package / "versions" / services.version_directory(metadata, version)
    variant = version_dir / compose_path.name
    if variant.is_file():
        compose_path = variant
    compose = (yaml.safe_load(compose_path.read_text(encoding="utf-8")) or {}) if compose_path.is_file() else {}
    version_map = services.version_services(metadata, version)
    declared = list((metadata["services"] if version_map is None else version_map).values())
    ports = [port for service in declared for port in service.get("ports", []) if port.get("public")]
    endpoints = [endpoint for port in ports for endpoint in port.get("endpoints", [])]
    dimensions = set()
    if any(endpoint.get("scheme") in {"http", "https", "ws", "wss"} for endpoint in endpoints):
        dimensions.add("http")
    dimensions.update(port.get("protocol", "tcp") for port in ports if not any(
        endpoint.get("scheme") in {"http", "https", "ws", "wss"} for endpoint in port.get("endpoints", [])
    ))
    if any(endpoint.get("credentials") for endpoint in endpoints):
        dimensions.add("authentication")
    if any(service.get("providers") for service in declared) or any(
        "db" in endpoint.get("roles", []) for endpoint in endpoints
    ):
        dimensions.add("database")
    if compose.get("volumes"):
        dimensions.add("named-volumes")
    if len(compose.get("services", {})) > 1:
        dimensions.add("multi-service")
    if any(service.get("profiles") for service in compose.get("services", {}).values()):
        dimensions.add("optional-profiles")
    core_cases = sorted(case["id"] for group in ("optional", "custom") for case in cases.get(group, [])
                        if case.get("level") == "core")
    return sorted(dimensions), core_cases


def _runtime_evidence(record: dict | None, version: str) -> dict:
    checks = {name: {"status": "not-verified"} for name in RUNTIME_CHECKS}
    if record is None or str(record["version"]) != version:
        return checks
    for name, entry in record["checks"].items():
        if name not in checks or entry.get("status") not in EVIDENCE_STATES or not entry.get("evidence"):
            raise ValueError(f"Invalid runtime evidence for {name}")
        checks[name] = dict(entry)
    return checks


def build_report() -> dict:
    evidence = json.loads(repo_path("metadata", "app-runtime-evidence.json").read_text(encoding="utf-8"))
    static_results = {(row["app"], row.get("dist")): row for row in package_checks.verify([])["results"]}
    case_results = {(row["app"], row.get("dist")): row for row in app_tests.check_case_definitions([])["results"]}
    entries = []
    packages = []
    for root in sorted(path for path in repo_path("apps").iterdir() if path.is_dir()):
        distributions = distribution_packages(root) if (root / "variables.json").is_file() else {}
        packages.extend((root.name, dist, package) for dist, package in (distributions or {None: root}).items())
    for name, dist, package in packages:
        static = static_results.get((name, dist))
        case_status = case_results.get((name, dist), {}).get("status", "not-verified")
        versions = []
        if static and static["ok"]:
            metadata = json.loads((package / "variables.json").read_text(encoding="utf-8"))
            versions = services.declared_versions(metadata)
        for version in versions or [""]:
            selection_status = case_status
            dimensions, core_cases = [], []
            if version:
                test_package = app_tests.test_package_for_version(package, version)
                try:
                    cases = app_tests.load_cases(name, test_package)
                    selection_status = "passed" if (test_package / "tests" / "cases.yml").is_file() else "not-declared"
                except (ValueError, OSError):
                    cases = {}
                    selection_status = "failed"
                dimensions, core_cases = _package_inventory(package, version, cases)
            record = evidence.get(_evidence_key(name, dist, version, versions))
            if record is None and not dist:
                legacy = evidence.get(name)
                if len(versions) <= 1 or (legacy and str(legacy["version"]) == version):
                    record = legacy
            revision = static.get("package_revision") if static and static["ok"] else None
            evidence_revision = record.get("package_revision") if record else None
            if record is None:
                match = "no-evidence"
            elif not version or str(record["version"]) != version:
                match = "version-mismatch"
            elif not evidence_revision:
                match = "historical-only"
            elif evidence_revision != revision:
                match = "revision-mismatch"
            else:
                match = "matched"
            entries.append({
                "app": name, "dist": dist, "version": version or None, "dimensions": dimensions, "core_cases": core_cases,
                "static": "passed" if static and static["ok"] else "failed",
                "case_definitions": selection_status,
                "evidence_version": record["version"] if record else None,
                "package_revision": revision,
                "evidence_revision": evidence_revision,
                "evidence_match": match,
                "historical_runtime": _runtime_evidence(record, str(record["version"])) if record and match != "matched" else None,
                "runtime": _runtime_evidence(record if match == "matched" else None, version),
            })
    summary = {
        name: dict(sorted(Counter(row["runtime"][name]["status"] for row in entries).items()))
        for name in RUNTIME_CHECKS
    }
    return {"ok": bool(entries) and all(row["static"] == "passed" and row["case_definitions"] in
                                      {"passed", "not-declared"} for row in entries),
            "app_count": len({row["app"] for row in entries}), "package_count": len(packages),
            "selection_count": len(entries), "runtime_summary": summary, "apps": entries}