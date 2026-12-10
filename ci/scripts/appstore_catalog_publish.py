#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

from library_publish import (
    _hash_content,
    build_catalog_artifacts,
    build_distribution_map_from_variables,
    load_contracts,
    load_json,
    sha256_file,
    write_checksum_file,
    write_json,
)


ROOT_MANIFEST = "manifests/appstore-manifest.json"
LIBRARY_MANIFEST = "library/manifest.json"
LIBRARY_ARCHIVE = "library/full/latest.zip"


def build_catalog_refresh(baseline: Path, source: Path, output: Path, generated_at: str) -> bool:
    for name in (ROOT_MANIFEST, LIBRARY_MANIFEST, LIBRARY_ARCHIVE):
        path = baseline / name
        checksum = path.with_suffix(path.suffix + ".sha256")
        expected = f"{sha256_file(path)}  {path.name}"
        if checksum.read_text(encoding="utf-8").rstrip("\n") != expected:
            raise ValueError(f"mismatched published Appstore checksum: {name}")

    root = load_json(baseline / ROOT_MANIFEST)
    library = load_json(baseline / LIBRARY_MANIFEST)
    contracts = load_contracts()
    if (
        root["channel"] != "release"
        or root["schemaVersion"] != contracts["schemaVersion"]
        or root["catalog"]["schemaVersion"] != contracts["catalog"]["schemaVersion"]
        or root["catalog"]["manifest"] != "catalog/manifest.json"
    ):
        raise ValueError("unsupported published Appstore root or catalog contract")
    if (
        root["library"]["manifest"] != LIBRARY_MANIFEST
        or library["channel"] != "release"
        or library["schemaVersion"] != root["library"]["schemaVersion"]
        or library["datasetVersion"] != root["library"]["datasetVersion"]
        or library["fullPackage"] != "full/latest.zip"
        or library["checksum"]["fullPackage"] != "full/latest.zip.sha256"
    ):
        raise ValueError("published Appstore root and library manifest disagree")

    # Use the published library contract, not the working tree's library schema.
    contracts["library"]["schemaVersion"] = library["schemaVersion"]
    library_version = library["datasetVersion"]
    old_catalog_version = root["catalog"]["datasetVersion"]
    contract_identity = json.dumps(contracts, sort_keys=True)
    if root["datasetVersion"] != _hash_content(contract_identity, old_catalog_version, library_version):
        raise ValueError("invalid published Appstore combination fingerprint")

    with ZipFile(baseline / LIBRARY_ARCHIVE) as archive:
        members = [
            (match.group(1), member)
            for member in archive.infolist()
            if (match := re.fullmatch(r"library/apps/([^/]+)/variables\.json", member.filename))
        ]
        if not members or len({app for app, _ in members}) != len(members):
            raise ValueError("missing or duplicate app variables in published library")
        distributions = build_distribution_map_from_variables(
            (app, json.loads(archive.read(member))) for app, member in members
        )

    catalog = build_catalog_artifacts(output / "catalog", source, generated_at, distributions)
    version = catalog["datasetVersion"]
    if version == old_catalog_version:
        return False
    root["catalog"]["datasetVersion"] = version
    root["datasetVersion"] = _hash_content(contract_identity, version, library_version)
    root["generatedAt"] = generated_at
    path = output / ROOT_MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, root)
    write_checksum_file(path)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a catalog-only update for the published release channel.")
    parser.add_argument("--baseline-dir", required=True, type=Path)
    parser.add_argument("--catalog-source-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    changed = build_catalog_refresh(
        args.baseline_dir, args.catalog_source_dir, args.output_dir / "appstore" / "release",
        datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    print("Catalog update built" if changed else "Catalog is unchanged; no publication needed")


if __name__ == "__main__":
    main()
