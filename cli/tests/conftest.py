from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from libs import repo


@pytest.fixture(autouse=True)
def clear_repo_root_cache():
    repo.repo_root.cache_clear()
    yield
    repo.repo_root.cache_clear()


@pytest.fixture
def repo_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for marker in ("apps", "metadata", "archive/apps"):
        (tmp_path / marker).mkdir(parents=True, exist_ok=True)
    (tmp_path / "metadata" / "maintenance.yaml").write_text(
        yaml.safe_dump(
            {
                "defaults": {"status": "active", "cadence": "monthly", "update_policy": "patch-minor"},
                "cadence": {},
                "update_policy": {},
                "lifecycle": {"frozen": []},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (tmp_path / "metadata" / "archive.yaml").write_text(
        yaml.safe_dump(
            {
                "defaults": {"archive_reason": "owner-retired", "contentful": {"action": "archive", "production": False}},
                "apps": [],
                "overrides": {},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    for name in (
        "variables.schema.json",
        "database-types.json",
        "secret-rules.json",
        "access-types.json",
    ):
        shutil.copy2(Path(__file__).resolve().parents[2] / "metadata" / name, tmp_path / "metadata" / name)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def app_factory(repo_fixture: Path):
    def create_app(
        name: str,
        *,
        env: str = "W9_ID=demo\n",
        compose: str = "services: {}\n",
        variables: dict | None = None,
        readme: str = "# README\n",
        archived: bool = False,
        declare_access: bool = True,
    ) -> Path:
        root = repo_fixture / ("archive/apps" if archived else "apps") / name
        root.mkdir(parents=True, exist_ok=True)
        (root / ".env").write_text(env, encoding="utf-8")
        (root / "docker-compose.yml").write_text(compose, encoding="utf-8")
        if variables is None:
            variables = {
                "name": name,
                "trademark": name.title(),
                "release": True,
                "upstream": {"image": "https://hub.docker.com/_/example/tags"},
                "edition": [{"dist": "community", "version": ["1.0"]}],
            }
        if declare_access:
            variables.setdefault("access", [])
        (root / "variables.json").write_text(json.dumps(variables, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (root / "README.md").write_text(readme, encoding="utf-8")
        (root / "CHANGELOG.md").write_text("# CHANGELOG\n", encoding="utf-8")
        return root

    return create_app


@pytest.fixture
def v3_app_factory(app_factory):
    def create_app(name: str, *, archived: bool = False):
        return app_factory(name, archived=archived, declare_access=False, env="",
                           compose=f"services:\n  {name}:\n    image: example/{name}:1.0\n    ports: ['9001:80']\n",
                           variables={"name": name, "trademark": name.title(), "release": True,
                                      "upstream": {"image": f"https://hub.docker.com/r/example/{name}/tags"},
                                      "edition": [{"dist": "community", "version": ["1.0"]}],
                                      "requirements": {"cpu": 1, "memory": 1, "disk": 1},
                                      "services": {name: {"scope": "public", "ports": [
                                        {"port": 80, "public": True, "usage": "web-access", "endpoints": [{"roles": ["web"], "scheme": "http", "path": "/"}]},
                                      ]}}})
    return create_app
