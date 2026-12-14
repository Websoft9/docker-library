import json
from zipfile import ZipFile

import pytest
import yaml

from _helpers import REPO_ROOT


@pytest.fixture
def catalog_release(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "ci/scripts"))
    import appstore_catalog_publish as refresh
    import library_publish as publisher

    source = tmp_path / "source"
    source.mkdir()
    for name in publisher.CATALOG_FILE_NAMES:
        payload = [{"key": "example", "title": "Before"}] if name.startswith("product_") else []
        publisher.write_json(source / name, payload)
    baseline = tmp_path / "baseline"
    catalog = publisher.build_catalog_artifacts(
        baseline / "catalog", source, "before", {"example": [{"key": "community", "value": ["1.2"]}]},
    )
    archive = baseline / refresh.LIBRARY_ARCHIVE
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as package:
        package.writestr("library/apps/example/variables.json", json.dumps({
            "edition": [{"dist": "community", "version": ["1.2"]}],
        }))
    publisher.write_checksum_file(archive)
    library_version = "1234567890abcdef"
    library = {
        "channel": "release", "schemaVersion": "1", "datasetVersion": library_version,
        "fullPackage": "full/latest.zip", "checksum": {"fullPackage": "full/latest.zip.sha256"},
    }
    contracts = publisher.load_contracts()
    contracts["library"]["schemaVersion"] = library["schemaVersion"]
    root = publisher.build_appstore_manifest(
        publisher._hash_content(json.dumps(contracts, sort_keys=True), catalog["datasetVersion"], library_version),
        "release", "before", catalog["datasetVersion"], library_version,
    )
    root["library"]["schemaVersion"] = library["schemaVersion"]
    for name, payload in ((refresh.ROOT_MANIFEST, root), (refresh.LIBRARY_MANIFEST, library)):
        path = baseline / name
        path.parent.mkdir(parents=True, exist_ok=True)
        publisher.write_json(path, payload)
        publisher.write_checksum_file(path)
    output = tmp_path / "out/appstore/release"
    return refresh, baseline, source, output, root


def test_refresh_changes_only_catalog_and_root(catalog_release):
    from appstore_upload import upload_plan

    refresh, baseline, source, output, previous_root = catalog_release
    (source / "product_en.json").write_text('[{"key":"example","title":"After","distribution":["wrong"]}]')
    assert refresh.build_catalog_refresh(baseline, source, output, "after")
    root = json.loads((output / refresh.ROOT_MANIFEST).read_text())
    catalog = json.loads((output / "catalog/manifest.json").read_text())
    product = json.loads((output / "catalog/product_en.json").read_text())[0]
    assert product == {
        "key": "example", "title": "After", "distribution": [{"key": "community", "value": ["1.2"]}],
    }
    assert root["catalog"]["datasetVersion"] == catalog["datasetVersion"]
    assert root["catalog"]["datasetVersion"] != previous_root["catalog"]["datasetVersion"]
    assert root["datasetVersion"] != previous_root["datasetVersion"]
    assert root["library"] == previous_root["library"]
    assert not (output / "library").exists()

    keys = [key.removeprefix("appstore/release/") for _, key, _ in upload_plan(
        output.parents[1], "release", catalog_only=True,
    )]
    assert set(keys[:-2]) == {
        str(path.relative_to(output)) for path in (output / "catalog").rglob("*") if path.is_file()
    }
    assert keys[-3:] == ["catalog/manifest.json", refresh.ROOT_MANIFEST + ".sha256", refresh.ROOT_MANIFEST]


def test_unchanged_content_does_not_stage_root(catalog_release):
    refresh, baseline, source, output, _ = catalog_release
    assert not refresh.build_catalog_refresh(baseline, source, output, "after")
    assert not (output / refresh.ROOT_MANIFEST).exists()


def test_refresh_rejects_corrupt_published_archive(catalog_release):
    refresh, baseline, source, output, _ = catalog_release
    (baseline / refresh.LIBRARY_ARCHIVE).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="mismatched published Appstore checksum: library/full/latest.zip"):
        refresh.build_catalog_refresh(baseline, source, output, "after")
    assert not output.exists()


def test_manual_catalog_workflow_shares_stable_publish_lock():
    path = REPO_ROOT / ".github/workflows/appstore-catalog-publish.yml"
    workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    job = workflow["jobs"]["publish"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["concurrency"] == {"group": "appstore-release", "cancel-in-progress": "false"}
    upload = next(step for step in job["steps"] if step.get("id") == "upload")
    assert upload["if"] == "steps.build.outputs.changed == 'true'"
    assert "--channel release --catalog-only" in upload["run"]
