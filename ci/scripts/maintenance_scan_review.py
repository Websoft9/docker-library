from __future__ import annotations

import argparse
import base64
import html
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit


WORKFLOW_MARKER = "<!-- libs:workflow=scan-review -->"
DATA_MARKER_RE = re.compile(r"<!-- libs:scan-review-data:([A-Za-z0-9_-]+) -->")
APPROVAL_START = "<!-- libs:approval-start -->"
APPROVAL_END = "<!-- libs:approval-end -->"
ACTION_START = "<!-- libs:version-actions-start -->"
ACTION_END = "<!-- libs:version-actions-end -->"
APP_SECTIONS = "app-sections-v1"
CURRENT_APP_SECTIONS = "app-sections-v2"
ACTION_LABELS = {"add-option": "Add install option", "upgrade-line": "Update version line",
                 "remove-option": "Retire from new installs"}
TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
CHECKLIST_RE = re.compile(r"^-\s*\[([ xX])\]\s*([^|]+?)\s*\|\s*target:\s*(.*?)\s*$")
APP_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$", re.IGNORECASE)


def build_update_child(item: dict, parent: str) -> dict:
    app = item["app"]
    if item.get("review"):
        if "distributions" in item:
            details = json.dumps(item["distributions"], indent=2)
            body = "\n".join([
                "<!-- libs:workflow=update-app -->", "<!-- libs:scan-review-child -->",
                f"<!-- libs:scan-review-child-key:{parent}:{app} -->", "", f"App: `{app}`", f"Parent: #{parent}",
                "", "## Update assessment only", "", "This is an assessment task, not an approved version change.",
                "Do not modify package files. Review the candidates against the current package and report whether an update is viable.",
                "", "```json", details, "```", ""
            ])
            return {"app": app, "title": f"Assess update for {app}", "body": body,
                    "instructions": "Read AGENTS.md and follow the update-assessment workflow for the listed candidates. "
                    "Assess only; do not change package files or substitute versions."}
        candidates = json.dumps(item.get("candidates") or [{"tag": item.get("tag"), "target": item.get("target")}], indent=2)
        body = "\n".join([
            "<!-- libs:workflow=update-app -->", "<!-- libs:scan-review-child -->",
            f"<!-- libs:scan-review-child-key:{parent}:{app} -->", "", f"App: `{app}`", f"Parent: #{parent}",
            "", "## Update assessment only", "", "This is an assessment task, not an approved version change.",
            "Do not modify package files. Review the candidate(s) against the current package and report whether an update is viable.",
            "", "```json", candidates, "```", ""
        ])
        return {"app": app, "title": f"Assess update for {app}", "body": body,
                "instructions": "Read AGENTS.md and follow the update-assessment workflow for the listed candidates. "
                "Assess only; do not change package files or substitute versions."}
    if "distributions" in item:
        approved = json.dumps(item["distributions"], indent=2)
        body = "\n".join([
            "<!-- libs:workflow=update-app -->", "<!-- libs:scan-review-child -->",
            f"<!-- libs:scan-review-child-key:{parent}:{app} -->", "", f"App: `{app}`", f"Parent: #{parent}",
            "", "## Approved version changes by distribution", "", "```json", approved, "```", "",
            "Validate each distribution baseline and update its package and root edition index together. "
            "Do not change other editions or migrate existing installations.",
        ])
        return {"app": app, "title": f"Update {app} install options", "body": body,
                "instructions": "Read AGENTS.md and apply only the approved changes to the named distributions. "
                "Run version-scoped validation for each affected package."}
    if "resulting_versions" in item:
        title = f"Update {app} install options"
        approved = json.dumps({key: item[key] for key in ("current", "actions", "resulting_versions")}, indent=2)
        body = "\n".join([
            "<!-- libs:workflow=update-app -->", "<!-- libs:scan-review-child -->",
            f"<!-- libs:scan-review-child-key:{parent}:{app} -->", "", f"App: `{app}`", f"Parent: #{parent}",
            "", "## Approved version changes", "", "```json", approved, "```", "",
            "Apply these actions together. Confirm the current community edition still matches the approved baseline; "
            "report drift instead of changing the plan. Evaluate each action and verify the resulting package. "
            "The first resulting version is the new-install default. Do not migrate existing installations.",
        ])
        return {"app": app, "title": title, "body": body,
                "instructions": "Read AGENTS.md and follow the update-app workflow. Assess and apply the exact approved "
                "version changes in the issue together, or report a blocker. Do not substitute versions. "
                "Run version-scoped validation for all new or affected options."}
    target = _clean_target(item.get("target"))
    if not target:
        raise ValueError(f"Set an explicit approval target for {app} before starting Copilot")
    title = f"Update: {app}, target version: {target}"
    pr_title = f"Update {app} to {target}"
    body = "\n".join([
        "<!-- libs:workflow=update-app -->",
        "<!-- libs:scan-review-child -->",
        f"<!-- libs:scan-review-child-key:{parent}:{app} -->",
        "",
        f"App: `{app}`",
        f"Target version: {target}",
        f"Initial PR title: {pr_title}",
        "",
        "The owner-approved checklist target above is authoritative. Use it from the initial "
        "branch/PR creation through implementation; do not replace it with a scan candidate "
        "or a newly discovered release. If it cannot be used, report the blocker instead.",
        "",
        f"Parent: #{parent}",
        f"Current version: {', '.join(item.get('current') or []) or 'unknown'}",
        "",
        "## Scan evidence (reference only; not the approved target)",
        f"Candidate version: {item.get('latest') or 'unknown'}",
        f"Scan result: {item.get('status') or 'planned'}",
        f"Scan error: {item['error']}" if item.get("error") else "",
    ])
    instructions = (
        f"Update {app} to the owner-approved target version {target}. "
        f"Use '{pr_title}' as the initial PR title, before implementation begins. "
        "The Target version in the child issue comes from the owner's approval checklist "
        "and overrides Candidate version and the parent scan table. "
        "Read AGENTS.md first. Use .github/skills/libs/SKILL.md and follow the update-app "
        "hidden marker in this issue. The canonical workflow documents and skills are under "
        "skills/. Work autonomously, run the repository quality gates, and let Copilot create "
        "the branch and pull request. Open the pull request as ready for review, not as a draft."
    )
    return {"app": app, "title": title, "body": body, "instructions": instructions}


def _display(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, list):
        value = ", ".join(str(part) for part in value)
    escaped = html.escape(str(value), quote=False)
    return escaped.replace("|", r"\|").replace("\r", " ").replace("\n", "<br>")


def _app_link(record: dict) -> str:
    label = _display(record["app"])
    url = str(record.get("upstream_image") or "")
    if urlsplit(url).scheme not in {"http", "https"}:
        return label
    return f"[{label}]({quote(url, safe=':/?=&%#@+~-._')})"


def _item_data(item: dict) -> dict:
    latest = item.get("latest_version")
    if isinstance(latest, dict):
        latest = latest.get("version")
    status = item.get("version_status")
    if item.get("error"):
        status = "undetermined"
    current = [
        value for value in (item.get("current_version") or [])
        if str(value).lower() != "latest"
    ]
    return {
        "app": item.get("name", ""),
        **({"dist": item["dist"]} if item.get("dist") else {}),
        "upstream_image": item.get("upstream_image"),
        "cadence": item.get("cadence"),
        "current": current,
        "latest": latest,
        "candidates": list(dict.fromkeys(
            candidate.get("display_version") or candidate["version"]
            for candidate in item.get("latest_candidates", [])
        ))[:3] or ([latest] if latest else []),
        "status": status or "planned",
        "error": item.get("error"),
        "update_policy": item.get("update_policy"),
        "version_actions": item.get("version_actions"),
        "recommendation": item.get("recommendation"),
        "review_actions": item.get("review_actions") or [],
        "recommendation_note": item.get("recommendation_note"),
        "version_lines": [line["line"] for line in item.get("version_lines", [])],
        "configured_versions": item.get("configured_versions", item.get("current_version") or []),
    }


def _clean_target(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip().strip("`").strip()
    if text.lower() in {"", "unknown", "n/a", "none", "—", "-"}:
        return None
    return text


def _parse_checklist(parent_body: str) -> list[tuple[bool, str, str | None]]:
    if APPROVAL_START not in parent_body or APPROVAL_END not in parent_body:
        return []
    section = parent_body.split(APPROVAL_START, 1)[1].split(APPROVAL_END, 1)[0]
    parsed: list[tuple[bool, str, str | None]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("- ["):
            continue
        match = CHECKLIST_RE.fullmatch(stripped)
        if not match:
            raise ValueError("Invalid approval checklist item")
        checked = match.group(1).lower() == "x"
        app = match.group(2).strip().strip("`").strip().lower()
        target = _clean_target(match.group(3))
        parsed.append((checked, app, target))
    return parsed


def _record_key(record: dict) -> tuple[str, str]:
    return record["app"], record.get("dist", "")


def _action_rows(records: list[dict], *, grouped: bool = False):
    for record in records:
        for index, action in enumerate(record.get("version_actions") or [], start=1):
            app = record["app"]
            dist = record.get("dist")
            scope = f"{app}:{dist}" if dist else app
            label = ACTION_LABELS[action["action"]]
            current, target = _display(action.get("current")), _display(action.get("target"))
            text = f"{app} | {label} | {current} to {target} [action:{app}:{index}]"
            if grouped:
                version = f"{current} to {target}" if action["action"] == "upgrade-line" else (
                    current if action["action"] == "remove-option" else target
                )
                reason = f" ({_review_text(action['reason'])})" if action.get("reason") else ""
                prefix = f"{_review_text(dist)}: " if dist else ""
                text = f"{prefix}{label}: {version}{reason} <!-- action:{scope}:{index} -->"
            selectable = not (action.get("blocked_by") or (grouped and record.get("error"))) and (
                action["action"] == "remove-option" or action.get("image_status") == "verified"
            )
            yield record, action, text, selectable


def _review_text(value: object) -> str:
    return re.sub(r"([\\`*_\[\]~])", r"\\\1", _display(value)).replace("<br>", " ")


def _review_rows(records: list[dict], *, grouped: bool = False):
    for record in records:
        for index, action in enumerate(record.get("review_actions") or [], start=1):
            app = record["app"]
            dist = record.get("dist")
            scope = f"{app}:{dist}" if dist else app
            current = _display(action.get("current"))
            target = _display(action.get("version") or action.get("target"))
            reason = action.get("reason")
            if grouped:
                prefix = f"{_review_text(dist)}: " if dist else ""
                suffix = f" ({_review_text(reason)})" if reason else ""
                text = f"{prefix}Assess update: {current} to {target}{suffix} <!-- review:{scope}:{index} -->"
            else:
                text = f"{app} | Assess update | {current} to {target} [review:{app}:{index}]"
            selectable = bool(target and target != "—" and not (grouped and record.get("error")))
            yield record, action, text, selectable


def _app_sections(records: list[dict], *, legacy_default: bool = False) -> list[str]:
    by_app = {_record_key(record): [] for record in records}
    for record, action, text, selectable in _action_rows(records, grouped=True):
        if selectable:
            by_app[_record_key(record)].append(f"- [ ] {text}")
        else:
            reason = action.get("blocked_by") or record.get("error") or action.get("image_status") or "unverified"
            by_app[_record_key(record)].append(f"- Not selectable: {text.split(' <!--', 1)[0]} ({_review_text(reason)})")
    for record, action, text, selectable in _review_rows(records, grouped=True):
        if selectable:
            by_app[_record_key(record)].append(f"- [ ] {text}")
        else:
            reason = record.get("error") or "invalid candidate"
            by_app[_record_key(record)].append(f"- Not selectable: {text.split(' <!--', 1)[0]} ({_review_text(reason)})")

    lines = []
    ordered = {}
    for record in records:
        ordered.setdefault(record["app"], []).append(record)
    for records_for_app in ordered.values():
        lines.extend([f"### {_app_link(records_for_app[0])}", ""])
        for record in records_for_app:
            lines.extend(_record_lines(record, by_app[_record_key(record)], legacy_default))
    return lines


def _record_lines(record: dict, actions: list[str], legacy_default: bool) -> list[str]:
    lines = []
    configured = record["configured_versions"]
    visible = [tag for tag in configured if str(tag).lower() != "latest"] or configured
    current = [_review_text(tag) for tag in visible]
    if legacy_default and not record.get("dist"):
        current = [f"**{_review_text(tag)}** (default)" if tag == configured[0] else _review_text(tag)
                   for tag in visible]
        if visible and configured[0] not in visible:
            current.append("floating default not shown")
    candidates = record["candidates"] or record["version_lines"]
    if dist := record.get("dist"):
        lines.extend([f"#### {_review_text(dist)}", ""])
    lines.extend([f"- Current: {', '.join(current) or 'Unknown'}",
                  f"- Upstream: {', '.join(_review_text(tag) for tag in candidates) or 'None reported'}"])
    recommendation = record.get("recommendation")
    if record["error"]:
        lines.append(f"- Check failed: {_review_text(record['error'])}")
    elif recommendation:
        message = recommendation.get("message") or record.get("recommendation_note") or "No action proposed"
        reason = recommendation.get("reason")
        suffix = f" ({_review_text(reason)})" if reason and reason not in {"up-to-date", "action-available"} else ""
        lines.append(f"- Recommendation: {_review_text(message)}{suffix}")
    elif record["recommendation_note"]:
        lines.append(f"- Recommendation: {_review_text(record['recommendation_note'])}")
    elif not actions:
        lines.append("- Recommendation: No action proposed")
    lines.extend([*actions, ""])
    return lines


def _selectable_actions(records: list[dict]) -> list[dict]:
    rows = [(record, "version", action, text) for record, action, text, selectable in
            _action_rows(records, grouped=True) if selectable]
    rows += [(record, "review", action, text) for record, action, text, selectable in
             _review_rows(records, grouped=True) if selectable]
    return [{"record": record, "kind": kind, "action": action, "text": text} for record, kind, action, text in rows]


def selectable_apps(items: list[dict]) -> list[str]:
    records = [_item_data(item) for item in items]
    return list(dict.fromkeys(row["record"]["app"] for row in _selectable_actions(records)))


def build_scan_review_issue(items: list[dict], run_id: str, run_url: str, scan_date: str) -> dict:
    records = [_item_data(item) for item in items]
    payload = {"run_id": str(run_id), "scan_date": scan_date, "layout": CURRENT_APP_SECTIONS, "items": records}
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    eligible = [row["record"]["app"] for row in _selectable_actions(records)]
    failures = sum(bool(record["error"]) for record in records)
    lines = [WORKFLOW_MARKER, f"<!-- libs:scan-run-id:{run_id} -->", f"<!-- libs:scan-review-data:{encoded} -->", "",
             f"Scanned: {len(records)} | Apps with choices: {len(set(eligible))} | Actions: {len(eligible)} | "
             f"No action: {len(records) - len(set(eligible)) - failures} | Checks failed: {failures}", ""]
    if eligible:
        lines.extend(["Check the actions to submit, then add `approve-updates` once. "
                      "Selected actions for the same app form one task.", "", ACTION_START])
    lines.extend(_app_sections(records))
    if eligible:
        lines.extend([ACTION_END, ""])
    elif not records:
        lines.extend(["No applications were due in this scan run.", ""])
    lines.append(f"[Full scan report (run #{run_id})]({run_url})")
    return {"title": f"Maintenance scan review: {scan_date} (run {run_id})", "body": "\n".join(lines),
            "selectable_actions": len(eligible)}


def _snapshot(body: str) -> dict:
    match = DATA_MARKER_RE.search(body)
    if not match:
        raise ValueError("Missing scan snapshot")
    encoded = match.group(1)
    return json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))


def _apply_actions(current: list[str], actions: list[dict]) -> list[str]:
    replacements = {}
    additions = []
    for action in actions:
        kind = action["action"]
        previous, target = action.get("current"), action.get("target")
        if kind == "add-option":
            if target in current:
                raise ValueError(f"Option already exists: {target}")
            additions.append(target)
        else:
            if previous not in current or previous in replacements:
                raise ValueError(f"Conflicting actions for option: {previous}")
            if kind == "remove-option" and previous == current[0]:
                raise ValueError("Cannot retire the default option without an approved replacement")
            replacements[previous] = target if kind == "upgrade-line" else None
        if kind != "remove-option" and (not isinstance(target, str) or not TAG_RE.fullmatch(target)):
            raise ValueError("Invalid target tag")
    result = [replacements.get(tag, tag) for tag in current] + additions
    result = [tag for tag in result if tag is not None]
    if not result or len(result) != len(set(result)):
        raise ValueError("Resulting version options must be nonempty and unique")
    return result


def assert_action_baseline(item: dict) -> None:
    app = item["app"]
    if item.get("review"):
        if "distributions" in item:
            for change in item["distributions"]:
                dist = change["dist"]
                variables = json.loads((Path("apps") / app / dist / "variables.json").read_text(encoding="utf-8"))
                current = [str(tag) for edition in variables.get("edition", [])
                           for tag in edition.get("version", [])]
                if not current or current != change["current"]:
                    raise ValueError(f"Version baseline changed for {app}/{dist}; scan again")
            return
        variables = json.loads((Path("apps") / app / "variables.json").read_text(encoding="utf-8"))
        current = [str(tag) for edition in variables.get("edition", [])
                   for tag in edition.get("version", [])]
        if not current or current != item["current"]:
            raise ValueError(f"Version baseline changed for {app}; scan again")
        return
    variables = json.loads((Path("apps") / app / "variables.json").read_text(encoding="utf-8"))
    if "distributions" in item:
        for change in item["distributions"]:
            dist = change["dist"]
            indexed = [{"dist": dist, "version": change["current"]}]
            child = Path("apps") / app / dist / "variables.json"
            manifest = json.loads(child.read_text(encoding="utf-8"))
            if (not manifest.get("release") or manifest.get("edition") != indexed
                    or indexed[0] not in variables["edition"]):
                raise ValueError(f"Version baseline changed for {app}/{dist}; scan again")
        return
    if any(edition.get("dist") != "community" and edition["version"] for edition in variables["edition"]):
        raise ValueError(f"Version-action approval requires a community-only package: {app}")
    current = [str(tag) for edition in variables["edition"] if edition.get("dist") == "community"
               for tag in edition["version"]]
    if not current or current != item["current"]:
        raise ValueError(f"Version baseline changed for {app}; scan again")


def parse_action_approval(parent_body: str, trusted_snapshot: str) -> dict:
    payload = _snapshot(trusted_snapshot)
    if _snapshot(parent_body) != payload:
        raise ValueError("Issue does not match the scan snapshot")
    if parent_body.count(ACTION_START) != 1 or parent_body.count(ACTION_END) != 1:
        raise ValueError("Missing or duplicated version-action checklist")
    section = parent_body.split(ACTION_START, 1)[1].split(ACTION_END, 1)[0]
    layout = payload.get("layout")
    grouped = layout in {APP_SECTIONS, CURRENT_APP_SECTIONS}
    rows = section.splitlines()
    if grouped:
        normalized = [re.sub(r"^- \[[xX]\] ", "- [ ] ", row) for row in rows]
        if normalized != ["", *_app_sections(payload["items"], legacy_default=layout == APP_SECTIONS)]:
            raise ValueError("Invalid, edited or duplicate version-action choice or app section")
        rows = [row for row in rows if row.startswith("- [")]
    version_choices = {text: (record, action) for record, action, text, selectable in
                       _action_rows(payload["items"], grouped=grouped) if selectable}
    review_choices = {text: (record, action) for record, action, text, selectable in
                      _review_rows(payload["items"], grouped=grouped) if selectable}
    selected_versions = {}
    selected_reviews = {}
    seen = set()
    for row in rows:
        if not row.strip():
            continue
        match = re.fullmatch(r"- \[([ xX])\] (.*)", row.strip())
        if not match or (match[2] not in version_choices and match[2] not in review_choices) or match[2] in seen:
            raise ValueError("Invalid, edited or duplicate version-action choice")
        seen.add(match[2])
        if match[1] != " ":
            if match[2] in version_choices:
                record, action = version_choices[match[2]]
                selected_versions.setdefault(_record_key(record), []).append(action)
            else:
                record, action = review_choices[match[2]]
                selected_reviews.setdefault(_record_key(record), []).append(action)
    if not selected_versions and not selected_reviews:
        raise ValueError("Select at least one action")
    if set(selected_versions) & set(selected_reviews):
        raise ValueError("Select version actions or a review candidate for an app, not both")
    approved = {}
    records = {_record_key(record): record for record in payload["items"]}
    for (app, dist), actions in sorted(selected_versions.items()):
        if not APP_NAME_RE.fullmatch(app) or (dist and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", dist)):
            raise ValueError("Invalid app or distribution name")
        current = records[app, dist]["configured_versions"]
        if not current:
            raise ValueError(f"Missing version baseline for {app}")
        actions = sorted(actions, key=lambda action: json.dumps(action, sort_keys=True))
        change = {"current": current, "actions": actions, "resulting_versions": _apply_actions(current, actions)}
        if dist:
            entry = approved.setdefault(app, {"app": app, "distributions": []})
            entry["distributions"].append({"dist": dist, **change})
        else:
            approved[app] = {"app": app, **change}
    for (app, dist), actions in sorted(selected_reviews.items()):
        if not APP_NAME_RE.fullmatch(app) or (dist and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", dist)):
            raise ValueError("Invalid app or distribution name")
        record = records[app, dist]
        review = {"dist": dist, "current": record["configured_versions"], "candidates": actions} if dist else {
            "current": record["configured_versions"], "candidates": actions}
        if dist:
            entry = approved.setdefault(app, {"app": app, "review": True, "distributions": []})
            entry["distributions"].append(review)
        else:
            target = actions[0].get("tag") or actions[0].get("target")
            approved[app] = {"app": app, "review": True, **review, "target": target,
                             "tag": target, "reason": actions[0].get("reason"),
                             "status": record.get("status"), "error": record.get("error"),
                             "latest": target, "version": actions[0].get("version") or target}
    return {"run_id": payload["run_id"], "items": list(approved.values())}


def parse_approval(parent_body: str, comment_body: str) -> dict:
    if WORKFLOW_MARKER not in parent_body:
        raise ValueError("This is not a maintenance scan review issue")

    data_match = DATA_MARKER_RE.search(parent_body)
    if not data_match:
        raise ValueError("This issue has no valid scan-review data marker")
    encoded = data_match.group(1)
    encoded += "=" * (-len(encoded) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("The scan-review data marker is invalid") from error

    if payload.get("layout") in {APP_SECTIONS, CURRENT_APP_SECTIONS}:
        raise ValueError("Use the approve-updates label for this issue")

    records = {}
    items = payload.get("items")
    if not isinstance(items, list):
        raise ValueError("The scan-review data marker is invalid")
    for item in items:
        if not isinstance(item, dict) or not item.get("app"):
            raise ValueError("The scan-review data marker is invalid")
        records[str(item["app"]).lower()] = item

    checklist = _parse_checklist(parent_body)
    names = [name for _, name, _ in checklist]
    if len(names) != len(set(names)):
        raise ValueError("Each app may only appear once in the approval checklist")
    target_by_app = {name: target for _, name, target in checklist}

    match = re.fullmatch(
        r"/approve-updates(?:\s+([a-z0-9][a-z0-9_-]*(?:\s*,\s*[a-z0-9][a-z0-9_-]*)*))?",
        comment_body.strip(),
        flags=re.IGNORECASE,
    )
    if not match:
        raise ValueError("Use exactly: /approve-updates or /approve-updates app1, app2")

    explicit = match.group(1)
    if explicit:
        requested = [part.strip().lower() for part in explicit.split(",")]
    else:
        requested = [name for checked, name, _ in checklist if checked]
        if not requested:
            raise ValueError("Check at least one app or list apps explicitly")
    if len(requested) != len(set(requested)):
        raise ValueError("Each app may only appear once in the approval list")

    approved = []
    approved_items = []
    for name in requested:
        if not APP_NAME_RE.fullmatch(name):
            raise ValueError(f"Invalid app name: {name}")
        item = records.get(name)
        if not item:
            raise ValueError(f"App is not part of this scan: {name}")
        if item.get("version_actions") is not None:
            raise ValueError(f"Version actions are report only: {name}")
        if not (Path("apps") / name / "variables.json").is_file():
            raise ValueError(f"App is not an active repository app: {name}")
        approved.append(name)
        # A present checklist row is authoritative, even if its target is unknown.
        # Never silently replace an owner's cleared target with the scan candidate.
        target = target_by_app[name] if name in target_by_app else _clean_target(item.get("latest"))
        approved_items.append({**item, "target": target})

    return {
        "run_id": str(payload.get("run_id", "")),
        "apps": approved,
        "items": approved_items,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or validate maintenance scan review issues")
    commands = parser.add_subparsers(dest="command", required=True)

    render = commands.add_parser("render")
    render.add_argument("--scan-file", required=True)
    render.add_argument("--run-id", required=True)
    render.add_argument("--run-url", required=True)
    render.add_argument("--scan-date", required=True)

    validate = commands.add_parser("validate")
    validate.add_argument("--parent-body-file", required=True)
    validate.add_argument("--comment-file", required=True)

    args = parser.parse_args()
    try:
        if args.command == "render":
            items = json.loads(Path(args.scan_file).read_text(encoding="utf-8"))
            payload = build_scan_review_issue(items, args.run_id, args.run_url, args.scan_date)
        else:
            parent_body = Path(args.parent_body_file).read_text(encoding="utf-8")
            comment_body = Path(args.comment_file).read_text(encoding="utf-8")
            payload = parse_approval(parent_body, comment_body)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
