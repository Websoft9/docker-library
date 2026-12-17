from __future__ import annotations

from pathlib import Path

import pytest

from libs import readme


def test_render_readme_writes_rendered_output(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", variables={
        "name": "demo",
        "trademark": "Demo App",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    template_root = repo_fixture / "metadata" / "templates"
    template_root.mkdir(parents=True, exist_ok=True)
    (template_root / "readme.jinja2").write_text("# {{ trademark }}\n", encoding="utf-8")
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", template_root)

    result = readme.render_readme("demo")

    assert result["app"] == "demo"
    assert result["path"] == "apps/demo/README.md"
    assert (repo_fixture / "apps" / "demo" / "README.md").read_text(encoding="utf-8") == "# Demo App\n"


@pytest.mark.parametrize("has_ports", [False, True])
def test_render_readme_reports_compose_ports(app_factory, monkeypatch, has_ports):
    compose = "services:\n  demo:\n    image: example/demo:1\n"
    if has_ports:
        compose += '    ports:\n      - "9001:80" # Web Console\n'
    package = app_factory("demo", compose=compose, declare_access=False)
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", Path(__file__).resolve().parents[2] / "metadata" / "templates")

    readme.render_readme("demo")

    text = (package / "README.md").read_text(encoding="utf-8")
    port_section = text.split("### Ports\n", 1)[1].split("### Data Directory", 1)[0]
    if has_ports:
        assert "| Web Console | 80 |" in port_section
        assert "No ports are defined" not in port_section
    else:
        assert "No ports are defined in the supplied Compose file." in port_section
        assert "| Purpose | Port |" not in port_section


def test_render_readme_raises_for_missing_app():
    with pytest.raises(FileNotFoundError):
        readme.render_readme("missing")


def test_render_readme_reports_version_services_versions_and_ports(app_factory, monkeypatch):
    compose = (
        "services:\n"
        "  demo:\n"
        "    image: example/demo:2.9\n"
        "    ports:\n"
        '      - "8086:8086" # InfluxDB HTTP API and UI\n'
    )
    package = app_factory("demo", env="", compose=compose, declare_access=False, variables={
        "name": "demo",
        "trademark": "Demo App",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo"},
        "edition": [{"dist": "community", "version": ["2.9", "latest", "3-core"]}],
        "services": {"demo": {"scope": "public"}},
        "versionServices": {"3-core": {"demo": {"scope": "public"}}},
    })
    version_dir = package / "versions" / "3-core"
    version_dir.mkdir(parents=True)
    (version_dir / "docker-compose.yml").write_text(
        "services:\n"
        "  demo:\n"
        "    image: example/demo:3-core\n"
        "    ports:\n"
        '      - "8181:8181" # InfluxDB 3 Core HTTP API\n',
        encoding="utf-8",
    )
    (version_dir / ".env").write_text("", encoding="utf-8")
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", Path(__file__).resolve().parents[2] / "metadata" / "templates")

    readme.render_readme("demo")

    text = (package / "README.md").read_text(encoding="utf-8")
    assert "Supported versions: 2.9, latest, 3-core." in text
    port_section = text.split("### Ports\n", 1)[1].split("### Data Directory", 1)[0]
    assert "| InfluxDB HTTP API and UI | 8086 |" in port_section
    assert "| 3-core | InfluxDB 3 Core HTTP API | 8181 |" in port_section


def test_render_readme_reports_version_dirs_shared_versions_and_ports(app_factory, monkeypatch):
    compose = (
        "services:\n"
        "  demo:\n"
        "    image: example/demo:2.9\n"
        "    ports:\n"
        '      - "8086:8086" # Root HTTP API\n'
    )
    package = app_factory("demo", env="", compose=compose, declare_access=False, variables={
        "name": "demo",
        "trademark": "Demo App",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo"},
        "edition": [{"dist": "community", "version": ["19", "18", "17"]}],
        "versionDirs": [{"directory": "19", "versions": ["18"]}],
        "services": {"demo": {"scope": "public"}},
    })
    version_dir = package / "versions" / "19"
    version_dir.mkdir(parents=True)
    (version_dir / "docker-compose.yml").write_text(
        "services:\n"
        "  demo:\n"
        "    image: example/demo:19\n"
        "    ports:\n"
        '      - "8181:8181" # Shared version HTTP API\n',
        encoding="utf-8",
    )
    (version_dir / ".env").write_text("", encoding="utf-8")
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", Path(__file__).resolve().parents[2] / "metadata" / "templates")

    readme.render_readme("demo")

    text = (package / "README.md").read_text(encoding="utf-8")
    port_section = text.split("### Ports\n", 1)[1].split("### Data Directory", 1)[0]
    assert "| 19 | Shared version HTTP API | 8181 |" in port_section
    assert "| 18 | Shared version HTTP API | 8181 |" in port_section
    assert "| 17 | Shared version HTTP API |" not in port_section


def test_first_startup_only_note_renders_when_env_listed(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", variables={
        "name": "demo",
        "trademark": "Demo App",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "env": {"first_startup_only": ["W9_LOGIN_PASSWORD"]},
    })
    template_root = repo_fixture / "metadata" / "templates"
    template_root.mkdir(parents=True, exist_ok=True)
    (template_root / "readme.jinja2").write_text(
        "{% if first_startup_only_note %}{{ first_startup_only_note }}{% endif %}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", template_root)

    readme.render_readme("demo")
    text = (repo_fixture / "apps" / "demo" / "README.md").read_text(encoding="utf-8")

    assert "`W9_LOGIN_PASSWORD` take effect on first startup only" in text


def test_first_startup_only_note_absent_without_env_node(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", variables={
        "name": "demo",
        "trademark": "Demo App",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    template_root = repo_fixture / "metadata" / "templates"
    template_root.mkdir(parents=True, exist_ok=True)
    (template_root / "readme.jinja2").write_text(
        "{% if first_startup_only_note %}{{ first_startup_only_note }}{% endif %}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", template_root)

    readme.render_readme("demo")
    text = (repo_fixture / "apps" / "demo" / "README.md").read_text(encoding="utf-8")

    assert text == "\n"


def test_references_include_ghcr_and_official_compose_sources():
    refs = readme._references({
        "upstream": {
            "image": "ghcr.io/example/app",
            "releases": "https://github.com/example/app/releases",
            "compose": {
                "compose": "https://raw.githubusercontent.com/example/app/main/docker-compose.yml",
                "env": "https://raw.githubusercontent.com/example/app/main/.env.example",
            },
            "docs": ["https://github.com/example/app", "https://example.com/docs"],
        }
    })

    assert refs == [
        {"label": "GHCR image", "url": "https://ghcr.io/example/app"},
        {"label": "Releases", "url": "https://github.com/example/app/releases"},
        {"label": "Official compose", "url": "https://raw.githubusercontent.com/example/app/main/docker-compose.yml"},
        {"label": "Official env example", "url": "https://raw.githubusercontent.com/example/app/main/.env.example"},
        {"label": "GitHub docs", "url": "https://github.com/example/app"},
        {"label": "Official docs", "url": "https://example.com/docs"},
    ]


def test_compose_volumes_deduplicates_shared_mounts():
    data_dirs, config_overrides = readme._compose_volumes(
        """
services:
  app:
    volumes:
      - shared_cache:/cache
  worker:
    volumes:
      - shared_cache:/cache
      - ./src/demo.conf:/etc/demo.conf:ro
      - ./src/demo.conf:/etc/demo.conf:ro
"""
    )

    assert data_dirs == [{"volume": "shared_cache", "path": "/cache"}]
    assert config_overrides == [{"source": "./src/demo.conf", "target": "/etc/demo.conf"}]


def test_compose_volumes_accepts_hyphenated_src_filenames():
    data_dirs, config_overrides = readme._compose_volumes(
        """
services:
  app:
    volumes:
      - ./src/websoft9-url.php:/usr/local/share/websoft9-url.php:ro
"""
    )

    assert data_dirs == []
    assert config_overrides == [{"source": "./src/websoft9-url.php", "target": "/usr/local/share/websoft9-url.php"}]


def test_readme_renders_no_preset_credentials_note(repo_fixture, app_factory, monkeypatch):
    app_factory("demo", variables={
        "name": "demo",
        "trademark": "Demo App",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/demo/tags"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "credentials": {"none": True},
    })
    template_root = repo_fixture / "metadata" / "templates"
    template_root.mkdir(parents=True, exist_ok=True)
    (template_root / "readme.jinja2").write_text(
        "{% if credentials and credentials.none %}NO_PRESET{% endif %}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(readme, "TEMPLATE_ROOT", template_root)

    readme.render_readme("demo")

    assert (repo_fixture / "apps" / "demo" / "README.md").read_text(encoding="utf-8") == "NO_PRESET\n"


def test_compose_ports_parses_single_quotes_literals_and_tcp_udp_suffixes():
    ports = readme._compose_ports(
        """
services:
  app:
    ports:
      - '9001:80' # Web Console
      - "9002:9000/tcp" # Web and API
      - "5140:5140/udp" # Syslog UDP
      - "127.0.0.1:3001:${PORT}" # Local App
"""
    )

    assert ports == [
        {"purpose": "Web Console", "port": "80"},
        {"purpose": "Web and API", "port": "9000"},
        {"purpose": "Syslog UDP", "port": "5140/udp"},
        {"purpose": "Local App", "port": "PORT"},
    ]
