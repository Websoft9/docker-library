from __future__ import annotations

import json

import pytest

from libs import validate


@pytest.mark.parametrize("entry,env,expected", [
    ("9001:${W9_HTTP_PORT}", {"W9_HTTP_PORT": "80"}, 80),
    ("9001:$W9_HTTP_PORT/tcp", {"W9_HTTP_PORT": "80"}, 80),
    ({"target": "${W9_HTTP_PORT}", "published": "9001"}, {"W9_HTTP_PORT": "80"}, 80),
    ("127.0.0.1:9001:80/udp", {}, 80),
    (80, {}, 80),
    ({"target": 80}, {}, 80),
    ("9001:${MISSING}", {}, None),
    ("9001:${W9_HTTP_PORT}", {"W9_HTTP_PORT": "invalid"}, None),
    ("9001:${W9_HTTP_PORT}", {"W9_HTTP_PORT": None}, None),
    (True, {}, None),
    ({"target": False}, {}, None),
    ("${HOST_PORT:-9001}:${NGINX_PORT:-80}", {}, 80),
    ("9001:${NGINX_PORT:-80}", {"NGINX_PORT": ""}, 80),
    ("9001:${NGINX_PORT:-80}", {"NGINX_PORT": "8080"}, 8080),
    ("9001:${NGINX_PORT-80}", {}, 80),
    ("9001:${NGINX_PORT-80}", {"NGINX_PORT": ""}, None),
    ({"target": "${NGINX_PORT:-80}"}, {}, 80),
])
def test_container_port_resolves_project_environment_only(entry, env, expected):
    assert validate._container_port(entry, env) == expected


def test_access_ports_resolve_quoted_project_values_not_shell_environment(app_factory, monkeypatch):
    monkeypatch.setenv("APP_PORT", "9999")
    target = app_factory("ports", env="W9_ID=ports\nAPP_PORT='80'\n", compose=(
        "services:\n  web:\n    ports:\n      - '9001:${APP_PORT}'\n"
    ), variables={"access": [{"id": "web", "service": "web", "port": 80, "public": True, "endpoints": [{"roles": ["web"], "scheme": "http"}]}]})
    result = validate.access_metadata(target)
    assert result["ok"] is True
    assert result["entries"][0]["container_port"] == 80


@pytest.mark.parametrize("database,status", [
    (None, "not_applicable"),
    ([], "ok"),
    ({"type": "postgresql", "supported_modes": ["bundled", "external"], "bundled": {"service": "db"}}, "legacy"),
])
def test_database_contract_support_does_not_require_app_migration(app_factory, database, status):
    from libs.app import collect_app_info

    app_factory("unmigrated", compose="services:\n  db:\n    image: postgres:17\n", variables={} if database is None else {"database": database})
    result = validate.check_app("unmigrated")
    assert result["ok"] is True
    assert result["database_metadata"]["status"] == status
    info = collect_app_info("unmigrated")
    assert info["database_connections"] == []
    assert info["database_metadata"]["status"] == status
    assert info["database"] == info["database_lifecycle"]


def test_database_metadata_accepts_partial_sources_without_resolving_credentials(app_factory):
    target = app_factory("demo", compose="services:\n  db:\n    image: postgres:17\n", variables={
        "database": [{"id": "rds", "providers": [
            {"type": "internal", "service": "db", "driver": "postgresql"},
            {"type": "external", "drivers": ["postgresql"]},
        ], "datasource": {"DATABASE_URL": "postgres://${users[*].user}:${users[*].password}@${host}:${port}/${name}"},
            "users": [{"user": "${MISSING_USER}", "password": "", "usage": ["application"]}]}],
    })
    result = validate.check_app("demo", gate="all")
    assert result["database_metadata"]["status"] == "ok"
    assert result["ok"] is True


@pytest.mark.parametrize("database", [
    [{"id": "rds", "providers": [{"type": "internal", "service": "missing", "driver": "postgresql"}]}],
    [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "not-an-engine"}]}],
    [{"id": "rds", "providers": [{"type": "external", "drivers": ["sqlite"]}], "datasource": {"URL": "${url}"}}],
    [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
      "datasource": {"DATABASE_URL": "${users[*].wrong}"}}],
        [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
            "datasource": {"DATABASE_URL": "${}"}}],
        [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
            "datasource": {"DATABASE_URL": "${host"}}],
        [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}],
            "datasource": {"DATABASE_URL": "${host}${port}${}"}}],
    [{"id": "rds", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}]}] * 2,
    [{"id": "first", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}]},
     {"id": "second", "providers": [{"type": "internal", "service": "db", "driver": "postgresql"}]}],
    [{"id": "rds", "providers": [{"type": "external", "drivers": ["postgresql"]}]}],
])
def test_invalid_database_metadata_fails_actual_quality_gate(app_factory, database):
    app_factory("demo", compose="services:\n  db:\n    image: postgres:17\n", variables={"database": database})
    result = validate.check_app("demo")
    assert result["structure"]["ok"] is True
    assert result["policy"]["ok"] is True
    assert result["database_metadata"]["errors"]
    assert result["ok"] is False
    assert validate.check_app("demo", gate="database-metadata")["ok"] is False


def test_database_metadata_reports_missing_dictionary_and_redacts_values(repo_fixture, app_factory):
    app_factory("demo", variables={"database": [{"id": "rds", "providers": [
        {"type": "external", "drivers": ["postgresql"]}], "datasource": {"URL": "${url}"}}]})
    (repo_fixture / "metadata" / "database-types.json").unlink()
    assert validate.check_app("demo")["database_metadata"]["ok"] is False
    target = app_factory("bad", variables={"database": [{"users": [{"password": "sensitive-value"}]}]})
    result = validate._database_metadata_result(target)
    assert result["ok"] is False
    assert "sensitive-value" not in json.dumps(result)


def test_upstream_gate_rejects_documentation_page_and_accepts_github_source(app_factory):
    app_factory("bad-upstream", variables={
        "name": "bad-upstream", "release": True,
        "upstream": {"image": "https://hub.docker.com/_/bad-upstream",
                     "releases": "https://www.drupal.org/project/drupal/releases"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    payload = validate.check_app("bad-upstream", gate="upstream")
    assert payload["ok"] is False
    assert payload["result"]["issues"][0]["field"] == "upstream.releases"
    assert validate.check_app("bad-upstream")["ok"] is False

    app_factory("good-upstream", variables={
        "name": "good-upstream", "release": True,
        "upstream": {"image": "https://hub.docker.com/_/good-upstream",
                     "releases": "https://github.com/org/good-upstream/releases"},
        "edition": [{"dist": "community", "version": ["1.0"]}],
    })
    assert validate.check_app("good-upstream", gate="upstream")["ok"] is True
    assert validate.check_app("good-upstream")["ok"] is True


def test_readiness_report_exposes_database_metadata_failure(app_factory):
    from typer.testing import CliRunner
    from libs import main

    app_factory("demo", variables={"database": [{"id": "rds", "providers": [
        {"type": "external", "drivers": ["not-an-engine"]}], "datasource": {"URL": "${url}"}}]})
    result = CliRunner().invoke(main.app, ["app-report", "--app", "demo", "--json"])
    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["decision"] == "blocked"
    assert report["automated_checks"]["database_metadata"]["ok"] is False


def test_structure_result_detects_missing_files_and_missing_src_mount(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  web:\n"
            "    volumes:\n"
            "      - ./src/init.sh:/data/init.sh\n"
        ),
    )
    (app_path / "README.md").unlink()

    result = validate._structure_result(app_path)

    assert result["ok"] is False
    assert result["missing_files"] == ["README.md"]
    assert result["missing_src"] == ["src/init.sh"]


def test_policy_result_checks_login_pair_and_deprecated_access_vars(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        env=(
            "W9_NAME_SET=Name\n"
            "W9_LOGIN_USER=admin\n"
            "W9_URL_REPLACE=true\n"
        ),
        compose="services: {}\n",
    )

    result = validate._policy_result(app_path)

    assert result["ok"] is False
    assert result["login_pair_ok"] is False
    assert result["deprecated_access_env_keys"] == ["W9_URL_REPLACE"]


def test_policy_result_rejects_deprecated_w9_port_and_url_keys_while_allowing_business_set(repo_fixture, app_factory):
    dirty = app_factory(
        "dirty",
        env="W9_ID=dirty\nW9_HTTP_PORT_SET=9001\nW9_URL=app.example.com\nW9_ADMIN_PATH=/admin\n",
    )
    dirty_result = validate._policy_result(dirty)
    assert dirty_result["ok"] is False
    assert dirty_result["deprecated_access_env_keys"] == ["W9_HTTP_PORT_SET", "W9_URL", "W9_ADMIN_PATH"]

    clean = app_factory(
        "clean",
        env="W9_ID=clean\nW9_DEEPSEEK_API_KEY_SET=''\nAPP_URL=http://localhost:9001\n",
    )
    clean_result = validate._policy_result(clean)
    assert clean_result["ok"] is True
    assert clean_result["deprecated_access_env_keys"] == []


def test_policy_result_rejects_hard_pinned_dependency_patch_tag(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  redis:\n"
            "    image: redis:7.0.7\n"
        ),
    )

    result = validate._policy_result(app_path)

    assert result["ok"] is False
    assert result["dependency_tag_policy_ok"] is False
    assert result["dependency_patch_tags"] == [{"service": "redis", "image": "redis:7.0.7"}]


def test_policy_result_only_allows_pgvector_composite_tags_for_official_image(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  vector:\n"
            "    image: pgvector/pgvector:0.8.0-pg14\n"
            "  qualified:\n"
            "    image: docker.io/pgvector/pgvector:0.8.1-pg17\n"
            "  unrelated:\n"
            "    image: example/pgvector:0.8.0-pg14\n"
            "  extra_suffix:\n"
            "    image: pgvector/pgvector:0.8.0-pg14-test\n"
            "  postgres:\n"
            "    image: postgres:14.15.0\n"
        ),
    )

    result = validate._policy_result(app_path)

    assert result["dependency_patch_tags"] == [
        {"service": "unrelated", "image": "example/pgvector:0.8.0-pg14"},
        {"service": "extra_suffix", "image": "pgvector/pgvector:0.8.0-pg14-test"},
        {"service": "postgres", "image": "postgres:14.15.0"},
    ]


def test_policy_result_allows_variable_or_two_segment_dependency_tags(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  db:\n"
            "    image: postgres:${W9_DB_VERSION}\n"
            "  redis:\n"
            "    image: redis:7.0\n"
        ),
        env="W9_DB_VERSION=15\n",
    )

    result = validate._policy_result(app_path)

    assert result["dependency_tag_policy_ok"] is True
    assert result["dependency_patch_tags"] == []


def test_policy_result_flags_access_port_missing_from_compose(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  web:\n"
            "    ports:\n"
            '      - "9001:8080"\n'
        ),
        variables={
            "name": "demo",
            "trademark": "Demo",
            "release": True,
            "edition": [{"dist": "community", "version": ["1.0"]}],
            "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
            "access": [
                {"id": "web", "service": "web", "port": 8080, "public": True, "endpoints": [{"roles": ["web"], "scheme": "http"}]},
                {"id": "admin", "service": "web", "port": 3000, "public": True, "endpoints": [{"roles": ["admin"], "scheme": "http"}]},
            ],
        },
    )

    result = validate.access_metadata(app_path)

    assert result["ok"] is False
    assert any("target service port configuration" in error for error in result["errors"])


def test_policy_result_accepts_access_port_present_in_compose(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  web:\n"
            "    ports:\n"
            '      - "9001:3080"\n'
            "  admin:\n"
            "    ports:\n"
            '      - "9002:3000"\n'
        ),
        variables={
            "name": "demo",
            "trademark": "Demo",
            "release": True,
            "edition": [{"dist": "community", "version": ["1.0"]}],
            "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
            "access": [
                {"id": "web", "service": "web", "port": 3080, "public": True, "endpoints": [{"roles": ["web"], "scheme": "http"}]},
                {"id": "admin", "service": "admin", "port": 3000, "public": True, "endpoints": [{"roles": ["admin"], "scheme": "http"}]},
            ],
        },
    )

    result = validate.access_metadata(app_path)

    assert result["ok"] is True
    assert len(result["entries"]) == 2


def test_policy_result_requires_declared_secrets_present_and_non_empty(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        env="APP_KEY=secretvalue\nEMPTY_KEY=\n",
        variables={
            "name": "demo",
            "trademark": "Demo",
            "release": True,
            "edition": [{"dist": "community", "version": ["1.0"]}],
            "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
            "env": {"secrets": ["APP_KEY", "MISSING_KEY", "EMPTY_KEY"]},
        },
    )

    result = validate._policy_result(app_path)

    assert result["ok"] is False
    assert result["secrets_ok"] is False
    assert result["secrets_declared"] == ["APP_KEY", "MISSING_KEY", "EMPTY_KEY"]
    assert result["secrets_missing"] == ["MISSING_KEY"]
    assert result["secrets_empty"] == ["EMPTY_KEY"]


def test_policy_result_accepts_declared_secrets_with_values(repo_fixture, app_factory):
    app_path = app_factory(
        "demo",
        env="APP_KEY=secretvalue\nOH_KEY=anothervalue\n",
        variables={
            "name": "demo",
            "trademark": "Demo",
            "release": True,
            "edition": [{"dist": "community", "version": ["1.0"]}],
            "requirements": {"cpu": "1", "memory": "1", "disk": "1"},
            "env": {"secrets": ["APP_KEY", "OH_KEY"]},
        },
    )

    result = validate._policy_result(app_path)

    assert result["ok"] is True
    assert result["secrets_ok"] is True
    assert result["secrets_missing"] == []
    assert result["secrets_empty"] == []


@pytest.mark.parametrize("template,rule,valid", [
    ("AbC123" * 6, None, True),
    ("a1" * 32, None, True),
    ("sk-" + "a1" * 32, None, True),
    ("1234-45687-12312", None, True),
    ("AbC123" * 6 + "," + "DeF456" * 6, None, True),
    ("CHANGE_ME", None, False),
    ("a1" * 4, None, False),
    ("string:" + "a1" * 16, None, False),
    ("YWJjZGVmZ2hpamtsbW5vcA==", None, False),
    ("eyJhbGc.eyJzdWI.signature", None, False),
    ("123e4567-e89b-12d3-a456-426614174000", None, False),
    ("prefix-1234567890123456", None, False),
    ("8NfDK/jj3+j+VRo+2bqbuTpwNiFM77wDhkIgIM7nK+Q=", "base64", True),
    ("YWJj", "base64", True),
    ("", "base64", False),
    ("YWJj!", "base64", False),
    ("YR==", "base64", False),
    ("46BKJoQYlPPOexq0OhDZnIlNepKFf87WFwLbfzqDDho=", "fernet", True),
    ("8NfDK/jj3+j+VRo+2bqbuTpwNiFM77wDhkIgIM7nK+Q=", "fernet", False),
    ("HwgJkbQi_AfS_zpMZSRsVoyEgoAyYK6etlkREwHvu_0", "base64url", True),
    ("HwgJkbQi_AfS_zpMZSRsVoyEgoAyYK6etlkREwHvu_0=", "base64url", False),
    ("YWJj", "base64url", False),
    (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.dc_X5iR_VP_qT0zsiyj_I_OZ2T9FtRU2BBNWN8Bu4GE",
        "jwt:JWT_SECRET",
        True,
    ),
    ("not-a-jwt", "jwt:JWT_SECRET", False),
    ("eyJhbGciOiJub25lIn0.e30.signature", "jwt:JWT_SECRET", False),
    ("eyJhbGciOiJSUzI1NiJ9.e30.signature", "jwt:JWT_SECRET", False),
])
def test_secret_template_format_contract(template, rule, valid):
    from libs.secret_audit import template_issue

    assert (template_issue(template, rule) is None) == valid


def test_base64url_generator_outputs_unpadded_32_bytes(repo_fixture):
    import base64
    import re

    from libs.secret_audit import load_secret_rules, template_issue
    from libs.services import generate_secret_value

    rules = load_secret_rules()
    value = generate_secret_value("base64url", rules)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", value)
    assert "=" not in value
    assert len(base64.urlsafe_b64decode(value + "=")) == 32
    assert template_issue(value, "base64url", rules) is None
    assert value != generate_secret_value("base64url", rules)


def test_secret_template_uses_dictionary_parameters(repo_fixture):
    from libs.secret_audit import load_secret_rules, template_issue

    rules = load_secret_rules()
    rules["base64"]["bytes"] = 4
    assert template_issue("YWJj", "base64", rules) is not None
    assert template_issue("YWJjZA==", "base64", rules) is None


@pytest.mark.parametrize("rule,valid", [
    ("base64", True), ("fernet", True), ("base64url", True), ("jwt:JWT_SECRET", True),
    ("base64:KEY", False), ("fernet:KEY", False), ("base64url:KEY", False), ("jwt", False),
    ("jwt:", False), ("jwt:INVALID-KEY", False), ("unknown", False),
])
def test_secret_declaration_generator_arguments(repo_fixture, rule, valid):
    from libs.secret_audit import parse_secret_declarations

    declarations, errors = parse_secret_declarations([{"KEY": rule}])
    assert bool(declarations) == valid
    assert bool(errors) != valid


def test_secret_declarations_reject_missing_dictionary(repo_fixture):
    from libs.secret_audit import parse_secret_declarations

    (repo_fixture / "metadata" / "secret-rules.json").unlink()
    declarations, errors = parse_secret_declarations([{"KEY": "base64"}])
    assert declarations == []
    assert errors


@pytest.mark.parametrize("env,secrets,valid", [
    ("SEED=" + "a1" * 32 + "\nKEY=string:${SEED}\n", ["KEY"], True),
    ("KEY=${W9_POWER_PASSWORD}\nW9_POWER_PASSWORD=\n", ["KEY"], True),
    ("KEY=8NfDK/jj3+j+VRo+2bqbuTpwNiFM77wDhkIgIM7nK+Q=\n", [{"KEY": "base64"}], True),
    ("KEY=46BKJoQYlPPOexq0OhDZnIlNepKFf87WFwLbfzqDDho=\n", [{"KEY": "fernet"}], True),
    (
        "JWT_SECRET=" + "a1" * 32 + "\nANON=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.sig\n",
        ["JWT_SECRET", {"ANON": "jwt:JWT_SECRET"}],
        True,
    ),
    (
        "JWT_SECRET=" + "a1" * 32 + "\nANON=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.sig\n",
        [{"ANON": "jwt:JWT_SECRET"}],
        False,
    ),
    ("KEY=8NfDK/jj3+j+VRo+2bqbuTpwNiFM77wDhkIgIM7nK+Q=\n", [{"KEY": "unknown"}], False),
    ("KEY=${MISSING}\n", ["KEY"], False),
    ("KEY=${SEED}\nSEED=${KEY}\n", ["KEY"], False),
    ("KEY=${SEED:-fallback}\n", ["KEY"], False),
    ("KEY=\n", ["KEY"], False),
])
def test_secret_gate_validates_references(repo_fixture, app_factory, env, secrets, valid):
    from libs.secret_audit import check_secret_templates

    target = app_factory("demo", env=env, variables={"env": {"secrets": secrets}})
    result = check_secret_templates(target)
    assert result["ok"] == valid
    assert "a1" * 32 not in json.dumps(result)


def test_ckan_secret_gate_preserves_shared_signing_seed():
    from pathlib import Path
    from dotenv import dotenv_values
    from libs.secret_audit import check_secret_templates

    target = Path(__file__).resolve().parents[2] / "apps" / "ckan"
    result = check_secret_templates(target)
    values = dotenv_values(target / ".env", interpolate=False)
    assert result["ok"]
    assert values["CKAN___API_TOKEN__JWT__ENCODE__SECRET"] == "string:${CKAN_API_TOKEN_SECRET}"
    assert values["CKAN___API_TOKEN__JWT__DECODE__SECRET"] == "${CKAN___API_TOKEN__JWT__ENCODE__SECRET}"
    services = json.loads((target / "variables.json").read_text())["services"]
    declared = [secret["name"] for service in services.values() for secret in service.get("secrets", [])]
    assert declared.count("CKAN___BEAKER__SESSION__SECRET") == 1
    assert declared.count("CKAN_API_TOKEN_SECRET") == 1
    assert "CKAN___API_TOKEN__JWT__ENCODE__SECRET" not in declared
    assert "CKAN___API_TOKEN__JWT__DECODE__SECRET" not in declared


def test_secret_gate_is_exposed_by_app_check(repo_fixture, app_factory):
    app_factory("demo", env="KEY=" + "a1" * 32 + "\n", variables={"env": {"secrets": ["KEY"]}})
    payload = validate.check_app("demo", gate="secrets")
    assert payload["gate"] == "secrets"
    assert payload["ok"]
    assert payload["result"]["fields"] == [{"name": "KEY", "kind": "random_template", "references": []}]

    all_payload = validate.check_app("demo", gate="all")
    assert all_payload["ok"] is True
    assert all_payload["secrets"]["ok"] is True

    from libs.app import collect_app_info

    info = collect_app_info("demo")
    assert info["secrets"] == ["KEY"]
    assert info["secret_metadata"]["ok"] is True

    (repo_fixture / "metadata" / "secret-rules.json").unlink()
    assert validate.check_app("demo", gate="all")["ok"] is False


def test_check_app_returns_gate_specific_payload(repo_fixture, app_factory):
    app_factory("demo")

    structure = validate.check_app("demo", gate="structure")
    policy = validate.check_app("demo", gate="policy")
    all_result = validate.check_app("demo", gate="all")

    assert structure["gate"] == "structure"
    assert policy["gate"] == "policy"
    assert all_result["ok"] is True


@pytest.mark.parametrize("repository", ["postgrest/postgrest", "supabase/postgres-meta", "registry.example/clickhouse/admin-panel"])
def test_database_engine_does_not_match_adjacent_images(repository):
    assert validate._db_engine(repository) is None


def test_database_result_uses_postgres_major_for_pgvector(repo_fixture, app_factory):
    (repo_fixture / "metadata" / "db-lifecycle.json").write_text(
        '{"engines":{"postgresql":{"tracks":['
        '{"version":"14","track":"14","eol":"2000-01-01"},'
        '{"version":"17","track":"17","eol":"2099-01-01"}'
        ']}}}',
        encoding="utf-8",
    )
    app_path = app_factory(
        "demo",
        compose=(
            "services:\n"
            "  old:\n"
            "    image: pgvector/pgvector:0.8.0-pg14\n"
            "  supported:\n"
            "    image: docker.io/pgvector/pgvector:0.8.1-pg17\n"
            "  unrelated:\n"
            "    image: example/pgvector:0.8.0-pg14\n"
        ),
    )

    result = validate._database_result(app_path)

    assert result["ok"] is True
    assert [(item["current"], item["track"], item["status"]) for item in result["databases"]] == [
        ("0.8.0-pg14", "14", "eol"),
        ("0.8.1-pg17", "17", "ok"),
        ("0.8.0-pg14", None, "unknown"),
    ]


def test_database_gate_reports_eol_without_blocking(repo_fixture, app_factory):
    (repo_fixture / "metadata" / "db-lifecycle.json").write_text(
        json.dumps({
            "version": 1,
            "engines": {
                "mysql": {
                    "tracks": [
                        {"version": "8.4", "track": "lts", "eol": "2032-04-30"},
                        {"version": "8.0", "track": "lts", "eol": "2026-04-30"},
                    ]
                }
            },
        }),
        encoding="utf-8",
    )
    app_factory(
        "demo",
        env="W9_DB_VERSION=8.0\n",
        compose="services:\n  db:\n    image: mysql:${W9_DB_VERSION}\n",
    )

    payload = validate.check_app("demo", gate="database")
    result = payload["result"]

    assert payload["ok"] is True
    assert result["status"] == "eol"
    assert result["databases"][0]["engine"] == "mysql"
    assert result["databases"][0]["current"] == "8.0"
    assert result["databases"][0]["eol"] == "2026-04-30"


def test_database_gate_accepts_alive_lts(repo_fixture, app_factory):
    (repo_fixture / "metadata" / "db-lifecycle.json").write_text(
        json.dumps({
            "version": 1,
            "engines": {
                "mysql": {"tracks": [{"version": "8.4", "track": "lts", "eol": "2032-04-30"}]}
            },
        }),
        encoding="utf-8",
    )
    app_factory(
        "demo",
        env="W9_DB_VERSION=8.4\n",
        compose="services:\n  db:\n    image: mysql:${W9_DB_VERSION}\n",
    )

    payload = validate.check_app("demo", gate="database")

    assert payload["ok"] is True
    assert payload["result"]["status"] == "ok"


def test_policy_requires_help_init_for_runtime_credentials(repo_fixture, app_factory):
    missing = app_factory(
        "missing-init",
        env="W9_ID=missing\n",
        compose="services: {}\n",
        variables={
            "credentials": {
                "token": {"source": "container-log", "match": "regex", "pattern": "Token: (\\S+)", "group": 1}
            }
        },
    )
    result = validate._policy_result(missing)
    assert result["ok"] is False
    assert result["help_init_ok"] is False
    assert result["runtime_credential_fields"] == ["token"]

    ok_app = app_factory(
        "has-init",
        env="W9_ID=ok\n",
        compose="services: {}\n",
        variables={
            "credentials": {"token": {"source": "container-log", "pattern": "Token"}},
            "help": {"init": "Read the token from the container logs.", "login": "Paste it into the sign-in screen."},
        },
    )
    assert validate._policy_result(ok_app)["ok"] is True


def test_policy_rejects_unknown_help_keys(repo_fixture, app_factory):
    target = app_factory(
        "bad-help",
        env="W9_ID=bad\n",
        compose="services: {}\n",
        variables={"help": {"db": "ok", "setup": "not allowed"}},
    )
    result = validate._policy_result(target)
    assert result["ok"] is False
    assert result["unknown_help_keys"] == ["setup"]
