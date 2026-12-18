from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from libs import scan_state, sources, versions


@pytest.mark.parametrize("notes, image_status, expected", [
    ("- Fix CVE-2026-1234 in authentication", "verified", "verified"),
    ("- Fix container startup failure", "unconfirmed", "unconfirmed"),
    ("- Fix documentation for CVE-2026-1234", "verified", None),
    ("```md\n- Fix CVE-2026-1234\n```", "verified", None),
    (None, "verified", None),
])
def test_scan_recommends_only_evidence_backed_patches(monkeypatch, app_factory, notes, image_status, expected):
    image = "https://hub.docker.com/_/demo"
    releases = "https://github.com/demo/demo/releases"
    app_factory("demo", variables={"name": "demo", "release": True,
                                 "edition": [{"dist": "community", "version": ["4.2.1", "latest"]}],
                                 "upstream": {"image": image, "releases": releases}})
    monkeypatch.setattr(versions, "fetch_verified_candidates", lambda *args, **kwargs: (
        {"version": "5.0.0", "candidates": [{"version": "5.0.0"}, {"version": "4.2.2"}]}, None))
    lookups = []

    def release_notes(url, tag):
        assert (url, tag) == (releases, "4.2.2")
        return (notes, f"{releases}/tag/v4.2.2") if notes else None

    def exact_tag(url, tag):
        lookups.append((url, tag))
        return image_status

    monkeypatch.setattr(versions.sources, "github_patch_notes", release_notes)
    monkeypatch.setattr(versions.sources, "dockerhub_tag_status", exact_tag)
    result, = versions.scan_apps(app_filter="demo")
    assert result["latest_version"]["version"] == "5.0.0"
    assert result["configured_versions"] == ["4.2.1", "latest"]
    if expected:
        action, = result["version_actions"]
        assert (action["current"], action["target"], action["image_status"]) == ("4.2.1", "4.2.2", expected)
        assert lookups == [(image, "4.2.2")]
    else:
        assert result["version_actions"] == lookups == []
        assert result["recommendation"]["status"] == "candidate-review-required"
        assert result["recommendation"]["reason"] == "cross-line-candidate"
        assert result["review_actions"]
        assert "review" in result["recommendation_note"]


def test_postgresql_maintained_lines_do_not_replace_default_or_add_extra_alternates(monkeypatch):
    policy = {"strategy": "maintained-lines", "source": "postgresql-lifecycle", "compatibility_line": "17"}
    lines = [{"line": line, "alias": line, "latest": f"{line}.7", "source": "upstream", "supported": line != "14"}
             for line in ("19", "18", "17", "16", "14")]
    monkeypatch.setattr(versions.sources, "postgresql_lifecycle", lambda: (lines, None))
    monkeypatch.setattr(versions.sources, "dockerhub_tag_status", lambda *_: "verified")
    result = versions._scan_version_actions(policy, ["18.1", "latest"], "")
    assert [(action["action"], action["target"]) for action in result["version_actions"]] == [("add-option", "17")]
    assert [line["line"] for line in result["version_lines"]] == ["19", "18", "17", "16"]
    result = versions._scan_version_actions(policy, ["18", "14", "latest"], "")
    assert [action["action"] for action in result["version_actions"]] == ["remove-option"]


def test_parse_target_date():
    assert versions._parse_target_date("2026-08-20") == date(2026, 8, 20)
    assert versions._parse_target_date(None) == date.today()


@pytest.mark.parametrize("index_error", [None, "index unavailable"])
def test_scan_uses_configured_lifecycle_policy(repo_fixture, app_factory, monkeypatch, index_error):
    policy = repo_fixture / "metadata" / "maintenance.yaml"
    policy.write_text("version_selection:\n  demo:\n    strategy: all-supported\n    source: postgresql-lifecycle\n")
    app_factory("demo", variables={
        "name": "demo", "release": True, "upstream": {"image": "https://hub.docker.com/_/postgres"},
        "edition": [{"dist": "community", "version": ["18", "17.1", "14", "latest"]}],
    })
    rows = [
        {"major": major, "latestMinor": patch, "supported": supported}
        for major, patch, supported in [("19", "0", True), ("18", "7", True), ("17", "12", True), ("14", "25", False)]
    ]

    def fetch(url, **kwargs):
        if url == sources.POSTGRESQL_RELEASE_INDEX:
            return rows, None, index_error
        if url.endswith("/tags/19"):
            return {"name": "19"}, None, None
        assert url.endswith("/tags/17.12")
        return None, None, "image verification unavailable"

    monkeypatch.setattr(sources, "get_json_with_fallback", fetch)
    result = versions.scan_apps(app_filter="demo")[0]
    assert "version_baseline" not in result
    assert result["latest_version"] is None
    if index_error:
        assert result["version_status"] == "unavailable"
        assert result["version_actions"] == []
    else:
        assert result["version_status"] == "review-actions"
        assert [(item["action"], item.get("target"), item.get("image_status")) for item in result["version_actions"]] == [
            ("add-option", "19", "verified"), ("upgrade-line", "17.12", "unconfirmed"), ("remove-option", None, None),
        ]


def test_resolve_source_type_uses_upstream_image():
    assert versions.resolve_source_type({"upstream": {"image": "ghcr.io/org/app"}}) == "ghcr-tags"
    assert versions.resolve_source_type({"upstream": {"image": "https://hub.docker.com/_/x/tags"}}) == "dockerhub-tags"
    assert versions.resolve_source_type({"upstream": {"image": "https://gallery.ecr.aws/gravitational/teleport-distroless"}}) == "ecr-public"
    assert versions.resolve_source_type({}) == "unknown"


def test_scan_apps_plan_only_uses_current_versions_without_network(repo_fixture, app_factory):
    app_factory("wordpress", variables={
        "name": "wordpress",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/wordpress/tags"},
        "edition": [{"dist": "community", "version": ["6.9", "latest"]}],
    })

    result = versions.scan_apps(plan_only=True, app_filter="wordpress")

    assert result == [{
        "name": "wordpress",
        "status": "active",
        "cadence": "monthly",
        "update_policy": "patch-minor",
        "selected_by": "all-active",
        "target_date": date.today().isoformat(),
        "current_version": ["6.9", "latest"],
        "upstream_image": "https://hub.docker.com/_/wordpress/tags",
        "source_type": "dockerhub-tags",
        "release": True,
    }]


def test_batch_scan_skips_release_false_apps(repo_fixture, app_factory, monkeypatch):
    app_factory("draft-app", variables={
        "name": "draft-app",
        "release": False,
        "upstream": {"image": "https://hub.docker.com/_/draft/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    calls = []
    monkeypatch.setattr(versions, "fetch_candidates", lambda *args, **kwargs: calls.append(args) or (None, "unexpected"))
    monkeypatch.setattr(versions, "fetch_verified_candidates", lambda *args, **kwargs: calls.append(args) or (None, "unexpected"))

    result = versions.scan_apps()

    assert calls == []
    assert result[0]["scan_note"] == "Skipped because release=false"
    assert result[0]["version_status"] == "not-released"
    assert result[0]["latest_version"] is None
    assert result[0]["release"] is False


def test_single_app_scan_probes_even_when_release_false(repo_fixture, app_factory, monkeypatch):
    app_factory("draft-app", variables={
        "name": "draft-app",
        "release": False,
        "upstream": {"image": "https://hub.docker.com/_/draft/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    monkeypatch.setattr(versions, "fetch_candidates", lambda *args, **kwargs: ({"version": "1.1", "last_updated": "2026-01-01"}, None))

    result = versions.scan_apps(app_filter="draft-app")

    assert result[0]["latest_version"] == {"version": "1.1", "last_updated": "2026-01-01"}
    assert result[0]["release"] is False
    assert "error" not in result[0]


def test_scan_apps_uses_fetch_candidates_when_release_enabled(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", variables={
        "name": "demo",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    monkeypatch.setattr(versions, "fetch_candidates", lambda *args, **kwargs: ({"version": "1.1", "last_updated": "2026-01-01"}, None))

    result = versions.scan_apps(app_filter="demo")

    assert result[0]["latest_version"] == {"version": "1.1", "last_updated": "2026-01-01"}
    assert result[0]["version_status"] == "update-available"


def test_scan_apps_finds_stable_target_for_latest_only_channel(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", variables={
        "name": "demo",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": ["latest"]}],
    })
    calls = []

    def fake_fetch(source_type, url, current_version, **kwargs):
        calls.append(current_version)
        return {"version": "1.2.0", "last_updated": "2026-01-01"}, None

    monkeypatch.setattr(versions, "fetch_candidates", fake_fetch)

    result = versions.scan_apps(app_filter="demo")

    assert calls == ["latest"]
    assert result[0]["current_version"] == ["latest"]
    assert result[0]["latest_version"]["version"] == "1.2.0"
    assert result[0]["version_status"] == "update-available"


def test_scan_apps_does_not_assume_alias_covers_same_minor_patch(repo_fixture, app_factory, monkeypatch):
    app_factory("grafana", variables={
        "name": "grafana",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/r/grafana/grafana"},
        "edition": [{"dist": "community", "version": ["13.2", "latest"]}],
    })
    monkeypatch.setattr(
        versions,
        "fetch_candidates",
        lambda *args, **kwargs: ({"version": "13.2.4", "last_updated": "2026-10-13"}, None),
    )

    result = versions.scan_apps(app_filter="grafana")

    assert result[0]["version_status"] == "update-available"
    assert result[0]["current_tag_coverage"] == "unverified"
    assert result[0]["maintenance_candidate"]["version"] == "13.2.4"


@pytest.mark.parametrize("upstream_tags, expected_cross_line", [
    (["6.1.1", "5.2.18"], None),
    (["7.0.2", "7.0.1", "6.2.1", "6.1.1", "5.2.18"], "7.0.2"),
])
def test_scan_apps_keeps_default_line_patch_with_newer_editions(
    repo_fixture, app_factory, monkeypatch, upstream_tags, expected_cross_line,
):
    app_factory("django", variables={
        "name": "django",
        "release": True,
        "upstream": {"image": "https://github.com/django/django"},
        "edition": [{"dist": "community", "version": ["5.2.17", "6.1.1", "latest"]}],
    })
    monkeypatch.setattr(sources, "_github_tags_raw", lambda *args: (
        [{"name": tag, "last_updated": ""} for tag in upstream_tags], None,
    ))

    result = versions.scan_apps(app_filter="django")[0]

    assert [line["current"] for line in result["option_checks"]] == ["5.2.17", "6.1.1"]
    assert result["maintenance_candidate"]["version"] == "5.2.18"
    assert (result["cross_line_candidate"] or {}).get("version") == expected_cross_line
    assert result["latest_version"]["version"] == (expected_cross_line or "5.2.18")
    assert {item["version"] for item in result["latest_candidates"]}.isdisjoint({"6.1.1"})


@pytest.mark.parametrize("self_hosted_tags, expected", [
    (["self-hosted/v0.8.2", "self-hosted/v0.9.0-rc.1"], "self-hosted/v0.8.2"),
    (["self-hosted/v0.8.1"], None),
])
def test_scan_apps_scopes_pinned_github_release_series(
    repo_fixture, app_factory, monkeypatch, self_hosted_tags, expected,
):
    app_factory("supabase", variables={
        "name": "supabase",
        "release": True,
        "upstream": {
            "image": "https://github.com/supabase/supabase/releases/tag/self-hosted/v0.8.1",
            "releases": "https://github.com/supabase/supabase/tags",
        },
        "edition": [{"dist": "community", "version": ["0.8.1"]}],
    })
    monkeypatch.setattr(sources, "_github_tags_raw", lambda *args: (
        [{"name": tag, "last_updated": ""} for tag in ["v2.1.0", "cli/v3.0.0", *self_hosted_tags]], None,
    ))

    result = versions.scan_apps(app_filter="supabase")[0]

    assert (result["latest_version"] or {}).get("version") == expected
    assert result["version_status"] == ("update-available" if expected else "up-to-date")


@pytest.mark.parametrize("raw", ["v1.46.0", "0.64.1.x", "v0.64-lts", "invalid-tag"])
def test_scan_preserves_literal_current_versions(repo_fixture, app_factory, monkeypatch, raw):
    app_factory("demo", variables={
        "name": "demo", "release": True,
        "upstream": {"image": "https://hub.docker.com/r/org/demo"},
        "edition": [{"dist": "community", "version": [raw, "latest"]}],
    })
    calls = []
    monkeypatch.setattr(versions, "fetch_candidates", lambda *args, **kwargs: calls.append(args) or (None, None))
    result = versions.scan_apps(app_filter="demo")[0]
    assert result["current_version"] == [raw]
    if calls:
        assert calls[0][2] == raw
    else:
        assert result["error"] == "No valid current versions found"


def test_distribution_scan_shares_directory_response_and_keeps_unpublished_informational(app_factory, monkeypatch):
    root = app_factory("demo")
    editions = [{"dist": "community", "version": ["21.3.0", "19.3.0"]},
                {"dist": "enterprise", "version": ["19.3.0"]}]
    (root / "variables.json").write_text(json.dumps({"name": "demo", "edition": editions}))
    (root / "docker-compose.yml").unlink()
    for edition in editions:
        package = root / edition["dist"]
        package.mkdir()
        (package / ".env").write_text("")
        (package / "docker-compose.yml").write_text("services: {}\n")
        (package / "variables.json").write_text(json.dumps({
            "name": "demo", "edition": [edition], "release": edition["dist"] == "community",
            "upstream": {"image": "https://container-registry.oracle.com/database/enterprise",
                         "releases": "https://github.com/oracle/docker-images/tree/main/OracleDatabase/SingleInstance/dockerfiles"},
        }))
    calls = []

    def fetch(url, params, headers):
        calls.append(url)
        return [{"name": "23.26.0", "type": "dir"}], None, None

    monkeypatch.setattr(sources, "get_json_with_fallback", fetch)
    community, enterprise = versions.scan_apps(app_filter="demo")
    assert len(calls) == 1
    assert community["dist"] == "community" and community["version_status"] == "unverified"
    assert [line["current"] for line in community["option_checks"]] == ["19.3.0", "21.3.0"]
    assert community["version_actions"] == []
    assert enterprise["dist"] == "enterprise" and enterprise["version_status"] == "not-released"


def test_scan_keeps_prefixed_prerelease_candidate_and_display_version(repo_fixture, app_factory, monkeypatch):
    app_factory("dsh", variables={
        "name": "dsh", "release": True,
        "upstream": {"image": "https://github.com/deepseek-ai/deepseek-harness",
                     "releases": "https://github.com/deepseek-ai/deepseek-harness/releases"},
        "edition": [{"dist": "community", "version": ["0.1.7-rc.2", "latest"]}],
    })
    monkeypatch.setattr(versions, "fetch_verified_candidates", lambda *args, **kwargs: (
        {"version": "dsh-v0.3.0-rc.4", "last_updated": "2026-01-01"}, None))

    result = versions.scan_apps(app_filter="dsh")[0]

    assert "error" not in result
    assert result["latest_version"]["version"] == "dsh-v0.3.0-rc.4"
    assert result["latest_version"]["display_version"] == "0.3.0-rc.4"
    assert result["recommendation"]["status"] == "candidate-review-required"
    assert result["recommendation"]["reason"] == "prerelease-candidate"
    assert result["review_actions"][0]["tag"] == "dsh-v0.3.0-rc.4"
    assert result["review_actions"][0]["version"] == "0.3.0-rc.4"


def test_scan_prefers_two_part_alias_for_recommendation_tag(repo_fixture, app_factory, monkeypatch):
    app_factory("drupal", variables={
        "name": "drupal", "release": True,
        "upstream": {"image": "https://hub.docker.com/_/drupal"},
        "edition": [{"dist": "community", "version": ["11.4-apache", "latest"]}],
    })
    monkeypatch.setattr(versions, "fetch_candidates", lambda *args, **kwargs: ({
        "version": "12.0.1-apache", "last_updated": "2026-01-03",
        "candidates": [
            {"version": "12.0.1-apache", "last_updated": "2026-01-03"},
            {"version": "12.0-apache", "last_updated": "2026-01-01"},
        ],
    }, None))

    result = versions.scan_apps(app_filter="drupal")[0]

    assert result["latest_version"]["version"] == "12.0.1-apache"
    assert result["latest_version"]["display_version"] == "12.0-apache"
    assert result["latest_version"]["preferred_tag"] == "12.0-apache"
    assert result["recommendation"]["candidate"]["version"] == "12.0.1-apache"
    action = result["review_actions"][0]
    assert (action["tag"], action["target"], action["version"], action["detected_tag"]) == (
        "12.0-apache", "12.0-apache", "12.0-apache", "12.0.1-apache")


def test_scan_ignores_floating_main_declared_version(repo_fixture, app_factory, monkeypatch):
    app_factory("openwebui", variables={
        "name": "openwebui", "release": True,
        "upstream": {"image": "ghcr.io/open-webui/open-webui",
                     "releases": "https://github.com/open-webui/open-webui/releases"},
        "edition": [{"dist": "community", "version": ["0.11", "main"]}],
    })
    monkeypatch.setattr(versions, "fetch_verified_candidates", lambda *args, **kwargs: (
        {"version": "0.12", "last_updated": "2026-01-01"}, None))

    result = versions.scan_apps(app_filter="openwebui")[0]

    assert "error" not in result
    assert [line["current"] for line in result["option_checks"]] == ["0.11"]
    assert result["recommendation"]["status"] == "candidate-review-required"
    assert result["review_actions"]


def test_upstream_check_validates_declared_sources(repo_fixture, app_factory):
    app_factory("demo", variables={
        "name": "demo", "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo",
                     "releases": "https://example.com/demo/releases"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    app_factory("good", variables={
        "name": "good", "release": True,
        "upstream": {"image": "https://hub.docker.com/_/good",
                     "releases": "https://github.com/org/good/releases"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })

    results = {item["name"]: item for item in versions.check_upstreams()}

    assert results["demo"]["ok"] is False
    assert results["demo"]["issues"][0]["field"] == "upstream.releases"
    assert results["good"]["ok"] is True


def _variables(name: str, version: str = "1.0") -> dict:
    return {
        "name": name,
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": [version]}],
    }


def test_scan_apps_due_requires_state(repo_fixture, app_factory):
    app_factory("demo", variables=_variables("demo"))

    with pytest.raises(ValueError):
        versions.scan_apps(selection="due", target_date="2026-10-25")


def test_scan_apps_due_selection_uses_state_and_limit(repo_fixture, app_factory, monkeypatch):
    app_factory("alpha", variables=_variables("alpha"))
    app_factory("beta", variables=_variables("beta"))
    calls = []
    monkeypatch.setattr(
        versions,
        "fetch_candidates",
        lambda *args, **kwargs: calls.append(args) or (None, "boom"),
    )
    state = {
        "apps": {
            "alpha": {"ok_at": "2026-01-01T00:00:00Z", "attempt_at": "2026-01-01T00:00:00Z"},
            "beta": {"ok_at": "2026-01-01T00:00:00Z", "attempt_at": "2026-01-02T00:00:00Z"},
        }
    }

    result = versions.scan_apps(
        selection="due",
        state=state,
        target_date="2026-10-25",
        limit=1,
    )

    assert [item["name"] for item in result] == ["alpha"]
    assert len(calls) == 1


def test_scan_apps_due_skips_never_checked_app_outside_slot_window(repo_fixture, app_factory):
    app_factory("demo", variables=_variables("demo"))
    interval = scan_state.INTERVAL_DAYS["monthly"]
    slot = scan_state.stable_slot("demo", interval)
    day = date.fromordinal((date(2026, 1, 1).toordinal() // interval) * interval + slot + 2)

    result = versions.scan_apps(
        selection="due",
        state={"apps": {}},
        target_date=day.isoformat(),
    )

    assert result == []


def test_scan_apps_rejects_corrupt_state_entry(repo_fixture, app_factory):
    app_factory("demo", variables=_variables("demo"))

    with pytest.raises(scan_state.ScanStateError):
        versions.scan_apps(
            selection="due",
            state={"apps": {"demo": "bad"}},
            target_date="2026-10-25",
        )


def test_due_selection_skips_release_false_apps(repo_fixture, app_factory):
    variables = _variables("draft-app")
    variables["release"] = False
    app_factory("draft-app", variables=variables)
    state = {"apps": {"draft-app": {"ok_at": "2026-01-01T00:00:00Z"}}}

    result = versions.scan_apps(selection="due", state=state, target_date="2026-10-25")

    assert result == []


def test_scan_apps_rejects_non_object_state_apps(repo_fixture, app_factory):
    app_factory("demo", variables=_variables("demo"))

    with pytest.raises(scan_state.ScanStateError):
        versions.scan_apps(selection="due", state={"apps": []}, target_date="2026-10-25")
