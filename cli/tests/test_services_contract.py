from __future__ import annotations

import hashlib
import hmac
import json
import re
import shutil
from pathlib import Path

import jsonschema
import pytest
import yaml
from typer.testing import CliRunner

from libs import app as app_ops
from libs import main, package_checks, services, validate


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_influxdb_version_services_replace_root_ports_and_stage_metadata(tmp_path):
    target = tmp_path / "influxdb"
    shutil.copytree(REPO_ROOT / "apps" / "influxdb", target)
    metadata_path = target / "variables.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["edition"][0]["version"] == ["2.9", "latest", "3-core"]
    assert services.default_version(metadata) == "2.9"
    assert sorted(metadata["versionServices"]) == ["3-core"]

    from libs.package_layout import require_instance_version

    with pytest.raises(ValueError, match="Select a version with --version"):
        require_instance_version(target, None)
    default = services.render_instance(target, instance_id="influxdb-test", version="2.9")
    assert default["compose"]["services"]["influxdb"]["ports"] == ["8086:8086"]
    assert default["env_map"]["DOCKER_INFLUXDB_INIT_MODE"] == "setup"
    assert default["env_map"]["DOCKER_INFLUXDB_INIT_PASSWORD"] != "Lofw7DByeUG51EOj"
    assert default["env_map"]["DOCKER_INFLUXDB_INIT_ADMIN_TOKEN"].startswith("apiv3_")
    config_text = (target / "src" / "config.yml").read_text(encoding="utf-8")
    assert "bolt-path: /var/lib/influxdb2/influxd.bolt" in config_text
    assert "engine-path: /var/lib/influxdb2/engine" in config_text
    check = services.validate_services_app(target, version="3-core")
    assert check["ok"], check["errors"]

    staged = tmp_path / "instance"
    version = services.stage_instance(target, staged, instance_id="influxdb-test", version="3-core")
    assert version["compose"]["services"]["influxdb"]["ports"] == ["8181:8181"]
    assert version["env_map"]["INFLUXDB3_ADMIN_TOKEN"].startswith("apiv3_")
    assert version["compose"]["services"]["influxdb"]["entrypoint"] == [
        "/bin/bash", "/usr/local/bin/preset-admin-token.sh"]
    staged_metadata = json.loads((staged / "variables.json").read_text())
    port, = staged_metadata["services"]["influxdb"]["ports"]
    assert port["endpoints"] == [{
        "roles": ["api"], "scheme": "http", "path": "/api/v3/",
        "credentials": [{
            "type": "token",
            "token": {"source": "env", "value": "INFLUXDB3_ADMIN_TOKEN"},
            "note": "Send as Authorization: Bearer <token>. The token is created from the preconfigured admin token file on first start.",
        }],
    }]
    assert "versionServices" not in staged_metadata
    assert not (staged / "src" / "config.yml").exists()
    assert (staged / "src" / "preset-admin-token.sh").is_file()

    metadata["edition"][0]["version"].reverse()
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    assert services.validate_services_app(target, version="3-core")["ok"]

    (target / "versions" / "3-core" / ".env").unlink()
    with pytest.raises(ValueError, match=r"requires versions/3-core/ with \.env"):
        services.render_instance(target, instance_id="influxdb-test", version="3-core")


def test_postgresql_version_specific_compose_selects_image_and_data_path(tmp_path):
    target = tmp_path / "postgresql"
    shutil.copytree(REPO_ROOT / "apps" / "postgresql", target)
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    assert metadata["edition"][0]["version"] == [
        "19", "18", "17", "16", "15", "14", "13", "12", "11",
    ]
    assert metadata["versionDirs"] == [{"directory": "19", "versions": ["18"]}]
    assert "versionServices" not in metadata
    assert sorted(path.name for path in (target / "versions").iterdir()) == ["19"]
    assert (target / "versions" / "19" / ".env").is_file()

    for version in ("11", "12", "13", "14", "15", "16", "17"):
        rendered = services.render_instance(target, instance_id="postgresql-test", version=version)
        service = rendered["compose"]["services"]["postgres"]
        assert service["image"] == f"postgres:{version}"
        assert service["volumes"] == ["postgres:/var/lib/postgresql/data"]

    for version in ("18", "19"):
        rendered = services.render_instance(target, instance_id="postgresql-test", version=version)
        service = rendered["compose"]["services"]["postgres"]
        assert service["image"] == f"postgres:{version}"
        assert service["volumes"] == ["postgres:/var/lib/postgresql"]
        assert services.version_directory(metadata, version) == "19"

    assert services.validate_services_app(target, version="18")["ok"]
    assert services.validate_services_app(target, version="19")["ok"]

    staged = tmp_path / "instance"
    rendered = services.stage_instance(target, staged, instance_id="postgresql-test", version="18")
    assert rendered["compose"]["services"]["postgres"]["image"] == "postgres:18"
    staged_metadata = json.loads((staged / "variables.json").read_text(encoding="utf-8"))
    assert staged_metadata["versionDirs"] == [{"directory": "19", "versions": ["18"]}]


def test_version_dirs_shared_src_replaces_root_src(tmp_path):
    target = tmp_path / "postgresql"
    shutil.copytree(REPO_ROOT / "apps" / "postgresql", target)
    (target / "src").mkdir(exist_ok=True)
    (target / "src" / "root-only.txt").write_text("root\n", encoding="utf-8")
    shared_src = target / "versions" / "19" / "src"
    shared_src.mkdir(parents=True)
    (shared_src / "shared.txt").write_text("shared\n", encoding="utf-8")

    staged = tmp_path / "instance"
    services.stage_instance(target, staged, instance_id="postgresql-test", version="18")

    assert (staged / "src" / "shared.txt").read_text(encoding="utf-8") == "shared\n"
    assert not (staged / "src" / "root-only.txt").exists()


def test_version_dirs_validation_rejects_invalid_groups(tmp_path):
    target = tmp_path / "postgresql"
    shutil.copytree(REPO_ROOT / "apps" / "postgresql", target)
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))

    def errors_for(version_dirs: list[dict]) -> list[str]:
        return services.validate_version_dirs(target, {**metadata, "versionDirs": version_dirs})

    missing = errors_for([{"directory": "20", "versions": ["18"]}])
    assert any("not declared in edition" in error for error in missing)
    assert any("requires versions/20/docker-compose.yml" in error for error in missing)

    undeclared = errors_for([{"directory": "19", "versions": ["10"]}])
    assert any("version '10' is not declared" in error for error in undeclared)

    lower_directory = errors_for([{"directory": "18", "versions": ["19"]}])
    assert any("must be the highest version in its group" in error for error in lower_directory)

    self_ref = errors_for([{"directory": "19", "versions": ["19"]}])
    assert any("must not include directory version" in error for error in self_ref)

    duplicate = errors_for([
        {"directory": "19", "versions": ["18"]},
        {"directory": "17", "versions": ["18"]},
    ])
    assert any("already mapped to directory '19'" in error for error in duplicate)

    chained = errors_for([
        {"directory": "19", "versions": ["18"]},
        {"directory": "18", "versions": ["17"]},
    ])
    assert any("both a directory and mapped" in error for error in chained)
    assert any("chained mapping" in error for error in chained)

    (target / "variables.json").write_text(
        json.dumps({**metadata, "versionDirs": [{"directory": "19", "versions": ["19"]}]}),
        encoding="utf-8",
    )
    gate = services.validate_services_app(target)
    assert not gate["ok"]
    assert any("versionDirs" in error for error in gate["errors"])


def test_version_directory_falls_back_to_own_version_assets(tmp_path):
    target = tmp_path / "postgresql"
    shutil.copytree(REPO_ROOT / "apps" / "postgresql", target)
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))

    assert services.version_directory({"edition": metadata["edition"]}, "18") == "18"
    assert services.version_directory(metadata, "18") == "19"

    # Without versionDirs, an existing versions/<version>/ directory is still used.
    no_mapping = {key: value for key, value in metadata.items() if key != "versionDirs"}
    (target / "versions" / "20").mkdir()
    shutil.copyfile(target / "versions" / "19" / "docker-compose.yml",
                    target / "versions" / "20" / "docker-compose.yml")
    shutil.copyfile(target / "versions" / "19" / ".env", target / "versions" / "20" / ".env")
    no_mapping["edition"][0]["version"].insert(0, "20")
    (target / "variables.json").write_text(json.dumps(no_mapping), encoding="utf-8")
    rendered = services.render_instance(target, instance_id="postgresql-test",
                                        version="20")
    assert rendered["compose"]["services"]["postgres"]["image"] == "postgres:20"
    assert rendered["compose"]["services"]["postgres"]["volumes"] == ["postgres:/var/lib/postgresql"]


def test_distribution_package_resolution_validates_index(v3_app_factory):
    from libs.package_layout import resolve_package

    root = v3_app_factory("demo")
    manifest_path = root / "variables.json"
    metadata = json.loads(manifest_path.read_text())
    assert resolve_package(root) == root
    editions = [{"dist": "community", "version": ["1.0"]}, {"dist": "enterprise", "version": ["1.0"]}]
    for edition in editions:
        child = root / edition["dist"]
        child.mkdir()
        for name in ("docker-compose.yml", ".env"):
            shutil.copyfile(root / name, child / name)
        (child / "variables.json").write_text(json.dumps({**metadata, "edition": [edition]}))
    (root / "docker-compose.yml").unlink()
    manifest_path.write_text(json.dumps({"name": "demo", "edition": editions}))
    with pytest.raises(ValueError, match="Select a distribution"):
        resolve_package(root)
    assert resolve_package(root, "enterprise") == root / "enterprise"
    editions[1]["version"] = ["2.0"]
    manifest_path.write_text(json.dumps({"name": "demo", "edition": editions}))
    with pytest.raises(ValueError, match="Distribution index does not match"):
        resolve_package(root, "enterprise")


def test_version_services_rules_require_assets_and_reject_undeclared_versions(v3_app_factory):
    target = v3_app_factory("demo")
    path = target / "variables.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    default = metadata["edition"][0]["version"][0]

    metadata["versionServices"] = {default: metadata["services"]}
    path.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="requires versions/"):
        services.effective_services(target, metadata, default)

    metadata["versionServices"] = {"9.9": {"web": {"scope": "public", "purpose": "web", "ports": [
        {"port": 80, "usage": "web-access", "public": True,
         "endpoints": [{"roles": ["web"], "scheme": "http", "path": "/"}]}]}}}
    path.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported version"):
        services.render_instance(target, instance_id="demo-test", version="9.9")


def test_schema_rejects_edition_scoped_services():
    schema = services.load_schema()
    validator = jsonschema.Draft202012Validator(schema)
    base = json.loads((REPO_ROOT / "apps" / "influxdb" / "variables.json").read_text(encoding="utf-8"))
    validator.validate(base)
    broken = json.loads(json.dumps(base))
    broken["edition"][0]["services"] = broken["versionServices"]["3-core"]
    assert not validator.is_valid(broken)


def test_schema_accepts_version_dirs_and_rejects_malformed_groups():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    base = json.loads((REPO_ROOT / "apps" / "postgresql" / "variables.json").read_text(encoding="utf-8"))
    validator.validate(base)

    for broken in (
        {**base, "versionDirs": [{"directory": "19"}]},
        {**base, "versionDirs": [{"directory": "19", "versions": []}]},
        {**base, "versionDirs": [{"directory": "19", "versions": ["18"], "extra": True}]},
        {**base, "versionDirs": "19"},
    ):
        assert not validator.is_valid(broken)

    v2 = json.loads((REPO_ROOT / "apps" / "postgresql" / "variables.json").read_text(encoding="utf-8"))
    v2.pop("services", None)
    v2["access"] = []
    v2["versionDirs"] = [{"directory": "19", "versions": ["18"]}]
    assert not validator.is_valid(v2)


def test_v3_access_gate_accepts_custom_port_usage(v3_app_factory):
    target = v3_app_factory("demo")
    path = target / "variables.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    service = next(service for service in metadata["services"].values() if service.get("ports"))
    service["ports"][0]["usage"] = "application-console"
    path.write_text(json.dumps(metadata), encoding="utf-8")

    check = services.validate_services_app(target)
    assert check["ok"], check["errors"]
    assert check["access_entries"][0]["usage"] == "application-console"


@pytest.mark.parametrize("endpoints", [[], [{"scheme": "http", "roles": ["web"], "path": "/"}]])
def test_v3_port_requires_usage_independent_of_endpoints(endpoints):
    schema = services.load_schema()
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/servicePort"})
    port = {"port": 8080, "public": True, "endpoints": endpoints}

    assert [error.validator for error in validator.iter_errors(port)] == ["required"]
    assert validator.is_valid({**port, "usage": "web-access"})
    assert not validator.is_valid({**port, "usage": "web-access", "purpose": "web-access"})


def test_v3_portless_service_accepts_a_purpose():
    schema = services.load_schema()
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/serviceItem"})

    assert validator.is_valid({"scope": "none", "purpose": "search"})
    assert not validator.is_valid({"scope": "none", "purpose": "Search engine"})
    assert not validator.is_valid({"scope": "none", "usage": "search"})


def test_dictionaries_match_schema_and_spec_doc():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    db_types = services.load_database_types(schema)
    secret_rules = services.load_secret_rules(schema)

    assert "mysql" in db_types and "postgresql" in db_types and "redis" in db_types
    assert set(secret_rules) == {"password", "secretKey", "hex", "base64", "fernet", "base64url", "jwt", "sha256"}

    spec_text = (REPO_ROOT / "docs" / "app-package-redesign-spec.md").read_text(encoding="utf-8")
    json_blocks = [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", spec_text, re.S)]
    assert db_types["mysql"] == json_blocks[0]["mysql"]
    assert secret_rules == json_blocks[1]


def test_v3_strict_secret_template_format_is_validated(v3_app_factory):
    target = v3_app_factory("demo")
    path = target / "variables.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    metadata["services"]["demo"]["secrets"] = [{"name": "DEMO_SECRET", "generator": "base64url"}]
    path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    valid = "HwgJkbQi_AfS_zpMZSRsVoyEgoAyYK6etlkREwHvu_0"
    (target / ".env").write_text(f"DEMO_SECRET={valid}\n", encoding="utf-8")

    check = services.validate_services_app(target)
    assert check["ok"], check["errors"]

    (target / ".env").write_text(f"DEMO_SECRET={valid}=\n", encoding="utf-8")
    check = services.validate_services_app(target)
    assert not check["ok"]
    assert any("/secrets/0" in error for error in check["errors"])


def test_spec_doc_v3_app_examples_all_validate_against_schema():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    spec_text = (REPO_ROOT / "docs" / "app-package-redesign-spec.md").read_text(encoding="utf-8")
    json_blocks = [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", spec_text, re.S)]

    app_examples = [b for b in json_blocks if isinstance(b, dict) and "services" in b]
    assert len(app_examples) == 7  # ffmpeg, dsh, wordpress, litellm, ollama, django, graylog
    for example in app_examples:
        sample = {
            "requirements": {"cpu": 1, "memory": 1, "disk": 1},
            **example,
        }
        validator.validate(sample)


@pytest.mark.parametrize("bad_patch", [
    {"access": []},
    {"database": []},
    {"externalDB": {}},
    {"env": {"secrets": ["A"]}},
    {"credentials": {}},
    {"help": {"db": "x"}},
    {"runtime": "k3s-helm"},
    {"requirements": {"cpu": "1", "memory": 1, "disk": 1}},
    {"services": {"ffmpeg": {"scope": "public", "ports": [{"id": "web", "port": 80, "public": True, "usage": "web-access", "endpoints": [{"roles": ["web"], "scheme": "http", "path": "/"}]}]}}},
    {"services": {"ffmpeg": {"scope": "public", "ports": [{"port": 80, "public": True, "usage": "web-access", "endpoints": [{"roles": ["web"], "scheme": "http"}]}]}}},
])
def test_v3_schema_rejects_legacy_fields_string_requirements_port_id_and_omitted_http_path(bad_patch):
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    base = {
        "name": "ffmpeg",
        "trademark": "FFmpeg",
        "release": True,
        "requirements": {"cpu": 1, "memory": 1, "disk": 1},
        "edition": [{"dist": "community", "version": ["8.0", "latest"]}],
        "services": {
            "ffmpeg": {
                "scope": "none",
                "image": {"tagFrom": "edition"},
            }
        },
    }
    candidate = {**base, **bad_patch}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(candidate)


def _create_v3_wordpress(app_factory) -> Path:
    target = app_factory(
        "wordpress",
        declare_access=False,
        env=(
            "WP_HOME=http://localhost:9001\n"
            "WP_SITEURL=http://localhost:9001\n"
            "WORDPRESS_DB_HOST=mysql:3306\n"
            "WORDPRESS_DB_USER=wordpress\n"
            "WORDPRESS_DB_PASSWORD=wp_default_password\n"
            "WORDPRESS_DB_NAME=wordpress\n"
        ),
        compose=(
            "services:\n"
            "  wordpress:\n"
            "    image: wordpress:7.1\n"
            "    restart: unless-stopped\n"
            "    ports:\n"
            "      - '9001:80'\n"
            "    env_file: .env\n"
            "    depends_on:\n"
            "      - mysql\n"
            "    volumes:\n"
            "      - wordpress:/var/www/html\n"
            "  mysql:\n"
            "    image: mysql:8.4\n"
            "    restart: unless-stopped\n"
            "    volumes:\n"
            "      - mysql_data:/var/lib/mysql\n"
            "    environment:\n"
            "      MYSQL_DATABASE: wordpress\n"
            "      MYSQL_USER: wordpress\n"
            "      MYSQL_PASSWORD: wp_default_password\n"
            "      MYSQL_ROOT_PASSWORD: wp_default_root_password\n"
            "volumes:\n"
            "  wordpress:\n"
            "  mysql_data:\n"
        ),
        variables={
            "name": "wordpress",
            "trademark": "WordPress",
            "release": True,
            "requirements": {"cpu": 1, "memory": 1, "disk": 1},
            "edition": [{"dist": "community", "version": ["7.1", "latest"]}],
            "services": {
                "wordpress": {
                    "scope": "public",
                    "image": {"tagFrom": "edition"},
                    "ports": [
                        {
                            "port": 80,
                            "public": True,
                            "usage": "web-access",
                            "bindings": [
                                {"name": "WP_HOME", "value": "{url}"},
                                {"name": "WP_SITEURL", "value": "{url}"},
                            ],
                            "endpoints": [
                                {"roles": ["web"], "scheme": "http", "path": "/"},
                                {"roles": ["admin"], "scheme": "http", "path": "/wp-admin"},
                            ],
                        }
                    ],
                },
                "mysql": {
                    "scope": "internal",
                    "providers": [
                        {"type": "internal", "driver": "mysql"},
                        {"type": "external", "drivers": ["mysql", "mariadb"]},
                    ],
                    "bindings": [
                        {"name": "WORDPRESS_DB_HOST", "value": "{host}:{port}"},
                        {"name": "WORDPRESS_DB_NAME", "value": "{database}"},
                        {"name": "WORDPRESS_DB_USER", "value": "{user}"},
                        {"name": "WORDPRESS_DB_PASSWORD", "value": "{password}"},
                    ],
                    "note": "WordPress recommends MySQL 8.0+ or MariaDB 10.11+.",
                },
            },
        },
    )
    (target / "src").mkdir(parents=True, exist_ok=True)
    (target / "src" / "nginx-proxy.conf").write_text("client_max_body_size 50m;\n", encoding="utf-8")
    return target


@pytest.mark.parametrize("mapping, protocol, published, overridden, target", [
    ("9001:${APP_PORT}", "tcp", 9001, "9012:${APP_PORT}", 8000),
    ("${APP_PORT}:${APP_PORT}/udp", "udp", 8000, "${APP_PORT}:${APP_PORT}/udp", 9012),
    ({"published": "9001", "target": "${APP_PORT}", "host_ip": "127.0.0.1"}, "tcp", 9001,
     {"published": "9012", "target": "${APP_PORT}", "host_ip": "127.0.0.1"}, 8000),
])
def test_render_preserves_compose_dynamic_port_relationship(tmp_path, mapping, protocol, published, overridden, target):
    (tmp_path / ".env").write_text("APP_PORT=8000\n", encoding="utf-8")
    (tmp_path / "docker-compose.yml").write_text(yaml.safe_dump({
        "services": {"app": {"image": "alpine:3.21", "ports": [mapping]}},
    }), encoding="utf-8")
    (tmp_path / "variables.json").write_text(json.dumps({
        "services": {"app": {"ports": [{
            "port": "${APP_PORT}", "protocol": protocol, "public": True,
            "usage": "application-traffic",
            "bindings": [{"name": "ADVERTISED_PORT", "value": "{port}"}],
        }]}},
    }), encoding="utf-8")

    original = services.render_instance(tmp_path, instance_id="demo-app")
    assert original["compose"]["services"]["app"]["ports"] == [mapping]
    assert original["env_map"]["APP_PORT"] == "8000"
    assert original["env_map"]["ADVERTISED_PORT"] == str(published)

    port_key = ("app", 8000, protocol)
    rendered = services.render_instance(
        tmp_path, instance_id="demo-app", port_overrides={port_key: 9012},
        port_domains={port_key: "https://example.test"} if protocol == "tcp" else None,
    )
    assert rendered["compose"]["services"]["app"]["ports"] == [overridden]
    assert rendered["env_map"]["APP_PORT"] == str(target)
    assert rendered["env_map"]["ADVERTISED_PORT"] == "9012"
    if protocol == "tcp":
        assert rendered["proxy_targets"][0]["forward_port"] == target


def test_v3_wordpress_passes_all_gates_and_renders_internal_and_external_modes(app_factory, tmp_path):
    target = _create_v3_wordpress(app_factory)

    check = validate.check_app("wordpress", gate="all")
    assert check["ok"] is True, check

    info = app_ops.collect_app_info("wordpress")
    assert info["schema_generation"] == "v3"
    assert info["kinds"] == ["ui"]
    assert len(info["database_connections"]) == 1

    # Reject underscore in instance_id (RFC 1123 enforcement)
    with pytest.raises(ValueError, match="RFC 1123"):
        services.render_instance(target, instance_id="wp_1uy84")

    # Scenario A: Internal DB + bound domain + port 80 host publishing turned off
    rendered_a = services.render_instance(
        target,
        instance_id="wp-1uy84",
        version="7.1",
        domain="https://blog.example.com",
        port_overrides={("wordpress", 80, "tcp"): False},
    )
    comp_a = rendered_a["compose"]
    assert comp_a["services"]["wordpress"]["container_name"] == "wp-1uy84-wordpress"
    assert comp_a["services"]["mysql"]["container_name"] == "wp-1uy84-mysql"
    assert "ports" not in comp_a["services"]["wordpress"]
    assert comp_a["networks"]["default"] == {"name": "websoft9", "external": True}

    gen_app_pwd = comp_a["services"]["mysql"]["environment"]["MYSQL_PASSWORD"]
    gen_root_pwd = comp_a["services"]["mysql"]["environment"]["MYSQL_ROOT_PASSWORD"]
    assert len(gen_app_pwd) == 16 and gen_app_pwd.isalnum()
    assert len(gen_root_pwd) == 16 and gen_root_pwd != gen_app_pwd

    assert rendered_a["env_map"]["WP_HOME"] == "https://blog.example.com"
    assert rendered_a["env_map"]["WP_SITEURL"] == "https://blog.example.com"
    assert rendered_a["env_map"]["WORDPRESS_DB_HOST"] == "wp-1uy84-mysql:3306"
    assert rendered_a["env_map"]["WORDPRESS_DB_PASSWORD"] == gen_app_pwd
    assert rendered_a["proxy_targets"] == [{
        "service": "wordpress",
        "forward_host": "wp-1uy84-wordpress",
        "forward_port": 80,
        "scheme": "http",
        "domain": "https://blog.example.com",
        "require_https": False,
        "proxy_config": "src/nginx-proxy.conf",
    }]

    # Secret persistence: redeploying with existing_secrets never rotates passwords
    rerendered_a = services.render_instance(
        target,
        instance_id="wp-1uy84",
        version="latest",
        existing_secrets=rendered_a["secrets"],
    )
    assert rerendered_a["env_map"]["WORDPRESS_DB_PASSWORD"] == gen_app_pwd
    assert rerendered_a["compose"]["services"]["wordpress"]["image"] == "wordpress:latest"
    assert rerendered_a["compose"]["services"]["mysql"]["image"] == "mysql:8.4"

    # Scenario B: Second instance sharing first instance's DB (prunes mysql, depends_on, mysql_data)
    out_b = tmp_path / "wp-b"
    rendered_b = services.render_instance(
        target,
        instance_id="wp-2ab91",
        version="latest",
        external_db={
            "mysql": {
                "driver": "mysql",
                "host": "wp-1uy84-mysql",
                "port": 3306,
                "database": "wordpress_2",
                "user": "wp2",
                "password": "SharedDbPassword123",
            }
        },
        output_dir=out_b,
    )
    comp_b = rendered_b["compose"]
    assert list(comp_b["services"].keys()) == ["wordpress"]
    assert "depends_on" not in comp_b["services"]["wordpress"]
    assert list(comp_b["volumes"].keys()) == ["wordpress"]
    assert rendered_b["env_map"]["WORDPRESS_DB_HOST"] == "wp-1uy84-mysql:3306"
    assert rendered_b["env_map"]["WORDPRESS_DB_NAME"] == "wordpress_2"
    assert rendered_b["images"] == ["wordpress:latest"]
    assert (out_b / "docker-compose.yml").is_file()
    assert (out_b / ".env").is_file()

    import shutil
    import subprocess

    if shutil.which("docker"):
        proc = subprocess.run(
            ["docker", "compose", "-f", str(out_b / "docker-compose.yml"), "--env-file", str(out_b / ".env"), "config", "--quiet"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr


def test_v3_graylog_multi_service_tags_sha256_secret_and_collector_ports(app_factory):
    target = app_factory(
        "graylog",
        declare_access=False,
        env=(
            "GRAYLOG_PASSWORD_SECRET=9mP2xQ7vN5rT4bL8sD1fH6jK3wY5zE9uM2nB4vC7xZ0qLa1B2c3D4e5F6g7H8j9K\n"
            "GRAYLOG_ROOT_PASSWORD=adminPassword123\n"
            "GRAYLOG_ROOT_PASSWORD_SHA2=240be518fabd2724ddb6f04eeb1da5967448d7e831c08c8fa822809f74c720a9\n"
            "GRAYLOG_MONGODB_URI=mongodb://mongodb:27017/graylog\n"
            "GRAYLOG_HTTP_EXTERNAL_URI=http://localhost:9001/\n"
        ),
        compose=(
            "services:\n"
            "  graylog:\n"
            "    image: graylog/graylog:7.2\n"
            "    env_file: .env\n"
            "    ports:\n"
            "      - '9001:9000/tcp'\n"
            "      - '5140:5140/tcp'\n"
            "      - '5140:5140/udp'\n"
            "  datanode:\n"
            "    image: graylog/graylog-datanode:7.2\n"
            "  mongodb:\n"
            "    image: mongo:7.0\n"
        ),
        variables={
            "name": "graylog",
            "trademark": "Graylog",
            "release": True,
            "requirements": {"cpu": 2, "memory": 4, "disk": 1},
            "edition": [{"dist": "community", "version": ["7.2", "7.3"]}],
            "services": {
                "graylog": {
                    "scope": "public",
                    "image": {"tagFrom": "edition"},
                    "ports": [
                        {
                            "port": 9000,
                            "public": True,
                            "usage": "web-access",
                            "bindings": [
                                {"name": "GRAYLOG_HTTP_EXTERNAL_URI", "value": "{url}/"}
                            ],
                            "endpoints": [
                                {
                                    "roles": ["dashboard"],
                                    "scheme": "http",
                                    "path": "/",
                                    "credentials": [
                                        {
                                            "type": "initial",
                                            "username": {"source": "literal", "value": "admin"},
                                            "password": {"source": "log", "value": "password '([^']+)'"},
                                            "note": "Check graylog container logs for the initial password.",
                                        },
                                        {
                                            "type": "login",
                                            "username": {"source": "literal", "value": "admin"},
                                            "password": {"source": "env", "value": "GRAYLOG_ROOT_PASSWORD"},
                                            "note": "Sign in after setup completes.",
                                        },
                                    ],
                                }
                            ],
                        },
                        {"port": 5140, "protocol": "tcp", "public": False, "usage": "syslog"},
                        {"port": 5140, "protocol": "udp", "public": False, "usage": "syslog"},
                    ],
                    "secrets": [
                        {"name": "GRAYLOG_PASSWORD_SECRET", "generator": "secretKey"},
                        {"name": "GRAYLOG_ROOT_PASSWORD", "generator": "password"},
                        {"name": "GRAYLOG_ROOT_PASSWORD_SHA2", "generator": "sha256", "from": "GRAYLOG_ROOT_PASSWORD"},
                    ],
                },
                "datanode": {
                    "scope": "none",
                    "image": {"tagFrom": "edition"},
                },
                "mongodb": {
                    "scope": "internal",
                    "providers": [{"type": "internal", "driver": "mongodb"}],
                    "databases": [{"source": "literal", "value": "graylog"}],
                    "users": [],
                    "bindings": [
                        {"name": "GRAYLOG_MONGODB_URI", "value": "mongodb://{host}:{port}/{database}"}
                    ],
                },
            },
        },
    )

    assert validate.check_app("graylog", gate="all")["ok"] is True
    entries = services.validate_services_app(target)["access_entries"]
    web_port = next(entry for entry in entries if entry["container_port"] == 9000)
    assert web_port["usage"] == "web-access"
    assert web_port["endpoints"][0]["roles"] == ["dashboard"]
    assert {(entry["protocol"], entry["usage"]) for entry in entries if entry["container_port"] == 5140} == {
        ("tcp", "syslog"), ("udp", "syslog"),
    }
    assert all(not entry["endpoints"] for entry in entries if entry["container_port"] == 5140)

    rendered = services.render_instance(target, instance_id="gl-01", version="7.3", domain="https://logs.example.com")
    assert rendered["compose"]["services"]["graylog"]["image"] == "graylog/graylog:7.3"
    assert rendered["compose"]["services"]["datanode"]["image"] == "graylog/graylog-datanode:7.3"
    assert rendered["compose"]["services"]["mongodb"]["image"] == "mongo:7.0"
    assert rendered["compose"]["services"]["graylog"]["ports"] == ["9001:9000/tcp"]

    plain_pwd = rendered["env_map"]["GRAYLOG_ROOT_PASSWORD"]
    sha_pwd = rendered["env_map"]["GRAYLOG_ROOT_PASSWORD_SHA2"]
    assert hashlib.sha256(plain_pwd.encode("utf-8")).hexdigest() == sha_pwd
    assert rendered["env_map"]["GRAYLOG_MONGODB_URI"] == "mongodb://gl-01-mongodb:27017/graylog"
    assert rendered["env_map"]["GRAYLOG_HTTP_EXTERNAL_URI"] == "https://logs.example.com/"
    # users: [] ensured no MongoDB root password was needlessly generated
    assert "MONGO_INITDB_ROOT_PASSWORD" not in rendered["secrets"]


def test_internal_service_ports_must_be_private_and_non_domain(app_factory):
    base_variables = {
        "name": "brokerapp",
        "trademark": "Brokerapp",
        "release": True,
        "upstream": {"image": "https://hub.docker.com/_/example/tags"},
        "requirements": {"cpu": 1, "memory": 1, "disk": 1},
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "services": {
            "app": {
                "scope": "public",
                "ports": [
                    {
                        "port": 80,
                        "public": True,
                        "usage": "web-access",
                        "endpoints": [{"roles": ["web"], "scheme": "http", "path": "/"}],
                    }
                ],
            },
            "broker": {
                "scope": "internal",
                "purpose": "message-broker",
                "ports": [
                    {"port": 9092, "public": True, "usage": "kafka"},
                    {
                        "port": 8081,
                        "public": False,
                        "usage": "schema-registry",
                        "requireDomain": True,
                        "endpoints": [{"roles": ["api"], "scheme": "http", "path": "/"}],
                    },
                ],
            },
        },
    }
    target = app_factory(
        "brokerapp",
        declare_access=False,
        env="",
        compose=(
            "services:\n"
            "  app:\n"
            "    image: example/app:1.0\n"
            "    ports:\n"
            "      - '9001:80'\n"
            "  broker:\n"
            "    image: example/broker:1.0\n"
        ),
        variables=base_variables,
    )

    result = services.validate_services_app(target)
    assert not result["ok"]
    assert any("internal service ports must declare public false" in error for error in result["errors"])
    assert any("internal service ports cannot require a domain or HTTPS" in error for error in result["errors"])

    fixed = json.loads(json.dumps(base_variables))
    fixed["services"]["broker"]["ports"] = [
        {"port": 9092, "public": False, "usage": "kafka"},
        {"port": 8081, "public": False, "usage": "schema-registry"},
    ]
    (target / "variables.json").write_text(json.dumps(fixed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert services.validate_services_app(target)["ok"] is True

    (target / "docker-compose.yml").write_text(
        "services:\n"
        "  app:\n"
        "    image: example/app:1.0\n"
        "  broker:\n"
        "    image: example/broker:1.0\n",
        encoding="utf-8",
    )
    public_result = services.validate_services_app(target)
    assert not public_result["ok"]
    assert any("has no listener evidence" in error for error in public_result["errors"])


@pytest.mark.parametrize("app_name, internal_ports", [
    ("budibase", [("minio-service", 9000, "tcp"), ("litellm-service", 4000, "tcp")]),
    ("jitsu", [("bulker", 3042, "tcp"), ("rotor", 3401, "tcp")]),
    ("langfuse", [("minio", 9000, "tcp")]),
    ("lobehub", [("rustfs", 9000, "tcp")]),
    ("zulip", [("rabbitmq", 5672, "tcp")]),
])
def test_internal_declared_ports_render_only_when_enabled(app_name, internal_ports):
    source = REPO_ROOT / "apps" / app_name
    default = services.render_instance(source, instance_id=f"{app_name}-port-check")
    for service, port, _ in internal_ports:
        compose_service = default["compose"]["services"][service]
        assert not compose_service.get("ports"), f"{app_name}/{service} published a closed internal port"

    overrides = {
        (service, port, protocol): 19000 + index
        for index, (service, port, protocol) in enumerate(internal_ports)
    }
    enabled = services.render_instance(
        source,
        instance_id=f"{app_name}-port-check",
        port_overrides=overrides,
    )
    for (service, port, _), host_port in zip(internal_ports, range(19000, 19000 + len(internal_ports))):
        compose_service = enabled["compose"]["services"][service]
        assert f"{host_port}:{port}" in compose_service.get("ports", [])


def test_v3_jwt_signing_django_version_env_and_inline_cross_service_bindings(app_factory):
    sample_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiIsImlhdCI6MTcwMDAwMDAwMCwiZXhwIjoyMDAwMDAwMDAwfQ.dummy"
    target = app_factory(
        "django",
        declare_access=False,
        env=(
            f"JWT_SECRET=placeholdersecretkey123456\n"
            f"ANON_KEY={sample_jwt}\n"
            "DJANGO_VERSION=5.2.17\n"
            "CSRF_TRUSTED_ORIGINS=http://localhost:9001\n"
            "# DATABASE_URL=postgres://u:p@localhost:5432/db\n"
        ),
        compose=(
            "services:\n"
            "  django:\n"
            "    image: python:3.13-slim\n"
            "    ports:\n"
            "      - '9001:8000'\n"
            "    environment:\n"
            "      HELPER_URL: http://helper:9000\n"
            "  helper:\n"
            "    image: busybox:1.36\n"
            "    network_mode: none\n"
        ),
        variables={
            "name": "django",
            "trademark": "Django",
            "release": True,
            "requirements": {"cpu": 2, "memory": 2, "disk": 5},
            "edition": [{"dist": "community", "version": ["6.1.1", "5.2.17"]}],
            "services": {
                "django": {
                    "scope": "public",
                    "versionEnv": "DJANGO_VERSION",
                    "ports": [
                        {
                            "port": 8000,
                            "public": True,
                            "usage": "web-access",
                            "bindings": [{"name": "CSRF_TRUSTED_ORIGINS", "value": "{url}"}],
                            "endpoints": [{"roles": ["admin"], "scheme": "http", "path": "/admin/"}],
                        }
                    ],
                    "secrets": [
                        {"name": "JWT_SECRET", "generator": "secretKey"},
                        {"name": "ANON_KEY", "generator": "jwt", "from": "JWT_SECRET"},
                    ],
                    "providers": [
                        {"type": "external", "drivers": ["postgresql", "mysql"]}
                    ],
                    "bindings": [
                        {"name": "DATABASE_URL", "value": "{url}"},
                        {"name": "HELPER_URL", "value": "http://{service.helper}:9000"},
                    ],
                },
                "helper": {
                    "scope": "none",
                },
            },
        },
    )

    assert validate.check_app("django", gate="all")["ok"] is True

    # Default render (no external DB chosen -> DATABASE_URL stays commented out!)
    r_default = services.render_instance(target, instance_id="dj-01", version="6.1.1")
    assert "DATABASE_URL" not in r_default["env_map"]
    assert r_default["env_map"]["DJANGO_VERSION"] == "6.1.1"
    assert r_default["compose"]["services"]["django"]["environment"]["HELPER_URL"] == "http://dj-01-helper:9000"

    # Verify HS256 signature on ANON_KEY
    jwt_secret = r_default["env_map"]["JWT_SECRET"]
    anon_jwt = r_default["env_map"]["ANON_KEY"]
    h, p, s = anon_jwt.split(".")
    expected_sig = services._b64url_encode(hmac.new(jwt_secret.encode("utf-8"), f"{h}.{p}".encode("ascii"), hashlib.sha256).digest())
    assert s == expected_sig

    # Render with external DB (uncomments DATABASE_URL and URL-encodes special password chars & IPv6 host!)
    r_ext = services.render_instance(
        target,
        instance_id="dj-02",
        version="6.1.1",
        external_db={
            "django": {
                "driver": "postgresql",
                "host": "2001:db8::1",
                "port": 5432,
                "database": "prod_db",
                "user": "dj_user",
                "password": "p@ss:word/1",
            }
        },
    )
    assert r_ext["env_map"]["DATABASE_URL"] == "postgres://dj_user:p%40ss%3Aword%2F1@[2001:db8::1]:5432/prod_db"


def test_v3_gate_catches_w9_residuals_missing_services_and_zombie_src(app_factory):
    target = _create_v3_wordpress(app_factory)
    (target / ".env").write_text((target / ".env").read_text(encoding="utf-8") + "W9_ID=wordpress\n", encoding="utf-8")
    (target / "src" / "get_version.sh").write_text("echo 1\n", encoding="utf-8")

    res = validate.check_app("wordpress", gate="all")
    assert res["ok"] is False
    errors = res["access_metadata"]["errors"]
    assert any("W9_ID" in e for e in errors)
    assert any("get_version.sh" in e for e in errors)


def test_cli_app_render_and_app_import_commands(app_factory, tmp_path):
    _create_v3_wordpress(app_factory)
    runner = CliRunner()

    res_render = runner.invoke(
        main.app,
        ["app-render", "--app", "wordpress", "--instance-id", "wp-cli1", "--version", "latest", "--json"],
    )
    assert res_render.exit_code == 0, res_render.output
    payload = json.loads(res_render.stdout)
    assert payload["compose"]["services"]["wordpress"]["container_name"] == "wp-cli1-wordpress"
    assert payload["compose"]["services"]["wordpress"]["image"] == "wordpress:latest"

    upstream_compose = tmp_path / "upstream-compose.yml"
    upstream_compose.write_text(
        "services:\n"
        "  web:\n"
        "    image: ghost:5.100\n"
        "    ports:\n"
        "      - '2368:2368'\n"
        "      - '10000:10000/udp'\n"
        "  db:\n"
        "    image: mysql:8.4\n"
        "  worker:\n"
        "    image: ghost:5.100\n",
        encoding="utf-8",
    )
    out_vars = tmp_path / "variables.json"
    res_import = runner.invoke(
        main.app,
        ["app-import", "--from", str(upstream_compose), "--name", "ghost-demo", "--trademark", "Ghost", "--output", str(out_vars), "--json"],
    )
    assert res_import.exit_code == 0, res_import.output
    imported = json.loads(out_vars.read_text(encoding="utf-8"))
    assert imported["services"]["web"]["scope"] == "public"
    tcp_port, udp_port = imported["services"]["web"]["ports"]
    assert tcp_port["usage"] == "web-access"
    assert udp_port == {"port": 10000, "protocol": "udp", "public": True, "usage": "unclassified"}
    assert imported["services"]["db"] == {"scope": "internal", "providers": [{"type": "internal", "driver": "mysql"}]}
    assert imported["services"]["worker"]["scope"] == "none"

    schema = services.load_schema()
    jsonschema.Draft202012Validator(schema).validate(imported)


@pytest.mark.parametrize("app_name", [
    "ffmpeg",
    "dsh",
    "wordpress",
    "litellm",
    "ollama",
    "django",
    "graylog",
    "erpnext",
    "jitsi",
    "redis",
    "drupal",
    "uptimekuma",
    "cloudbeaver",
])
def test_stage2_pilot_apps_pass_all_gates_and_render_valid_compose(app_name, tmp_path):
    import shutil
    import subprocess

    target = REPO_ROOT / "apps" / app_name
    check = validate.check_app(app_name, gate="all")
    assert check["ok"] is True, check

    out_dir = tmp_path / f"inst-{app_name}"
    out_dir.mkdir(parents=True, exist_ok=True)
    if (target / "src").is_dir():
        (out_dir / "src").symlink_to(target / "src")

    rendered = services.render_instance(
        target,
        instance_id=f"{app_name}-01",
        version=services.default_version(json.loads((target / "variables.json").read_text())),
        domain=f"https://{app_name}.example.com",
        output_dir=out_dir,
    )
    assert rendered["instance_id"] == f"{app_name}-01"
    if app_name == "litellm":
        assert rendered["env_map"]["LITELLM_MASTER_KEY"].startswith("sk-")
        assert len(rendered["env_map"]["LITELLM_SALT_KEY"]) >= 32
    if app_name == "erpnext":
        assert rendered["env_map"]["BACKEND"] == "erpnext-01-backend:8000"
        assert rendered["env_map"]["SOCKETIO"] == "erpnext-01-websocket:9000"
        assert rendered["env_map"]["DB_HOST"] == "erpnext-01-mariadb"

    if shutil.which("docker"):
        proc = subprocess.run(
            ["docker", "compose", "-f", str(out_dir / "docker-compose.yml"), "--env-file", str(out_dir / ".env"), "config", "--quiet"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{app_name} rendered compose failed: {proc.stderr}"


def test_cloudbeaver_render_binds_url_and_reuses_initial_admin_password():
    target = REPO_ROOT / "apps" / "cloudbeaver"
    first = services.render_instance(target, instance_id="cloudbeaver-01", version="26.2.0")
    recreated = services.render_instance(
        target,
        instance_id="cloudbeaver-01",
        version=first["version"],
        domain="https://cloudbeaver.example.com",
        existing_secrets=first["secrets"],
    )

    password = first["secrets"]["CB_ADMIN_PASSWORD"]
    assert password != "cloudbeaver-local-change-me"
    assert recreated["env_map"]["CB_ADMIN_PASSWORD"] == password
    assert recreated["env_map"]["CB_ADMIN_NAME"] == "cbadmin"
    assert recreated["env_map"]["CB_SERVER_URL"] == "https://cloudbeaver.example.com"


def test_redis_render_reuses_password_and_preserves_service_storage():
    target = REPO_ROOT / "apps" / "redis"
    first = services.render_instance(target, instance_id="redis-01", version="8.10")
    recreated = services.render_instance(
        target, instance_id="redis-01", version=first["version"], existing_secrets=first["secrets"]
    )

    password = first["secrets"]["REDIS_PASSWORD"]
    assert password != "redis-local-change-me"
    assert recreated["env_map"]["REDIS_PASSWORD"] == password
    redis_service = recreated["compose"]["services"]["redis"]
    assert redis_service["environment"]["REDIS_PASSWORD"] in (password, "${REDIS_PASSWORD}")
    assert redis_service["command"][1:3] == ["--requirepass", "${REDIS_PASSWORD}"]
    assert redis_service["volumes"] == ["redis_data:/data"]


def test_drupal_render_keeps_installer_driven_database_configuration():
    target = REPO_ROOT / "apps" / "drupal"
    first = services.render_instance(target, instance_id="drupal-01", version="11.4-apache")
    recreated = services.render_instance(
        target, instance_id="drupal-01", version=first["version"], existing_secrets=first["secrets"]
    )
    assert set(first["secrets"]) == {"MYSQL_ROOT_PASSWORD", "MYSQL_PASSWORD"}
    assert recreated["secrets"] == first["secrets"]
    assert "environment" not in recreated["compose"]["services"]["drupal"]

    assert set(recreated["compose"]["services"]) == {"drupal", "mysql"}
    assert set(recreated["compose"]["volumes"]) == {"modules", "profiles", "themes", "sites"}
    with pytest.raises(ValueError, match="does not support external database providers"):
        services.render_instance(
            target,
            instance_id="drupal-01",
            version=first["version"],
            external_db={"mysql": {"driver": "mysql", "host": "db.example.test"}},
        )


def test_jitsi_proxy_and_media_port_are_independent():
    rendered = services.render_instance(
        REPO_ROOT / "apps" / "jitsi",
        instance_id="jitsi-02",
        domain="meet.example.test",
        port_overrides={("web", 8443, "tcp"): False, ("jvb", 10000, "udp"): 12000},
        parameters={"JVB_ADVERTISE_IPS": "192.0.2.10"},
    )
    compose_services = rendered["compose"]["services"]
    assert "ports" not in compose_services["web"]
    assert compose_services["jvb"]["ports"] == ["${JVB_PORT}:${JVB_PORT}/udp"]
    assert compose_services["jvb"]["container_name"] == "jitsi-02-jvb"
    env = rendered["env_map"]
    assert env["PUBLIC_URL"] == "https://meet.example.test"
    assert env["JVB_PORT"] == "12000"
    assert env["JVB_ADVERTISE_IPS"] == "192.0.2.10"
    assert env["XMPP_SERVER"] == "jitsi-02-prosody"
    assert env["XMPP_BOSH_URL_BASE"] == "http://jitsi-02-prosody:5280"
    assert [(entry["forward_host"], entry["forward_port"], entry["scheme"])
            for entry in rendered["proxy_targets"]] == [("jitsi-02-web", 8443, "https")]


@pytest.mark.parametrize(("profiles", "extra"), [(None, True), ([], False), (["*"], True)])
def test_render_and_deploy_use_the_same_profiles(app_factory, tmp_path, profiles, extra):
    target = app_factory(
        "demo-app", env="COMPOSE_PROFILES=optional\n",
        variables={"services": {"web": {}, "worker": {}}}, declare_access=False,
        compose="services:\n  web:\n    image: nginx:1\n  worker:\n    image: busybox:1\n"
                "    profiles: [optional]\n    ports: ['9911:80']\n",
    )
    rendered = services.render_instance(target, instance_id="demo-app", profiles=profiles,
                                        network_name=None, output_dir=tmp_path)
    assert "networks" not in rendered["compose"]
    assert rendered["images"] == (["nginx:1", "busybox:1"] if extra else ["nginx:1"])
    assert package_checks.app_deploy._pull_services("demo-app", tmp_path) == (["web", "worker"] if extra else ["web"])
    assert len(package_checks.app_deploy._compose_port_bindings(tmp_path, rendered["env_map"])) == int(extra)


def test_package_checks_discovers_new_packages_and_reports_all_failures(app_factory, monkeypatch):
    app_factory("legacy")
    for name in ("demo-alpha", "demo-beta"):
        app_factory(name, variables={"services": {"web": {}}}, declare_access=False)
    monkeypatch.setattr(package_checks, "_verify_one", lambda target, runtime, timeout: {
        "app": target.name, "ok": target.name == "demo-beta", "runtime": runtime, "timeout": timeout,
    })

    runner = CliRunner()
    response = runner.invoke(main.app, ["app-check", "--batch", "--json"])
    assert response.exit_code == 1, response.output
    assert json.loads(response.output)["results"] == [
        {"app": "demo-alpha", "ok": False, "runtime": False, "timeout": 60},
        {"app": "demo-beta", "ok": True, "runtime": False, "timeout": 60},
    ]
    response = runner.invoke(main.app, [
        "app-tests", "--isolated", "--app", "demo-beta", "--wait-timeout", "7", "--json",
    ])
    assert response.exit_code == 0, response.output
    assert json.loads(response.output)["results"] == [
        {"app": "demo-beta", "ok": True, "runtime": True, "timeout": 7},
    ]
    assert runner.invoke(main.app, ["app-check", "--batch", "--app", "legacy"]).exit_code == 2
    assert runner.invoke(main.app, ["app-tests", "--isolated"]).exit_code == 2
    assert runner.invoke(main.app, ["app-tests", "--isolated", "--app", "demo-beta", "--target", "remote"]).exit_code == 2


def test_single_app_commands_keep_existing_report_shape(monkeypatch):
    monkeypatch.setattr(validate, "check_app", lambda app, gate: {"ok": True, "app": app, "gate": gate})
    monkeypatch.setattr(main.app_tests, "run_app_tests", lambda app, **kwargs: {"ok": True, "app": app})
    runner = CliRunner()
    checked = runner.invoke(main.app, ["app-check", "--app", "legacy", "--gate", "access", "--json"])
    tested = runner.invoke(main.app, ["app-tests", "--app", "legacy", "--json"])
    assert checked.exit_code == tested.exit_code == 0
    assert json.loads(checked.output) == {"ok": True, "app": "legacy", "gate": "access"}
    assert json.loads(tested.output) == {"ok": True, "app": "legacy"}


@pytest.mark.parametrize("scenario", ["image-drift", "env-drift", "env-file", "alternate-invalid", "alternate-services", "unbound", "compatible", "root-second"])
def test_package_checks_validates_default_and_alternate_versions(app_factory, monkeypatch, scenario):
    declaration = {"versionEnv": "APP_VERSION"} if scenario in {"env-drift", "env-file"} else {"image": {"tagFrom": "edition"}}
    if scenario == "unbound":
        declaration = {}
    target = app_factory("demo-app", env="APP_VERSION=2.0\n", variables={
        "edition": [{"dist": "community", "version": ["2.0", "1.0"]}],
        "services": {"web": declaration},
    })
    staged_versions = []

    def stage(source, destination, *, version=None, **kwargs):
        staged_versions.append(version)
        return {"version": version or "2.0"}

    def compose(directory, filename, action, *options, **kwargs):
        assert action == "config" and kwargs["all_profiles"]
        if directory.name.startswith("alternate-") and scenario == "alternate-invalid":
            raise ValueError("Invalid alternate Compose")
        if directory.name.startswith("alternate-") and scenario == "alternate-services":
            return json.dumps({"services": {"replaced": {}}})
        source = directory.name == "package"
        return json.dumps({"services": {"web": {
            "image": {"image-drift": "demo:9.0", "root-second": "demo:1.0"}.get(scenario, "demo:2.0") if source else "demo:2.0",
            "environment": {} if scenario == "env-file" else {"APP_VERSION": "9.0" if source and scenario == "env-drift" else "2.0"},
        }}})

    monkeypatch.setattr(validate, "check_app", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(services, "stage_instance", stage)
    monkeypatch.setattr(package_checks, "_compose", compose)
    result = package_checks._verify_one(target, runtime=False, wait_timeout=1)

    if scenario in {"compatible", "root-second", "env-file"}:
        expected = ["1.0", "2.0"] if scenario == "root-second" else ["2.0", "1.0"]
        assert result["ok"] and result["checked_versions"] == expected
        assert staged_versions == expected
    else:
        assert not result["ok"] and result["verification"]["static"] == "failed"
        if scenario.startswith("alternate-"):
            assert result["failed_version"] == "1.0"
            assert result["checked_versions"] == ["2.0"]
        else:
            assert staged_versions == []
            assert "do not match any declared version" in result["error"] or "must declare a single version" in result["error"]


@pytest.mark.parametrize("existing_resource", [None, "ps", "volume", "network", "inspection-error"])
def test_package_checks_protects_existing_projects_and_cleans_up_failed_start(app_factory, monkeypatch, existing_resource):
    target = app_factory("demo-app", variables={"services": {"web": {}}, "edition": [{"version": ["1.0"]}]})
    calls = []
    inspections = []
    config_projects = []

    def compose(directory, filename, action, *options, **kwargs):
        calls.append((directory.name, action))
        if action == "up":
            override = (directory / filename).read_text(encoding="utf-8")
            assert "!override" in override and "127.0.0.1" in override and "9911" in override
            raise ValueError("port is already allocated")
        if action == "config" and "--format" in options:
            config_projects.append(directory.parent.name)
            published = "9911" if directory.name == "rendered" else "9001"
            return json.dumps({"services": {"web": {"ports": [{"target": 80, "published": published}]}}})
        return ""

    def inspect(command, **kwargs):
        assert command[0] == "docker"
        assert command[-2:] == ["--filter", f"label=com.docker.compose.project={config_projects[-1]}"]
        inspections.append(command[1])
        return package_checks.subprocess.CompletedProcess(
            command, int(existing_resource == "inspection-error"),
            stdout="existing-resource\n" if command[1] == existing_resource else "",
        )

    monkeypatch.setattr(package_checks, "_compose", compose)
    monkeypatch.setattr(package_checks.subprocess, "run", inspect)
    monkeypatch.setattr(validate, "check_app", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(services, "render_instance", lambda source, *, output_dir, **kwargs: {
        filename: (output_dir / filename).touch() for filename in (".env", "docker-compose.yml")
    })
    result = package_checks._verify_one(target, runtime=True, wait_timeout=1)

    if existing_resource:
        assert calls == [("package", "config"), ("rendered", "config")]
        assert inspections[-1] == ("ps" if existing_resource == "inspection-error" else existing_resource)
        assert result["checks"] == {"gate": True, "template": True, "render": True, "runtime": False}
        assert result["verification"]["startup"] == "not-verified"
        assert "existing Docker resources" in result["error"]
        assert not result["ok"]
        return

    assert inspections == ["ps", "volume", "network"]
    assert calls == [("package", "config"), ("rendered", "config"), ("rendered", "up"), ("rendered", "down")]
    assert result["checks"] == {"gate": True, "template": True, "render": True, "runtime": False, "cleanup": True}
    assert result["verification"] == {"static": "passed", "startup": "failed", "reachability": "not-verified", "core": "not-verified"}
    assert not result["ok"]


def test_package_checks_rejects_external_resources(tmp_path):
    with pytest.raises(ValueError, match="project-local volumes"):
        package_checks._isolation_override({"services": {}, "volumes": {"data": {"external": True}}}, tmp_path)
