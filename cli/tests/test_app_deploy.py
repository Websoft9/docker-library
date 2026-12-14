from __future__ import annotations

import json
import types
from pathlib import Path

import pytest
import typer

from libs import app_deploy, main


def test_app_deploy_cli_contract_progress_to_stderr(monkeypatch):
    output = []

    def fake_deploy(**kwargs):
        assert callable(kwargs["progress"])
        assert kwargs["verbose"] is False
        kwargs["progress"]("[1/6] syncing deploy package")
        return {"app": kwargs["app_name"], "target": "remote", "action": "up -d"}

    monkeypatch.setattr(app_deploy, "deploy", fake_deploy)
    monkeypatch.setattr(typer, "echo", lambda message, err=False: output.append((message, err)))

    main.app_deploy_command(
        app_name="demo",
        target=None,
        ssh_host=None,
        ssh_user=None,
        ssh_secret_path=None,
        deploy_root=None,
        down=False,
        progress=True,
        verbose=False,
        as_json=True,
    )

    assert output == [
        ("[1/6] syncing deploy package", True),
        (json.dumps({"app": "demo", "target": "remote", "action": "up -d"}, indent=2, ensure_ascii=False), False),
    ]


def test_app_deploy_local_step_sequence(monkeypatch, repo_fixture, app_factory):
    app_factory("demo", compose="services:\n  demo:\n    build: .\n")
    output = []

    def fake_run(command, *, progress=None, verbose=False):
        if progress and verbose:
            progress(f"$ {' '.join(command)}")
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    def fake_build(app_name, mode, *, compose_env_file=None, progress=None, **kwargs):
        if progress:
            progress("build line")

    monkeypatch.setattr(app_deploy, "_run", fake_run)
    monkeypatch.setattr(app_deploy, "_build_via_app_build", fake_build)

    payload = app_deploy.deploy("demo", target="local", progress=output.append, verbose=False)

    assert payload["target"] == "local"
    assert output == [
        "[1/6] ensuring shared network",
        "[2/6] validating compose config",
        "[3/6] pulling images",
        "[4/6] building local images",
        "build line",
        "[5/6] starting application",
        "[6/6] showing container status",
    ]


def test_app_deploy_remote_step_sequence_for_down(monkeypatch, repo_fixture, app_factory):
    app_factory("demo", compose="services:\n  demo:\n    build: .\n")
    output = []

    monkeypatch.setattr(app_deploy, "_sync_app_dir", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        app_deploy,
        "_run_remote",
        lambda *args, **kwargs: types.SimpleNamespace(returncode=0, stdout="ok", stderr=""),
    )
    monkeypatch.setattr(app_deploy.remote, "ssh_host", lambda value=None: value or "1.2.3.4")
    monkeypatch.setattr(app_deploy.remote, "ssh_user", lambda value=None: value or "root")
    monkeypatch.setattr(app_deploy.remote, "resolve_secret_path", lambda value=None: repo_fixture / ".secrets" / "ssh" / "default.pem")
    monkeypatch.setattr(app_deploy.remote, "deploy_root", lambda value=None: value or "/websoft9/library/apps")
    (repo_fixture / ".secrets" / "ssh").mkdir(parents=True, exist_ok=True)
    (repo_fixture / ".secrets" / "ssh" / "default.pem").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n", encoding="utf-8")

    payload = app_deploy.deploy("demo", target="remote", progress=output.append, down=True)

    assert payload["target"] == "remote"
    assert output == [
        "[1/4] syncing deploy package",
        "[2/4] validating compose config",
        "[3/4] stopping application",
        "[4/4] showing container status",
    ]


def test_app_deploy_rejects_version_override_without_legacy_key(monkeypatch, repo_fixture, app_factory):
    app_factory("demo", env="NATIVE_SETTING=example\n")
    monkeypatch.setattr(app_deploy, "_run", lambda *args, **kwargs: pytest.fail("deployment started"))

    with pytest.raises(ValueError, match="deploy the fixed Compose tag for V3"):
        app_deploy.deploy("demo", target="local", version="7.0")


def test_v3_instance_keeps_rendered_version_secret_and_ports(monkeypatch, app_factory):
    source = app_factory(
        "demo", env="DEMO_PASSWORD=template\n",
        variables={"edition": [{"version": ["2.0", "1.0"]}], "services": {"web": {
            "image": {"tagFrom": "edition"}, "secrets": [{"name": "DEMO_PASSWORD", "generator": "password"}],
            "ports": [{"port": 80, "public": True, "usage": "web-access", "endpoints": [{"scheme": "http"}]}],
        }}}, declare_access=False,
        compose="services:\n  web:\n    image: nginx:2.0\n    ports: ['9001:80']\n    env_file: [.env]\n",
    )
    commands = []
    monkeypatch.setattr(app_deploy, "_occupied_ports_local", lambda: {9001})
    monkeypatch.setattr(app_deploy, "_run", lambda command, **kwargs: (
        commands.append(command), types.SimpleNamespace(returncode=0, stdout="", stderr="")
    )[1])
    args = {"target": "local", "instance_id": "smoke"}

    first = app_deploy.deploy("demo", **args, version="1.0")
    instance = Path(first["app_target"])
    original = {name: (instance / name).read_text() for name in (".env", "docker-compose.yml")}
    assert "nginx:1.0" in original["docker-compose.yml"]
    assert "v3-demo-smoke-web" in original["docker-compose.yml"]
    assert "DEMO_PASSWORD=template" not in original[".env"]
    assert (instance / ".env").stat().st_mode & 0o777 == 0o600
    assert first["base_url"] == "http://localhost:9002"
    assert first["port_overrides"] == {"web:80/tcp": "9002"}
    assert commands[4][-4:] == ["pull", "--ignore-buildable", "--policy", "always"]
    assert all(str(instance / "docker-compose.yml") in command for command in commands[3:])
    assert "DEMO_PASSWORD=template" in (source / ".env").read_text()

    with pytest.raises(ValueError, match="keeps its rendered version"):
        app_deploy.deploy("demo", **args, version="2.0")
    commands.clear()
    assert app_deploy.deploy("demo", **args, down=True)["action"] == "down"
    assert commands[1][-1] == "down" and "-v" not in commands[1]
    commands.clear()
    assert app_deploy.deploy("demo", **args, pull_policy="never")["version"] == "1.0"
    assert commands[1][-4:] == ["up", "-d", "--pull", "never"]
    assert {name: (instance / name).read_text() for name in original} == original


def test_v3_instance_refuses_unmanaged_destination(app_factory, monkeypatch):
    source = app_factory("demo", variables={"services": {"demo": {}}}, declare_access=False)
    instance = source.parents[1] / "build" / "v3-instances" / "v3-demo-smoke"
    instance.mkdir(parents=True)
    (instance / ".env").write_text("KEEP=existing\n")
    monkeypatch.setattr(app_deploy, "_run", lambda *args, **kwargs: pytest.fail("deployment started"))
    with pytest.raises(ValueError, match="unmanaged or incomplete"):
        app_deploy.deploy("demo", target="local", instance_id="smoke")
    assert (instance / ".env").read_text() == "KEEP=existing\n"


@pytest.mark.parametrize("resource", ["ps", "volume", "network", "inspection-error"])
def test_v3_instance_refuses_unmanaged_docker_resources(app_factory, monkeypatch, resource):
    source = app_factory("demo", variables={"services": {"demo": {}}}, declare_access=False)
    queries = iter((["ps", "-aq"], ["volume", "ls", "-q"], ["network", "ls", "-q"]))
    inspected = []

    def run(command, **kwargs):
        query = next(queries)
        assert command == ["docker", *query, "--filter", "label=com.docker.compose.project=v3-demo-smoke"]
        inspected.append(query[0])
        return types.SimpleNamespace(
            returncode=int(resource == "inspection-error"),
            stdout="existing-resource\n" if resource == query[0] else "",
            stderr="",
        )

    monkeypatch.setattr(app_deploy, "_run", run)
    expected_error = (RuntimeError, "inspect existing project") if resource == "inspection-error" else (
        ValueError, "unmanaged Docker resources",
    )
    with pytest.raises(expected_error[0], match=expected_error[1]):
        app_deploy.deploy("demo", target="local", instance_id="smoke")
    assert inspected[-1] == ("ps" if resource == "inspection-error" else resource)
    assert not (source.parents[1] / "build" / "v3-instances").exists()


def test_app_deploy_local_version_uses_patched_env(monkeypatch, repo_fixture, app_factory):
    app_factory("demo", env="W9_VERSION='6.9'\nW9_ID=demo\n")
    captured_env = {}

    def fake_run(command, *, progress=None, verbose=False):
        if "--env-file" in command:
            index = command.index("--env-file")
            captured_env["path"] = command[index + 1]
            captured_env["text"] = Path(command[index + 1]).read_text(encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(app_deploy, "_run", fake_run)

    payload = app_deploy.deploy("demo", target="local", version="7.0")

    assert payload["version"] == "7.0"
    assert captured_env["text"] == "W9_VERSION='7.0'\nW9_ID=demo\n"
    assert not Path(captured_env["path"]).exists()


def test_app_down_cli_forwards_down_flag(monkeypatch):
    calls = {}

    def fake_deploy(**kwargs):
        calls.update(kwargs)
        return {"app": kwargs["app_name"], "target": "local", "action": "down -v"}

    monkeypatch.setattr(app_deploy, "deploy", fake_deploy)
    monkeypatch.setattr(typer, "echo", lambda message, err=False: None)

    main.app_down_command(
        app_name="demo",
        target=None,
        ssh_host=None,
        ssh_user=None,
        ssh_secret_path=None,
        deploy_root=None,
        progress=False,
        verbose=False,
        as_json=True,
    )

    assert calls["down"] is True
    assert calls["app_name"] == "demo"


def test_app_deploy_remote_version_patches_remote_env(monkeypatch, repo_fixture, app_factory):
    app_factory(
        "demo",
        env="W9_VERSION=1\n",
        compose="services:\n  web:\n    build: .\n    image: demo:${W9_VERSION}\n  jobs:\n    image: demo:${W9_VERSION}\n  db:\n    image: postgres:16\n",
    )
    calls = []
    build_calls = []
    (repo_fixture / ".secrets" / "ssh").mkdir(parents=True, exist_ok=True)
    (repo_fixture / ".secrets" / "ssh" / "default.pem").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n", encoding="utf-8")

    monkeypatch.setattr(app_deploy, "_sync_app_dir", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_deploy.remote, "ssh_host", lambda value=None: value or "1.2.3.4")
    monkeypatch.setattr(app_deploy.remote, "ssh_user", lambda value=None: value or "root")
    monkeypatch.setattr(app_deploy.remote, "resolve_secret_path", lambda value=None: repo_fixture / ".secrets" / "ssh" / "default.pem")
    monkeypatch.setattr(app_deploy.remote, "deploy_root", lambda value=None: value or "/websoft9/library/apps")
    monkeypatch.setattr(
        app_deploy,
        "_run_remote",
        lambda *args, **kwargs: (calls.append(args[3]), types.SimpleNamespace(returncode=0, stdout="ok", stderr=""))[1],
    )
    monkeypatch.setattr(
        app_deploy,
        "_build_via_app_build",
        lambda app_name, mode, **kwargs: (build_calls.append((app_name, mode, kwargs)), None)[1],
    )

    payload = app_deploy.deploy("demo", target="remote", version="7.0")

    assert payload["version"] == "7.0"
    assert any("W9_VERSION='7.0'" in call for call in calls)
    assert any("pull --policy always db" in call for call in calls)
    assert not any("pull jobs" in call for call in calls)
    assert build_calls == [("demo", "remote", {"ssh_host": "1.2.3.4", "ssh_user": "root", "ssh_secret_path": str(repo_fixture / ".secrets" / "ssh" / "default.pem"), "deploy_root": "/websoft9/library/apps", "progress": None})]


def test_app_deploy_skips_build_when_compose_has_no_build(monkeypatch, repo_fixture, app_factory):
    app_factory("demo", compose="services:\n  demo:\n    image: nginx:latest\n")
    output = []
    calls = []

    def fake_run(command, *, progress=None, verbose=False):
        calls.append(command)
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(app_deploy, "_run", fake_run)

    payload = app_deploy.deploy("demo", target="local", progress=output.append, verbose=False)

    assert payload["target"] == "local"
    assert output == [
        "[1/5] ensuring shared network",
        "[2/5] validating compose config",
        "[3/5] pulling images",
        "[4/5] starting application",
        "[5/5] showing container status",
    ]
    assert not any(command[:4] == ["docker", "compose", "--progress", "plain"] for command in calls)


def test_app_deploy_never_pull_uses_existing_images(monkeypatch, repo_fixture, app_factory):
    app_factory("demo", compose="services:\n  demo:\n    image: nginx:latest\n")
    calls = []

    def fake_run(command, *, progress=None, verbose=False):
        calls.append(command)
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(app_deploy, "_run", fake_run)

    payload = app_deploy.deploy("demo", target="local", pull_policy="never")

    assert payload["pull_policy"] == "never"
    assert not any("pull" in command[-3:] and "--pull" not in command[-3:] for command in calls)
    assert any(command[-4:] == ["up", "-d", "--pull", "never"] for command in calls)


def test_compose_published_ports_resolves_env_reference(repo_fixture, app_factory):
    app = app_factory(
        "demo",
        env="W9_HTTP_PORT_SET=9011\n",
        compose="services:\n  demo:\n    image: demo:1\n    ports:\n      - \"${W9_HTTP_PORT_SET}:80\"\n",
    )

    rows = app_deploy._compose_published_ports(app, app_deploy._env_map(app / ".env"))

    assert rows == [{"service": "demo", "env": "W9_HTTP_PORT_SET", "published": 9011, "target": 80}]


def test_parse_occupied_ports_excludes_own_containers():
    text = "drupal|0.0.0.0:9001->80/tcp\nwordpress|0.0.0.0:9002->80/tcp\n"

    assert app_deploy._parse_occupied_ports(text, ["drupal"]) == {9002}


def test_pick_free_port_skips_occupied_ports():
    assert app_deploy._pick_free_port({9001, 9002}, 9001) == 9003


def test_app_deploy_local_auto_port_overrides_temp_env(monkeypatch, repo_fixture, app_factory):
    app_factory(
        "demo",
        env="W9_ID=demo\nW9_VERSION='1.0'\nW9_HTTP_PORT_SET=9001\n",
        compose="services:\n  demo:\n    image: demo:1\n    ports:\n      - \"${W9_HTTP_PORT_SET}:80\"\n",
        declare_access=False,
    )
    captured = {}

    def fake_run(command, *, progress=None, verbose=False):
        if "--env-file" in command:
            path = Path(command[command.index("--env-file") + 1])
            captured["text"] = path.read_text(encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(app_deploy, "_run", fake_run)
    monkeypatch.setattr(app_deploy, "_occupied_ports_local", lambda prefixes=None: {9001})

    payload = app_deploy.deploy("demo", target="local")

    assert payload["port_overrides"] == {"W9_HTTP_PORT_SET": "9002"}
    assert payload["base_url"] == "http://localhost:9002"
    assert "W9_HTTP_PORT_SET=9002" in captured["text"]


@pytest.mark.parametrize(("occupied", "ssh_port"), [({9001}, 9002), ({9001, 9002}, 9004)])
def test_app_deploy_local_literal_port_override_and_mapped_port_sync(monkeypatch, repo_fixture, app_factory, occupied, ssh_port):
    app_factory(
        "gitlab",
        env="W9_ID=gitlab\nW9_VERSION='1.0'\nGITLAB_SSH_PORT=9002\nGITLAB_EXTERNAL_URL=http://localhost:9001\n",
        compose=(
            "services:\n"
            "  gitlab:\n"
            "    image: gitlab:1\n"
            "    env_file: .env\n"
            "    ports:\n"
            "      - '9001:80'\n"
            "      - '9002:22'\n"
        ),
        variables={
            "name": "gitlab",
            "trademark": "GitLab",
            "release": True,
            "edition": [{"dist": "community", "version": ["1.0"]}],
            "access": [
                {"id": "http", "service": "gitlab", "port": 80, "public": True, "rootUrl": ["GITLAB_EXTERNAL_URL"], "endpoints": [{"roles": ["web"], "scheme": "http"}]},
                {"id": "ssh", "service": "gitlab", "port": 22, "public": True, "mappedPort": ["GITLAB_SSH_PORT"], "endpoints": [{"roles": ["ssh"], "scheme": "ssh"}]},
            ],
        },
    )
    captured = {}

    def fake_run(command, *, progress=None, verbose=False):
        if "--env-file" in command:
            env_path = Path(command[command.index("--env-file") + 1])
            captured["env_path"] = env_path
            captured["env_text"] = env_path.read_text(encoding="utf-8")
        if "-f" in command:
            compose_path = Path(command[command.index("-f") + 1])
            captured["compose_path"] = compose_path
            captured["compose_text"] = compose_path.read_text(encoding="utf-8")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(app_deploy, "_run", fake_run)
    monkeypatch.setattr(app_deploy, "_occupied_ports_local", lambda prefixes=None: occupied)

    payload = app_deploy.deploy("gitlab", target="local")

    expected = {"gitlab:80": "9003"}
    if ssh_port != 9002:
        expected.update({"gitlab:22": "9004", "GITLAB_SSH_PORT": "9004"})
    assert payload["port_overrides"] == expected
    assert payload["base_url"] == "http://localhost:9003"
    assert "GITLAB_EXTERNAL_URL=http://localhost:9003" in captured["env_text"]
    assert f"GITLAB_SSH_PORT={ssh_port}" in captured["env_text"]
    assert "9003:80" in captured["compose_text"]
    assert f"{ssh_port}:22" in captured["compose_text"]
    assert not captured["env_path"].exists()
    assert not captured["compose_path"].exists()


def test_base_url_uses_first_url_access_group_and_https_scheme(repo_fixture, app_factory):
    graylog = app_factory(
        "graylog",
        env="W9_ID=graylog\n",
        compose=(
            "services:\n"
            "  graylog:\n"
            "    ports:\n"
            "      - '5044:5044/tcp'\n"
            "      - '9001:9000/tcp'\n"
        ),
        variables={
            "access": [
                {"id": "http", "service": "graylog", "port": 9000, "public": True, "endpoints": [{"roles": ["dashboard"], "scheme": "http"}]},
                {"id": "beats", "service": "graylog", "port": 5044, "public": True, "endpoints": []},
            ]
        },
    )
    assert app_deploy._base_url(graylog, {}, {}, "10.0.0.5") == "http://10.0.0.5:9001"

    jitsi = app_factory(
        "jitsi",
        env="W9_ID=jitsi\n",
        compose="services:\n  web:\n    ports:\n      - '9443:8443'\n",
        variables={
            "access": [
                {"id": "https", "service": "web", "port": 8443, "public": True, "endpoints": [{"roles": ["web"], "scheme": "https"}]},
            ]
        },
    )
    assert app_deploy._base_url(jitsi, {}, {}, None) == "https://localhost:9443"


def test_base_url_does_not_infer_http_for_database(app_factory):
    target = app_factory(
        "db",
        compose="services:\n  db:\n    ports: ['3306:3306']\n",
        variables={"access": [
            {"id": "db", "service": "db", "port": 3306, "public": True,
             "endpoints": [{"roles": ["db"], "scheme": "mysql"}]},
        ]},
    )
    assert app_deploy._base_url(target, {}, {}, None) is None


def test_port_planner_leaves_exempt_media_and_profile_bindings_unchanged(app_factory):
    target = app_factory(
        "video",
        compose=(
            "services:\n  web:\n    ports: ['9001:80']\n"
            "  media:\n    ports: ['9002:10000/udp']\n"
            "    x-websoft9-unmanaged-ports: {'10000/udp': 'WebRTC media'}\n"
            "  optional:\n    profiles: ['optional']\n    ports: ['9003:8080']\n"
        ),
    )
    _, ports, _ = app_deploy._plan_port_overrides(target, {}, {9001, 9002})
    assert ports == {("web", 80, "tcp"): 9003}
