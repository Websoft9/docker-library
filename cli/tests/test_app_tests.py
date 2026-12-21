from __future__ import annotations

import json
import types

import pytest
import requests
from typer.testing import CliRunner

from libs import app_tests, main


runner = CliRunner()


class DummyResponse:
    def __init__(self, status_code: int, url: str = "http://localhost:8080/"):
        self.status_code = status_code
        self.url = url


def test_named_instance_tests_saved_version_and_exact_project(repo_fixture, monkeypatch):
    project = "v3-demo-edition-check"
    package = repo_fixture / "build" / "v3-instances" / project
    package.mkdir(parents=True)
    (package / ".libs-instance.json").write_text(json.dumps({
        "app": "demo", "instance_id": "edition-check", "dist": "enterprise", "version": "2.0",
    }))
    (package / ".env").write_text("")
    (package / "docker-compose.yml").write_text("services:\n  database:\n    healthcheck: {test: [CMD, 'true']}\n")
    tests = package / "versions" / "2.0" / "tests"
    tests.mkdir(parents=True)
    (tests / "cases.yml").write_text("skip: [{id: compose-config}]\n")
    calls = []

    def run(command):
        calls.append(command)
        stdout = "container-id\n" if command[1] == "ps" else '{"Status":"running","Health":{"Status":"healthy"}}\n'
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(app_tests, "_run_subprocess", run)
    result = app_tests.run_app_tests("demo", target="local", instance_id="edition-check", wait_timeout=0)
    assert result["ok"] and result["dist"] == "enterprise" and result["version"] == "2.0"
    assert [command[1] for command in calls] == ["ps", "ps", "inspect"]
    assert f"label=com.docker.compose.project={project}" in calls[0]
    assert "label=com.docker.compose.service=database" in calls[0]
    assert calls[-1][-1] == "container-id"


def test_named_instance_health_check_uses_health_service(repo_fixture, monkeypatch):
    calls = []

    def run(command):
        calls.append(command)
        stdout = "container-id\n" if command[1] == "ps" else '{"Status":"running","Health":{"Status":"healthy"}}\n'
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(app_tests, "_run_subprocess", run)
    instance = {
        "path": str(repo_fixture),
        "project": "v3-demo-case",
        "package": repo_fixture,
        "state": {},
        "service": "nginx",
        "health_service": "api",
    }
    result = app_tests.run_case("demo", {"id": "container-healthy", "type": "container-healthy"}, {}, None, None, instance=instance)

    assert result["ok"]
    assert "label=com.docker.compose.service=api" in calls[0]
    assert calls[-1][-1] == "container-id"


def test_remote_named_instance_rejects_changed_checkout(app_factory, monkeypatch):
    from libs.package_checks import package_revision

    package = app_factory("demo")
    state = {"app": "demo", "instance_id": "case", "version": "1.0", "package_revision": package_revision(package)}

    def read(_context, command):
        content = json.dumps(state) if command.endswith(".libs-instance.json") else ""
        return types.SimpleNamespace(returncode=0, stdout=content)

    monkeypatch.setattr(app_tests, "_run_remote_script", read)
    instance, _, _ = app_tests._load_named_instance("demo", "case", {"app_target": "/apps/demo"})
    assert instance["package"] == package
    (package / "tests").mkdir(exist_ok=True)
    (package / "tests" / "cases.yml").write_text("optional: []\n")
    with pytest.raises(ValueError, match="does not match the deployed package"):
        app_tests._load_named_instance("demo", "case", {"app_target": "/apps/demo"})


def test_case_definition_gate_checks_version_owned_cases(app_factory):
    package = app_factory("demo", variables={"edition": [{"version": ["2.0", "3.0"]}]})
    directory = package / "versions" / "3.0" / "tests"
    directory.mkdir(parents=True)
    (directory / "cases.yml").write_text("unsupported: true\n")
    result = app_tests.check_case_definitions(["demo"])
    assert not result["ok"]
    assert "Version 3.0:" in result["results"][0]["error"]


def test_load_cases_and_env_resolution(repo_fixture, app_factory):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_LOGIN_USER=admin\nW9_LOGIN_PASSWORD=${W9_POWER_PASSWORD}\nW9_POWER_PASSWORD=secret\n",
    )
    cases_dir = repo_fixture / "apps" / "demo" / "tests"
    cases_dir.mkdir()
    (cases_dir / "cases.yml").write_text(
        "optional:\n  - id: console-login\n    type: http-basic\n    path: /admin/\n",
        encoding="utf-8",
    )

    assert app_tests.load_cases("demo")["optional"][0]["type"] == "http-basic"
    assert app_tests.load_env("demo")["W9_LOGIN_PASSWORD"] == "secret"


def test_load_env_strips_matching_outer_quotes(repo_fixture, app_factory):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET='8080'\nW9_URL=\"http://example.com\"\nW9_ID='demo'\n",
    )

    payload = app_tests.load_env("demo")

    assert payload["W9_HTTP_PORT_SET"] == "8080"
    assert payload["W9_URL"] == "http://example.com"
    assert payload["W9_ID"] == "demo"


def test_run_app_tests_with_mocked_cases(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_LOGIN_USER=admin\nW9_LOGIN_PASSWORD=secret\nW9_ID=demo\n",
    )
    cases_dir = repo_fixture / "apps" / "demo" / "tests"
    cases_dir.mkdir()
    (cases_dir / "cases.yml").write_text(
        "optional:\n  - id: console-login\n    type: http-basic\n    path: /admin/\n    expect_status: 200\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(app_tests, "_run_subprocess", lambda command: types.SimpleNamespace(returncode=0, stdout="demo Up", stderr=""))
    monkeypatch.setattr(app_tests.requests, "get", lambda *args, **kwargs: DummyResponse(200, url=args[0]))

    payload = app_tests.run_app_tests("demo")

    assert payload["ok"] is True
    assert [item["id"] for item in payload["results"]] == ["compose-config", "container-up", "web-access", "console-login"]
    assert payload["verification"] == {"compose": "passed", "startup": "passed", "core": "not-verified"}


@pytest.mark.parametrize("definition, error", [
    ("optional:\n\t- id: bad\n", "invalid YAML"),
    ("optional: [{id: bad, type: unknown}]", "unsupported case type"),
    ("custom: [{id: bad, type: script, script: ../outside.sh}]", "existing file under tests/"),
    ("optional: [{id: bad, type: web-access, expect_status: '200'}]", "HTTP status"),
])
def test_check_cases_reports_invalid_definitions_and_missing_files(app_factory, definition, error):
    target = app_factory("invalid") / "tests"
    target.mkdir()
    (target / "cases.yml").write_text(definition, encoding="utf-8")
    (target.parent / "outside.sh").touch()
    app_factory("no-cases")

    result = runner.invoke(main.app, ["app-tests", "--check-cases", "--json"])

    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert [(item["app"], item["status"]) for item in report["results"]] == [
        ("invalid", "failed"), ("no-cases", "not-declared"),
    ]
    assert error in report["results"][0]["error"]


@pytest.mark.parametrize("core, expected", [("passed", 0), ("failed", 1), ("not-verified", 1)])
def test_app_tests_require_core_uses_explicit_evidence(monkeypatch, core, expected):
    monkeypatch.setattr(app_tests, "run_app_tests", lambda *args, **kwargs: {
        "ok": core != "failed", "verification": {"core": core}, "results": [],
    })

    result = runner.invoke(main.app, ["app-tests", "--app", "demo", "--require-core", "--json"])

    assert result.exit_code == expected
    assert json.loads(result.stdout)["ok"] == (expected == 0)


def test_default_cases_add_container_healthy_when_healthcheck_exists(repo_fixture, app_factory):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n",
        compose="services:\n  demo:\n    container_name: ${W9_ID}\n    healthcheck:\n      test: ['CMD', 'true']\n",
    )

    cases = app_tests._default_cases(app_tests.load_env("demo"), app_tests.load_compose("demo"), "http://localhost:8080", "demo")

    assert [item["id"] for item in cases] == ["compose-config", "container-up", "container-healthy", "web-access"]


def test_main_service_skips_one_shot_init_and_prefers_public_service():
    compose = {
        "services": {
            "sample-init": {"restart": "no"},
            "sample-gateway": {"restart": "unless-stopped", "healthcheck": {"test": ["CMD", "true"]}},
        }
    }
    variables = {
        "services": {
            "sample-init": {"scope": "none"},
            "sample-gateway": {"scope": "public", "ports": [{"port": 8080, "public": True}]},
        }
    }

    assert app_tests._main_service_name("sample", compose, {}, variables) == "sample-gateway"
    assert app_tests._health_service_name("sample", compose, {}, variables) == "sample-gateway"


def test_health_service_uses_healthcheck_service_when_public_service_has_none():
    compose = {
        "services": {
            "api": {"healthcheck": {"test": ["CMD", "true"]}},
            "nginx": {},
        }
    }
    variables = {
        "services": {
            "api": {"scope": "internal"},
            "nginx": {"scope": "public", "ports": [{"port": 80, "public": True}]},
        }
    }

    assert app_tests._main_service_name("sample", compose, {}, variables) == "nginx"
    assert app_tests._health_service_name("sample", compose, {}, variables) == "api"
    cases = app_tests._default_cases({}, compose, "http://localhost", "sample", variables)
    assert [item["id"] for item in cases] == ["compose-config", "container-up", "container-healthy", "web-access"]


def test_select_container_line_prefers_exact_match_over_prefixed_worker_name():
    stdout = "activepieces-worker Up 1 minute\nactivepieces Up 1 minute\n"

    assert app_tests._select_container_line(stdout, "activepieces") == "activepieces Up 1 minute"


def test_skip_suppresses_required_case(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_LOGIN_USER=admin\nW9_LOGIN_PASSWORD=secret\nW9_ID=demo\n",
    )
    cases_dir = repo_fixture / "apps" / "demo" / "tests"
    cases_dir.mkdir()
    (cases_dir / "cases.yml").write_text(
        "skip:\n  - id: web-access\n    reason: no web check\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(app_tests, "_run_subprocess", lambda command: types.SimpleNamespace(returncode=0, stdout="demo Up", stderr=""))
    monkeypatch.setattr(app_tests.requests, "get", lambda *args, **kwargs: DummyResponse(200, url=args[0]))

    payload = app_tests.run_app_tests("demo")

    assert [item["id"] for item in payload["results"]] == ["compose-config", "container-up"]


def test_app_tests_cli_contract(monkeypatch):
    monkeypatch.setattr(
        app_tests,
        "run_app_tests",
        lambda app_name=None, base_url=None, target=None, ssh_host=None, ssh_user=None, ssh_secret_path=None, deploy_root=None, wait_timeout=60, wait_interval=5, progress=None, verbose=False: {
            "app": app_name,
            "base_url": base_url,
            "target": target or "local",
            "ok": True,
            "results": [],
        },
    )

    result = runner.invoke(main.app, ["app-tests", "--app", "demo", "--base-url", "http://localhost:8080", "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["app"] == "demo"
    assert payload["base_url"] == "http://localhost:8080"


def test_app_tests_cli_forwards_target(monkeypatch):
    calls = {}

    def fake_run_app_tests(app_name=None, **kwargs):
        calls["app_name"] = app_name
        calls.update(kwargs)
        return {"app": app_name, "target": kwargs.get("target") or "local", "ok": True, "results": []}

    monkeypatch.setattr(app_tests, "run_app_tests", fake_run_app_tests)

    result = runner.invoke(main.app, ["app-tests", "--app", "demo", "--target", "local", "--json"])

    assert result.exit_code == 0
    assert calls["app_name"] == "demo"
    assert calls["target"] == "local"


def test_app_tests_cli_forwards_wait_options(monkeypatch):
    calls = {}

    def fake_run_app_tests(app_name=None, **kwargs):
        calls["app_name"] = app_name
        calls.update(kwargs)
        return {"app": app_name, "ok": True, "results": []}

    monkeypatch.setattr(app_tests, "run_app_tests", fake_run_app_tests)

    result = runner.invoke(main.app, ["app-tests", "--app", "demo", "--wait-timeout", "90", "--wait-interval", "3", "--json"])

    assert result.exit_code == 0
    assert calls["app_name"] == "demo"
    assert calls["wait_timeout"] == 90
    assert calls["wait_interval"] == 3


def test_run_app_tests_stops_after_required_failure(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_LOGIN_USER=admin\nW9_LOGIN_PASSWORD=secret\nW9_ID=demo\n",
    )
    cases_dir = repo_fixture / "apps" / "demo" / "tests"
    cases_dir.mkdir()
    (cases_dir / "cases.yml").write_text(
        "optional:\n  - id: console-login\n    type: http-basic\n    level: core\n    path: /admin/\n    expect_status: 200\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(app_tests, "_run_subprocess", lambda command: types.SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(
        app_tests.requests,
        "get",
        lambda *args, **kwargs: (_ for _ in ()).throw(requests.ConnectionError("connection refused")),
    )

    monkeypatch.setattr(app_tests.time, "sleep", lambda seconds: None)
    payload = app_tests.run_app_tests("demo", wait_timeout=1, wait_interval=1)

    assert payload["ok"] is False
    assert [item["id"] for item in payload["results"]] == ["compose-config", "container-up"]
    assert payload["verification"] == {"compose": "passed", "startup": "failed", "core": "not-verified"}


def test_run_app_tests_http_failure_is_structured(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_LOGIN_USER=admin\nW9_LOGIN_PASSWORD=secret\nW9_ID=demo\n",
    )

    def fake_run(command):
        if command[:2] == ["docker", "ps"]:
            return types.SimpleNamespace(returncode=0, stdout="demo Up\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(app_tests, "_run_subprocess", fake_run)
    monkeypatch.setattr(
        app_tests.requests,
        "get",
        lambda *args, **kwargs: (_ for _ in ()).throw(requests.ConnectionError("connection refused")),
    )

    monkeypatch.setattr(app_tests.time, "sleep", lambda seconds: None)
    payload = app_tests.run_app_tests("demo", wait_timeout=1, wait_interval=1)

    assert payload["ok"] is False
    assert [item["id"] for item in payload["results"]] == ["compose-config", "container-up", "web-access"]
    assert payload["results"][-1]["error"] == "connection refused"


def test_run_app_tests_retries_until_web_check_succeeds(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n",
    )
    attempts = {"count": 0}

    def fake_run(command):
        if command[:2] == ["docker", "ps"]:
            return types.SimpleNamespace(returncode=0, stdout="demo Up\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    def fake_get(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise requests.ConnectionError("not ready")
        return DummyResponse(200, url=args[0])

    monkeypatch.setattr(app_tests, "_run_subprocess", fake_run)
    monkeypatch.setattr(app_tests.requests, "get", fake_get)
    monkeypatch.setattr(app_tests.time, "sleep", lambda seconds: None)

    payload = app_tests.run_app_tests("demo", wait_timeout=1, wait_interval=1)

    assert payload["ok"] is True
    assert attempts["count"] == 3
    assert payload["results"][2]["id"] == "web-access"


def test_run_app_tests_retries_remote_compose_config(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n")
    secret_path = repo_fixture / ".secrets" / "ssh" / "default.pem"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n", encoding="utf-8")
    attempts = {"compose-config": 0}

    monkeypatch.setattr(app_tests.remote, "default_target", lambda: "remote")
    monkeypatch.setattr(app_tests.remote, "ssh_host", lambda value=None: value or "1.2.3.4")
    monkeypatch.setattr(app_tests.remote, "ssh_user", lambda value=None: value or "root")
    monkeypatch.setattr(app_tests.remote, "resolve_secret_path", lambda value=None: secret_path)
    monkeypatch.setattr(app_tests.remote, "deploy_root", lambda value=None: value or "/websoft9/library/apps")
    monkeypatch.setattr(
        app_tests.remote,
        "preflight_ssh",
        lambda host, user, secret_path: types.SimpleNamespace(returncode=0, stdout="", stderr=""),
    )

    def fake_run_case(app_name, case, env, base_url, remote_ctx):
        if case["type"] == "compose-config":
            attempts["compose-config"] += 1
            return {"id": case.get("id") or case["type"], "ok": attempts["compose-config"] >= 2, "stdout": "", "stderr": ""}
        return {"id": case.get("id") or case["type"], "ok": False, "stdout": "", "stderr": ""}

    monkeypatch.setattr(app_tests, "run_case", fake_run_case)
    monkeypatch.setattr(app_tests.time, "sleep", lambda seconds: None)

    payload = app_tests.run_app_tests("demo", wait_timeout=1, wait_interval=1)

    assert payload["ok"] is False
    assert attempts["compose-config"] == 2
    assert payload["results"][0]["id"] == "compose-config"
    assert payload["results"][0]["ok"] is True


def test_run_app_tests_container_healthy_reads_inspect_state(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n",
        compose="services:\n  demo:\n    container_name: ${W9_ID}\n    healthcheck:\n      test: ['CMD', 'true']\n",
    )

    def fake_run(command):
        if command[:2] == ["docker", "ps"]:
            return types.SimpleNamespace(returncode=0, stdout="demo Up\n", stderr="")
        if command[:2] == ["docker", "inspect"]:
            return types.SimpleNamespace(returncode=0, stdout=json.dumps({"Status": "running", "Health": {"Status": "healthy"}}), stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(app_tests, "_run_subprocess", fake_run)
    monkeypatch.setattr(app_tests.requests, "get", lambda *args, **kwargs: DummyResponse(200, url=args[0]))

    payload = app_tests.run_app_tests("demo")

    assert payload["ok"] is True
    assert [item["id"] for item in payload["results"]] == ["compose-config", "container-up", "container-healthy", "web-access"]
    assert payload["results"][2]["health"] == "healthy"


def test_run_app_tests_remote_preflight_failure_stops_immediately(repo_fixture, app_factory, monkeypatch):
    app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n",
    )
    secret_path = repo_fixture / ".secrets" / "ssh" / "default.pem"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n", encoding="utf-8")

    monkeypatch.setattr(app_tests.remote, "default_target", lambda: "remote")
    monkeypatch.setattr(app_tests.remote, "ssh_host", lambda value=None: value or "1.2.3.4")
    monkeypatch.setattr(app_tests.remote, "ssh_user", lambda value=None: value or "root")
    monkeypatch.setattr(app_tests.remote, "resolve_secret_path", lambda value=None: secret_path)
    monkeypatch.setattr(app_tests.remote, "deploy_root", lambda value=None: value or "/websoft9/library/apps")
    monkeypatch.setattr(
        app_tests.remote,
        "preflight_ssh",
        lambda host, user, secret_path: types.SimpleNamespace(returncode=255, stdout="", stderr="ssh: connect to host 1.2.3.4 port 22: Connection refused"),
    )

    payload = app_tests.run_app_tests("demo")

    assert payload["ok"] is False
    assert payload["target"] == "remote"
    assert [item["id"] for item in payload["results"]] == ["remote-connect"]
    assert "Connection refused" in payload["results"][0]["error"]


def test_remote_context_accepts_legacy_remote_path_profile(repo_fixture, app_factory):
    app_factory("demo", env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n")
    secret_path = repo_fixture / ".secrets" / "ssh" / "default.pem"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n", encoding="utf-8")
    (repo_fixture / ".secrets" / "remote.env").write_text(
        "TARGET=remote\nSSH_HOST=1.2.3.4\nSSH_USER=root\nSSH_SECRET_PATH=.secrets/ssh/default.pem\nREMOTE_PATH=/legacy/apps\n",
        encoding="utf-8",
    )

    remote_ctx = app_tests._remote_context("demo", "remote", None, None, None, None)

    assert remote_ctx is not None
    assert remote_ctx["app_target"] == "/legacy/apps/demo"


def test_scrub_ssh_warning_removes_known_hosts_noise():
    cleaned = app_tests.remote.scrub_ssh_stderr(
        "Warning: Permanently added '1.2.3.4' (ED25519) to the list of known hosts.\npermission denied\n"
    )

    assert cleaned == "permission denied"


def test_app_tests_cli_contract_progress_to_stderr(monkeypatch):
    def fake_run_app_tests(app_name=None, **kwargs):
        assert callable(kwargs["progress"])
        assert kwargs["verbose"] is False
        kwargs["progress"]("[1/3] running compose-config")
        return {"app": app_name, "target": "local", "ok": True, "results": []}

    monkeypatch.setattr(app_tests, "run_app_tests", fake_run_app_tests)
    result = runner.invoke(main.app, ["app-tests", "--app", "demo", "--progress", "--json"])

    assert result.exit_code == 0, result.output
    assert result.stderr.strip() == "[1/3] running compose-config"
    assert json.loads(result.stdout) == {"app": "demo", "target": "local", "ok": True, "results": []}


def test_run_app_tests_target_local_ignores_remote_default(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n")

    monkeypatch.setattr(app_tests.remote, "default_target", lambda: "remote")
    monkeypatch.setattr(app_tests.remote, "ssh_host", lambda value=None: value or "1.2.3.4")

    def fake_run(command):
        if command[:2] == ["docker", "ps"]:
            return types.SimpleNamespace(returncode=0, stdout="demo Up\n", stderr="")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(app_tests, "_run_subprocess", fake_run)
    monkeypatch.setattr(app_tests.requests, "get", lambda *args, **kwargs: DummyResponse(200, url=args[0]))

    payload = app_tests.run_app_tests("demo", target="local")

    assert payload["ok"] is True
    assert payload["target"] == "local"
    assert payload["base_url"] == "http://localhost:8080"


def test_run_app_tests_remote_progress_starts_with_connectivity_check(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n")
    secret_path = repo_fixture / ".secrets" / "ssh" / "default.pem"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n", encoding="utf-8")
    progress = []

    monkeypatch.setattr(app_tests.remote, "default_target", lambda: "remote")
    monkeypatch.setattr(app_tests.remote, "ssh_host", lambda value=None: value or "1.2.3.4")
    monkeypatch.setattr(app_tests.remote, "ssh_user", lambda value=None: value or "root")
    monkeypatch.setattr(app_tests.remote, "resolve_secret_path", lambda value=None: secret_path)
    monkeypatch.setattr(app_tests.remote, "deploy_root", lambda value=None: value or "/websoft9/library/apps")
    monkeypatch.setattr(
        app_tests.remote,
        "preflight_ssh",
        lambda host, user, secret_path: types.SimpleNamespace(returncode=0, stdout="", stderr=""),
    )
    monkeypatch.setattr(
        app_tests,
        "run_case",
        lambda *args, **kwargs: {"id": args[1].get("id") or args[1]["type"], "ok": False, "stdout": "", "stderr": ""},
    )

    monkeypatch.setattr(app_tests.time, "sleep", lambda seconds: None)
    payload = app_tests.run_app_tests("demo", wait_timeout=1, wait_interval=1, progress=progress.append, verbose=False)

    assert payload["ok"] is False
    assert progress == [
        "[1/4] checking remote connectivity",
        "[2/4] running compose-config",
    ]


def test_emit_case_detail_prefers_health_summary_over_raw_stdout():
    output = []

    app_tests._emit_case_detail(
        output.append,
        {"stdout": '{"Status":"running"}', "status": "running", "health": "healthy", "stderr": ""},
    )

    assert output == ["status=running health=healthy"]


def test_remote_script_command_sources_env_and_uses_localhost():
    remote_ctx = {"app_target": "/opt/apps/demo"}

    command = app_tests._remote_script_command(
        remote_ctx, "demo", "smoke.sh", {"W9_HTTP_PORT_SET": "8080"}, "http://1.2.3.4:8080"
    )

    assert command.startswith("cd /opt/apps/demo && ")
    assert "set -a; [ -f .env ] && . ./.env; set +a;" in command
    assert "BASE_URL=http://localhost:8080" in command
    assert "APP_NAME=demo" in command
    assert "W9_TARGET=remote" in command
    assert command.endswith('bash "$stage"/smoke.sh')


def test_remote_script_command_falls_back_to_base_url_without_port():
    command = app_tests._remote_script_command(
        {"app_target": "/opt/apps/demo"}, "demo", "smoke.sh", {}, "http://1.2.3.4:9000"
    )

    assert "BASE_URL=http://1.2.3.4:9000" in command


def test_remote_script_streams_checkout_fixtures_without_installed_tests(tmp_path, monkeypatch):
    tests_dir = tmp_path / "checkout" / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "fixture").write_text("fixture\n")
    (tests_dir / "smoke.sh").write_text('cat "${BASH_SOURCE[0]%/*}/fixture"\nprintf "%s\\n" "$APP_SETTING"\nexit 7\n')
    deployed = tmp_path / "deployed app"
    deployed.mkdir()
    (deployed / ".env").write_text("APP_SETTING=deployed\n")
    monkeypatch.setattr(app_tests.remote, "ssh_base", lambda *args: ["bash", "-c"])
    ctx = {"app_target": str(deployed), "host": "unused", "user": "unused", "secret_path": "unused"}
    command = app_tests._remote_script_command(ctx, "demo", "smoke.sh", {}, None)

    result = app_tests._run_remote_script(ctx, command, tests_dir)

    assert result.returncode == 7
    assert result.stdout == "fixture\ndeployed\n"
    assert list(deployed.iterdir()) == [deployed / ".env"]


def test_script_case_runs_on_remote_by_default(repo_fixture, app_factory, monkeypatch):
    root = app_factory("demo", env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n")
    tests_dir = root / "tests"
    tests_dir.mkdir()
    (tests_dir / "smoke.sh").write_text("#!/usr/bin/env bash\ntrue\n", encoding="utf-8")

    calls = {}

    def fake_remote_script(remote_ctx, command, tests_dir):
        calls["remote_ctx"] = remote_ctx
        calls["command"] = command
        calls["tests_dir"] = tests_dir
        return types.SimpleNamespace(returncode=0, stdout="remote ok", stderr="")

    monkeypatch.setattr(app_tests, "_run_remote_script", fake_remote_script)

    remote_ctx = {"host": "1.2.3.4", "user": "root", "secret_path": "/tmp/key", "app_target": "/opt/apps/demo"}
    result = app_tests.run_case(
        "demo", {"id": "welcome", "type": "script", "script": "smoke.sh"}, app_tests.load_env("demo"), "http://1.2.3.4:8080", remote_ctx
    )

    assert result["ok"] is True
    assert result["stdout"] == "remote ok"
    assert calls["remote_ctx"] == remote_ctx
    assert 'bash "$stage"/smoke.sh' in calls["command"]
    assert calls["tests_dir"] == tests_dir


def test_script_case_target_local_forces_local_execution(repo_fixture, app_factory, monkeypatch):
    root = app_factory("demo", env="W9_HTTP_PORT_SET=8080\nW9_ID=demo\n")
    tests_dir = root / "tests"
    tests_dir.mkdir()
    (tests_dir / "smoke.sh").write_text("#!/usr/bin/env bash\necho local-run target=${W9_TARGET:-unset}\n", encoding="utf-8")

    def fail_remote(*args, **kwargs):
        raise AssertionError("remote execution not expected for target: local")

    monkeypatch.setattr(app_tests, "_run_remote_script", fail_remote)

    remote_ctx = {"host": "1.2.3.4", "user": "root", "secret_path": "/tmp/key", "app_target": "/opt/apps/demo"}
    result = app_tests.run_case(
        "demo",
        {"id": "smoke", "type": "script", "script": "smoke.sh", "target": "local"},
        app_tests.load_env("demo"),
        "http://1.2.3.4:8080",
        remote_ctx,
    )

    assert result["ok"] is True
    assert "local-run target=local" in result["stdout"]


def test_v2_https_and_variable_port_base_url_and_remote_script_rewrite(repo_fixture, app_factory):
    app_factory(
        "secureapp",
        env="W9_ID=secureapp\nPORT=8443\n",
        compose="services:\n  web:\n    ports:\n      - '9443:${PORT}'\n",
        variables={
            "access": [
                {"id": "https", "service": "web", "port": "${PORT}", "public": True, "endpoints": [{"roles": ["web"], "scheme": "https"}]},
            ]
        },
    )
    env = app_tests.load_env("secureapp")

    assert app_tests._base_url("secureapp", env, None, "local", None) == "https://localhost:9443"
    assert app_tests._base_url("secureapp", env, None, "remote", "1.2.3.4") == "https://1.2.3.4:9443"
    command = app_tests._remote_script_command(
        {"app_target": "/opt/apps/secureapp"}, "secureapp", "smoke.sh", env, "https://1.2.3.4:9555"
    )
    assert "BASE_URL=https://localhost:9555" in command
