from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from _helpers import REPO_ROOT, load_build_module


review = load_build_module(
    "maintenance_scan_review",
    REPO_ROOT / "ci" / "scripts" / "maintenance_scan_review.py",
)


def legacy_issue(items, run_id, _run_url, _scan_date):
    records = [{**item, "app": item["name"], "current": item.get("current_version"),
                "latest": (item.get("latest_version") or {}).get("version")} for item in items]
    encoded = base64.urlsafe_b64encode(json.dumps({"run_id": run_id, "items": records}).encode()).decode().rstrip("=")
    body = "\n".join([review.WORKFLOW_MARKER, f"<!-- libs:scan-review-data:{encoded} -->", review.APPROVAL_START,
                      *(f"- [ ] {record['app']} | target: {record['latest'] or 'unknown'}" for record in records),
                      review.APPROVAL_END])
    return {"body": body}


@pytest.mark.skipif(shutil.which("jq") is None, reason="GitHub Actions workflow uses jq")
@pytest.mark.parametrize("mode", ["no-choice", "create", "rerun"])
def test_scan_workflow_publishes_only_choices_and_preserves_existing_issue(tmp_path, mode):
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/maintenance-scan.yml").read_text())
    script = next(step["run"] for step in workflow["jobs"]["scan"]["steps"] if step.get("id") == "review")
    (tmp_path / "ci").symlink_to(REPO_ROOT / "ci", target_is_directory=True)
    actions = [{"action": "add-option", "target": "17", "image_status": "verified"}] if mode == "create" else []
    (tmp_path / "scan.json").write_text(json.dumps([
        {"name": "postgresql", "current_version": ["18"], "version_actions": actions},
    ]))
    stub = tmp_path / "gh-stub.bash"
    stub.write_text("""
gh() {
    printf '%s\\n' "$*" >> api.log
    case "$*" in
        *'issues?state=all'*) printf '%s\\n' '[[{"number":4,"title":"Old date (run 123)","user":{"login":"github-actions[bot]"}}]]' ;;
        *'--method POST repos/owner/repo/issues --input'*)
            jq -e 'keys == ["body", "title"]' > submitted.json || return 1
            printf '%s\\n' 4 ;;
        *'issues/4/comments?per_page'*)
            if [[ "$MODE" == rerun ]]; then
                printf '%s\\n' '[[{"body":"<!-- libs:trusted-version-scan -->","user":{"login":"github-actions[bot]"}}]]'
            else
                printf '%s\\n' '[[]]'
            fi ;;
        *'--method POST repos/owner/repo/issues/4/comments'*) jq -er .body > snapshot.txt ;;
        *) return 1 ;;
    esac
}
""")
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}", "BASH_ENV": str(stub),
           "MODE": mode, "RUN_ID": "123", "RUN_URL": "https://example.com/run", "REPO": "owner/repo",
           "GITHUB_RUN_ATTEMPT": "2" if mode == "rerun" else "1", "GITHUB_OUTPUT": "output.txt",
           "GITHUB_STEP_SUMMARY": "summary.txt"}
    subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env, check=True, capture_output=True, text=True)
    if mode == "no-choice":
        assert not (tmp_path / "api.log").exists()
        assert not (tmp_path / "output.txt").exists()
    else:
        assert (tmp_path / "output.txt").read_text() == "number=4\n"
        calls = (tmp_path / "api.log").read_text()
        assert "PATCH" not in calls
        if mode == "create":
            assert calls.count("POST") == 2
            assert (tmp_path / "snapshot.txt").read_text().startswith("<!-- libs:trusted-version-scan -->\n")
        else:
            assert "POST" not in calls


def test_scan_issue_shows_actions_without_enabling_legacy_approval():
    issue = review.build_scan_review_issue([{
        "name": "postgresql", "version_actions": [
            {"action": "add-option", "target": "19", "image_status": "verified"},
            {"action": "remove-option", "current": "14", "blocked_by": "default-replacement-required"},
        ],
    }], "12345", "https://example.com/run", "2026-12-11")
    assert "- [ ] Add install option: 19" in issue["body"]
    assert "default-replacement-required" in issue["body"]
    assert "## Approval" not in issue["body"]
    with pytest.raises(ValueError, match="approve-updates label"):
        review.parse_approval(issue["body"], "/approve-updates postgresql")


@pytest.mark.parametrize("link_fails", [False, True])
def test_version_action_dispatch_merges_selection_and_reuses_child(tmp_path, monkeypatch, link_fails):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "ci" / "scripts"))
    dispatcher = load_build_module("dispatch_version_actions", REPO_ROOT / "ci" / "scripts" / "dispatch_version_actions.py")
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps" / "postgresql"
    app.mkdir(parents=True)
    (app / "variables.json").write_text(json.dumps({
        "edition": [{"dist": "community", "version": ["18", "14", "latest"]}],
    }))
    rendered = review.build_scan_review_issue([{
        "name": "postgresql", "current_version": ["18", "14"], "configured_versions": ["18", "14", "latest"],
        "version_actions": [
            {"action": "add-option", "target": "19", "image_status": "verified"},
            {"action": "remove-option", "current": "14"},
            {"action": "add-option", "target": "17", "image_status": "unconfirmed"},
        ],
    }], "123", "https://example.com/run", "2026-12-11")["body"]
    snapshot = review.DATA_MARKER_RE.search(rendered).group(0)
    assert "- [ ] Add install option: 17" not in rendered
    body = rendered.replace("- [ ]", "- [x]")
    event = {"sender": {"login": "maintainer", "type": "User"}, "issue": {"number": 1, "body": body}}
    approval = review.parse_action_approval(body, snapshot)
    assert [item["resulting_versions"] for item in approval["items"]] == [["18", "latest", "19"]]
    with pytest.raises(ValueError, match="edited"):
        review.parse_action_approval(body.replace("option: 19", "option: 20"), snapshot)

    comments = [{"body": dispatcher.TRUSTED_SCAN + snapshot, "user": {"login": dispatcher.BOT}}]
    linked = []
    created = []
    assigned = []

    def api(path, *, method="GET", data=None, **kwargs):
        if path.endswith("/permission"):
            return {"role_name": "maintain"}
        if path.endswith("/1/comments"):
            if method == "POST":
                comments.append({"id": 80, "user": {"login": dispatcher.BOT}, **data})
                return comments[-1]
            return [comments]
        if path.endswith("/issues/comments/80"):
            comments[-1].update(data)
        elif path.endswith("/issues") and method == "POST":
            created.append({"id": 40, "number": 2, **data})
            return created[-1]
        elif path.endswith("/sub_issues"):
            if method == "POST":
                if link_fails:
                    raise ValueError("could not link")
                linked.append({"id": data["sub_issue_id"]})
            else:
                return [linked]
        elif path.endswith("/issues/2"):
            return {"body": created[0]["body"], "state": "open", "assignees": []}
        elif path.endswith("/assignees"):
            assigned.append(data)
        else:
            pytest.fail(f"Unexpected API call: {method} {path}")

    if link_fails:
        with pytest.raises(ValueError, match="could not link"):
            dispatcher.dispatch("owner/repo", event, "test", api)
        assert not assigned
        link_fails = False
    assert dispatcher.dispatch("owner/repo", event, "test", api) == [2]
    (app / "variables.json").write_text(json.dumps({
        "edition": [{"dist": "community", "version": ["18", "latest", "19"]}],
    }))
    assert dispatcher.dispatch("owner/repo", event, "test", api) == [2]
    assert len(created) == len(assigned) == 1
    assert '"resulting_versions"' in created[0]["body"]
    event["issue"]["body"] = body.replace("- [x] Retire", "- [ ] Retire")
    with pytest.raises(ValueError, match="already locked"):
        dispatcher.dispatch("owner/repo", event, "test", api)


def test_review_candidate_issue_creates_assessment_child(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "ci" / "scripts"))
    dispatcher = load_build_module("dispatch_version_actions", REPO_ROOT / "ci" / "scripts" / "dispatch_version_actions.py")
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps" / "wordpress"
    app.mkdir(parents=True)
    (app / "variables.json").write_text(json.dumps({
        "edition": [{"dist": "community", "version": ["6.9", "latest"]}],
    }))
    rendered = review.build_scan_review_issue([{
        "name": "wordpress", "current_version": ["6.9", "latest"],
        "configured_versions": ["6.9", "latest"],
        "recommendation": {"status": "candidate-review-required", "reason": "no-release-notes-source",
                           "message": "New upstream version found; manual review is required"},
        "review_actions": [{"action": "review-update", "current": "6.9", "target": "7.0",
                            "tag": "7.0", "version": "7.0", "reason": "no-release-notes-source"}],
    }], "123", "https://example.com/run", "2026-12-11")
    body = rendered["body"]
    assert rendered["selectable_actions"] == 1
    assert "- Recommendation: New upstream version found; manual review is required (no-release-notes-source)" in body
    assert "- [ ] Assess update: 6.9 to 7.0 (no-release-notes-source)" in body
    snapshot = review.DATA_MARKER_RE.search(body).group(0)
    approval = review.parse_action_approval(body.replace("- [ ]", "- [x]"), snapshot)
    item, = approval["items"]
    assert item["review"] is True
    assert item["target"] == "7.0"
    assert item["current"] == ["6.9", "latest"]
    child = review.build_update_child(item, "1")
    assert child["title"] == "Assess update for wordpress"
    assert "Update assessment only" in child["body"]
    assert "Do not modify package files" in child["body"]
    review.assert_action_baseline(item)

    comments = [{"body": dispatcher.TRUSTED_SCAN + snapshot, "user": {"login": dispatcher.BOT}}]
    linked, created, assigned = [], [], []

    def api(path, *, method="GET", data=None, **kwargs):
        if path.endswith("/permission"):
            return {"role_name": "maintain"}
        if path.endswith("/1/comments"):
            if method == "POST":
                comments.append({"id": 80, "user": {"login": dispatcher.BOT}, **data})
                return comments[-1]
            return [comments]
        if path.endswith("/issues/comments/80"):
            comments[-1].update(data)
        elif path.endswith("/issues") and method == "POST":
            created.append({"id": 40, "number": 2, **data})
            return created[-1]
        elif path.endswith("/sub_issues"):
            if method == "POST":
                linked.append({"id": data["sub_issue_id"]})
            else:
                return [linked]
        elif path.endswith("/issues/2"):
            return {"body": created[0]["body"], "state": "open", "assignees": []}
        elif path.endswith("/assignees"):
            assigned.append(data)
        else:
            pytest.fail(f"Unexpected API call: {method} {path}")

    event = {"sender": {"login": "maintainer", "type": "User"}, "issue": {"number": 1, "body": body.replace("- [ ]", "- [x]")}}
    assert dispatcher.dispatch("owner/repo", event, "test", api) == [2]
    assert len(created) == len(assigned) == 1
    assert "Update assessment only" in created[0]["body"]


def test_default_retirement_is_rejected_even_with_an_addition():
    with pytest.raises(ValueError, match="default option"):
        review._apply_actions(["18", "latest"], [
            {"action": "remove-option", "current": "18"}, {"action": "add-option", "target": "19"},
        ])


def test_build_scan_review_issue_displays_all_apps_without_approving_candidates():
    result = review.build_scan_review_issue(
        [
            {
                "name": "wordpress",
                "cadence": "weekly",
                "current_version": ["6.9", "latest"],
                "latest_version": {"version": "7.0", "last_updated": "2026-10-20"},
                "version_status": "update-available",
                "update_policy": "patch-minor",
            },
            {
                "name": "mysql",
                "cadence": "monthly",
                "current_version": ["9.5"],
                "error": "registry timeout",
            },
            *({"name": f"app-{index}", "current_version": ["latest"]} for index in range(13)),
        ],
        "12345",
        "https://github.com/Websoft9/docker-library/actions/runs/12345",
        "2026-10-26",
    )

    assert result["title"] == "Maintenance scan review: 2026-10-26 (run 12345)"
    assert "<!-- libs:workflow=scan-review -->" in result["body"]
    assert result["selectable_actions"] == 0
    assert result["body"].count("### ") == 15
    assert "### wordpress\n\n- Current: 6.9\n- Upstream: 7.0" in result["body"]
    assert "- Check failed: registry timeout" in result["body"]
    assert "- Current: latest" in result["body"]
    assert "- [ ]" not in result["body"]

    marker = review.DATA_MARKER_RE.search(result["body"])
    assert marker
    encoded = marker.group(1) + "=" * (-len(marker.group(1)) % 4)
    payload = json.loads(base64.urlsafe_b64decode(encoded))
    assert payload["run_id"] == "12345"
    assert [item["app"] for item in payload["items"][:2]] == ["wordpress", "mysql"]
    assert payload["items"][0]["configured_versions"] == ["6.9", "latest"]
    assert payload["items"][1]["status"] == "undetermined"


def test_distribution_actions_are_scoped_but_share_one_child():
    issue = review.build_scan_review_issue([
        {"name": "oracle", "dist": dist, "current_version": ["1.0"],
         "version_actions": [{"action": "upgrade-line", "current": "1.0", "target": target,
                              "image_status": "verified"}]}
        for dist, target in [("community", "1.1"), ("enterprise", "1.2")]
    ], "1", "https://example.com", "2026-10-30")
    body = issue["body"]
    assert body.count("\n### oracle\n") == 1
    assert "action:oracle:community:1" in body
    assert "action:oracle:enterprise:1" in body
    approval = review.parse_action_approval(body.replace("- [ ]", "- [x]"), body)
    item, = approval["items"]
    assert [(change["dist"], change["resulting_versions"]) for change in item["distributions"]] == [
        ("community", ["1.1"]), ("enterprise", ["1.2"]),
    ]
    assert "Approved version changes by distribution" in review.build_update_child(item, "2")["body"]


def test_report_links_registry_and_preserves_exact_current_tags():
    issue = review.build_scan_review_issue([
        {"name": "inngest", "upstream_image": "https://hub.docker.com/r/inngest/inngest",
         "current_version": ["v1.46.0", "latest"]},
        {"name": "metabase", "current_version": ["0.64.1.x"]},
    ], "1", "https://example.com", "2026-10-30")
    assert "### [inngest](https://hub.docker.com/r/inngest/inngest)" in issue["body"]
    assert "- Current: 0.64.1.x" in issue["body"]


def test_report_lists_three_candidates_without_implicit_approval():
    issue = review.build_scan_review_issue([{
        "name": "metabase", "current_version": ["v0.64-lts"],
        "latest_version": {"version": "v0.65-lts"},
        "latest_candidates": [{"version": tag} for tag in ["v0.65-lts", "v0.66", "v0.65-core", "v0.67"]],
    }], "1", "https://example.com", "2026-10-30")
    assert "- Upstream: v0.65-lts, v0.66, v0.65-core" in issue["body"]
    assert "v0.67" not in issue["body"]
    assert issue["selectable_actions"] == 0


def test_parse_approval_accepts_only_apps_in_parent_scan(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps" / "wordpress"
    app.mkdir(parents=True)
    (app / "variables.json").write_text("{}", encoding="utf-8")
    issue = legacy_issue(
        [{"name": "wordpress", "current_version": ["6.9"], "version_status": "update-available"}],
        "12345",
        "https://github.com/Websoft9/docker-library/actions/runs/12345",
        "2026-10-26",
    )

    result = review.parse_approval(issue["body"], "/approve-updates wordpress")

    assert result["run_id"] == "12345"
    assert result["apps"] == ["wordpress"]
    assert result["items"][0]["app"] == "wordpress"


def test_parse_approval_uses_checked_checklist_and_target(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps" / "wordpress"
    app.mkdir(parents=True)
    (app / "variables.json").write_text("{}", encoding="utf-8")
    issue = legacy_issue(
        [
            {
                "name": "wordpress",
                "current_version": ["6.9"],
                "latest_version": {"version": "7.0"},
                "version_status": "update-available",
            },
            {
                "name": "mysql",
                "current_version": ["9.5"],
                "latest_version": {"version": "9.6"},
                "version_status": "update-available",
            },
        ],
        "12345",
        "https://github.com/Websoft9/docker-library/actions/runs/12345",
        "2026-10-26",
    )
    body = issue["body"].replace(
        "- [ ] wordpress | target: 7.0",
        "- [x] wordpress | target: 7.1",
    )

    result = review.parse_approval(body, "/approve-updates")

    assert result["apps"] == ["wordpress"]
    assert result["items"][0]["target"] == "7.1"


def test_approved_target_drives_child_title_and_initial_assignment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps/metabase"
    app.mkdir(parents=True)
    (app / "variables.json").write_text("{}")
    issue = legacy_issue(
        [{"name": "metabase", "latest_version": {"version": "v0.65.x"}}],
        "1", "https://example.com/run", "2026-10-30",
    )
    body = issue["body"].replace("- [ ] metabase | target: v0.65.x", "- [x] metabase | target: v0.64-lts")
    approved = review.parse_approval(body, "/approve-updates")
    child = review.build_update_child(approved["items"][0], "2209")
    assert child["title"] == "Update: metabase, target version: v0.64-lts"
    assert "Initial PR title: Update metabase to v0.64-lts" in child["body"]
    assert child["body"].index("Target version: v0.64-lts") < child["body"].index("Candidate version: v0.65.x")
    assert "v0.64-lts" in child["instructions"]
    assert "v0.65.x" not in child["instructions"]

    cleared = body.replace("target: v0.64-lts", "target: unknown")
    approved = review.parse_approval(cleared, "/approve-updates")
    assert approved["items"][0]["target"] is None
    with pytest.raises(ValueError, match="explicit approval target"):
        review.build_update_child(approved["items"][0], "2209")


def test_parse_approval_requires_a_checked_item_for_empty_command(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps" / "wordpress"
    app.mkdir(parents=True)
    (app / "variables.json").write_text("{}", encoding="utf-8")
    issue = legacy_issue(
        [{"name": "wordpress", "current_version": ["6.9"], "version_status": "update-available"}],
        "12345",
        "https://github.com/Websoft9/docker-library/actions/runs/12345",
        "2026-10-26",
    )

    with pytest.raises(ValueError, match="Check at least one app"):
        review.parse_approval(issue["body"], "/approve-updates")


@pytest.mark.parametrize(
    ("body", "comment", "message"),
    [
        ("not a scan review", "/approve-updates wordpress", "not a maintenance scan review"),
        ("<!-- libs:workflow=scan-review -->", "/approve-updates wordpress", "no valid scan-review data"),
    ],
)
def test_parse_approval_requires_scan_snapshot(body, comment, message):
    with pytest.raises(ValueError, match=message):
        review.parse_approval(body, comment)


def test_parse_approval_rejects_apps_not_in_scan(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = tmp_path / "apps" / "mysql"
    app.mkdir(parents=True)
    (app / "variables.json").write_text("{}", encoding="utf-8")
    issue = legacy_issue(
        [{"name": "wordpress", "current_version": ["6.9"], "version_status": "update-available"}],
        "12345",
        "https://github.com/Websoft9/docker-library/actions/runs/12345",
        "2026-10-26",
    )

    with pytest.raises(ValueError, match="App is not part of this scan"):
        review.parse_approval(issue["body"], "/approve-updates mysql")


def test_parse_approval_rejects_duplicate_and_non_command_text():
    issue = legacy_issue(
        [{"name": "wordpress", "current_version": ["6.9"], "version_status": "update-available"}],
        "12345",
        "https://github.com/Websoft9/docker-library/actions/runs/12345",
        "2026-10-26",
    )

    with pytest.raises(ValueError, match="exactly"):
        review.parse_approval(issue["body"], "Please /approve-updates wordpress")
    with pytest.raises(ValueError, match="only appear once"):
        review.parse_approval(issue["body"], "/approve-updates wordpress, wordpress")


def test_parse_approval_rejects_malformed_scan_items():
    encoded = base64.urlsafe_b64encode(
        json.dumps({"run_id": "1", "items": {"wordpress": {}}}).encode()
    ).decode().rstrip("=")
    body = f"<!-- libs:workflow=scan-review -->\n<!-- libs:scan-review-data:{encoded} -->"

    with pytest.raises(ValueError, match="data marker is invalid"):
        review.parse_approval(body, "/approve-updates wordpress")


def test_scan_workflow_writes_job_summary(tmp_path):
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/maintenance-scan.yml").read_text())
    script = next(
        step["run"] for step in workflow["jobs"]["scan"]["steps"]
        if step.get("name") == "Write job summary"
    )
    (tmp_path / "scan.json").write_text(json.dumps([
        {"name": "postgresql", "current_version": ["18"], "version_status": "up-to-date"},
    ]))
    (tmp_path / "state.json").write_text(json.dumps({"apps": {}}))
    summary = tmp_path / "summary.md"
    env = {
        **os.environ,
        "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}",
        "GITHUB_STEP_SUMMARY": str(summary),
        "TARGET_DATE": "2026-12-17",
        "DUE_WITHIN_DAYS": "0",
    }
    subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    content = summary.read_text()
    assert "| postgresql | 18 | n/a | up-to-date |" in content
