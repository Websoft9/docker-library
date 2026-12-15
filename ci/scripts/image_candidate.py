#!/usr/bin/env python3
"""Reuse a published build-input candidate, never treating registry failures as misses."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path


def reuse_candidate(plan: dict) -> bool:
    repository = plan["w9_repo"]
    candidate = f"{repository}:{plan['context_tag']}"
    result = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", candidate, "--format", "{{.Manifest.Digest}}"],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        lowered = detail.lower()
        denied = any(word in lowered for word in ("denied", "unauthorized", "forbidden"))
        missing = any(word in lowered for word in ("manifest unknown", "no such manifest", "not found"))
        if missing and not denied:
            print(f"No matching candidate: {candidate}; building.")
            return False
        raise RuntimeError(f"Cannot inspect candidate {candidate}: {detail}")
    digest = result.stdout.strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"Invalid candidate digest: {digest}")
    print(f"Reusing {candidate} at {digest}")
    # Do not rewrite the identity tag; all commit/rolling aliases refer to the
    # exact manifest that was inspected, including its platform set.
    for tag in plan["tags"]:
        if tag != candidate:
            subprocess.run(
                ["docker", "buildx", "imagetools", "create", "--prefer-index=false", "--tag", tag,
                 f"{repository}@{digest}"], check=True, timeout=120,
            )
    return True


def verify_candidate(app: str, record: dict) -> str:
    import yaml
    from libs.appstore_sync import _stage_app_dir

    if record.get("app") != app:
        raise ValueError(f"Candidate application does not match {app}")
    tag, image, digest = (record.get(field) for field in ("tag", "image", "digest"))
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        raise ValueError(f"Invalid candidate tag for {app}")
    if not isinstance(image, str) or not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]*", image):
        raise ValueError(f"Invalid candidate repository for {app}")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"Invalid candidate digest for {app}")

    reference = f"{image}:{tag}"
    staged, cleanup = _stage_app_dir(app, tag)
    try:
        variables = json.loads((staged / "variables.json").read_text(encoding="utf-8"))
        compose = yaml.safe_load((staged / "docker-compose.yml").read_text(encoding="utf-8"))
        edition_images = {
            compose["services"][name].get("image")
            for name, spec in variables.get("services", {}).items()
            if (spec.get("image") or {}).get("tagFrom") == "edition"
        }
        if variables["edition"][0]["version"][0] != tag or edition_images != {reference}:
            raise ValueError(f"Candidate image does not match staged Compose for {app}")
    finally:
        if cleanup is not None:
            shutil.rmtree(cleanup)

    result = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", reference, "--format", "{{.Manifest.Digest}}"],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode or result.stdout.strip() != digest:
        raise ValueError(f"Registry digest could not be verified for candidate {reference}")
    return tag


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", type=Path)
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--app")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.verify is not None:
        if not args.app:
            parser.error("--verify requires --app")
        print(verify_candidate(args.app, json.loads(args.verify.read_text(encoding="utf-8"))))
        return
    if args.output is None:
        parser.error("--plan requires --output")
    reused = reuse_candidate(json.loads(args.plan.read_text(encoding="utf-8")))
    with args.output.open("a", encoding="utf-8") as output:
        output.write(f"reused={'true' if reused else 'false'}\n")


if __name__ == "__main__":
    main()
