from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from _helpers import REPO_ROOT, load_build_module


candidate = load_build_module("image_candidate_test", REPO_ROOT / "ci/scripts/image_candidate.py")


@pytest.mark.parametrize("tags", [
    ["example/app:dev-abc1234", "example/app:dev-src-123"],
    ["example/app:dev-abc1234", "example/app:dev-latest", "example/app:dev-src-123"],
])
def test_reuse_retags_exact_digest_without_building(monkeypatch, tags):
    calls = []
    digest = "sha256:" + "a" * 64

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout=digest, stderr="")

    monkeypatch.setattr(candidate.subprocess, "run", run)
    assert candidate.reuse_candidate({"w9_repo": "example/app", "context_tag": "dev-src-123", "tags": tags})
    assert all("build" not in call for call in calls)
    retags = calls[1:]
    assert len(retags) == len(tags) - 1
    assert all(call[-1] == f"example/app@{digest}" for call in retags)
    assert all("--prefer-index=false" in call for call in retags)


@pytest.mark.parametrize("detail,missing", [
    ("manifest unknown", True),
    ("unauthorized: repository not found", False),
    ("connection timed out", False),
])
def test_only_confirmed_missing_manifest_allows_rebuild(monkeypatch, detail, missing):
    monkeypatch.setattr(candidate.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout="", stderr=detail,
    ))
    plan = {"w9_repo": "example/app", "context_tag": "dev-src-123", "tags": []}
    if missing:
        assert candidate.reuse_candidate(plan) is False
    else:
        with pytest.raises(RuntimeError, match="Cannot inspect"):
            candidate.reuse_candidate(plan)


@pytest.mark.parametrize("override,registry,error", [
    ({}, "a", None),
    ({"app": "wrong"}, "a", "Candidate application"),
    ({"image": "example/different"}, "a", "does not match staged Compose"),
    ({"digest": "sha256:invalid"}, "a", "Invalid candidate digest"),
    ({}, "b", "Registry digest could not be verified"),
])
def test_verify_candidate_checks_staged_v3_package_and_registry(tmp_path, monkeypatch, override, registry, error):
    from libs import appstore_sync

    source = tmp_path / "apps" / "demo"
    source.mkdir(parents=True)
    (source / "variables.json").write_text(json.dumps({
        "edition": [{"version": ["2.0"]}],
        "services": {"web": {"image": {"tagFrom": "edition"}}, "database": {}},
    }))
    compose = "services:\n  web:\n    image: example/demo:2.0\n  database:\n    image: postgres:16\n"
    (source / "docker-compose.yml").write_text(compose)
    (source / ".libs-instance.json").write_text("{}")
    (source / "v3-instances").mkdir()
    (source / "v3-instances" / ".env").write_text("PASSWORD=instance-only\n")
    monkeypatch.setattr(appstore_sync, "repo_path", lambda *parts: tmp_path.joinpath(*parts))
    stage_app = appstore_sync._stage_app_dir

    def stage_checked(*args):
        staged, cleanup = stage_app(*args)
        assert not (staged / "v3-instances").exists()
        assert not (staged / ".libs-instance.json").exists()
        return staged, cleanup

    monkeypatch.setattr(appstore_sync, "_stage_app_dir", stage_checked)
    monkeypatch.setattr(candidate.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(
        returncode=0, stdout="sha256:" + registry * 64, stderr="",
    ))
    record = {"app": "demo", "image": "example/demo", "tag": "dev-abc1234", "digest": "sha256:" + "a" * 64} | override
    if error:
        with pytest.raises(ValueError, match=error):
            candidate.verify_candidate("demo", record)
    else:
        assert candidate.verify_candidate("demo", record) == "dev-abc1234"
    assert (source / "docker-compose.yml").read_text() == compose
