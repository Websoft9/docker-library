import json
import re
from pathlib import Path


_DIST = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def _read_manifest(path: Path) -> dict:
    metadata = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return metadata


def distribution_packages(root: Path) -> dict[str, Path]:
    if (root / "docker-compose.yml").is_file():
        return {}
    metadata = _read_manifest(root / "variables.json")
    editions = metadata.get("edition")
    if not isinstance(editions, list) or not editions:
        return {}
    if len(editions) == 1:
        dist = editions[0].get("dist") if isinstance(editions[0], dict) else None
        if not isinstance(dist, str) or not _DIST.fullmatch(dist) or not (root / dist).exists():
            return {}
    if metadata.get("name") != root.name or {"access", "services", "versionServices", "versionDirs"} & metadata.keys():
        raise ValueError(f"Invalid root distribution index for {root.name}")
    packages = {}
    for edition in editions:
        if not isinstance(edition, dict):
            raise ValueError(f"Invalid distribution entry for {root.name}")
        dist = edition.get("dist")
        versions = edition.get("version")
        if (edition.keys() != {"dist", "version"} or not isinstance(dist, str) or not _DIST.fullmatch(dist) or dist in packages
            or not isinstance(versions, list) or not versions
            or any(not isinstance(option, str) or not _VERSION.fullmatch(option) for option in versions)
            or len(set(versions)) != len(versions)):
            raise ValueError(f"Invalid distribution entry for {root.name}: {edition!r}")
        child = root / dist
        if child.is_symlink() or not all((child / name).is_file() and not (child / name).is_symlink()
                                        for name in ("variables.json", "docker-compose.yml", ".env")):
            raise ValueError(f"Incomplete distribution package: {root.name}/{dist}")
        package = _read_manifest(child / "variables.json")
        if package.get("name") != root.name or package.get("edition") != [edition]:
            raise ValueError(f"Distribution index does not match {root.name}/{dist}")
        if package.get("release") is True and (package.get("requirements") or {}).get("cpu") == "unverified":
            raise ValueError(f"Cannot publish {root.name}/{dist} with an unverified CPU requirement")
        packages[dist] = child
    return packages


def resolve_package(root: Path, dist: str | None = None) -> Path:
    packages = distribution_packages(root)
    if not packages:
        if dist is not None:
            manifest = _read_manifest(root / "variables.json")
            if dist not in {edition.get("dist") for edition in manifest.get("edition", [])}:
                raise ValueError(f"Unsupported distribution {dist!r} for {root.name}")
        return root
    if dist is None and len(packages) == 1:
        return next(iter(packages.values()))
    if dist not in packages:
        raise ValueError(f"Select a distribution with --dist; allowed: {', '.join(packages)}")
    return packages[dist]


def package_app_name(target: Path) -> str:
    parent = target.parent
    if (parent / "variables.json").is_file() and not (parent / "docker-compose.yml").is_file():
        if target in distribution_packages(parent).values():
            return parent.name
    return target.name


def require_instance_version(target: Path, version: str | None) -> None:
    if version is not None:
        return
    metadata = _read_manifest(target / "variables.json")
    versions = [str(option) for edition in metadata.get("edition", []) for option in edition.get("version", [])]
    if len(versions) > 1:
        raise ValueError(f"Select a version with --version; allowed: {versions}")