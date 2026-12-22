from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
import yaml
from jinja2 import Environment, FileSystemLoader

from libs.maintenance import load_maintenance_metadata
from libs.package_layout import distribution_packages


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_all_active_apps_have_valid_access_declarations():
    from libs.access import access_metadata

    for app_dir in sorted((REPO_ROOT / "apps").iterdir()):
        if app_dir.is_dir():
            for package in distribution_packages(app_dir).values() or [app_dir]:
                result = access_metadata(package)
                assert result["ok"], f"{package.relative_to(REPO_ROOT)}: {result['status']} {result['errors']}"


@pytest.mark.parametrize("name,entry_id,service,port,scheme,path,roles", [
    ("youtrack", "web", "youtrack", 8080, "http", "/", ["web"]),
    ("codeserver", "web", "code-server", 8443, "http", "/", ["web"]),
    ("elasticsearch", "db", "elasticsearch", 9200, "https", "/", ["db"]),
    ("couchdb", "admin", "couchdb", 5984, "http", "/_utils/", ["admin"]),
    ("pocketbase", "admin", "pocketbase", 8090, "http", "/_/", ["admin"]),
    ("haproxy", "stats", "haproxy", 80, "http", "/stats", ["dashboard"]),
    ("ollama", "api", "app-nogpu", 11434, "http", "/", ["api"]),
    ("umbraco", "admin", "umbraco", 8443, "https", "/umbraco/", ["admin"]),
    ("milvus", "db", "standalone", 19530, "grpc", None, ["db"]),
    ("weaviate", "grpc", "weaviate", 50051, "grpc", None, ["db"]),
])
def test_access_migration_preserves_distinct_entry_semantics(name, entry_id, service, port, scheme, path, roles):
    variables = json.loads((REPO_ROOT / "apps" / name / "variables.json").read_text(encoding="utf-8"))
    if "services" in variables:
        svc_ports = variables["services"][service]["ports"]
        entry = next(item for item in svc_ports if item["port"] == port)
        assert any(
            endpoint["scheme"] == scheme
            and endpoint.get("path", "/") == (path or "/")
            and endpoint["roles"] == roles
            for endpoint in entry["endpoints"]
        )
        return
    raw = variables["access"]
    entries = raw if isinstance(raw, list) else raw["entries"]
    entry = next(item for item in entries if item["id"] == entry_id)
    if isinstance(raw, list):
        assert (entry["service"], entry["port"]) == (service, port)
        assert any(
            endpoint["scheme"] == scheme
            and endpoint.get("path", "/") == (path or "/")
            and endpoint["roles"] == roles
            for endpoint in entry["endpoints"]
        )
    else:
        assert (entry["service"], entry["port"], entry["scheme"], entry.get("path"), entry["roles"]) == (service, port, scheme, path, roles)


def test_database_types_match_machine_schema():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    database_types = json.loads((REPO_ROOT / "metadata" / "database-types.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/databaseTypes"})
    validator.validate(database_types)


def test_secret_rules_match_machine_schema():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    secret_rules = json.loads((REPO_ROOT / "metadata" / "secret-rules.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/secretRules"})
    validator.validate(secret_rules)
    assert set(secret_rules.keys()) >= {"base64", "fernet", "base64url", "jwt"}


def test_secret_rules_match_documented_profiles():
    import re

    rules = json.loads((REPO_ROOT / "metadata" / "secret-rules.json").read_text(encoding="utf-8"))
    spec = (REPO_ROOT / "docs" / "app-package-redesign-spec.md").read_text(encoding="utf-8")
    json_blocks = [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", spec, re.S)]
    assert rules == json_blocks[1]


def test_secret_rules_release_manifest_example():
    spec = (REPO_ROOT / "docs" / "appstore-release-spec.md").read_text(encoding="utf-8")
    examples = [block.split("```", 1)[0] for block in spec.split("```json\n")[1:]]
    manifests = [json.loads(example) for example in examples if '"secretRules"' in example]
    assert len(manifests) == 1
    manifest = manifests[0]
    assert manifest["metadata"]["secretRules"]["path"] == "metadata/secret-rules-<sha256>.json"
    assert manifest["checksum"]["secretRules"] == "metadata/secret-rules-<sha256>.json.sha256"


@pytest.mark.parametrize("name,field,value", [
    ("base64", "generator", "shell"),
    ("base64", "encoding", "hex"),
    ("base64", "bytes", 0),
    ("base64", "min_bytes", 16),
    ("fernet", "bytes", 16),
    ("fernet", "encoding", "base64"),
    ("base64url", "bytes", 16),
    ("base64url", "encoding", "base64"),
    ("base64url", "padding", True),
    ("jwt", "algorithm", "none"),
    ("jwt", "encoding", "base64"),
])
def test_secret_rules_reject_invalid_generator_parameters(name, field, value):
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    rules = json.loads((REPO_ROOT / "metadata" / "secret-rules.json").read_text(encoding="utf-8"))
    rules[name][field] = value
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/secretRules"})
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(rules)


@pytest.mark.parametrize("database", [
    [],
    [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}]}],
    [{"id": "rds", "providers": [{"type": "external", "drivers": ["postgresql"]}],
      "datasource": {"DATABASE_URL": "${url}"}, "name": [], "users": []}],
    [{"id": "cache", "providers": [{"type": "internal", "service": "redis", "driver": "redis"}],
      "users": [{"user": "default", "password": "", "usage": ["initialization", "application"]}]}],
    {"type": "postgresql", "supported_modes": ["bundled", "external"], "bundled": {"service": "db"}},
])
def test_database_schema_accepts_declarations_and_legacy_transition(database):
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], **schema["properties"]["database"]})
    validator.validate(database)


@pytest.mark.parametrize("component", [
    {"providers": [{"type": "internal", "service": "db", "driver": "postgresql"}]},
    {"id": "rds", "providers": []},
    {"id": "rds", "providers": [{"type": "internal", "driver": "postgresql"}]},
    {"id": "rds", "providers": [{"type": "external", "drivers": ["postgresql"]}]},
    {"id": "rds", "providers": [{"type": "external", "drivers": []}], "datasource": {"URL": "${url}"}},
    {"id": "rds", "providers": [{"type": "external", "drivers": ["postgresql"]}], "datasource": {}},
    {"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}], "name": "db"},
    {"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
     "users": [{"password": "${PASSWORD}"}]},
    {"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
     "users": [{"user": "admin", "usage": []}]},
    {"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
     "users": [{"user": "admin", "usage": ["application", "application"]}]},
    {"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
     "users": [{"user": "admin", "usage": ["root"]}]},
])
def test_database_schema_rejects_invalid_components(component):
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/databaseComponents"})
    with pytest.raises(jsonschema.ValidationError):
        validator.validate([component])


def test_database_types_match_documented_definitions():
    import re

    database_types = json.loads((REPO_ROOT / "metadata" / "database-types.json").read_text(encoding="utf-8"))
    spec = (REPO_ROOT / "docs" / "app-package-redesign-spec.md").read_text(encoding="utf-8")
    json_blocks = [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", spec, re.S)]
    assert database_types["mysql"] == json_blocks[0]["mysql"]
    assert not {"sqlite", "etcd", "memcached"} & database_types.keys()
    for definition in database_types.values():
        assert type(definition["port"]) is int
        assert 1 <= definition["port"] <= 65535
        assert definition["images"]
        assert len(definition["images"]) == len(set(definition["images"]))
        assert all(isinstance(image, str) and image for image in definition["images"])
        assert isinstance(definition["url"], str)
        assert isinstance(definition["databases"], list)
        assert isinstance(definition["users"], list)
        tools = definition.get("tools")
        assert isinstance(tools, list) and 1 <= len(tools) <= 2
        assert len(tools) == len(set(tools))
        assert all(isinstance(tool, str) and tool for tool in tools)
        assert not {"mysql", "mariadb", "postgresql", "redis", "mongodb"} & set(tools)


def test_maintenance_metadata_validator_accepts_current_repository(monkeypatch):
    monkeypatch.chdir(REPO_ROOT)

    data = load_maintenance_metadata()

    assert isinstance(data, dict)
    assert "defaults" in data


def test_active_packages_use_service_centric_metadata():
    from dotenv import dotenv_values

    legacy_fields = {"access", "database", "externalDB", "credentials", "env", "help"}
    for compose_file in sorted((REPO_ROOT / "apps").glob("*/docker-compose.yml")):
        app = compose_file.parent
        variables = json.loads((app / "variables.json").read_text(encoding="utf-8"))
        compose = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
        assert not legacy_fields & variables.keys(), app.name
        assert variables["services"].keys() == compose["services"].keys(), app.name
        assert not any(key.startswith("W9_") for key in dotenv_values(app / ".env", interpolate=False)), app.name


def test_new_app_manifest_matches_template_files():
    manifest = json.loads((REPO_ROOT / "metadata" / "templates" / "new-app" / "manifest.json").read_text(encoding="utf-8"))
    template_root = REPO_ROOT / "metadata" / "templates" / "new-app"

    expected = {
        ".env": ".env.tmpl",
        "docker-compose.yml": "docker-compose.yml.tmpl",
        "variables.json": "variables.json.tmpl",
        "README.md": "README.md.tmpl",
        "CHANGELOG.md": "CHANGELOG.md.tmpl",
        "src/.gitkeep": "src/.gitkeep",
    }

    assert manifest["generated_files"] == list(expected.keys())
    for generated, template_name in expected.items():
        assert (template_root / template_name).exists(), f"missing template for {generated}"


def test_new_app_templates_render_and_parse():
    template_root = REPO_ROOT / "metadata" / "templates" / "new-app"
    context = {
        "name": "demo-app",
        "trademark": "Demo App",
        "version": "1.0",
        "repo": "bitnami/demo-app",
        "image_url": "https://hub.docker.com/r/bitnami/demo-app/tags",
        "releases_url": "https://github.com/example/demo-app/tags",
        "compose_url": "https://raw.githubusercontent.com/example/demo-app/main/docker-compose.yml",
        "compose_env_url": "https://raw.githubusercontent.com/example/demo-app/main/.env.example",
        "github_url": "https://github.com/example/demo-app",
        "install_url": "https://example.com/install",
        "docs_json": json.dumps(["https://github.com/example/demo-app", "https://example.com/install"]),
        "has_releases": True,
        "has_compose": True,
        "has_compose_env": True,
        "has_compose_group": True,
        "has_install_url": True,
        "has_fork_url": True,
        "power_password": "dummy-password",
        "date": "2026-08-28",
    }

    env = Environment(loader=FileSystemLoader(str(template_root)), keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True)
    env_text = env.get_template(".env.tmpl").render(**context)
    compose_text = env.get_template("docker-compose.yml.tmpl").render(**context)
    variables_text = env.get_template("variables.json.tmpl").render(**context)
    readme_text = env.get_template("README.md.tmpl").render(**context)
    changelog_text = env.get_template("CHANGELOG.md.tmpl").render(**context)

    assert "W9_" not in env_text + compose_text
    compose = yaml.safe_load(compose_text)
    variables = json.loads(variables_text)
    assert variables["name"] == "demo-app"
    assert not {"access", "database", "credentials", "env"} & variables.keys()
    assert variables["edition"][0]["version"] == ["1.0"]
    assert compose["services"].keys() == variables["services"].keys()
    assert compose["services"]["demo-app"]["image"] == "bitnami/demo-app:1.0"
    assert "container_name" not in compose["services"]["demo-app"]
    assert compose["services"]["demo-app"]["ports"] == ["9001:80"]
    assert variables["services"]["demo-app"]["ports"][0]["port"] == 80
    assert "Demo App" in readme_text
    assert "# CHANGELOG" in changelog_text
    assert "## 2026-08-28" in changelog_text


def test_readme_template_renders_with_minimal_context():
    env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "metadata" / "templates")), keep_trailing_newline=True)
    rendered = env.get_template("readme.jinja2").render(
        trademark="Demo App",
        name="demo-app",
        edition=[{"dist": "community", "version": ["1.0", "latest"]}],
        requirements={"memory": "1", "cpu": "1", "disk": "1", "url": "https://example.com"},
        ports=[{"purpose": "Web Console", "port": "8080"}],
        data_dirs=[{"volume": "data", "path": "/opt/data"}],
        guide="## 快速入门\nhandwritten",
        troubleshooting="## 故障\nnotes",
    )

    assert "# Demo App on Docker" in rendered
    assert "Supported versions: 1.0, latest" in rendered
    assert "W9_GUIDE_START" in rendered and "handwritten" in rendered
    assert "W9_TROUBLESHOOT_START" in rendered and "notes" in rendered
    assert "Web Console" in rendered and "8080" in rendered
    assert "packages this app from the official" in rendered
    assert "Apps run as containers; rebuild after any configuration change." in rendered


def test_new_app_schema_accepts_sample_request():
    schema = json.loads((REPO_ROOT / "metadata" / "new-app.schema.json").read_text(encoding="utf-8"))
    sample = {
        "name": "demo-app",
        "trademark": "Demo App",
        "version": "1.0",
        "repo": "bitnami/demo-app",
        "docs": {"github": "https://github.com/example/demo-app"},
    }

    jsonschema.Draft202012Validator(schema).validate(sample)


def test_variables_schema_accepts_env_secrets():
    import pytest

    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    sample = {
        "name": "demo",
        "trademark": "Demo",
        "release": True,
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
        "access": [],
        "env": {
            "secrets": [
                "APP_KEY",
                "OH_KEY",
                {"SEMAPHORE_ACCESS_KEY_ENCRYPTION": "base64"},
                {"AIRFLOW__CORE__FERNET_KEY": "fernet"},
                {"ANON_KEY": "jwt:APP_KEY"},
            ],
            "first_startup_only": ["APP_KEY"],
        },
    }

    jsonschema.Draft202012Validator(schema).validate(sample)

    invalid_rule = {**sample, "env": {"secrets": [{"APP_KEY": "unknown"}]}}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(invalid_rule)


def test_variables_schema_rejects_unknown_env_keys():
    import pytest

    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    sample = {
        "name": "demo",
        "trademark": "Demo",
        "release": True,
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
        "env": {"rules": ["APP_KEY"]},
    }

    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(sample)


def test_variables_schema_rejects_unconsumed_setup_field():
    import pytest

    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    sample = {
        "name": "demo",
        "trademark": "Demo",
        "release": True,
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
        "access": [],
        "setup": {
            "steps": [
                {
                    "id": "setup-token",
                    "text": "Unconsumed intermediate setup block.",
                }
            ]
        },
    }

    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(schema).validate(sample)


def test_variables_schema_accepts_only_opt_in_pull_auth():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    sample = json.loads((REPO_ROOT / "apps/oracle/enterprise/variables.json").read_text(encoding="utf-8"))
    sample["release"] = False
    validator = jsonschema.Draft202012Validator(schema)
    image = sample["services"]["oracle"]["image"]
    assert image.pop("pullAuth") is True
    validator.validate(sample)
    image["pullAuth"] = True
    validator.validate(sample)
    for invalid in (False, "token", {"password": "example"}):
        image["pullAuth"] = invalid
        with pytest.raises(jsonschema.ValidationError, match="True was expected"):
            validator.validate(sample)


def test_variables_schema_accepts_staged_credentials():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    sample = {
        "name": "demo",
        "trademark": "Demo",
        "release": True,
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
        "access": [],
        "credentials": {
            "initial": {
                "username": {"source": "inline", "value": "admin"},
                "password": {
                    "source": "container-log",
                    "match": "regex",
                    "pattern": "password '([^']+)'",
                    "group": 1,
                },
            },
            "login": {
                "username": {"source": "inline", "value": "admin"},
                "password": {"source": "container-env", "name": "W9_LOGIN_PASSWORD"},
            },
        },
    }

    jsonschema.Draft202012Validator(schema).validate(sample)


def test_repository_variables_json_match_schema():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    index_validator = jsonschema.Draft202012Validator({
        "$ref": "#/$defs/distributionIndex", "$defs": schema["$defs"], "properties": schema["properties"],
    })
    problems: dict[str, list[str]] = {}
    for root_path in sorted((REPO_ROOT / "apps").glob("*/variables.json")):
        packages = distribution_packages(root_path.parent)
        manifests = [(root_path, index_validator if packages else validator)]
        manifests.extend((package / "variables.json", validator) for package in packages.values())
        for variables_path, manifest_validator in manifests:
            data = json.loads(variables_path.read_text(encoding="utf-8"))
            errors = sorted(manifest_validator.iter_errors(data), key=lambda e: list(e.path))
            if errors:
                problems[str(variables_path.relative_to(REPO_ROOT))] = [
                    f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors
                ]
    assert problems == {}, f"apps with variables.json schema violations: {problems}"


@pytest.mark.parametrize("app,services", [
    ("wordpress", ["wordpress"]),
    ("woocommerce", ["woocommerce", "woocommerce-bootstrap"]),
    ("wordpresspro", ["wordpress", "redis-bootstrap"]),
])
def test_wordpress_database_declaration_matches_native_inputs(app, services):
    from libs.app import collect_app_info

    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    if "services" in variables:
        mysql_svc = variables["services"]["mysql"]
        assert mysql_svc["providers"] == [
            {"type": "internal", "driver": "mysql"},
            {"type": "external", "drivers": ["mysql", "mariadb"]},
        ]
        native_inputs = {b["name"] for b in mysql_svc["bindings"]}
        assert native_inputs == {"WORDPRESS_DB_HOST", "WORDPRESS_DB_NAME", "WORDPRESS_DB_USER", "WORDPRESS_DB_PASSWORD"}
    else:
        components = {component["id"]: component for component in variables["database"]}
        assert len(components) == len(variables["database"])
        assert set(components) == ({"rds", "redis"} if app == "wordpresspro" else {"rds"})
        component = components["rds"]
        assert component == {
            "id": "rds",
            "providers": [
                {"type": "internal", "service": "mysql", "driver": "mysql"},
                {"type": "external", "drivers": ["mysql", "mariadb"]},
            ],
            "datasource": {
                "WORDPRESS_DB_HOST": "${host}:${port}",
                "WORDPRESS_DB_NAME": "${name}",
                "WORDPRESS_DB_USER": "${users[*].user}",
                "WORDPRESS_DB_PASSWORD": "${users[*].password}",
            },
        }
        native_inputs = set(component["datasource"])
        if app == "wordpresspro":
            assert components["redis"] == {
                "id": "redis",
                "providers": [{"type": "internal", "service": "redis", "driver": "redis"}],
                "name": ["${WP_REDIS_DATABASE}"],
                "users": [],
                "datasource": {
                    "WP_REDIS_HOST": "${host}",
                    "WP_REDIS_PORT": "${port}",
                    "WP_REDIS_DATABASE": "${name}",
                },
            }
            native_inputs.update(components["redis"]["datasource"])
    env_keys = set(collect_app_info(app)["env_keys"])
    assert native_inputs <= env_keys
    if app == "wordpress":
        assert not (target / ".env.external-db").exists()
        assert not env_keys.intersection({
            "W9_DB_HOST_SET", "W9_DB_PORT_SET", "W9_DB_NAME_SET",
            "W9_DB_USER_SET", "W9_DB_PASSWORD_SET",
        })
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    for service_name in services:
        service = compose["services"][service_name]
        env_files = service.get("env_file", [])
        assert ".env" in ([env_files] if isinstance(env_files, str) else env_files)
        environment = service.get("environment") or {}
        if isinstance(environment, list):
            environment = dict(entry.split("=", 1) if "=" in entry else (entry, None) for entry in environment)
        for native_input in native_inputs:
            reference = "${" + native_input + "}"
            assert environment.get(native_input, reference) == reference


@pytest.mark.parametrize("app,db_service,host,name,user,password", [
    ("nextcloud", "db", "POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"),
    ("matomo", "mysql", "MATOMO_DATABASE_HOST", "MATOMO_DATABASE_DBNAME", "MATOMO_DATABASE_USERNAME", "MATOMO_DATABASE_PASSWORD"),
])
def test_native_database_inputs_preserve_defaults_and_independent_initialization(app, db_service, host, name, user, password):
    from string import Template

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / app
    rendered = render_instance(target, instance_id=f"test-{app}")
    values = rendered["env_map"]
    services = rendered["compose"]["services"]
    assert values[host] == f"test-{app}-{db_service}"
    assert values[name] == values[user] == app
    assert values[password]
    environment = services[app]["environment"]
    if isinstance(environment, list):
        environment = dict(entry.split("=", 1) for entry in environment)
    for native_input in [host, name, user, password]:
        assert Template(environment[native_input]).substitute(values) == values[native_input]
    assert services[app]["env_file"] == ".env"
    database_env = services[db_service]["environment"]
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"][db_service]
    if app == "nextcloud":
        for native_input in [name, user, password]:
            assert Template(database_env[native_input]).substitute(values) == values[native_input]
        assert database["providers"] == [
            {"type": "internal", "driver": "postgresql"}, {"type": "external", "drivers": ["postgresql"]},
        ]
    else:
        assert database_env["MYSQL_DATABASE"] == database_env["MYSQL_USER"] == app
        assert Template(database_env["MYSQL_PASSWORD"]).substitute(values) == values[password]
        assert database_env["MYSQL_ROOT_PASSWORD"]
        assert database["providers"] == [
            {"type": "internal", "driver": "mysql"}, {"type": "external", "drivers": ["mysql", "mariadb"]},
        ]
    assert {binding["name"]: binding["value"] for binding in database["bindings"]} == {
        host: "{host}", name: "{database}", user: "{user}", password: "{password}",
    }
    if app == "matomo":
        assert values["MATOMO_DATABASE_ADAPTER"] == "mysql"


def test_kong_database_initialization_and_healthcheck_are_independent_of_application_inputs():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "kong"
    rendered = render_instance(target, instance_id="test-kong")
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    services = rendered["compose"]["services"]
    assert values["POSTGRES_DB"] == values["KONG_PG_DATABASE"] == "kong"
    assert values["POSTGRES_USER"] == values["KONG_PG_USER"] == "kong"
    assert values["POSTGRES_PASSWORD"] == values["KONG_PG_PASSWORD"]
    assert values["KONG_PG_HOST"] == "test-kong-db"
    assert values["KONG_DATABASE"] == "postgres"
    database_env = services["db"]["environment"]
    assert set(database_env) == {"POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"}
    for key, value in database_env.items():
        assert Template(value).substitute(values) == values[key]
    assert services["db"]["healthcheck"]["test"] == [
        "CMD", "pg_isready", "-d", "${POSTGRES_DB}", "-U", "${POSTGRES_USER}",
    ]
    assert services["kong-migrations"]["command"] == "kong migrations bootstrap"
    assert services["kong-migrations-up"]["command"][-1] == "kong migrations up && kong migrations finish"
    assert services["kong"]["depends_on"]["kong-migrations-up"]["condition"] == "service_completed_successfully"


def test_airflow_native_database_urls_reach_all_consumers_with_independent_initialization():
    from io import StringIO
    from string import Template
    from urllib.parse import unquote, urlsplit

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "airflow"
    rendered = render_instance(target, instance_id="test-airflow")
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    services = rendered["compose"]["services"]
    inputs = {
        "AIRFLOW__DATABASE__SQL_ALCHEMY_CONN": "postgresql+psycopg2",
        "AIRFLOW__CELERY__RESULT_BACKEND": "db+postgresql",
    }
    for key, scheme in inputs.items():
        url = urlsplit(values[key])
        assert (url.scheme, url.hostname, url.port, url.path) == (scheme, "test-airflow-postgres", 5432, "/airflow")
        assert unquote(url.username) == values["POSTGRES_USER"]
        assert unquote(url.password) == values["POSTGRES_PASSWORD"]
    consumers = {name for name in services if name.startswith("airflow-")}
    assert consumers == {
        "airflow-apiserver", "airflow-scheduler", "airflow-dag-processor", "airflow-worker",
        "airflow-triggerer", "airflow-init", "airflow-cli",
    }
    for consumer in consumers:
        environment = services[consumer]["environment"]
        for native_input in inputs:
            assert Template(environment[native_input]).substitute(values) == values[native_input]
        assert Template(environment["AIRFLOW__CELERY__BROKER_URL"]).substitute(values) == "redis://:@test-airflow-redis:6379/0"
    database_env = services["postgres"]["environment"]
    assert set(database_env) == {"POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"}
    for key, value in database_env.items():
        assert Template(value).substitute(values) == values[key]
    assert services["airflow-init"]["environment"]["_AIRFLOW_DB_MIGRATE"] == "true"
    for service, job in (("airflow-dag-processor", "DagProcessorJob"), ("airflow-triggerer", "TriggererJob")):
        assert services[service]["healthcheck"]["test"] == [
            "CMD-SHELL", f'/entrypoint airflow jobs check --job-type {job} --hostname "$${{HOSTNAME}}"',
        ]
        assert services[service]["healthcheck"]["timeout"] == "10s"
    worker_probe = services["airflow-worker"]["healthcheck"]["test"]
    assert worker_probe[0] == "CMD-SHELL"
    assert worker_probe[1].startswith("/entrypoint bash -c '")
    assert worker_probe[1].endswith("'")
    assert 'inspect ping -d "celery@$${HOSTNAME}"' in worker_probe[1]
    assert services["airflow-worker"]["healthcheck"]["timeout"] == "10s"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert metadata["postgres"]["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    assert {binding["name"]: binding["value"] for binding in metadata["postgres"]["bindings"]} == {
        name: scheme + "://{user}:{password}@{host}:{port}/{database}" for name, scheme in inputs.items()
    }
    assert metadata["redis"]["providers"] == [{"type": "internal", "driver": "redis"}]
    assert not metadata["redis"].get("users")


def test_phpmyadmin_optional_database_uses_password_source_and_existing_host_alias():
    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "phpmyadmin"
    values = dotenv_values(target / ".env", interpolate=False)
    services = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    assert values["MYSQL_ROOT_PASSWORD"]
    assert not any(key.startswith("W9_") for key in values)
    assert values["PMA_HOST"] == "mysql"
    assert values["PMA_PORT"] == "3306"
    assert "COMPOSE_PROFILES" not in values
    assert services["phpmyadmin"]["env_file"] == ".env"
    assert "depends_on" not in services["phpmyadmin"]
    assert services["db"]["profiles"] == ["db"]
    assert services["db"]["environment"] == {"MYSQL_ROOT_PASSWORD": "${MYSQL_ROOT_PASSWORD}"}
    assert services["db"]["networks"]["default"]["aliases"] == ["mysql"]
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["db"]
    assert database["profile"] == "db"
    assert database["providers"] == [{"type": "internal", "driver": "mariadb"}]
    assert database["databases"] == []
    assert database["users"] == [{
        "user": {"source": "literal", "value": "root"},
        "password": {"source": "env", "value": "MYSQL_ROOT_PASSWORD"},
        "usage": ["administration"],
    }]
    rendered = render_instance(target, instance_id="phpmyadmin-check", existing_secrets={
        "MYSQL_ROOT_PASSWORD": "retained-test-password",
    })
    assert rendered["env_map"]["MYSQL_ROOT_PASSWORD"] == "retained-test-password"
    assert rendered["env_map"]["PMA_HOST"] == "mysql"
    rendered_db = rendered["compose"]["services"]["db"]
    assert rendered_db["profiles"] == ["db"]
    assert rendered_db["networks"]["default"]["aliases"] == ["mysql"]
    assert not rendered_db.get("ports")


def test_thingsboard_native_database_inputs_and_file_marker_initialization():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "thingsboard"
    rendered = render_instance(target, instance_id="test-thingsboard")
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    services = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    assert values["POSTGRES_DB"] == "thingsboard"
    assert values["POSTGRES_USER"] == values["SPRING_DATASOURCE_USERNAME"] == "postgres"
    password_defaults_match = values["POSTGRES_PASSWORD"] == values["SPRING_DATASOURCE_PASSWORD"]
    assert password_defaults_match
    assert values["SPRING_DATASOURCE_URL"] == "jdbc:postgresql://test-thingsboard-postgres:5432/thingsboard"
    assert not any(key.startswith("POSTGRESQL_") for key in values)
    assert set(services) == {"thingsboard-ce", "postgres", "tb-web-report"}
    for consumer in ["thingsboard-ce"]:
        assert services[consumer]["env_file"] == [".env"]
        environment = dict(entry.split("=", 1) for entry in rendered["compose"]["services"][consumer]["environment"])
        for native_input in ["SPRING_DATASOURCE_URL", "SPRING_DATASOURCE_USERNAME", "SPRING_DATASOURCE_PASSWORD"]:
            assert Template(environment[native_input]).substitute(values) == values[native_input]
        assert services[consumer]["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert services["postgres"]["environment"] == [
        "POSTGRES_USER=${POSTGRES_USER}", "POSTGRES_DB=${POSTGRES_DB}", "POSTGRES_PASSWORD=${POSTGRES_PASSWORD}",
    ]
    assert services["postgres"]["healthcheck"]["test"] == [
        "CMD", "pg_isready", "-U", "${POSTGRES_USER}", "-d", "${POSTGRES_DB}",
    ]
    assert services["thingsboard-ce"]["depends_on"] == {"postgres": {"condition": "service_healthy"}}
    assert services["thingsboard-ce"]["entrypoint"] == ["bash", "/bootstrap/init.sh"]
    assert "./src:/bootstrap:ro" in services["thingsboard-ce"]["volumes"]
    assert "license-data:/data" in services["thingsboard-ce"]["volumes"]
    assert not any("bootstrap-state" in volume for volume in services["thingsboard-ce"]["volumes"])
    report_env = dict(entry.split("=", 1) for entry in rendered["compose"]["services"]["thingsboard-ce"]["environment"])
    assert report_env["REPORTS_SERVER_ENDPOINT_URL"] == "http://test-thingsboard-tb-web-report:8383"
    rendered_services = rendered["compose"]["services"]
    assert rendered_services["tb-web-report"]["image"].startswith("thingsboard/tb-web-report:")
    assert rendered_services["tb-web-report"]["image"].rsplit(":", 1)[1] == rendered_services["thingsboard-ce"]["image"].rsplit(":", 1)[1]
    assert services["tb-web-report"]["environment"]["HTTP_BIND_PORT"] == 8383
    assert services["thingsboard-ce"]["ports"] == ["9009:8080"]
    assert "/data/.tb-installed" in services["thingsboard-ce"]["healthcheck"]["test"][-1]
    assert not any(service.get("ports") for name, service in services.items() if name != "thingsboard-ce")
    initializer = (target / "src" / "init.sh").read_text(encoding="utf-8")
    assert "set -euo pipefail" in initializer
    assert "INSTALL_TB=true UPGRADE_TB=false /usr/bin/start-tb-node.sh" in initializer
    assert "exec /usr/bin/start-tb-node.sh" in initializer
    assert "psql" not in initializer
    assert "case " not in initializer
    assert initializer.index("mkdir /data/.tb-installing") < initializer.index("INSTALL_TB=true UPGRADE_TB=false")
    assert initializer.index("touch /data/.tb-installed") > initializer.index("INSTALL_TB=true UPGRADE_TB=false")
    assert not (target / "src" / "InstallState.java").exists()
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["postgres"]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"}, {"type": "external", "drivers": ["postgresql"]},
    ]


@pytest.mark.parametrize("scenario", ["fresh_and_recreate", "installer_failure", "existing_marker", "interrupted_install"])
def test_thingsboard_file_marker_startup(tmp_path, scenario):
    import os
    import subprocess

    data = tmp_path / "data"
    data.mkdir()
    installed = data / ".tb-installed"
    installing = data / ".tb-installing"
    calls = tmp_path / "calls"
    upstream = tmp_path / "upstream.sh"
    upstream.write_text(
        '#!/usr/bin/env bash\nset -eu\n'
        'printf "%s:%s:%s\\n" "${INSTALL_TB:-normal}" "${UPGRADE_TB:-unset}" "${LOAD_DEMO:-unset}" >> "$CALL_LOG"\n'
        'if [[ "${INSTALL_TB:-}" == true ]]; then exit "$INSTALL_EXIT_CODE"; fi\n',
        encoding="utf-8",
    )
    upstream.chmod(0o755)
    script = (REPO_ROOT / "apps" / "thingsboard" / "src" / "init.sh").read_text(encoding="utf-8")
    script = script.replace("/data/", str(data) + "/").replace("/usr/bin/start-tb-node.sh", str(upstream))
    environment = {**os.environ, "CALL_LOG": str(calls), "INSTALL_EXIT_CODE": "7" if scenario == "installer_failure" else "0",
                   "INSTALL_TB": "true", "UPGRADE_TB": "true", "LOAD_DEMO": "true"}
    if scenario == "existing_marker":
        installed.touch()
    if scenario == "interrupted_install":
        installing.mkdir()
    result = subprocess.run(["bash", "-c", script], env=environment, capture_output=True, text=True, timeout=5)
    if scenario in {"installer_failure", "interrupted_install"}:
        assert result.returncode == (7 if scenario == "installer_failure" else 1)
        assert not installed.exists()
        assert installing.is_dir()
        before = calls.read_text() if calls.exists() else ""
        retried = subprocess.run(["bash", "-c", script], env=environment, capture_output=True, text=True, timeout=5)
        assert retried.returncode == 1
        assert (calls.read_text() if calls.exists() else "") == before
    else:
        assert result.returncode == 0, result.stderr
        assert installed.is_file()
        assert not installing.exists()
        expected = ["normal:unset:unset"]
        if scenario == "fresh_and_recreate":
            expected.insert(0, "true:false:unset")
            recreated = subprocess.run(["bash", "-c", script], env=environment, capture_output=True, text=True, timeout=5)
            assert recreated.returncode == 0, recreated.stderr
            expected.append("normal:unset:unset")
        assert calls.read_text().splitlines() == expected


def test_database_coverage_ledger_accounts_for_every_active_app():
    import re

    specification = (REPO_ROOT / "docs" / "app-database-connection-spec.md").read_text(encoding="utf-8")
    section = specification.split("### 1.2 ", 1)[1].split("\n### ", 1)[0]
    groups = {}
    listed_apps = []
    for line in section.splitlines():
        columns = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(columns) != 4 or not columns[1].isdigit():
            continue
        status = columns[0].strip("`")
        assert status not in groups
        apps = re.findall(r"`([a-z0-9]+)`", columns[2])
        assert len(apps) == int(columns[1]), status
        groups[status] = apps
        listed_apps.extend(apps)
    assert set(groups) == {
        "declared", "deferred-runtime", "deferred-policy", "deferred-source",
        "excluded-product", "excluded-sqlite", "excluded-internal", "excluded-client", "excluded-tool",
    }
    assert len(listed_apps) == len(set(listed_apps))
    active_apps = {path.name for path in (REPO_ROOT / "apps").iterdir() if path.is_dir()}
    assert set(listed_apps) == active_apps
    for status, apps in groups.items():
        for app in apps:
            variables = json.loads((REPO_ROOT / "apps" / app / "variables.json").read_text(encoding="utf-8"))
            has_v3_db = "services" in variables and any(
                "providers" in s for s in variables["services"].values() if isinstance(s, dict)
            )
            if status == "declared":
                assert has_v3_db or (isinstance(variables.get("database"), list) and variables["database"]), app
            else:
                assert not has_v3_db and "database" not in variables, (status, app)


def test_all_declared_database_apps_pass_non_deployment_quality_gates():
    from libs.validate import check_app

    failures = {}
    declared = []
    for path in sorted((REPO_ROOT / "apps").glob("*/variables.json")):
        variables = json.loads(path.read_text(encoding="utf-8"))
        has_v3_db = any(service.get("providers") for service in variables.get("services", {}).values())
        if not has_v3_db and not variables.get("database"):
            continue
        declared.append(path.parent.name)
        report = check_app(path.parent.name)
        failed_gates = {
            gate: report[gate].get("errors", [])
            for gate in ["structure", "policy", "database_metadata"]
            if not report[gate]["ok"]
        }
        if failed_gates:
            failures[path.parent.name] = failed_gates
    assert declared
    assert failures == {}


def test_database_deployment_followup_matches_documented_scope_and_declarations():
    import re

    specification = (REPO_ROOT / "docs" / "app-database-connection-spec.md").read_text(encoding="utf-8")
    section = specification.split("### 1.4 ", 1)[1].split("\n## ", 1)[0]
    runtime_section = section.split("#### 1.4.1 ", 1)[1].split("\n#### ", 1)[0]
    expected_runtime = {
        "activepieces", "airflow", "akeneo", "canvas", "dify", "erpnext", "kong",
        "matomo", "nextcloud", "phpmyadmin", "superset", "thingsboard", "typo3",
    }
    runtime_apps = []
    for line in runtime_section.splitlines():
        columns = [column.strip() for column in line.strip().strip("|").split("|")]
        if len(columns) != 4 or not re.fullmatch(r"`[a-z0-9]+`", columns[0]):
            continue
        app = columns[0].strip("`")
        runtime_apps.append(app)
        files = re.findall(r"`([^`]+)`", columns[1])
        assert files and all((REPO_ROOT / "apps" / app / filename).is_file() for filename in files), app
        assert columns[2] and columns[3], app
    assert len(runtime_apps) == len(set(runtime_apps))
    assert set(runtime_apps) == expected_runtime
    metadata_section = section.split("#### 1.4.2 ", 1)[1].split("\n\n", 1)[1].split("\n\n", 1)[0]
    external_section = section.split("#### 1.4.3 ", 1)[1].split("\n#### ", 1)[0]
    metadata_apps = re.findall(r"`([a-z0-9]+)`", metadata_section)
    external_apps = re.findall(r"`([a-z0-9]+)`", external_section)
    declared = set()
    external = set()
    for path in (REPO_ROOT / "apps").glob("*/variables.json"):
        variables = json.loads(path.read_text(encoding="utf-8"))
        if "services" in variables:
            prov_svcs = [s for s in variables["services"].values() if isinstance(s, dict) and s.get("providers")]
            if not prov_svcs:
                continue
            declared.add(path.parent.name)
            if any(p["type"] == "external" for s in prov_svcs for p in s["providers"]):
                external.add(path.parent.name)
            continue
        components = variables.get("database")
        if not components:
            continue
        declared.add(path.parent.name)
        if any(provider["type"] == "external" for component in components for provider in component["providers"]):
            external.add(path.parent.name)
    assert len(metadata_apps) == len(set(metadata_apps))
    assert set(metadata_apps).isdisjoint(expected_runtime)
    assert set(metadata_apps) | expected_runtime == declared
    assert len(external_apps) == len(set(external_apps))
    assert set(external_apps) == external


@pytest.mark.parametrize("app", [
    "postgresql", "pgvector", "timescaledb", "mysql", "mariadb",
    "mongodb", "redis", "clickhouse", "couchdb",
])
def test_standalone_database_products_do_not_declare_themselves(app):
    from libs.validate import _database_metadata_result

    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    assert "database" not in variables
    result = _database_metadata_result(target)
    assert result["ok"] and result["status"] == "not_applicable", result


@pytest.mark.parametrize("app", ["n8n", "keycloak", "gitea", "onlyofficedocs", "strapi", "jfrog", "umbraco"])
def test_embedded_storage_apps_do_not_invent_database_services(app):
    from dotenv import dotenv_values
    from libs.validate import _database_metadata_result

    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(compose["services"]) == {app}
    assert "database" not in variables
    result = _database_metadata_result(target)
    assert result["ok"] and result["status"] == "not_applicable", result
    if app == "strapi":
        values = dotenv_values(target / ".env", interpolate=False)
        assert values["DATABASE_FILENAME"] == ".tmp/data.db"
        assert "DATABASE_CLIENT" not in values
        assert "DATABASE_HOST" not in values
    elif app == "jfrog":
        values = dotenv_values(target / ".env", interpolate=False)
        assert values["JF_SHARED_DATABASE_TYPE"] == "derby"
        assert values["JF_SHARED_DATABASE_ALLOWNONPOSTGRESQL"] == "true"
    elif app == "umbraco":
        values = dotenv_values(target / ".env", interpolate=False)
        is_sqlite = "sqlite" in values["UMBRACO_DB_DSN"].lower()
        assert is_sqlite


@pytest.mark.parametrize("app,consumers,expected_services", [
    ("activepieces", ["activepieces", "worker"], {"postgres": "postgresql", "redis": "redis"}),
    ("litellm", ["litellm"], {"postgresql": "postgresql"}),
    ("lobehub", ["lobehub"], {"postgresql": "postgresql", "redis": "redis"}),
    ("mautic", ["mautic_web", "mautic_cron", "mautic_worker"], {"db": "mysql"}),
    ("typo3", ["typo3"], {"mysql": "mysql"}),
    ("ghost", ["ghost"], {"mysql": "mysql"}),
    ("redmine", ["redmine"], {"mysql": "mysql"}),
    ("dolibarr", ["dolibarr"], {"mariadb": "mariadb"}),
    ("directus", ["directus"], {"postgresql": "postgresql", "cache": "redis"}),
    ("espocrm", ["espocrm", "espocrm-daemon"], {"mariadb": "mariadb"}),
    ("metabase", ["metabase"], {"postgres": "postgresql"}),
    ("moodle", ["moodle"], {"mariadb": "mariadb"}),
    ("prestashop", ["prestashop"], {"mysql": "mysql"}),
    ("semaphoreui", ["semaphoreui"], {"mysql": "mysql"}),
    ("xwiki", ["xwiki"], {"db": "mysql"}),
    ("sonarqube", ["app"], {"db": "postgresql"}),
    ("mattermost", ["mattermost"], {"postgres": "postgresql"}),
    ("nextcloud", ["nextcloud"], {"db": "postgresql"}),
    ("matomo", ["matomo"], {"mysql": "mysql"}),
    ("phpmyadmin", ["phpmyadmin"], {"db": "mariadb"}),
    ("thingsboard", ["thingsboard-ce"], {"postgres": "postgresql"}),
    ("kong", ["kong", "kong-migrations", "kong-migrations-up"], {"db": "postgresql"}),
    ("seafile", ["seafile"], {"db": "mariadb", "redis": "redis"}),
    ("umami", ["umami"], {"postgresql": "postgresql"}),
    ("odoo", ["odoo"], {"postgresql": "postgresql"}),
    ("langfuse", ["langfuse-web", "langfuse-worker"], {"postgres": "postgresql", "clickhouse": "clickhouse", "redis": "redis"}),
    ("vaultwarden", ["vaultwarden"], {"mariadb": "mariadb"}),
    ("chatwoot", ["rails", "sidekiq"], {"postgres": "postgresql", "redis": "redis"}),
    ("inngest", ["inngest"], {"postgresql": "postgresql", "redis": "redis"}),
    ("zentao", ["zentao"], {"mysql": "mysql"}),
    ("zulip", ["zulip"], {"database": "postgresql", "redis": "redis"}),
    ("ckan", ["ckan-base"], {"db": "postgresql", "solr": "solr", "redis": "redis"}),
    ("zammad", ["zammad-nginx", "zammad-init", "zammad-railsserver", "zammad-scheduler", "zammad-websocket"], {
        "zammad-postgresql": "postgresql", "zammad-elasticsearch": "elasticsearch", "zammad-redis": "redis",
    }),
    ("budibase", ["app-service", "worker-service", "proxy-service", "litellm-service"], {
        "couchdb-service": "couchdb", "redis-service": "redis", "litellm-db": "postgresql",
    }),
    ("akeneo", ["akeneo", "worker"], {"mysql": "mysql", "elasticsearch": "elasticsearch"}),
    ("librechat", ["api", "rag_api"], {"mongodb": "mongodb", "meilisearch": "meilisearch", "vectordb": "postgresql"}),
    ("openwebui", ["app"], {"chroma": "chroma"}),
    ("wazuh", ["wazuh.manager", "wazuh.dashboard"], {"wazuh.indexer": "opensearch"}),
    ("canvas", ["web", "jobs"], {"postgresql": "postgresql", "redis": "redis"}),
    ("superset", ["superset", "superset-init", "superset-worker", "superset-worker-beat"], {"db": "postgresql", "redis": "redis"}),
])
def test_standard_database_migrations_match_existing_inputs(app, consumers, expected_services):
    from libs.app import collect_app_info
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    if "services" in variables:
        internal = {
            sname: p["driver"]
            for sname, sspec in variables["services"].items()
            for p in (sspec.get("providers") or [])
            if p["type"] == "internal"
        }
        assert internal == expected_services
        inputs = {
            b["name"]
            for sspec in variables["services"].values()
            if sspec.get("providers")
            for b in (sspec.get("bindings") or [])
        }
        assert inputs.isdisjoint({
            "database__client", "DB_CLIENT", "MB_DB_TYPE", "MOODLE_DATABASE_TYPE",
            "SEMAPHORE_DB_DIALECT", "KONG_DATABASE", "MM_SQLSETTINGS_DRIVERNAME", "DATABASE_TYPE",
        })
        if app == "kong":
            assert variables["services"]["db"]["providers"] == [
                {"type": "internal", "driver": "postgresql"},
                {"type": "external", "drivers": ["postgresql"]},
            ]
        if app == "mattermost":
            assert {"name": "MM_SQLSETTINGS_DATASOURCE", "value": "{url}?sslmode=disable&connect_timeout=10"} in (
                variables["services"]["postgres"]["bindings"]
            )
        if app == "moodle":
            database = variables["services"]["mariadb"]
            assert database["databases"] == [{"source": "env", "value": "MYSQL_DATABASE"}]
            assert {account["password"]["value"] for account in database["users"]} == {
                "MYSQL_ROOT_PASSWORD", "MYSQL_PASSWORD",
            }
        rendered = render_instance(target, instance_id=f"{app}-check")
        effective = set()
        for consumer in consumers:
            service = rendered["compose"]["services"][consumer]
            env_files = service.get("env_file", [])
            if ".env" in ([env_files] if isinstance(env_files, str) else env_files):
                effective.update(key for key, value in rendered["env_map"].items() if value)
            environment = service.get("environment") or {}
            if isinstance(environment, list):
                environment = dict(entry.split("=", 1) for entry in environment if "=" in entry)
            effective.update(key for key, value in environment.items() if value)
        assert inputs <= effective
        return
    else:
        components = variables["database"]
        assert isinstance(components, list) and components
        internal = {
            provider["service"]: provider["driver"]
            for component in components for provider in component["providers"]
            if provider["type"] == "internal"
        }
        assert internal == expected_services
        inputs = {
            native_input for component in components
            for native_input in component.get("datasource", {})
        }
    assert inputs.isdisjoint({
        "database__client", "DB_CLIENT", "MB_DB_TYPE", "MOODLE_DATABASE_TYPE",
        "SEMAPHORE_DB_DIALECT", "KONG_DATABASE", "MM_SQLSETTINGS_DRIVERNAME", "DATABASE_TYPE",
    })
    if app == "kong":
        assert components[0]["providers"] == [
            {"type": "internal", "service": "db", "driver": "postgresql"},
            {"type": "external", "drivers": ["postgresql"]},
        ]
    if app == "mattermost":
        assert components[0]["datasource"]["MM_SQLSETTINGS_DATASOURCE"] == "${url}?sslmode=disable&connect_timeout=10"
    if app == "moodle":
        assert components[0]["name"] == ["${MYSQL_DATABASE}"]
        assert {account["password"] for account in components[0]["users"]} == {"${MYSQL_ROOT_PASSWORD}", "${MYSQL_PASSWORD}"}
    assert inputs <= set(collect_app_info(app)["env_keys"])
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    for consumer in consumers:
        service = compose["services"][consumer]
        env_files = service.get("env_file", [])
        assert ".env" in ([env_files] if isinstance(env_files, str) else env_files)
        environment = service.get("environment") or {}
        if isinstance(environment, list):
            environment = dict(entry.split("=", 1) if "=" in entry else (entry, None) for entry in environment)
        for native_input in inputs:
            reference = "${" + native_input + "}"
            assert environment.get(native_input, reference) == reference


def test_mautic_database_declaration_uses_existing_consumers_and_independent_initialization():
    from libs.services import render_instance
    from libs.validate import check_app

    target = REPO_ROOT / "apps" / "mautic"
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["db"]
    assert database["providers"] == [
        {"type": "internal", "driver": "mysql"},
        {"type": "external", "drivers": ["mysql"]},
    ]
    rendered = render_instance(target, instance_id="test-mautic")
    services = rendered["compose"]["services"]
    env = rendered["env_map"]
    database_env = services["db"]["environment"]
    assert env["MAUTIC_DB_HOST"] == "test-mautic-db"
    assert env["MAUTIC_DB_PORT"] == "3306"
    assert env["MAUTIC_DB_DATABASE"] == database_env["MYSQL_DATABASE"] == "mautic"
    assert env["MAUTIC_DB_USER"] == database_env["MYSQL_USER"] == "mautic"
    assert env["MAUTIC_DB_PASSWORD"] == database_env["MYSQL_PASSWORD"]
    assert database_env["MYSQL_ROOT_PASSWORD"]
    external = render_instance(target, instance_id="test-mautic", external_db={"db": {
        "driver": "mysql", "host": "db.example", "port": 3307,
        "database": "external_mautic", "user": "fixture", "password": "fixture-only",
    }})
    assert "db" not in external["compose"]["services"]
    assert [external["env_map"][f"MAUTIC_DB_{suffix}"] for suffix in ("HOST", "PORT", "DATABASE", "USER", "PASSWORD")] == [
        "db.example", "3307", "external_mautic", "fixture", "fixture-only",
    ]
    report = check_app("mautic")
    assert report["structure"]["ok"] and report["policy"]["ok"] and report["database_metadata"]["ok"]


def test_typo3_database_inputs_preserve_first_install_and_login_pair():
    from libs.services import render_instance
    from libs.validate import check_app

    target = REPO_ROOT / "apps" / "typo3"
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    database = variables["services"]["mysql"]
    assert database["providers"] == [
        {"type": "internal", "driver": "mysql"},
        {"type": "external", "drivers": ["mysql"]},
    ]
    rendered = render_instance(target, instance_id="test-typo3")
    values = rendered["env_map"]
    database_env = rendered["compose"]["services"]["mysql"]["environment"]
    assert values["TYPO3_DB_HOST"] == "test-typo3-mysql"
    assert values["TYPO3_DB_PORT"] == "3306"
    assert values["TYPO3_DB_DBNAME"] == database_env["MYSQL_DATABASE"] == "typo3"
    assert values["TYPO3_DB_USERNAME"] == database_env["MYSQL_USER"] == "typo3"
    assert values["TYPO3_DB_PASSWORD"] == database_env["MYSQL_PASSWORD"]
    assert values["TYPO3_SETUP_ADMIN_USERNAME"] == "admin"
    assert values["TYPO3_SETUP_ADMIN_PASSWORD"]
    assert values["TYPO3_DB_DRIVER"] == "mysqli"
    assert all(binding["name"] != "TYPO3_DB_DRIVER" for binding in database["bindings"])
    report = check_app("typo3")
    assert report["structure"]["ok"] and report["policy"]["ok"] and report["database_metadata"]["ok"]


def test_dify_internal_database_sources_keep_main_and_plugin_databases_distinct():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance
    from libs.validate import check_app

    target = REPO_ROOT / "apps" / "dify"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    for service, driver in (("db", "postgresql"), ("redis", "redis"), ("weaviate", "weaviate")):
        assert metadata[service]["providers"] == [{"type": "internal", "driver": driver}]
        assert not metadata[service].get("bindings")
    assert metadata["db"]["users"] == [{
        "user": {"source": "literal", "value": "postgres"},
        "password": {"source": "env", "value": "DB_PASSWORD"},
    }]
    password = "fixture-dify-only"
    rendered = render_instance(target, instance_id="test-dify", existing_secrets={"DB_PASSWORD": password})
    services = rendered["compose"]["services"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    for consumer in ["api", "worker", "plugin_daemon"]:
        environment = services[consumer]["environment"]
        for native_input in ["DB_HOST", "DB_PORT", "DB_USERNAME", "DB_PASSWORD"]:
            assert Template(environment[native_input]).substitute(values) == values[native_input]
        database_input = "DB_PLUGIN_DATABASE" if consumer == "plugin_daemon" else "DB_DATABASE"
        assert Template(environment["DB_DATABASE"]).substitute(values) == values[database_input]
    database_env = services["db"]["environment"]
    assert set(database_env) == {"PGUSER", "POSTGRES_PASSWORD", "POSTGRES_DB", "PGDATA"}
    for name in ("PGUSER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        assert Template(database_env[name]).substitute(values) == values[name]
    assert database_env["PGDATA"] == "${PGDATA:-/var/lib/postgresql/data/pgdata}"
    assert "env_file" not in services["db"]
    assert "env_file" not in services["redis"]
    redis_env = services["redis"]["environment"]
    assert set(redis_env) == {"REDIS_PASSWORD", "REDISCLI_AUTH"}
    assert Template(redis_env["REDIS_PASSWORD"]).substitute(values) == values["REDIS_PASSWORD"]
    assert redis_env["REDISCLI_AUTH"] == "${REDIS_PASSWORD:-difyai123456}"
    assert values["DB_HOST"] == "test-dify-db"
    assert values["DB_PORT"] == "5432"
    assert values["REDIS_HOST"] == "test-dify-redis"
    assert values["REDIS_PORT"] == "6379"
    assert values["WEAVIATE_ENDPOINT"] == "http://test-dify-weaviate:8080"
    assert values["PGUSER"] == values["DB_USERNAME"] == "postgres"
    assert values["POSTGRES_DB"] == values["DB_DATABASE"] == "dify"
    assert values["DB_PLUGIN_DATABASE"] == "dify_plugin"
    assert values["POSTGRES_PASSWORD"] == values["REDIS_PASSWORD"] == values["DB_PASSWORD"] == password
    from libs.secret_audit import load_secret_rules, template_issue

    agent_secret = rendered["secrets"]["DIFY_AGENT_SERVER_SECRET_KEY"]
    assert values["DIFY_AGENT_SERVER_SECRET_KEY"] == agent_secret
    assert len(agent_secret) == 43 and "=" not in agent_secret
    assert template_issue(agent_secret, "base64url", load_secret_rules()) is None
    report = check_app("dify")
    assert report["structure"]["ok"] and report["policy"]["ok"] and report["database_metadata"]["ok"]


@pytest.mark.parametrize("app", ["supabase", "erpnext", "dify", "budibase", "jitsu", "librechat", "graylog"])
def test_complex_bundled_database_declarations_are_information_only(app):
    from libs.validate import _database_metadata_result

    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    if "services" in variables:
        prov_svcs = [s for s in variables["services"].values() if s.get("providers")]
        assert prov_svcs
        for s in prov_svcs:
            assert all(p["type"] == "internal" for p in s["providers"])
    else:
        components = variables["database"]
        assert components
        for component in components:
            assert all(provider["type"] == "internal" for provider in component["providers"])
            assert "datasource" not in component
    readme = (target / "README.md").read_text(encoding="utf-8")
    assert "does not offer external databases" in readme
    report = _database_metadata_result(target)
    assert report["ok"] and report["status"] == "ok", report


def test_graylog_declares_known_mongodb_without_guessing_managed_search_connection():
    from dotenv import dotenv_values
    from libs.validate import check_app

    target = REPO_ROOT / "apps" / "graylog"
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    services = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    values = dotenv_values(target / ".env", interpolate=False)
    if "services" in variables:
        mongo_meta = variables["services"]["mongodb"]
        assert mongo_meta["providers"] == [{"type": "internal", "driver": "mongodb"}]
        assert mongo_meta["databases"] == [{"source": "literal", "value": "graylog"}]
        assert mongo_meta["users"] == []
        assert values["GRAYLOG_MONGODB_URI"] == "mongodb://mongodb:27017/graylog"
        assert "managed Data Node" in mongo_meta["note"]
    else:
        assert variables["database"] == [{
            "id": "mongodb", "providers": [{"type": "internal", "service": "mongodb", "driver": "mongodb"}],
            "name": ["graylog"], "users": [],
        }]
        assert values["GRAYLOG_MONGODB_URI"] == "mongodb://${W9_ID}-mongodb:27017/graylog"
        assert "managed Data Node" in variables["help"]["db"]
    assert services["graylog"]["environment"]["GRAYLOG_MONGODB_URI"] == "${GRAYLOG_MONGODB_URI}"
    assert services["datanode"]["environment"]["GRAYLOG_DATANODE_MONGODB_URI"] == "${GRAYLOG_MONGODB_URI}"
    assert "environment" not in services["mongodb"] and "env_file" not in services["mongodb"]
    report = check_app("graylog")
    assert report["structure"]["ok"] and report["policy"]["ok"] and report["database_metadata"]["ok"]


def test_kibana_optional_backend_preserves_unconfigured_default_and_native_host_array():
    from dotenv import dotenv_values
    from libs.services import render_instance
    from libs.validate import check_app

    target = REPO_ROOT / "apps" / "kibana"
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["kibana"]
    assert database["providers"] == [{"type": "external", "drivers": ["elasticsearch"]}]
    assert database["bindings"] == [{"name": "ELASTICSEARCH_HOSTS", "value": '["{url}"]'}]
    rendered = render_instance(target, instance_id="test-kibana")
    assert "ELASTICSEARCH_HOSTS" not in rendered["env_map"]
    values = dotenv_values(target / ".env", interpolate=False)
    assert "ELASTICSEARCH_HOSTS" not in values
    assert "ELASTICSEARCH_SERVICEACCOUNTTOKEN" not in values
    assert '# ELASTICSEARCH_HOSTS=["http://elasticsearch:9200"]' in (target / ".env").read_text(encoding="utf-8")
    services = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    assert set(services) == {"kibana"}
    assert services["kibana"]["env_file"] == ".env"
    assert "ELASTICSEARCH_HOSTS" not in (services["kibana"].get("environment") or {})
    report = check_app("kibana")
    assert report["structure"]["ok"] and report["policy"]["ok"] and report["database_metadata"]["ok"]


def test_activepieces_database_initialization_is_independent_of_application_inputs():
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "activepieces"
    instance = "activepieces-check"
    retained = {"POSTGRES_PASSWORD": "retained-db-password", "AP_ENCRYPTION_KEY": "a" * 32}
    internal = render_instance(target, instance_id=instance, existing_secrets=retained)
    services = internal["compose"]["services"]
    assert services["postgres"]["image"] == "pgvector/pgvector:0.8.0-pg14"
    assert services["postgres"]["environment"] == {
        "POSTGRES_DB": "activepieces", "POSTGRES_USER": "postgres", "POSTGRES_PASSWORD": retained["POSTGRES_PASSWORD"],
    }
    assert "env_file" not in services["postgres"]
    assert "command" not in services["redis"]
    internal_env = internal["env_map"]
    assert internal_env["AP_POSTGRES_HOST"] == f"{instance}-postgres"
    assert internal_env["AP_POSTGRES_DATABASE"] == "activepieces"
    assert internal_env["AP_POSTGRES_USERNAME"] == "postgres"
    assert internal_env["AP_POSTGRES_PASSWORD"] == retained["POSTGRES_PASSWORD"]
    assert internal_env["POSTGRES_PASSWORD"] == retained["POSTGRES_PASSWORD"]

    external = render_instance(target, instance_id=instance, existing_secrets=retained, external_db={"postgres": {
        "driver": "postgresql", "host": "db.example", "port": 5544, "database": "existing_db",
        "user": "existing_user", "password": "external-password",
    }})
    assert "postgres" not in external["compose"]["services"]
    assert "postgres_data" not in external["compose"]["volumes"]
    assert "redis" in external["compose"]["services"]
    for key, value in {
        "AP_DB_TYPE": "POSTGRES", "AP_REDIS_HOST": f"{instance}-redis", "AP_REDIS_PORT": "6379",
        "AP_ENCRYPTION_KEY": retained["AP_ENCRYPTION_KEY"],
    }.items():
        assert internal_env[key] == external["env_map"][key] == value
    for key, value in {
        "AP_POSTGRES_HOST": "db.example", "AP_POSTGRES_PORT": "5544", "AP_POSTGRES_DATABASE": "existing_db",
        "AP_POSTGRES_USERNAME": "existing_user", "AP_POSTGRES_PASSWORD": "external-password",
    }.items():
        assert external["env_map"][key] == value


def test_litellm_database_url_keeps_bundled_initialization_independent():
    from dotenv import dotenv_values

    target = REPO_ROOT / "apps" / "litellm"
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    services = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    values = dotenv_values(target / ".env", interpolate=False)
    if "services" in variables:
        pg_meta = variables["services"]["postgresql"]
        assert pg_meta["providers"] == [
            {"type": "internal", "driver": "postgresql"},
            {"type": "external", "drivers": ["postgresql"]},
        ]
        assert pg_meta["bindings"] == [
            {"name": "DATABASE_URL", "value": "postgresql://{user}:{password}@{host}:{port}/{database}"},
        ]
        assert set(services["postgresql"]["environment"]) == {"POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD"}
        assert "env_file" not in services["postgresql"]
        assert values["DATABASE_URL"].startswith("postgresql://litellm:")
    else:
        database, = variables["database"]
        assert database["providers"] == [
            {"type": "internal", "service": "postgresql", "driver": "postgresql"},
            {"type": "external", "drivers": ["postgresql"]},
        ]
        assert database["datasource"] == {
            "DATABASE_URL": "postgresql://${users[*].user}:${users[*].password}@${host}:${port}/${name}",
        }
        assert services["postgresql"]["environment"] == {
            "POSTGRES_USER": "litellm", "POSTGRES_DB": "litellm", "POSTGRES_PASSWORD": "${W9_POWER_PASSWORD}",
        }
        assert "env_file" not in services["postgresql"]
        assert values["DATABASE_URL"] == "postgresql://litellm:${W9_POWER_PASSWORD}@${W9_ID}-postgresql:5432/litellm"
    config = yaml.safe_load((target / "src" / "proxy_server_config.yaml").read_text(encoding="utf-8"))
    assert config["general_settings"].get("database_url") in [None, "os.environ/DATABASE_URL"]


def test_lobehub_database_url_preserves_extensions_and_auxiliary_stores():
    from string import Template
    from urllib.parse import unquote, urlsplit

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "lobehub"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database, redis = metadata["postgresql"], metadata["redis"]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    assert database["bindings"] == [{
        "name": "DATABASE_URL", "value": "postgresql://{user}:{password}@{host}:{port}/{database}",
    }]
    rendered = render_instance(target, instance_id="test-lobehub")
    services = rendered["compose"]["services"]
    values = rendered["env_map"]
    init = services["postgresql"]["environment"]
    connection = urlsplit(values["DATABASE_URL"])
    assert (connection.scheme, connection.hostname, connection.port) == ("postgresql", "test-lobehub-postgresql", 5432)
    assert connection.path == "/lobechat"
    assert Template(init["POSTGRES_DB"]).substitute(values) == "lobechat"
    assert connection.username == init["POSTGRES_USER"] == "postgres"
    assert unquote(connection.password) == Template(init["POSTGRES_PASSWORD"]).substitute(values)
    assert "env_file" not in services["postgresql"]
    assert services["postgresql"]["command"] == ["postgres", "-c", "shared_preload_libraries=pg_search,pg_cron"]
    assert redis["providers"] == [{"type": "internal", "driver": "redis"}]
    assert redis["users"] == []
    assert values["REDIS_URL"] == "redis://test-lobehub-redis:6379"
    assert services["redis"]["command"] == "redis-server --save 60 1000 --appendonly yes"
    assert services["rustfs-init"]["depends_on"] == {"rustfs": {"condition": "service_healthy"}}


def test_seafile_database_declaration_preserves_multiple_names_and_initialization():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "seafile"
    services = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database, cache = services["db"], services["redis"]
    assert database["providers"] == [
        {"type": "internal", "driver": "mariadb"},
        {"type": "external", "drivers": ["mariadb", "mysql"]},
    ]
    names = [f"SEAFILE_MYSQL_DB_{name}_DB_NAME" for name in ("CCNET", "SEAFILE", "SEAHUB")]
    assert database["databases"] == [{"source": "env", "value": name} for name in names]
    assert [(role["user"]["value"], role["password"]["value"], role["usage"]) for role in database["users"]] == [
        ("root", "INIT_SEAFILE_MYSQL_ROOT_PASSWORD", ["initialization", "administration"]),
        ("SEAFILE_MYSQL_DB_USER", "SEAFILE_MYSQL_DB_PASSWORD", ["application"]),
    ]
    assert {binding["name"]: binding["value"] for binding in database["bindings"]} == {
        "SEAFILE_MYSQL_DB_HOST": "{host}", "SEAFILE_MYSQL_DB_PORT": "{port}",
        "SEAFILE_MYSQL_DB_USER": "{user}", "SEAFILE_MYSQL_DB_PASSWORD": "{password}",
    }
    rendered = render_instance(target, instance_id="test-seafile")
    compose = rendered["compose"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    init = dict(entry.split("=", 1) for entry in compose["services"]["db"]["environment"])
    assert Template(init["MYSQL_ROOT_PASSWORD"]).substitute(values) == values["INIT_SEAFILE_MYSQL_ROOT_PASSWORD"]
    assert values["SEAFILE_MYSQL_DB_PASSWORD"]
    assert len({values[name] for name in names}) == 3 and all(values[name] for name in names)
    assert values["SEAFILE_MYSQL_DB_HOST"] == "test-seafile-db"
    assert values["CACHE_PROVIDER"] == "redis"
    assert cache["providers"] == [{"type": "internal", "driver": "redis"}]
    assert cache["users"] == []
    assert (values["REDIS_HOST"], values["REDIS_PORT"], values["REDIS_PASSWORD"]) == ("test-seafile-redis", "6379", "")
    assert compose["services"]["redis"]["environment"] == ["REDIS_PASSWORD=${REDIS_PASSWORD}"]
    assert '--requirepass "$${REDIS_PASSWORD}"' in compose["services"]["redis"]["command"][-1]


def test_umami_database_declaration_matches_script_created_account():
    from urllib.parse import unquote, urlsplit

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "umami"
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["postgresql"]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    assert [(role["user"]["value"], role["password"]["value"], role["usage"]) for role in database["users"]] == [
        ("POSTGRES_USER", "POSTGRES_PASSWORD", ["initialization", "administration"]),
        ("umami", "POSTGRES_UMAMI_PASSWORD", ["application"]),
    ]
    assert database["bindings"] == [{"name": "DATABASE_URL", "value": "{url}"}]
    rendered = render_instance(target, instance_id="test-umami")
    service = rendered["compose"]["services"]["postgresql"]
    environment = service["environment"]
    assert environment["POSTGRES_DB"] == "umami"
    assert environment["POSTGRES_USER"] == "postgres"
    assert environment["POSTGRES_PASSWORD"] != environment["POSTGRES_UMAMI_PASSWORD"]
    assert "./src/postgresql_init.sh:/docker-entrypoint-initdb.d/postgresql_init.sh" in service["volumes"]
    script = (target / "src" / "postgresql_init.sh").read_text(encoding="utf-8")
    assert '--username "$POSTGRES_USER"' in script
    assert "CREATE USER umami WITH PASSWORD '${POSTGRES_UMAMI_PASSWORD}'" in script
    values = rendered["env_map"]
    connection = urlsplit(values["DATABASE_URL"])
    assert connection.username == "umami"
    assert connection.hostname == "test-umami-postgresql"
    assert unquote(connection.password) == environment["POSTGRES_UMAMI_PASSWORD"]
    assert connection.path == "/umami"


def test_kafka_bindings_preserve_compose_listener_interpolation():
    from dotenv import dotenv_values
    from io import StringIO
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "kafka"
    rendered = render_instance(target, instance_id="kafka-check")
    broker = rendered["compose"]["services"]["kafka"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    assert values["KAFKA_CONTROLLER_QUORUM_VOTERS"] == "1@kafka-check-kafka:29093"
    assert values["KAFKA_ADVERTISED_PORT"] == "9092"
    assert values["KAFKA_ADVERTISED_LISTENERS"] == "PLAINTEXT_HOST://localhost:9092,PLAINTEXT://kafka-check-kafka:19092"
    assert len(broker["ports"]) == 1


def test_odoo_database_declaration_preserves_dynamic_database_support():
    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "odoo"
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    assert not (target / ".env.external-db").exists()
    assert variables["edition"][0]["version"] == ["20.0", "19.0", "latest"]
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    values = dotenv_values(target / ".env")
    assert not any(name.startswith("W9_") for name in values)
    assert compose["odoo"]["env_file"] == ".env"
    postgres = compose["postgresql"]["environment"]
    assert postgres["POSTGRES_DB"] == "postgres"
    assert values["HOST"] == "postgresql"
    assert values["PORT"] == "5432"
    assert values["USER"] == postgres["POSTGRES_USER"]
    assert values["PASSWORD"] == values["POSTGRES_PASSWORD"]
    assert postgres["POSTGRES_PASSWORD"] == "${POSTGRES_PASSWORD}"

    internal = render_instance(target, instance_id="odoo-check", existing_secrets={"POSTGRES_PASSWORD": "retained-test-password"})
    assert internal["env_map"]["HOST"] == "odoo-check-postgresql"
    assert internal["env_map"]["PASSWORD"] == internal["env_map"]["POSTGRES_PASSWORD"] == "retained-test-password"

    external = render_instance(target, instance_id="odoo-check", version="19.0", external_db={"postgresql": {
        "driver": "postgresql", "host": "db.example.test", "port": 6543,
        "database": "postgres", "user": "odoo-external", "password": "synthetic-test-password",
    }})
    assert external["pruned_services"] == ["postgresql"]
    odoo = external["compose"]["services"]["odoo"]
    assert odoo["image"] == "odoo:19.0"
    assert "postgresql" not in odoo.get("depends_on", {})
    assert [external["env_map"][name] for name in ("HOST", "PORT", "USER", "PASSWORD")] == [
        "db.example.test", "6543", "odoo-external", "synthetic-test-password",
    ]


def test_langfuse_database_declaration_matches_internal_storage_sources():
    from string import Template

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "langfuse"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name: spec["providers"] for name, spec in metadata.items() if spec.get("providers")} == {
        name: [{"type": "internal", "driver": driver}]
        for name, driver in (("postgres", "postgresql"), ("clickhouse", "clickhouse"), ("redis", "redis"))
    }
    assert metadata["redis"]["users"] == [{
        "user": {"source": "literal", "value": "default"},
        "password": {"source": "env", "value": "REDIS_AUTH"}, "usage": ["application"],
    }]
    rendered = render_instance(target, instance_id="test-langfuse")
    services = rendered["compose"]["services"]
    values = rendered["env_map"]
    for service, keys in [
        ("postgres", ["POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"]),
        ("clickhouse", ["CLICKHOUSE_DB", "CLICKHOUSE_USER", "CLICKHOUSE_PASSWORD"]),
    ]:
        for key in keys:
            assert Template(services[service]["environment"][key]).substitute(values) == values[key]
            assert values[key]
    assert "--requirepass ${REDIS_AUTH}" in services["redis"]["command"]
    assert "REDIS_AUTH" not in services["redis"].get("environment", {})
    assert values["REDIS_AUTH"]


def test_vaultwarden_database_declaration_preserves_mysql_aliases_and_password_source():
    from string import Template
    from urllib.parse import unquote, urlsplit

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "vaultwarden"
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["mariadb"]
    assert database["providers"] == [
        {"type": "internal", "driver": "mariadb"}, {"type": "external", "drivers": ["mysql", "mariadb"]},
    ]
    assert [(role["user"]["value"], role["password"]["value"], role["usage"]) for role in database["users"]] == [
        ("root", "MYSQL_ROOT_PASSWORD", ["initialization", "administration"]),
        ("MYSQL_USER", "MYSQL_PASSWORD", ["application"]),
    ]
    assert database["bindings"] == [{"name": "DATABASE_URL", "value": "{url}"}]
    rendered = render_instance(target, instance_id="test-vaultwarden")
    service = rendered["compose"]["services"]["mariadb"]
    environment = dict(entry.split("=", 1) for entry in service["environment"])
    assert environment["MYSQL_DATABASE"] == environment["MYSQL_USER"] == "vaultwarden"
    values = rendered["env_map"]
    connection = urlsplit(values["DATABASE_URL"])
    assert connection.scheme == "mysql"
    assert connection.username == environment["MYSQL_USER"]
    assert unquote(connection.password) == Template(environment["MYSQL_PASSWORD"]).substitute(values)
    assert connection.path == "/" + environment["MYSQL_DATABASE"]
    assert connection.hostname == "test-vaultwarden-mariadb"
    assert connection.port == 3306


@pytest.mark.parametrize("app,service,expected_datasource", [
    ("chatwoot", "postgres", {
        "POSTGRES_HOST": "${host}", "POSTGRES_DATABASE": "${name}",
        "POSTGRES_USERNAME": "${users[*].user}", "POSTGRES_PASSWORD": "${users[*].password}",
    }),
    ("inngest", "postgresql", {"INNGEST_POSTGRES_URI": "${url}"}),
])
def test_native_postgresql_declarations_keep_redis_independent(app, service, expected_datasource):
    from io import StringIO
    from string import Template
    from urllib.parse import unquote, urlsplit

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / app
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert metadata[service]["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    expected_inputs = set(expected_datasource)
    if app == "chatwoot":
        expected_inputs.add("POSTGRES_PORT")
    assert {binding["name"] for binding in metadata[service]["bindings"]} == expected_inputs
    cache_input = "REDIS_URL" if app == "chatwoot" else "INNGEST_REDIS_URI"
    assert metadata["redis"]["providers"] == [{"type": "internal", "driver": "redis"}]
    assert metadata["redis"]["users"] == []
    assert metadata["redis"]["bindings"] == [{"name": cache_input, "value": "redis://{host}:{port}"}]
    rendered = render_instance(target, instance_id=f"test-{app}")
    compose = rendered["compose"]
    environment = compose["services"][service]["environment"]
    if isinstance(environment, list):
        environment = dict(entry.split("=", 1) for entry in environment)
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    init = {key: Template(str(environment[key])).substitute(values) for key in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")}
    assert init["POSTGRES_DB"] == app
    consumer = compose["services"]["inngest" if app == "inngest" else "rails"]
    assert consumer["env_file"] == ".env"
    native = consumer.get("environment", {})
    if isinstance(native, list):
        native = dict(entry.split("=", 1) for entry in native)

    def effective(key):
        return Template(str(native.get(key, values.get(key, "")))).substitute(values)

    if app == "chatwoot":
        assert compose["services"]["sidekiq"]["env_file"] == ".env"
        assert effective("POSTGRES_HOST") == f"test-{app}-{service}"
        assert effective("POSTGRES_PORT") == "5432"
        assert effective("POSTGRES_DATABASE") == init["POSTGRES_DB"]
        assert effective("POSTGRES_USERNAME") == init["POSTGRES_USER"]
        assert effective("POSTGRES_PASSWORD") == init["POSTGRES_PASSWORD"]
    else:
        connection = urlsplit(effective("INNGEST_POSTGRES_URI"))
        assert connection.hostname == f"test-{app}-{service}"
        assert unquote(connection.username) == init["POSTGRES_USER"]
        assert unquote(connection.password) == init["POSTGRES_PASSWORD"]
        assert connection.path == "/" + init["POSTGRES_DB"]
        assert not connection.query
    assert effective(cache_input) == f"redis://test-{app}-redis:6379"
    assert "--requirepass" not in json.dumps(compose["services"]["redis"].get("command", []))
    external = render_instance(target, instance_id=f"test-{app}", external_db={service: {
        "driver": "postgresql", "host": "fixture.example", "database": "fixture", "user": "fixture", "password": "fixture-only",
    }})
    assert "redis" in external["compose"]["services"]
    assert service not in external["compose"]["services"]


def test_zentao_database_declaration_matches_root_only_native_inputs():
    from string import Template

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "zentao"
    database = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]["mysql"]
    assert database["providers"] == [
        {"type": "internal", "driver": "mysql"},
        {"type": "external", "drivers": ["mysql"]},
    ]
    assert database["users"] == [
        {"user": {"source": "literal", "value": "root"},
         "password": {"source": "env", "value": "MYSQL_ROOT_PASSWORD"},
         "usage": ["application", "administration"]},
    ]
    rendered = render_instance(target, instance_id="test-zentao")
    environment = rendered["compose"]["services"]["mysql"]["environment"]
    assert set(environment) == {"MYSQL_DATABASE", "MYSQL_ROOT_PASSWORD"}
    values = rendered["env_map"]
    assert values["ZT_MYSQL_HOST"] == "test-zentao-mysql"
    assert values["ZT_MYSQL_PORT"] == "3306"
    assert values["ZT_MYSQL_USER"] == "root"
    assert values["ZT_MYSQL_DB"] == environment["MYSQL_DATABASE"] == "zentao"
    assert values["ZT_MYSQL_PASSWORD"] == Template(environment["MYSQL_ROOT_PASSWORD"]).substitute(values)


def test_zulip_database_declaration_preserves_authenticated_redis_source():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "zulip"
    services = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert services["database"]["providers"] == [{"type": "internal", "driver": "postgresql"}]
    assert services["redis"]["providers"] == [{"type": "internal", "driver": "redis"}]
    password = "fixture-zulip-redis-only"
    rendered = render_instance(target, instance_id="test-zulip", existing_secrets={"SECRETS_postgres_password": password})
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    compose = rendered["compose"]["services"]
    redis = compose["redis"]
    assert Template(redis["environment"]["REDIS_PASSWORD"]).substitute(values) == password
    assert Template(compose["database"]["environment"]["POSTGRES_PASSWORD"]).substitute(values) == password
    assert Template(compose["memcached"]["environment"]["MEMCACHED_PASSWORD"]).substitute(values) == password
    assert compose["zulip"]["env_file"] == ".env"
    assert values["SECRETS_redis_password"] == values["SECRETS_memcached_password"] == password
    assert "requirepass '$$REDIS_PASSWORD'" in redis["command"][-1]
    assert services["redis"]["users"] == [{
        "user": {"source": "literal", "value": "default"},
        "password": {"source": "env", "value": "SECRETS_postgres_password"},
        "usage": ["application"],
    }]


def test_ckan_database_declaration_matches_multiple_roles_and_script_created_names():
    from io import StringIO
    from urllib.parse import urlsplit

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "ckan"
    services = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database, search, cache = services["db"], services["solr"], services["redis"]
    assert [(item["source"], item["value"]) for item in database["databases"]] == [
        ("env", "CKAN_POSTGRES_DB"), ("env", "CKAN_DATASTORE_POSTGRES_DB"),
        ("literal", "ckan_test"), ("literal", "datastore_test"),
    ]
    assert [(role["user"]["value"], role["password"]["value"], role["usage"]) for role in database["users"]] == [
        ("POSTGRES_USER", "POSTGRES_PASSWORD", ["initialization", "administration"]),
        ("CKAN_POSTGRES_USER", "CKAN_POSTGRES_USER_PWD", ["application"]),
        ("CKAN_DATASTORE_POSTGRES_WRITE_USER", "CKAN_DATASTORE_POSTGRES_WRITE_PWD", ["application"]),
        ("CKAN_DATASTORE_POSTGRES_READ_USER", "CKAN_DATASTORE_POSTGRES_READ_PWD", ["application"]),
    ]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    rendered = render_instance(target, instance_id="test-ckan")
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    for native_input, user, password, name in [
        ("CKAN_SQLALCHEMY_URL", "CKAN_POSTGRES_USER", "CKAN_POSTGRES_USER_PWD", "CKAN_POSTGRES_DB"),
        ("CKAN_DATASTORE_WRITE_URL", "CKAN_DATASTORE_POSTGRES_WRITE_USER", "CKAN_DATASTORE_POSTGRES_WRITE_PWD", "CKAN_DATASTORE_POSTGRES_DB"),
        ("CKAN_DATASTORE_READ_URL", "CKAN_DATASTORE_POSTGRES_READ_USER", "CKAN_DATASTORE_POSTGRES_READ_PWD", "CKAN_DATASTORE_POSTGRES_DB"),
    ]:
        connection = urlsplit(values[native_input])
        assert connection.hostname == "test-ckan-db"
        assert connection.username == values[user]
        assert connection.password == values[password]
        assert connection.path == "/" + values[name]
    scripts = target / "src" / "postgresql" / "docker-entrypoint-initdb.d"
    assert 'CREATE DATABASE "$CKAN_POSTGRES_DB"' in (scripts / "10_create_ckandb.sh").read_text(encoding="utf-8")
    assert 'CREATE DATABASE "$CKAN_DATASTORE_POSTGRES_DB"' in (scripts / "20_create_datastore.sh").read_text(encoding="utf-8")
    tests = (scripts / "30_setup_test_databases.sh").read_text(encoding="utf-8")
    assert "CREATE DATABASE ckan_test" in tests
    assert "CREATE DATABASE datastore_test" in tests
    assert search["providers"] == [{"type": "internal", "driver": "solr"}]
    assert search["databases"] == [{"source": "literal", "value": "ckan"}] and search["users"] == []
    assert values["CKAN_SOLR_URL"] == "http://test-ckan-solr:8983/solr/ckan"
    assert cache["providers"] == [{"type": "internal", "driver": "redis"}]
    assert cache["users"] == []
    assert cache["databases"] == [{"source": "literal", "value": "1"}, {"source": "env", "value": "CKAN__HARVEST__MQ__REDIS_DB"}]
    assert values["CKAN__HARVEST__MQ__REDIS_DB"]
    assert urlsplit(values["CKAN_REDIS_URL"]).path == "/1"


def test_zammad_database_declaration_matches_bootstrap_role_and_search_security():
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "zammad"
    services = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database = services["zammad-postgresql"]
    search = services["zammad-elasticsearch"]
    cache = services["zammad-redis"]
    assert database["databases"] == [{"source": "env", "value": "ZAMMAD_DB"}]
    assert [(role["user"]["value"], role["password"]["value"], role["usage"]) for role in database["users"]] == [
        ("POSTGRES_USER", "POSTGRES_PASSWORD", ["initialization", "administration"]),
        ("ZAMMAD_DB_USER", "ZAMMAD_DB_PASS", ["application"]),
    ]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    rendered = render_instance(target, instance_id="test-zammad")
    compose = rendered["compose"]
    environment = compose["services"]["zammad-postgresql"]["environment"]
    values = rendered["env_map"]
    assert values["POSTGRESQL_HOST"] == "test-zammad-zammad-postgresql"
    assert values["POSTGRESQL_PORT"] == "5432"
    assert values["POSTGRESQL_DB"] == environment["ZAMMAD_DB"] == "zammad_production"
    assert values["POSTGRESQL_USER"] == environment["ZAMMAD_DB_USER"]
    assert values["POSTGRESQL_PASS"] == environment["ZAMMAD_DB_PASS"]
    assert values["POSTGRESQL_PASS"] != environment["POSTGRES_PASSWORD"]
    external = render_instance(target, instance_id="test-zammad", external_db={"zammad-postgresql": {
        "driver": "postgresql", "host": "db.example", "port": 6543,
        "database": "external_zammad", "user": "fixture", "password": "fixture-only",
    }})
    assert "zammad-postgresql" not in external["compose"]["services"]
    assert [external["env_map"][f"POSTGRESQL_{suffix}"] for suffix in ("HOST", "PORT", "DB", "USER", "PASS")] == [
        "db.example", "6543", "external_zammad", "fixture", "fixture-only",
    ]
    script = (target / "src" / "postgresql_init.sh").read_text(encoding="utf-8")
    assert '--variable role="${ZAMMAD_DB_USER}"' in script
    assert '--variable pass="${ZAMMAD_DB_PASS}"' in script
    assert '--variable db="${ZAMMAD_DB}"' in script
    assert search["providers"] == [{"type": "internal", "driver": "elasticsearch"}]
    assert not search.get("users")
    assert compose["services"]["zammad-elasticsearch"]["environment"]["xpack.security.enabled"] == "false"
    assert values["ELASTICSEARCH_HOST"] == "test-zammad-zammad-elasticsearch"
    assert all(binding["name"] != "ELASTICSEARCH_SCHEMA" for binding in search.get("bindings", []))
    assert cache["providers"] == [{"type": "internal", "driver": "redis"}]
    assert not cache.get("users")
    assert values["REDIS_URL"] == "redis://test-zammad-zammad-redis:6379"
    assert "--requirepass" not in json.dumps(compose["services"]["zammad-redis"].get("command", []))


def test_supabase_database_declaration_matches_current_base_stack_roles_and_shared_database_instance():
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "supabase"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name for name, spec in metadata.items() if spec.get("providers")} == {"db"}
    database = metadata["db"]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
    ]
    assert not database.get("bindings")
    accounts = {account["user"]["value"]: account.get("usage", []) for account in database["users"]}
    assert len(accounts) == len(database["users"]) == 7
    assert all(account["user"]["source"] == "literal" for account in database["users"])
    assert all(account["password"] == {"source": "env", "value": "POSTGRES_PASSWORD"} for account in database["users"])
    assert accounts == {
        "postgres": ["application", "administration"], "supabase_admin": ["application"],
        "authenticator": ["application"], "pgbouncer": ["application"], "supabase_auth_admin": ["application"],
        "supabase_functions_admin": [], "supabase_storage_admin": ["application"],
    }
    password = "fixture-supabase-only"
    rendered = render_instance(target, instance_id="test-supabase", existing_secrets={"POSTGRES_PASSWORD": password})
    assert rendered["env_map"]["POSTGRES_PASSWORD"] == password
    assert rendered["compose"]["services"]["db"]["environment"]["POSTGRES_PASSWORD"] == password
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert services["db"]["environment"]["POSTGRES_DB"] == services["db"]["environment"]["PGDATABASE"] == "${POSTGRES_DB}"
    assert services["db"]["environment"]["POSTGRES_PASSWORD"] == services["db"]["environment"]["PGPASSWORD"] == "${POSTGRES_PASSWORD}"
    assert services["db"]["environment"]["POSTGRES_PORT"] == services["db"]["environment"]["PGPORT"] == "${POSTGRES_PORT}"
    assert "POSTGRES_USER" not in services["db"]["environment"]
    assert "./src/db/_supabase.sql:/docker-entrypoint-initdb.d/migrations/97-_supabase.sql:ro" in services["db"]["volumes"]
    assert "./src/db/roles.sql:/docker-entrypoint-initdb.d/init-scripts/99-roles.sql:ro" in services["db"]["volumes"]
    scripts = target / "src" / "db"
    assert "CREATE DATABASE _supabase WITH OWNER :pguser;" in (scripts / "_supabase.sql").read_text(encoding="utf-8")
    roles = (scripts / "roles.sql").read_text(encoding="utf-8")
    assert '\\set pgpass `echo "$POSTGRES_PASSWORD"`' in roles
    for role in ["authenticator", "pgbouncer", "supabase_auth_admin", "supabase_functions_admin", "supabase_storage_admin"]:
        assert "ALTER USER " + role + " WITH PASSWORD :'pgpass';" in roles
    for consumer, native_input, protocol, user, name in [
        ("auth", "GOTRUE_DB_DATABASE_URL", "postgres", "supabase_auth_admin", "${POSTGRES_DB}"),
        ("rest", "PGRST_DB_URI", "postgres", "authenticator", "${POSTGRES_DB}"),
        ("storage", "DATABASE_URL", "postgres", "supabase_storage_admin", "${POSTGRES_DB}"),
        ("functions", "SUPABASE_DB_URL", "postgresql", "postgres", "${POSTGRES_DB}"),
        ("supavisor", "DATABASE_URL", "ecto", "supabase_admin", "_supabase"),
    ]:
        assert services[consumer]["environment"][native_input] == (
            protocol + "://" + user + ":${POSTGRES_PASSWORD}@${POSTGRES_HOST}:${POSTGRES_PORT}/" + name
        )
    for consumer, user_key, password_key in [
        ("studio", "POSTGRES_USER_READ_WRITE", "POSTGRES_PASSWORD"),
        ("meta", "PG_META_DB_USER", "PG_META_DB_PASSWORD"),
        ("realtime", "DB_USER", "DB_PASSWORD"),
    ]:
        expected_user = "supabase_admin" if consumer == "realtime" else "postgres"
        assert services[consumer]["environment"][user_key] == expected_user
        assert services[consumer]["environment"][password_key] == "${POSTGRES_PASSWORD}"
    pooler = (target / "src" / "pooler" / "pooler.exs").read_text(encoding="utf-8")
    for native_input, parameter in [("POSTGRES_HOST", "db_host"), ("POSTGRES_PORT", "db_port"), ("POSTGRES_DB", "db_database")]:
        assert '"' + parameter + '" => System.get_env("' + native_input + '")' in pooler
        for consumer in ["studio", "supavisor"]:
            assert services[consumer]["environment"][native_input] == "${" + native_input + "}"
    assert '"db_user" => "pgbouncer"' in pooler
    assert '"db_password" => System.get_env("POSTGRES_PASSWORD")' in pooler
    assert "\\c _supabase" in (scripts / "pooler.sql").read_text(encoding="utf-8")
    readme = (target / "README.md").read_text(encoding="utf-8")
    assert "Note: `POSTGRES_PASSWORD`" in readme
    assert "does not offer external databases" in readme


def test_superset_database_declaration_matches_script_created_databases_and_accounts():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "superset"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database, cache = metadata["db"], metadata["redis"]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    assert [(item["source"], item["value"]) for item in database["databases"]] == [
        ("env", "POSTGRES_DB"), ("literal", "superset_cypress"),
    ]
    assert [(role["user"]["value"], role["password"]["value"], role["usage"]) for role in database["users"]] == [
        ("POSTGRES_USER", "POSTGRES_PASSWORD", ["application", "initialization", "administration"]),
    ]
    rendered = render_instance(target, instance_id="test-superset")
    compose = rendered["compose"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    initialization = dict(entry.split("=", 1) for entry in compose["services"]["db"]["environment"])
    for suffix in ("DB", "USER", "PASSWORD"):
        assert Template(initialization[f"POSTGRES_{suffix}"]).substitute(values) == values[f"DATABASE_{suffix}"]
    assert values["DATABASE_DB"] == values["DATABASE_USER"] == "superset"
    assert values["DATABASE_HOST"] == "test-superset-db"
    assert values["DATABASE_PORT"] == "5432"
    assert not any(key.startswith("EXAMPLES_") for key in values)
    assert not any(key.startswith("EXAMPLES_") for key in initialization)
    assert "./src/docker/docker-entrypoint-initdb.d:/docker-entrypoint-initdb.d" in compose["services"]["db"]["volumes"]
    scripts = target / "src" / "docker" / "docker-entrypoint-initdb.d"
    assert not (scripts / "examples-init.sh").exists()
    assert "CREATE DATABASE superset_cypress" in (scripts / "cypress-init.sh").read_text(encoding="utf-8")
    configuration = (target / "src" / "docker" / "pythonpath_dev" / "superset_config.py").read_text(encoding="utf-8")
    for native_input in (f"DATABASE_{suffix}" for suffix in ("HOST", "PORT", "DB", "USER", "PASSWORD")):
        assert 'os.getenv("' + native_input + '"' in configuration
    assert "EXAMPLES_" not in configuration
    assert "/app/docker/pythonpath_dev" in values["PYTHONPATH"].split(":")
    assert cache["providers"] == [{"type": "internal", "driver": "redis"}]
    assert cache["databases"] == [{"source": "literal", "value": name} for name in ("0", "1")]
    assert cache["users"] == []
    assert (values["REDIS_HOST"], values["REDIS_PORT"]) == ("test-superset-redis", "6379")
    assert 'os.getenv("REDIS_CELERY_DB", "0")' in configuration
    assert 'os.getenv("REDIS_RESULTS_DB", "1")' in configuration
    assert not {"REDIS_CELERY_DB", "REDIS_RESULTS_DB"} & values.keys()
    assert not compose["services"]["redis"].get("command")


def test_superset_mounted_docker_scripts_preserve_image_healthcheck():
    from dotenv import dotenv_values

    target = REPO_ROOT / "apps" / "superset"
    assert dotenv_values(target / ".env", interpolate=False)["SUPERSET_LOAD_EXAMPLES"] == "no"
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    for service in ["superset", "superset-init", "superset-worker", "superset-worker-beat"]:
        assert "./src/docker:/app/docker" in compose["services"][service]["volumes"]
    scripts = target / "src" / "docker"
    probe = scripts / "docker-healthcheck.sh"
    assert probe.stat().st_mode & 0o111
    assert 'curl -f "http://localhost:${SUPERSET_PORT}/${SUPERSET_APP_ROOT/\\//}/health" || exit 1' in probe.read_text(encoding="utf-8")
    bootstrap = (scripts / "docker-bootstrap.sh").read_text(encoding="utf-8")
    postgres_condition = next(line for line in bootstrap.splitlines() if line.startswith('if [[ "${DATABASE_DIALECT}"'))
    assert '! python -c "import psycopg2"' in postgres_condition
    assert '"${1}"' not in postgres_condition


def test_erpnext_database_declaration_preserves_dynamic_sites_and_distinct_redis_instances():
    from dotenv import dotenv_values

    target = REPO_ROOT / "apps" / "erpnext"
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert services["mariadb"]["healthcheck"]["test"] == [
        "CMD", "healthcheck.sh", "--connect", "--innodb_initialized",
    ]
    for service in ["redis-cache", "redis-queue"]:
        assert not services[service].get("command") and not services[service].get("environment")
    for consumer in ["backend", "configurator", "create-site", "queue-long", "queue-short", "scheduler", "websocket"]:
        assert "sites:/home/frappe/frappe-bench/sites" in services[consumer]["volumes"]
    configuration = services["configurator"]["command"][0]
    assert 'bench set-config -g db_host "$${DB_HOST}"' in configuration
    assert 'bench set-config -gp db_port "$${DB_PORT}"' in configuration
    assert 'bench set-config -g redis_cache "redis://$${REDIS_CACHE}"' in configuration
    assert 'bench set-config -g redis_queue "redis://$${REDIS_QUEUE}"' in configuration
    script = (target / "src" / "create-site.sh").read_text(encoding="utf-8")
    assert "bench new-site" in script and "--db-root-username=root" in script
    assert "--db-name" not in script
    values = dotenv_values(target / ".env", interpolate=False)
    if "services" in variables:
        assert variables["services"]["mariadb"]["providers"] == [{"type": "internal", "driver": "mariadb"}]
        assert variables["services"]["mariadb"]["databases"] == []
        assert variables["services"]["redis-cache"]["providers"] == [{"type": "internal", "driver": "redis"}]
        assert variables["services"]["redis-queue"]["providers"] == [{"type": "internal", "driver": "redis"}]
        assert values["DB_HOST"] == "mariadb" and values["DB_PORT"] == "3306"
        assert values["MYSQL_ROOT_PASSWORD"] != values["ERPNEXT_ADMIN_PASSWORD"]
    else:
        database, cache, queue = variables["database"]
        assert database == {
            "id": "mariadb", "providers": [{"type": "internal", "service": "mariadb", "driver": "mariadb"}],
            "name": [], "users": [{"user": "root", "password": "${MYSQL_ROOT_PASSWORD}", "usage": ["initialization", "administration"]}],
        }
        for component, service in [(cache, "redis-cache"), (queue, "redis-queue")]:
            assert component == {"id": service, "providers": [{"type": "internal", "service": service, "driver": "redis"}], "users": []}


@pytest.mark.parametrize("existing_site", [False, True])
def test_erpnext_initializer_uses_bundled_database_and_separate_admin_password(tmp_path, existing_site):
    import os
    import subprocess
    import sys

    target = REPO_ROOT / "apps" / "erpnext"
    (tmp_path / "apps" / "hrms").mkdir(parents=True)
    (tmp_path / "sites").mkdir()
    if existing_site:
        (tmp_path / "sites" / "frontend").mkdir()
    binary_directory = tmp_path / "bin"
    binary_directory.mkdir()
    stub = "#!" + sys.executable + "\n" + '''import json
import os
import sys
from pathlib import Path

command = Path(sys.argv[0]).name
arguments = sys.argv[1:]
with open(os.environ["COMMAND_LOG"], "a") as output:
    output.write(json.dumps({"command": command, "args": arguments}) + "\\n")
if command == "jq":
    document = json.load(sys.stdin)
    print(document.get(arguments[-1].split()[0].lstrip("."), ""))
elif command == "bench":
    if arguments[0] == "set-config":
        configuration = Path("sites/common_site_config.json")
        document = json.loads(configuration.read_text()) if configuration.exists() else {}
        document[arguments[-2]] = int(arguments[-1]) if "-gp" in arguments else arguments[-1]
        configuration.write_text(json.dumps(document))
    elif arguments[0] == "new-site":
        Path("sites/frontend").mkdir(exist_ok=True)
    elif arguments == ["--site", "frontend", "list-apps"]:
        print("hrms")
'''
    for command in ["bench", "wait-for-it", "jq"]:
        executable = binary_directory / command
        executable.write_text(stub, encoding="utf-8")
        executable.chmod(0o755)
    environment = {
        **os.environ, "PATH": str(binary_directory) + os.pathsep + os.environ["PATH"],
        "COMMAND_LOG": str(tmp_path / "commands.jsonl"), "W9_ID": "erpnext",
        "DB_HOST": "erpnext-mariadb", "DB_PORT": "3306",
        "W9_LOGIN_PASSWORD": "application-admin-password", "W9_POWER_PASSWORD": "bundled-initialization-password",
        "ERPNEXT_ADMIN_PASSWORD": "application-admin-password", "MYSQL_ROOT_PASSWORD": "bundled-initialization-password",
        "REDIS_CACHE": "erpnext-redis-cache:6379", "REDIS_QUEUE": "erpnext-redis-queue:6379", "SOCKETIO_PORT": "9000",
        "BACKEND": "erpnext-backend:8000",
    }
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    configuration = compose["services"]["configurator"]["command"][0].replace("$$", "$")
    subprocess.run(["bash", "-c", configuration], cwd=tmp_path, env=environment, capture_output=True, check=True, timeout=10)
    shared = json.loads((tmp_path / "sites" / "common_site_config.json").read_text(encoding="utf-8"))
    assert shared["db_host"] == environment["DB_HOST"]
    assert shared["db_port"] == 3306
    assert shared["redis_cache"] == "redis://erpnext-redis-cache:6379"
    assert shared["redis_queue"] == shared["redis_socketio"] == "redis://erpnext-redis-queue:6379"
    assert shared["webserver_host"] == "erpnext-backend"
    assert shared["webserver_port"] == 8000
    subprocess.run(["bash", str(target / "src" / "create-site.sh")], cwd=tmp_path, env=environment, capture_output=True, check=True, timeout=10)
    commands = [json.loads(line) for line in (tmp_path / "commands.jsonl").read_text(encoding="utf-8").splitlines()]
    waits = [command["args"][-1] for command in commands if command["command"] == "wait-for-it"]
    assert waits == ["erpnext-mariadb:3306", "erpnext-redis-cache:6379", "erpnext-redis-queue:6379"]
    site_calls = [command["args"] for command in commands if command["command"] == "bench" and command["args"][0] == "new-site"]
    if existing_site:
        assert not site_calls
    else:
        assert len(site_calls) == 1
        assert "--db-root-username=root" in site_calls[0]
        assert "--db-root-password=bundled-initialization-password" in site_calls[0]
        assert "--admin-password=application-admin-password" in site_calls[0]
        assert not any(argument.startswith("--db-name") for argument in site_calls[0])


def test_canvas_database_inputs_match_templates_with_independent_initialization():
    from io import StringIO
    from string import Template
    from urllib.parse import urlsplit

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "canvas"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database, cache = metadata["postgresql"], metadata["redis"]
    assert database["providers"] == [
        {"type": "internal", "driver": "postgresql"},
        {"type": "external", "drivers": ["postgresql"]},
    ]
    bindings = {binding["name"]: binding["value"] for binding in database["bindings"]}
    assert bindings == {
        "CANVAS_DATABASE_HOST": "{host}", "CANVAS_DATABASE_USERNAME": "{user}",
        "CANVAS_DATABASE_PRODUCTION": "{database}", "POSTGRES_PASSWORD": "{password}",
    }
    configuration = (target / "src" / "database.yml").read_text(encoding="utf-8")
    for native_input in bindings:
        assert "ENV.fetch('" + native_input + "'" in configuration
    rendered = render_instance(target, instance_id="test-canvas")
    compose = rendered["compose"]
    init = compose["services"]["postgresql"]["environment"]
    assert set(init) == {"POSTGRES_PASSWORD", "POSTGRES_DB", "POSTGRES_USER"}
    assert "env_file" not in compose["services"]["postgresql"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    assert values["CANVAS_DATABASE_HOST"] == "test-canvas-postgresql"
    assert values["CANVAS_DATABASE_PRODUCTION"] == Template(init["POSTGRES_DB"]).substitute(values)
    assert values["CANVAS_DATABASE_USERNAME"] == Template(init["POSTGRES_USER"]).substitute(values)
    assert values["POSTGRES_PASSWORD"] == Template(init["POSTGRES_PASSWORD"]).substitute(values)
    assert cache["providers"] == [{"type": "internal", "driver": "redis"}]
    assert compose["services"]["redis"]["command"] == ["redis-server", "--appendonly", "yes"]
    assert "ENV.fetch('CANVAS_REDIS_URL'" in (target / "src" / "redis.yml").read_text(encoding="utf-8")
    connection = urlsplit(values["CANVAS_REDIS_URL"])
    assert (connection.scheme, connection.hostname, connection.port or 6379) == ("redis", "test-canvas-redis", 6379)
    assert not connection.username and not connection.password and not connection.path
    script = (target / "src" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "bundle exec rake db:initial_setup" in script and "bundle exec rake db:migrate" in script
    assert compose["services"]["jobs"]["environment"]["CANVAS_SKIP_BOOTSTRAP"] == "true"


def test_wazuh_database_declaration_preserves_tls_and_indexer_not_api_accounts():
    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "wazuh"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name for name, spec in metadata.items() if spec.get("providers")} == {"wazuh.indexer"}
    indexer_spec = metadata["wazuh.indexer"]
    assert indexer_spec["providers"] == [{"type": "internal", "driver": "opensearch"}]
    assert indexer_spec["users"] == [
        {"user": {"source": "env", "value": "INDEXER_USERNAME"}, "usage": ["application", "administration"]},
        {"user": {"source": "env", "value": "DASHBOARD_USERNAME"}, "usage": ["application"]},
    ]
    assert indexer_spec["secrets"] == [
        {"name": "WAZUH_ADMIN_PASSWORD", "generator": "password"},
        {"name": "DASHBOARD_PASSWORD", "generator": "password"},
    ]
    rendered = render_instance(target, instance_id="test-wazuh")
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    indexer = compose["services"]["wazuh.indexer"]
    assert indexer["env_file"] == ".env"
    assert "./src/wazuh.indexer.yml:/usr/share/wazuh-indexer/config/opensearch.yml" in indexer["volumes"]
    assert "./src/internal_users.yml:/wazuh-internal-users.yml:ro" in indexer["volumes"]
    assert "./src/init-indexer-credentials.sh:/init-indexer-credentials.sh:ro" in indexer["volumes"]
    assert indexer["entrypoint"] == ["/bin/bash", "/init-indexer-credentials.sh"]
    assert indexer["command"] == ["opensearchwrapper"]
    configuration = yaml.safe_load((target / "src" / "wazuh.indexer.yml").read_text(encoding="utf-8"))
    assert configuration["plugins.security.ssl.http.enabled"] is True
    dashboard = yaml.safe_load((target / "src" / "opensearch_dashboards.yml").read_text(encoding="utf-8"))
    values = dotenv_values(target / ".env", interpolate=False)
    assert dashboard["opensearch.hosts"] == values["INDEXER_URL"] == "https://wazuh.indexer:9200"
    accounts = yaml.safe_load((target / "src" / "internal_users.yml").read_text(encoding="utf-8"))
    for user_key, password_key in [("INDEXER_USERNAME", "INDEXER_PASSWORD"), ("DASHBOARD_USERNAME", "DASHBOARD_PASSWORD")]:
        assert accounts[values[user_key]]["hash"]
        assert values[password_key]
    assert values["WAZUH_INIT_INDEXER_CREDENTIALS"] == "true"
    assert rendered["env_map"]["INDEXER_PASSWORD"] == "${WAZUH_ADMIN_PASSWORD}"
    assert rendered["env_map"]["WAZUH_ADMIN_PASSWORD"] == rendered["secrets"]["WAZUH_ADMIN_PASSWORD"]
    assert rendered["env_map"]["WAZUH_ADMIN_PASSWORD"] != values["WAZUH_ADMIN_PASSWORD"]
    assert rendered["env_map"]["DASHBOARD_PASSWORD"] == rendered["secrets"]["DASHBOARD_PASSWORD"]
    assert rendered["env_map"]["DASHBOARD_PASSWORD"] != values["DASHBOARD_PASSWORD"]
    assert values["API_USERNAME"] not in {values["INDEXER_USERNAME"], values["DASHBOARD_USERNAME"]}
    dictionary = json.loads((REPO_ROOT / "metadata" / "database-types.json").read_text(encoding="utf-8"))
    assert dictionary["opensearch"]["port"] == 9200
    assert dictionary["opensearch"]["url"] == "https://{host}:{port}"
    assert "wazuh/wazuh-indexer" in dictionary["opensearch"]["images"]


def test_librechat_database_declaration_excludes_admin_panel_and_api_key_credentials():
    from string import Template

    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "librechat"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name: spec["providers"] for name, spec in metadata.items() if spec.get("providers")} == {
        name: [{"type": "internal", "driver": driver}]
        for name, driver in (("mongodb", "mongodb"), ("meilisearch", "meilisearch"), ("vectordb", "postgresql"))
    }
    assert not metadata["mongodb"].get("users")
    assert not metadata["meilisearch"].get("users")
    rendered = render_instance(target, instance_id="test-librechat")
    services = rendered["compose"]["services"]
    values = rendered["env_map"]

    def effective(service):
        environment = services[service]["environment"]
        env = dict(entry.split("=", 1) for entry in environment) if isinstance(environment, list) else environment
        return {name: Template(value).safe_substitute(values) if isinstance(value, str) else value for name, value in env.items()}

    assert services["mongodb"]["command"] == "mongod --noauth"
    assert effective("api")["MONGO_URI"] == "mongodb://test-librechat-mongodb:27017/LibreChat"
    assert effective("api")["MEILI_HOST"] == effective("meilisearch")["MEILI_HOST"] == "http://test-librechat-meilisearch:7700"
    assert effective("meilisearch")["MEILI_MASTER_KEY"] == values["MEILI_MASTER_KEY"]
    assert services["meilisearch"]["env_file"] == ".env"
    vector = effective("vectordb")
    rag = effective("rag_api")
    assert rag["DB_HOST"] == "test-librechat-vectordb"
    assert vector["POSTGRES_DB"] == rag["POSTGRES_DB"] == "librechat"
    assert vector["POSTGRES_USER"] == rag["POSTGRES_USER"] == "librechat"
    assert vector["POSTGRES_PASSWORD"] == rag["POSTGRES_PASSWORD"]
    assert not {"DB_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"} & set(services["admin-panel"].get("environment", {}))
    assert not services["admin-panel"].get("env_file")
    assert "clickhouse" in services["admin-panel"]["image"]
    dictionary = json.loads((REPO_ROOT / "metadata" / "database-types.json").read_text(encoding="utf-8"))
    assert dictionary["meilisearch"]["port"] == 7700
    assert dictionary["meilisearch"]["users"] == []


def test_openwebui_database_declaration_preserves_optional_chroma_profile():
    from dotenv import dotenv_values

    target = REPO_ROOT / "apps" / "openwebui"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name: spec["providers"] for name, spec in metadata.items() if spec.get("providers")} == {
        "chroma": [{"type": "internal", "driver": "chroma"}],
    }
    assert not metadata["chroma"].get("users")
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    assert compose["services"]["chroma"]["profiles"] == ["chroma"]
    assert compose["services"]["ollama"]["profiles"] == ["ollama"]
    values = dotenv_values(target / ".env", interpolate=False)
    assert not values.get("COMPOSE_PROFILES")
    assert not values.get("CHROMA_HTTP_HOST")
    dictionary = json.loads((REPO_ROOT / "metadata" / "database-types.json").read_text(encoding="utf-8"))
    assert dictionary["chroma"]["port"] == 8000
    assert "chromadb/chroma" in dictionary["chroma"]["images"]


def test_akeneo_database_inputs_are_independent_of_initialization():
    from io import StringIO
    from string import Template

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "akeneo"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    database, search = metadata["mysql"], metadata["elasticsearch"]
    assert database["providers"] == [
        {"type": "internal", "driver": "mysql"},
        {"type": "external", "drivers": ["mysql"]},
    ]
    rendered = render_instance(target, instance_id="test-akeneo")
    services = rendered["compose"]["services"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    init = services["mysql"]["environment"]
    assert set(init) == {"MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD"}
    assert values["APP_DATABASE_HOST"] == "test-akeneo-mysql"
    assert values["APP_DATABASE_PORT"] == "3306"
    assert Template(init["MYSQL_DATABASE"]).substitute(values) == values["APP_DATABASE_NAME"] == "akeneo_pim"
    assert Template(init["MYSQL_USER"]).substitute(values) == values["APP_DATABASE_USER"] == "akeneo_pim"
    assert Template(init["MYSQL_PASSWORD"]).substitute(values) == values["APP_DATABASE_PASSWORD"]
    for consumer in ["akeneo", "worker"]:
        for suffix in ("HOST", "PORT", "NAME", "USER", "PASSWORD"):
            key = "APP_DATABASE_" + suffix
            assert Template(services[consumer]["environment"][key]).substitute(values) == values[key]
    assert search["providers"] == [{"type": "internal", "driver": "elasticsearch"}]
    assert not search.get("users")
    assert services["elasticsearch"]["environment"]["xpack.security.enabled"] == "false"

    final_build = (target / "Dockerfile").read_text(encoding="utf-8").rsplit("USER root", 1)[1]
    assert "chown -R www-data:www-data /var/www/html/var" in final_build
    assert "chown -R www-data:www-data /var/www/html\n" not in final_build
    entrypoint = (target / "src" / "entrypoint.sh").read_text(encoding="utf-8")
    assert 'chown -R www-data:www-data "${APP_DIR}/var"' in entrypoint
    assert 'chown -R www-data:www-data "${APP_DIR}"' not in entrypoint


def test_jitsu_internal_database_sources_preserve_schema_not_database():
    from io import StringIO
    from string import Template
    from urllib.parse import urlsplit

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "jitsu"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name for name, spec in metadata.items() if spec.get("providers")} == {"postgres", "mongodb", "clickhouse"}
    for name, driver in (("postgres", "postgresql"), ("mongodb", "mongodb"), ("clickhouse", "clickhouse")):
        assert metadata[name]["providers"] == [{"type": "internal", "driver": driver}]
        assert not metadata[name].get("bindings")
    password = "fixture-jitsu-only"
    rendered = render_instance(target, instance_id="test-jitsu", existing_secrets={"JITSU_POSTGRES_PASSWORD": password})
    effective_env = dotenv_values(stream=StringIO(rendered["env_text"]))
    effective_services = rendered["compose"]["services"]

    def effective(service, key):
        return Template(effective_services[service]["environment"][key]).substitute(effective_env)

    assert effective("postgres", "POSTGRES_PASSWORD") == password
    assert effective("mongodb", "MONGO_INITDB_ROOT_PASSWORD") == password
    assert effective("clickhouse", "CLICKHOUSE_PASSWORD") == password
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert services["postgres"]["environment"] == {"POSTGRES_USER": "postgres", "POSTGRES_PASSWORD": "${JITSU_POSTGRES_PASSWORD}"}
    assert services["mongodb"]["environment"] == {"MONGO_INITDB_ROOT_USERNAME": "admin", "MONGO_INITDB_ROOT_PASSWORD": "${JITSU_MONGODB_PASSWORD}"}
    assert services["clickhouse"]["environment"] == {
        "CLICKHOUSE_DB": "default", "CLICKHOUSE_USER": "default", "CLICKHOUSE_PASSWORD": "${JITSU_CLICKHOUSE_PASSWORD}",
        "CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT": 1,
    }
    for consumer in ["console", "rotor"]:
        assert urlsplit(effective(consumer, "DATABASE_URL")).password == password
        assert urlsplit(effective(consumer, "MONGODB_URL")).password == password
        assert effective(consumer, "CLICKHOUSE_PASSWORD") == password
        environment = services[consumer]["environment"]
        assert environment["DATABASE_URL"] == environment["APP_DATABASE_URL"] == "postgresql://postgres:${JITSU_POSTGRES_PASSWORD}@postgres:5432/postgres?schema=newjitsu"
        assert environment["MONGODB_URL"] == "mongodb://admin:${JITSU_MONGODB_PASSWORD}@mongodb:27017/admin"
        assert environment["CLICKHOUSE_URL"] == "http://clickhouse:8123/"
        assert environment["CLICKHOUSE_HOST"] == "clickhouse:8123"
        assert environment["CLICKHOUSE_USERNAME"] == environment["CLICKHOUSE_DATABASE"] == "default"
        assert environment["CLICKHOUSE_PASSWORD"] == "${JITSU_CLICKHOUSE_PASSWORD}"
        assert environment["CLICKHOUSE_SSL"] == "false"
    for consumer, prefix in [("bulker", "BULKER"), ("ingest", "INGEST")]:
        assert services[consumer]["environment"][prefix + "_CLICKHOUSE_HOST"] == "clickhouse:8123"
        assert services[consumer]["environment"][prefix + "_CLICKHOUSE_PASSWORD"] == "${JITSU_CLICKHOUSE_PASSWORD}"
        assert services[consumer]["environment"][prefix + "_CLICKHOUSE_DATABASE"] == "default"
    values = dotenv_values(target / ".env", interpolate=False)
    assert not {"DATABASE_URL", "APP_DATABASE_URL", "MONGODB_URL", "CLICKHOUSE_URL", "CLICKHOUSE_HOST", "CLICKHOUSE_USERNAME", "CLICKHOUSE_PASSWORD", "CLICKHOUSE_DATABASE"} & values.keys()
    assert effective_env["JITSU_POSTGRES_PASSWORD"] == effective_env["JITSU_MONGODB_PASSWORD"] == effective_env["JITSU_CLICKHOUSE_PASSWORD"] == password


def test_budibase_database_declaration_keeps_aliases_and_litellm_storage_distinct():
    from io import StringIO
    from string import Template
    from urllib.parse import unquote, urlsplit

    from dotenv import dotenv_values
    from libs.services import render_instance

    target = REPO_ROOT / "apps" / "budibase"
    metadata = json.loads((target / "variables.json").read_text(encoding="utf-8"))["services"]
    assert {name: item["providers"] for name, item in metadata.items() if item.get("providers")} == {
        name: [{"type": "internal", "driver": driver}]
        for name, driver in (("couchdb-service", "couchdb"), ("redis-service", "redis"), ("litellm-db", "postgresql"))
    }
    rendered = render_instance(target, instance_id="test-budibase")
    services = rendered["compose"]["services"]
    values = dotenv_values(stream=StringIO(rendered["env_text"]))
    assert "COUCHDB_USER=${COUCH_DB_USER}" in services["couchdb-service"]["environment"]
    assert "COUCHDB_PASSWORD=${COUCH_DB_PASSWORD}" in services["couchdb-service"]["environment"]
    assert services["couchdb-service"]["env_file"] == services["litellm-db"]["env_file"] == ".env"
    for consumer in ("app-service", "worker-service"):
        couch = urlsplit(Template(services[consumer]["environment"]["COUCH_DB_URL"]).substitute(values))
        assert (couch.scheme, couch.hostname, couch.port) == ("http", "test-budibase-couchdb-service", 5984)
        assert couch.username == values["COUCH_DB_USER"]
        assert couch.password == values["COUCH_DB_PASSWORD"]
    assert services["worker-service"]["environment"]["COUCH_DB_USERNAME"] == "${COUCH_DB_USER}"
    assert "COUCHDB_UPSTREAM_URL=http://couchdb-service:5984" in services["proxy-service"]["environment"]
    assert services["redis-service"]["command"] == "redis-server --requirepass ${REDIS_PASSWORD}"
    assert "env_file" not in services["redis-service"]
    database = services["litellm-db"]["environment"]
    connection = urlsplit(services["litellm-service"]["environment"]["DATABASE_URL"])
    assert (connection.hostname, connection.port, connection.path) == ("test-budibase-litellm-db", 5432, "/litellm")
    assert connection.username == Template(database["POSTGRES_USER"]).substitute(values) == "llmproxy"
    assert connection.path[1:] == Template(database["POSTGRES_DB"]).substitute(values)
    assert unquote(connection.password) == Template(database["POSTGRES_PASSWORD"]).substitute(values)
    assert {"COUCH_DB_USER", "COUCH_DB_PASSWORD", "REDIS_PASSWORD", "LITELLM_DB_NAME", "LITELLM_DB_USER", "LITELLM_DB_PASSWORD"} <= values.keys()
    assert not {"COUCH_DB_USERNAME", "COUCH_DB_URL", "COUCHDB_UPSTREAM_URL", "DATABASE_URL"} & values.keys()


@pytest.mark.parametrize("app,service", [
    ("drupal", "mysql"),
    ("nopcommerce", "mysql"),
    ("teamcity", "teamcity-mysql"),
])
def test_install_wizard_database_declarations_do_not_invent_external_mapping(app, service):
    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    if "services" in variables:
        database = variables["services"][service]
        assert database["providers"] == [{"type": "internal", "driver": "mysql"}]
        assert database.get("bindings", []) == []
    else:
        assert variables["database"] == [{
            "id": "mysql",
            "providers": [{"type": "internal", "service": service, "driver": "mysql"}],
        }]
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    environment = compose["services"][service]["environment"]
    if isinstance(environment, list):
        environment = dict(entry.split("=", 1) for entry in environment)
    assert {"MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD"} <= set(environment)


@pytest.mark.parametrize("app", ["django", "laravel", "nextjs", "springboot"])
def test_runtime_database_declarations_are_optional_external_inputs(app):
    import re

    from dotenv import dotenv_values

    target = REPO_ROOT / "apps" / app
    variables = json.loads((target / "variables.json").read_text(encoding="utf-8"))
    if "services" in variables:
        svc_meta = variables["services"][app]
        assert svc_meta["providers"] == [{"type": "external", "drivers": ["postgresql", "mysql", "mariadb"]}]
        assert svc_meta["bindings"] == [{"name": "DATABASE_URL", "value": "{url}"}]
    else:
        components = variables["database"]
        assert components == [{
            "id": "rds",
            "providers": [{"type": "external", "drivers": ["postgresql", "mysql", "mariadb"]}],
            "datasource": {"DATABASE_URL": "${url}"},
        }]
    env_path = target / ".env"
    assert not dotenv_values(env_path, interpolate=False).get("DATABASE_URL")
    assert re.search(r"^#\s*DATABASE_URL\s*=", env_path.read_text(encoding="utf-8"), re.MULTILINE)
    readme = (target / "README.md").read_text(encoding="utf-8")
    data_directory = readme.split("### Data Directory", 1)[1].split("###", 1)[0]
    assert "postgres_data" not in data_directory
    compose = yaml.safe_load((target / "docker-compose.yml").read_text(encoding="utf-8"))
    assert set(compose["services"]) <= {app, "permissions"}
    service = compose["services"][app]
    env_files = service["env_file"]
    assert ".env" in ([env_files] if isinstance(env_files, str) else env_files)
    environment = service.get("environment") or {}
    if isinstance(environment, list):
        environment = dict(entry.split("=", 1) for entry in environment)
    assert environment.get("DATABASE_URL", "${DATABASE_URL}") == "${DATABASE_URL}"


def test_repository_database_declarations_match_services_and_dictionary():
    from libs.validate import _database_metadata_result

    problems = {}
    for path in sorted((REPO_ROOT / "apps").glob("*/variables.json")):
        variables = json.loads(path.read_text(encoding="utf-8"))
        if "database" not in variables:
            continue
        result = _database_metadata_result(path.parent)
        if isinstance(variables["database"], dict):
            assert result["status"] == "legacy"
        if not result["ok"]:
            problems[path.parent.name] = result["errors"]
    assert problems == {}


@pytest.mark.parametrize("native_input,reference,coupled", [
    (None, None, False),
    ("database__connection__password", "${database__connection__password}", True),
    ("database__connection__password", "$database__connection__password", True),
    ("DB_PASSWORD", "${DB_PASSWORD}", True),
    ("database__connection__password", "${W9_POWER_PASSWORD}", False),
])
def test_external_database_inputs_are_independent_of_bundled_initialization(tmp_path, native_input, reference, coupled):
    import re

    from libs.validate import ENV_REF_RE

    root = REPO_ROOT
    if reference is not None:
        root = tmp_path
        target = root / "apps" / "example"
        target.mkdir(parents=True)
        component = {
            "id": "mysql",
            "providers": [
                {"type": "internal", "service": "mysql", "driver": "mysql"},
                {"type": "external", "drivers": ["mysql"]},
            ],
            "datasource": {native_input: "${users[*].password}"},
        }
        (target / "variables.json").write_text(json.dumps({"database": [component]}), encoding="utf-8")
        compose_fixture = {"services": {"mysql": {"environment": {"MYSQL_PASSWORD": reference}}}}
        (target / "docker-compose.yml").write_text(yaml.safe_dump(compose_fixture), encoding="utf-8")
    problems = []
    for path in sorted((root / "apps").glob("*/variables.json")):
        variables = json.loads(path.read_text(encoding="utf-8"))
        components = variables.get("database", [])
        if not components or isinstance(components, dict):
            continue
        compose = yaml.safe_load((path.parent / "docker-compose.yml").read_text(encoding="utf-8"))
        for component in components:
            if not any(provider["type"] == "external" for provider in component["providers"]):
                continue
            native_inputs = set(component["datasource"])
            for provider in component["providers"]:
                if provider["type"] != "internal":
                    continue
                environment = compose["services"][provider["service"]].get("environment") or {}
                if isinstance(environment, list):
                    environment = dict(entry.split("=", 1) if "=" in entry else (entry, None) for entry in environment)
                for key, value in environment.items():
                    if native_inputs.intersection(re.findall(ENV_REF_RE.pattern, str(value), re.IGNORECASE)):
                        problems.append(f"{path.parent.name}/{provider['service']}/{key}")
    assert problems == (["example/mysql/MYSQL_PASSWORD"] if coupled else []), f"external inputs still control bundled initialization: {problems}"


def test_documented_database_examples_validate_without_migrating_apps(tmp_path):
    import re

    from libs.validate import _database_metadata_result

    spec = (REPO_ROOT / "docs" / "app-database-connection-spec.md").read_text(encoding="utf-8")
    examples = []
    for block in re.findall(r"```json\n(.*?)\n```", spec, re.DOTALL):
        value = json.loads(block)
        if "database" in value:
            examples.append(value["database"])
    assert examples
    for example_index, example in enumerate(examples):
        components = [
            {"id": f"component-{index}", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}], **component}
            for index, component in enumerate(example)
        ]
        services = {
            provider["service"]: {}
            for component in components
            for provider in component["providers"]
            if provider["type"] == "internal"
        }
        target = tmp_path / str(example_index)
        target.mkdir()
        (target / "variables.json").write_text(json.dumps({"database": components}), encoding="utf-8")
        (target / "docker-compose.yml").write_text(yaml.safe_dump({"services": services}), encoding="utf-8")
        result = _database_metadata_result(target)
        assert result["ok"], f"documented example {example_index}: {result['errors']}"


def test_all_apps_pass_secret_gate():
    from libs.secret_audit import check_secret_templates

    failures = {}
    for path in sorted((REPO_ROOT / "apps").glob("*/variables.json")):
        result = check_secret_templates(path.parent)
        if not result["ok"]:
            failures[path.parent.name] = result["errors"]
        assert all("value" not in field for field in result["fields"])
    assert failures == {}, f"apps failed secret gate: {failures}"


def test_declared_env_secrets_exist_in_dotenv():
    from libs.drift import parse_env_file
    from libs.secret_audit import declared_secret_names

    problems: dict[str, list[str]] = {}
    for variables_path in sorted((REPO_ROOT / "apps").glob("*/variables.json")):
        data = json.loads(variables_path.read_text(encoding="utf-8"))
        secrets = declared_secret_names((data.get("env") or {}).get("secrets"))
        if not secrets:
            continue
        env_path = variables_path.parent / ".env"
        env = parse_env_file(env_path) if env_path.exists() else {}
        missing = [name for name in secrets if name not in env]
        if missing:
            problems[variables_path.parent.name] = missing
    assert problems == {}, f"apps declare env.secrets missing from .env: {problems}"


def test_repository_upstream_sources_are_supported():
    from libs.sources import IMAGE_SOURCE_TYPES, RELEASE_SOURCE_TYPES, detect_source_type

    problems = []
    for variables_path in sorted((REPO_ROOT / "apps").glob("**/variables.json")):
        data = json.loads(variables_path.read_text(encoding="utf-8"))
        upstream = data.get("upstream")
        if not isinstance(upstream, dict):
            continue
        image = upstream.get("image")
        if image and detect_source_type(str(image)) not in IMAGE_SOURCE_TYPES:
            problems.append(f"{variables_path}: unsupported upstream.image {image}")
        releases = upstream.get("releases")
        if releases and detect_source_type(str(releases)) not in RELEASE_SOURCE_TYPES:
            problems.append(f"{variables_path}: unsupported upstream.releases {releases}")
    assert problems == []


def test_repository_variables_json_have_consistent_shapes():
    for variables_path in sorted((REPO_ROOT / "apps").glob("*/variables.json")):
        data = json.loads(variables_path.read_text(encoding="utf-8"))
        assert isinstance(data.get("name"), str), f"{variables_path}: missing name"
        if "upstream" in data:
            assert isinstance(data["upstream"], dict), f"{variables_path}: upstream must be object"
            docs = data["upstream"].get("docs")
            if docs is not None:
                assert isinstance(docs, list), f"{variables_path}: upstream.docs must be list"
            for key in ("image", "releases"):
                if key in data["upstream"] and data["upstream"][key] is not None:
                    assert isinstance(data["upstream"][key], str), f"{variables_path}: upstream.{key} must be string"
            for key in ("compose_source", "config_source", "version_source"):
                if key in data["upstream"] and data["upstream"][key] is not None:
                    assert isinstance(data["upstream"][key], dict), f"{variables_path}: upstream.{key} must be object"

        if "env" in data:
            assert isinstance(data["env"], dict), f"{variables_path}: env must be object"
            first = data["env"].get("first_startup_only")
            if first is not None:
                assert isinstance(first, list) and all(isinstance(x, str) for x in first), (
                    f"{variables_path}: env.first_startup_only must be a list of strings"
                )


def test_db_lifecycle_snapshot_has_valid_structure():
    from datetime import date
    import re

    path = REPO_ROOT / "metadata" / "db-lifecycle.json"
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert isinstance(payload.get("version"), int)
    date.fromisoformat(payload["updated_at"])
    assert isinstance(payload.get("engines"), dict)

    for engine, engine_data in payload["engines"].items():
        assert isinstance(engine_data.get("source"), str)
        tracks = engine_data.get("tracks")
        assert isinstance(tracks, list)
        for track in tracks:
            assert isinstance(track.get("version"), str)
            assert isinstance(track.get("track"), str)
            assert track.get("eol") is None or isinstance(track.get("eol"), str)


def test_variables_schema_accepts_explicit_no_credentials():
    schema = json.loads((REPO_ROOT / "metadata" / "variables.schema.json").read_text(encoding="utf-8"))
    sample = {
        "name": "demo",
        "trademark": "Demo",
        "release": True,
        "edition": [{"dist": "community", "version": ["1.0"]}],
        "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
        "access": [],
        "credentials": {"none": True},
    }

    jsonschema.Draft202012Validator(schema).validate(sample)
