from __future__ import annotations

import json
import time
from datetime import date, datetime

import typer

from libs import http, scan_state, sources
from libs.metadata import active_app_dirs, resolve_app_metadata
from libs.output import print_output
from libs.package_layout import distribution_packages
from libs.sources import detect_source_type, fetch_candidates, fetch_verified_candidates, github_release_series
from libs.versioning import (
    get_current_versions, is_exact_patch_upgrade, normalize_tag, patch_fix_reason,
    plan_version_actions, same_minor, update_status, variant_score,
)
from packaging.version import Version, InvalidVersion


app = typer.Typer(help="Scan upstream versions", context_settings={"help_option_names": ["-h", "--help"]})


def _comparable(tag: str, reference: str | None = None) -> Version | None:
    try:
        return Version(normalize_tag(tag, reference))
    except InvalidVersion:
        return None


def _parse_target_date(raw_date: str | None) -> date:
    if not raw_date:
        return date.today()
    return datetime.strptime(raw_date, "%Y-%m-%d").date()


def _selected(app_name: str, selection: str, target_date: date, entry: dict | None) -> tuple[bool, str]:
    metadata = resolve_app_metadata(app_name)
    if metadata.status == "archived":
        return False, "archived"
    if selection == "all-active":
        return True, "all-active"
    if selection == "due":
        if entry is None:
            raise ValueError("state is required when selection is due")
        return scan_state.app_due(entry, metadata.cadence, app_name, target_date)
    return metadata.cadence == selection, metadata.cadence


def resolve_source_type(variables: dict) -> str:
    upstream = variables.get("upstream") or {}
    image = upstream.get("image")
    if image:
        return detect_source_type(image) or "unknown"
    return "unknown"


def _scan_version_actions(policy: dict, configured: list[str], image_url: str) -> dict:
    result = {"version_actions": [], "latest_version": None}
    if not isinstance(policy, dict) or policy.get("source") != "postgresql-lifecycle":
        return {**result, "version_status": "unavailable", "error": "Unsupported version selection policy"}
    strategy = policy.get("strategy")
    compatibility = policy.get("compatibility_line")
    if strategy not in ("all-supported", "maintained-lines") or (
        strategy == "maintained-lines" and not isinstance(compatibility, str) and compatibility is not None
    ):
        return {**result, "version_status": "unavailable", "error": "Unsupported version selection policy"}
    lines, error = sources.postgresql_lifecycle()
    if error:
        return {**result, "version_status": "unavailable", "error": error}
    actions = plan_version_actions(configured, lines)
    if strategy == "maintained-lines":
        has_alternate = any(tag.lower() != "latest" for tag in configured[1:])
        actions = [action for action in actions if action["action"] == "remove-option" or (
            not has_alternate and action["action"] == "add-option" and action["line"] == compatibility
        )]
    for action in actions:
        if action["action"] == "remove-option":
            action["reason"] = "Upstream support has ended"
        elif action["action"] == "add-option":
            action["reason"] = ("Configured compatibility line; the default stays unchanged"
                                if strategy == "maintained-lines" else "Upstream-supported version line")
    for action in actions:
        if target := action.get("target"):
            action["image_status"] = sources.dockerhub_tag_status(image_url, target)
    return {**result, "version_actions": actions, "version_lines": [line for line in lines if line["supported"]],
            "version_status": "review-actions" if actions else "up-to-date"}


def _record_patch_recommendation(payload: dict, edition: list[dict], releases: str | None, pending: list[dict], current: str) -> None:
    payload["version_actions"] = []
    if not pending:
        return
    payload["recommendation_note"] = "Candidates found; no qualifying package fix was confirmed"
    if payload["source_type"] != "dockerhub-tags" or not releases or (not payload.get("dist") and any(
        item.get("dist") != "community" and item.get("version") for item in edition
    )):
        return
    if not (candidate := next((item["version"] for item in pending if is_exact_patch_upgrade(current, item["version"])), None)):
        return
    if not (notes := sources.github_patch_notes(releases, candidate)) or not (reason := patch_fix_reason(notes[0])):
        return
    image_status = sources.dockerhub_tag_status(payload["upstream_image"], candidate)
    payload.pop("recommendation_note")
    payload["version_actions"] = [{"action": "upgrade-line", "current": current, "target": candidate,
                                   "image_status": image_status, "reason": reason, "source": notes[1]}]


def _scan_source_line(payload: dict, variables: dict, configured: list[str], current: str,
                      major_ahead: int, page_size: int) -> dict:
    source_type = payload["source_type"]
    image = payload["upstream_image"]
    series = github_release_series(image) if source_type.startswith("github-") else ""
    comparison = series + current.removeprefix(series) if series and current.lower() != "latest" else current
    releases = (variables.get("upstream") or {}).get("releases")
    release_source = detect_source_type(releases) if releases else None
    options = {"major_ahead": major_ahead, "page_size": page_size, "candidate_limit": 3}
    if releases:
        latest, error = fetch_verified_candidates(source_type, image, release_source or "github-tags", releases, current, **options)
    else:
        latest, error = fetch_candidates(source_type, image, current, **options)
    result = {"current": current, "version_actions": []}
    if error:
        return {**result, "version_status": "unavailable", "error": f"Failed to fetch tags: {error}"}
    ranked = (latest or {}).get("candidates", [latest] if latest else [])
    pending = [item for item in ranked if not any(
        _comparable(item["version"], comparison) == _comparable(tag, comparison)
        and variant_score(item["version"].removeprefix(series), tag.removeprefix(series))[0] == 0
        for tag in configured
    )]
    maintenance = next((item for item in pending if same_minor(item["version"], comparison)), None)
    result.update(
        maintenance_candidate=maintenance,
        cross_line_candidate=next((item for item in pending if not same_minor(item["version"], comparison)), None)
        if current.lower() != "latest" else None,
        latest_candidates=pending,
        version_status=update_status(comparison, pending[0] if pending else None),
    )
    if "github-dirs" in {release_source, source_type}:
        result.update(version_status="unverified", recommendation_note="Upstream directories only; registry images were not verified")
    else:
        context = {**payload, **result}
        _record_patch_recommendation(context, variables.get("edition", []), releases, pending, current)
        result["version_actions"] = context["version_actions"]
        if context.get("recommendation_note"):
            result["recommendation_note"] = context["recommendation_note"]
    baseline = _comparable(current, comparison)
    if maintenance and baseline and len(baseline.release) == 2 and not series and not source_type.startswith("github-"):
        result["current_tag_coverage"] = "unverified"
    return result


def _merge_source_lines(payload: dict, lines: list[dict]) -> None:
    def ranked(items):
        distinct = {item["version"]: item for item in items if item}
        return sorted(distinct.values(), key=lambda item: (_comparable(item["version"]) or Version("0"), item["version"]), reverse=True)

    candidates = ranked(item for line in lines for item in line.get("latest_candidates", []))
    payload.update(option_checks=lines, latest_candidates=candidates[:3], latest_version=next(iter(candidates), None),
                   version_actions=[action for line in lines for action in line["version_actions"]])
    for field in ("maintenance_candidate", "cross_line_candidate"):
        payload[field] = next(iter(ranked(line.get(field) for line in lines)), None)
    errors = list(dict.fromkeys(line["error"] for line in lines if line.get("error")))
    if errors:
        status = "unavailable" if all(line.get("error") for line in lines) else "partial"
        payload.update(error="; ".join(errors), version_status=status)
    elif any(line["version_status"] == "unverified" for line in lines):
        payload["version_status"] = "unverified"
    else:
        payload["version_status"] = next((line["version_status"] for line in lines if line.get("latest_candidates")), "up-to-date")
    notes = list(dict.fromkeys(line["recommendation_note"] for line in lines if line.get("recommendation_note")))
    if notes and not payload["version_actions"]:
        payload["recommendation_note"] = "; ".join(notes)
    if any(line.get("current_tag_coverage") == "unverified" for line in lines):
        payload["current_tag_coverage"] = "unverified"


def scan_apps(
    selection: str = "all-active",
    target_date: str | None = None,
    plan_only: bool = False,
    page_size: int = 100,
    major_ahead: int = 3,
    app_filter: str | None = None,
    network_timeout: float = 15.0,
    state: dict | None = None,
    limit: int | None = None,
) -> list[dict]:
    started = time.monotonic()
    http.reset_network_state(network_timeout)
    target = _parse_target_date(target_date)
    if selection == "due" and state is None:
        raise ValueError("state is required when selection is due")

    state_apps = (state or {}).get("apps")
    if state_apps is None:
        state_apps = {}
    if not isinstance(state_apps, dict):
        raise scan_state.ScanStateError("state.apps must be an object")
    candidates = []

    for app_dir in active_app_dirs():
        if app_filter and app_dir.name != app_filter:
            continue

        variables_path = app_dir / "variables.json"
        if not variables_path.exists():
            continue

        metadata = resolve_app_metadata(app_dir.name)
        entry = state_apps.get(app_dir.name)
        if entry is None:
            entry = {}
        if not isinstance(entry, dict):
            raise scan_state.ScanStateError(f"state entry for {app_dir.name} must be an object")
        included, selected_by = _selected(
            app_dir.name,
            selection,
            target,
            entry if state is not None else None,
        )
        if not included:
            continue

        variables = json.loads(variables_path.read_text(encoding="utf-8"))
        distributions = distribution_packages(app_dir)
        manifests = {dist: json.loads((path / "variables.json").read_text(encoding="utf-8"))
                 for dist, path in distributions.items()} if distributions else {None: variables}
        if selection == "due" and not any(manifest.get("release") for manifest in manifests.values()):
            continue

        candidates.append({
            "app_dir": app_dir,
            "metadata": metadata,
            "selected_by": selected_by,
            "manifests": manifests,
            "attempt_at": entry.get("attempt_at") or "",
        })

    if selection == "due":
        candidates.sort(key=lambda item: (item["attempt_at"], item["app_dir"].name))
    if limit and limit > 0:
        candidates = candidates[:limit]

    output = []

    for candidate, dist, variables in (
        (candidate, dist, variables) for candidate in candidates for dist, variables in candidate["manifests"].items()
    ):
        metadata = candidate["metadata"]
        selected_by = candidate["selected_by"]
        current_versions, all_versions = get_current_versions(variables.get("edition", []), dist or "community")
        reported_versions = all_versions if plan_only else [
            value for value in all_versions if str(value).lower() != "latest"
        ]
        if not reported_versions and all_versions and all(str(value).lower() == "latest" for value in all_versions):
            reported_versions = ["latest"]
        upstream = variables.get("upstream") or {}
        image_url = upstream.get("image") or ""
        payload = {
            "name": variables["name"],
            **({"dist": dist} if dist else {}),
            "status": metadata.status,
            "cadence": metadata.cadence,
            "update_policy": metadata.update_policy,
            "selected_by": selected_by,
            "target_date": target.isoformat(),
            "current_version": reported_versions,
            "upstream_image": image_url,
            "source_type": resolve_source_type(variables),
            "release": variables.get("release"),
        }

        if plan_only:
            output.append(payload)
            continue

        payload["configured_versions"] = all_versions
        if not variables.get("release", False) and (dist or not app_filter):
            payload["scan_note"] = "Skipped because release=false"
            payload["latest_version"] = None
            payload["version_status"] = "not-released"
            payload["network"] = http.network_snapshot()
            payload["scan_elapsed_ms"] = int((time.monotonic() - started) * 1000)
            output.append(payload)
            continue

        if not current_versions:
            payload["error"] = "No valid current versions found"
            payload["latest_version"] = None
            payload["network"] = http.network_snapshot()
            payload["scan_elapsed_ms"] = int((time.monotonic() - started) * 1000)
            output.append(payload)
            continue

        if metadata.version_selection is not None and dist in {None, "community"}:
            payload.update(_scan_version_actions(metadata.version_selection, list(map(str, all_versions)), image_url))
        else:
            configured = list(dict.fromkeys(map(str, all_versions)))
            concrete = sorted(tag for tag in configured if tag.lower() != "latest")
            active = [tag for tag in concrete if _comparable(tag, tag) is not None] if concrete else ["latest"]
            with sources.share_scan_responses():
                lines = [_scan_source_line(payload, variables, configured, tag, major_ahead, page_size) for tag in active]
            if not lines:
                payload.update(error="No valid current versions found", latest_version=None, version_status="unavailable")
            else:
                lines.extend({"current": tag, "error": f"Cannot compare declared version {tag!r}",
                              "version_status": "unavailable", "version_actions": []}
                             for tag in concrete if tag not in active)
                _merge_source_lines(payload, lines)

        payload["network"] = http.network_snapshot()
        payload["scan_elapsed_ms"] = int((time.monotonic() - started) * 1000)
        output.append(payload)

    return output


@app.command()
def scan(
    selection: str = typer.Option("all-active", help="all-active | due | weekly | monthly | quarterly"),
    target_date: str | None = typer.Option(None, "--date", help="Date used for cadence selection in YYYY-MM-DD format"),
    plan_only: bool = typer.Option(False, help="Only list selected apps without remote version checks"),
    max_pages: int = typer.Option(1, help="Deprecated; ignored"),
    page_size: int = typer.Option(100, help="Number of tags per Docker Hub page"),
    network_timeout: float = typer.Option(15.0, "--network-timeout", min=1.0, max=3600.0, help="Total seconds for upstream network checks"),
    as_json: bool = typer.Option(False, "--json", help="Machine-readable output"),
) -> None:
    _ = max_pages
    output = scan_apps(selection=selection, target_date=target_date, plan_only=plan_only, page_size=page_size, network_timeout=network_timeout)
    print_output(output, as_json)
