import json

import pytest
from typer.testing import CliRunner

from libs import app_acceptance, main


@pytest.fixture
def isolated_evidence(repo_fixture, app_factory):
    package = app_factory("demo", variables={"edition": [{"version": ["2.0"]}], "services": {}},
                          declare_access=False)
    prior = {"version": "2.0", "checks": {"database": {"status": "passed", "evidence": "historical write"}}}
    records = {"demo": prior, "other": prior}
    ledger = repo_fixture / "metadata" / "app-runtime-evidence.json"
    ledger.write_text(json.dumps(records))
    report_path = repo_fixture / "isolated.json"
    report = {"runtime": True, "results": [{
        "app": "demo", "version": "2.0", "package_revision": app_acceptance.package_checks.package_revision(package),
        "verification": {"static": "passed", "startup": "passed", "reachability": "not-verified", "core": "passed"},
        "checks": {"cleanup": True},
    }]}
    return package, ledger, records, report_path, report


def test_record_isolated_report_previews_then_preserves_history(isolated_evidence):
    _, ledger, records, report_path, report = isolated_evidence
    report_path.write_text(json.dumps(report))
    args = ["app-evidence-record", "--app", "demo", "--report", str(report_path)]
    original = ledger.read_bytes()

    preview = CliRunner().invoke(main.app, args)
    assert preview.exit_code == 0, preview.output
    proposed = json.loads(preview.output)
    assert proposed["applied"] is False and ledger.read_bytes() == original
    assert proposed["before"] == records["demo"]
    assert proposed["after"]["history"] == [records["demo"]]
    assert set(proposed["after"]["checks"]) == {"startup", "cleanup"}

    applied = CliRunner().invoke(main.app, [*args, "--apply"])
    assert applied.exit_code == 0, applied.output
    assert json.loads(applied.output)["applied"] is True
    assert json.loads(ledger.read_text()) == {**records, "demo": proposed["after"]}


@pytest.mark.parametrize("mismatch", ["app", "version", "revision", "static-report"])
def test_record_isolated_report_rejects_mismatch(isolated_evidence, mismatch):
    package, ledger, _, report_path, report = isolated_evidence
    row = report["results"][0]
    if mismatch == "app":
        row["app"] = "other"
    elif mismatch == "version":
        row["version"] = "1.0"
    elif mismatch == "revision":
        (package / "docker-compose.yml").write_text("services: {}\n# changed after smoke\n")
    else:
        report["runtime"] = False
    report_path.write_text(json.dumps(report))
    original = ledger.read_bytes()

    result = CliRunner().invoke(main.app, ["app-evidence-record", "--app", "demo", "--report", str(report_path), "--apply"])
    assert result.exit_code == 1, result.output
    assert json.loads(result.output)["ok"] is False
    assert ledger.read_bytes() == original


def test_record_isolated_failure_keeps_unchecked_dimensions(isolated_evidence):
    _, ledger, records, _, report = isolated_evidence
    row = report["results"][0]
    records["demo"] = {**records["demo"], "package_revision": row["package_revision"]}
    ledger.write_text(json.dumps(records))
    row["verification"]["startup"] = "failed"
    row["checks"]["cleanup"] = False
    row["error"] = "raw runtime details"

    result = app_acceptance.record_isolated_report("demo", report, apply=True)
    checks = result["after"]["checks"]
    assert set(checks) == {"database", "startup", "cleanup"}
    assert checks["database"] == records["demo"]["checks"]["database"]
    assert checks["startup"]["status"] == checks["cleanup"]["status"] == "failed"
    assert "raw runtime details" not in ledger.read_text()


def test_acceptance_separates_case_declarations_and_runtime(repo_fixture, app_factory, monkeypatch):
    metadata = {
        "edition": [{"version": ["2.0"]}],
        "services": {"web": {"ports": [{"public": True, "endpoints": [{"scheme": "https"}]}]}},
    }
    current = app_factory("current", variables=metadata, declare_access=False)
    updated = app_factory("updated", variables=metadata, declare_access=False)
    revised = app_factory("revised", variables=metadata, declare_access=False)
    historical = app_factory("historical", variables=metadata, declare_access=False)
    cases = current / "tests"
    cases.mkdir()
    (cases / "cases.yml").write_text("optional:\n  - id: login\n    type: web-access\n    level: core\n")
    evidence = {"startup": {"status": "passed", "evidence": "started"},
                "reachability": {"status": "failed", "evidence": "redirect loop"}}
    folder = repo_fixture / "metadata"
    revisions = {path.name: app_acceptance.package_checks.package_revision(path)
                 for path in (current, updated, revised, historical)}
    (folder / "app-runtime-evidence.json").write_text(json.dumps({
        "current": {"version": "2.0", "package_revision": revisions["current"], "checks": evidence},
        "updated": {"version": "1.0", "checks": evidence},
        "revised": {"version": "2.0", "package_revision": revisions["revised"], "checks": evidence},
        "historical": {"version": "2.0", "checks": evidence},
    }))
    (revised / "docker-compose.yml").write_text("services: {}\n# changed without changing the version\n")
    revisions["revised"] = app_acceptance.package_checks.package_revision(revised)
    monkeypatch.setattr(app_acceptance.package_checks, "verify", lambda apps: {
        "results": [{"app": name, "ok": True, "package_revision": revision} for name, revision in revisions.items()],
    })

    result = CliRunner().invoke(main.app, ["app-acceptance"])
    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["ok"] and report["app_count"] == 4
    rows = {entry["app"]: entry for entry in report["apps"]}
    assert rows["current"]["core_cases"] == ["login"]
    assert rows["current"]["dimensions"] == ["http"]
    assert rows["current"]["case_definitions"] == "passed"
    assert rows["current"]["runtime"]["core"]["status"] == "not-verified"
    assert rows["current"]["runtime"]["reachability"]["status"] == "failed"
    assert rows["updated"]["evidence_version"] == "1.0"
    assert rows["updated"]["runtime"]["startup"]["status"] == "not-verified"
    assert rows["current"]["evidence_match"] == "matched"
    assert rows["updated"]["evidence_match"] == "version-mismatch"
    for name, status in (("revised", "revision-mismatch"), ("historical", "historical-only")):
        assert rows[name]["evidence_match"] == status
        assert rows[name]["runtime"]["startup"]["status"] == "not-verified"
        assert rows[name]["historical_runtime"]["startup"]["status"] == "passed"


def test_acceptance_does_not_hide_packages_missing_static_results(repo_fixture, monkeypatch):
    (repo_fixture / "metadata" / "app-runtime-evidence.json").write_text("{}")
    (repo_fixture / "apps" / "incomplete").mkdir(parents=True)
    monkeypatch.setattr(app_acceptance.package_checks, "verify", lambda apps: {"results": []})

    report = app_acceptance.build_report()
    assert not report["ok"]
    assert report["app_count"] == 1
    assert report["apps"][0]["static"] == "failed"
    assert report["apps"][0]["runtime"]["startup"]["status"] == "not-verified"


def test_isolated_evidence_keeps_install_versions_separate(isolated_evidence):
    package, ledger, records, _, report = isolated_evidence
    manifest_path = package / "variables.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["edition"][0]["version"].append("3.0")
    manifest_path.write_text(json.dumps(manifest))
    row = report["results"][0]
    row["package_revision"] = app_acceptance.package_checks.package_revision(package)
    first = app_acceptance.record_isolated_report("demo", report, apply=True)
    row["version"] = "3.0"
    second = app_acceptance.record_isolated_report("demo", report, apply=True)
    assert json.loads(ledger.read_text()) == {**records, "demo:2.0": first["after"], "demo:3.0": second["after"]}