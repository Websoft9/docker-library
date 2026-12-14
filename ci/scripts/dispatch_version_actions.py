from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from maintenance_scan_review import assert_action_baseline, build_update_child, parse_action_approval


TRUSTED_SCAN = "<!-- libs:trusted-version-scan -->\n"
JOURNAL = "<!-- libs:version-action-dispatch -->\n"
BOT = "github-actions[bot]"
COPILOT = {"copilot", "copilot-swe-agent", "copilot-swe-agent[bot]"}


def github(path, *, method="GET", data=None, token=None, paginate=False):
    args = ["gh", "api", "--method", method, path, "-H", "X-GitHub-Api-Version: 2022-11-28"]
    if paginate:
        args += ["--paginate", "--slurp"]
    if data is not None:
        args += ["--input", "-"]
    env = {**os.environ, "GH_TOKEN": token} if token else None
    output = subprocess.run(args, input=json.dumps(data) if data is not None else None,
                            capture_output=True, text=True, check=True, env=env).stdout
    return json.loads(output) if output.strip() else None


def flatten(pages):
    return [entry for page in pages for entry in page]


def dispatch(repo: str, event: dict, token: str, api=github) -> list[int]:
    issue = event["issue"]
    parent = issue["number"]
    repo_api = f"repos/{repo}"
    owner = quote(event["sender"]["login"], safe="")
    if event["sender"].get("type") != "User" or not token:
        raise ValueError("An authorized maintainer and assignment token are required")
    permission = api(f"{repo_api}/collaborators/{owner}/permission", token=token)
    if permission.get("permission") != "admin" and permission.get("role_name") not in {"admin", "maintain"}:
        raise ValueError("Version actions require admin or maintain permission")

    parent_api = f"{repo_api}/issues/{parent}"
    comments = flatten(api(f"{parent_api}/comments", paginate=True))
    bot_bodies = [comment for comment in comments if comment.get("user", {}).get("login") == BOT]
    snapshots = {comment["body"] for comment in bot_bodies if comment["body"].startswith(TRUSTED_SCAN)
                 and comment.get("created_at") == comment.get("updated_at")}
    if len(snapshots) != 1:
        raise ValueError("Missing or inconsistent trusted scan snapshot; run a new scan")
    journals = [comment for comment in bot_bodies if comment["body"].startswith(JOURNAL)]
    if len(journals) > 1:
        raise ValueError("Multiple dispatch records; reconcile before retrying")

    approval = parse_action_approval(issue["body"], snapshots.pop())
    state = {"approval": approval, "children": {}}
    comment_id = journals[0]["id"] if journals else None
    if journals:
        encoded = journals[0]["body"].removeprefix(JOURNAL).splitlines()[0].removeprefix("<!-- ").removesuffix(" -->")
        state = json.loads(base64.b64decode(encoded))
        if state["approval"] != approval:
            raise ValueError("This scan's approval is already locked; rerun the original approval or start a new scan")
    for item in approval["items"]:
        if not state["children"].get(item["app"], {}).get("dispatched"):
            assert_action_baseline(item)

    def persist():
        nonlocal comment_id
        encoded = base64.b64encode(json.dumps(state, sort_keys=True).encode()).decode()
        lines = [f"{JOURNAL}<!-- {encoded} -->", "### Approved version actions"]
        for item in approval["items"]:
            app = item["app"]
            entry = state["children"].get(app)
            if entry is not None and "number" in entry:
                number = entry["number"]
                status = "dispatched" if entry.get("dispatched") else "pending assignment"
                lines.append(f"- {app}: [#{number}](https://github.com/{repo}/issues/{number}) ({status})")
            else:
                lines.append(f"- {app}: {'creation pending confirmation' if entry is not None else 'pending'}")
        body = "\n".join(lines)
        if comment_id is None:
            comment_id = api(f"{parent_api}/comments", method="POST", data={"body": body})["id"]
        else:
            api(f"{repo_api}/issues/comments/{comment_id}", method="PATCH", data={"body": body})

    # Checkpoint before each create so an uncertain response cannot produce a duplicate on retry.
    numbers = []
    for item in approval["items"]:
        app = item["app"]
        child = build_update_child(item, str(parent))
        if app in state["children"]:
            entry = state["children"][app]
            if "number" not in entry:
                linked = flatten(api(f"{parent_api}/sub_issues", paginate=True))
                matches = [issue for issue in linked if issue.get("body") == child["body"]]
                if len(matches) != 1:
                    raise ValueError(f"Creation outcome unknown for {app}; reconcile and link its exact child before retrying")
                entry.update(number=matches[0]["number"], id=matches[0]["id"])
                persist()
        else:
            entry = state["children"][app] = {}
            persist()
            created = api(f"{repo_api}/issues", method="POST", data={key: child[key] for key in ("title", "body")}, token=token)
            entry.update(number=created["number"], id=created["id"])
            persist()

        number = entry["number"]
        if not entry.get("dispatched"):
            linked = {linked["id"] for linked in flatten(api(f"{parent_api}/sub_issues", paginate=True))}
            if entry["id"] not in linked:
                api(f"{parent_api}/sub_issues", method="POST", data={"sub_issue_id": entry["id"]})
            child_path = f"{repo_api}/issues/{number}"
            details = api(child_path)
            if details.get("body") != child["body"] or details.get("state") != "open":
                raise ValueError(f"Child #{number} changed or was closed; not assigning Copilot")
            if not any(person["login"].lower() in COPILOT for person in details.get("assignees", [])):
                if entry.get("assigning"):
                    raise ValueError(f"Assignment outcome unknown for #{number}; check Copilot assignment before retrying")
                entry["assigning"] = True
                persist()
                api(f"{child_path}/assignees", method="POST", token=token, data={
                    "assignees": ["copilot-swe-agent[bot]"],
                    "agent_assignment": {"target_repo": repo, "base_branch": "main", "custom_instructions": child["instructions"],
                                         "custom_agent": "", "model": ""},
                })
            entry.pop("assigning", None)
            entry["dispatched"] = True
            persist()
        numbers.append(number)
    return numbers


if __name__ == "__main__":
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        repo = os.environ["GITHUB_REPOSITORY"]
        dispatch(repo, event, os.environ.get("ASSIGNMENT_TOKEN", ""))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Version action dispatch stopped: {getattr(error, 'stderr', None) or error}", file=sys.stderr)
        raise SystemExit(1)