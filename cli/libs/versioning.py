from __future__ import annotations

import re

from packaging import version


VARIANT_SUFFIX_RE = re.compile(
    r"^v?(\d+(?:\.\d+)*)(?:[-_]?(rc|alpha|beta|dev|pre|preview|canary|nightly|snapshot|insider)[.-]?(\d+)?)?(?:[-_].*)?$",
    re.IGNORECASE,
)
PREFIXED_VERSION_RE = re.compile(r"^([a-z][a-z_/-]*?)(?:v)?(\d+(?:\.\d+)*)(.*)$", re.IGNORECASE)

NON_STABLE_CHANNELS = {"canary", "nightly", "snapshot", "preview", "insider"}
UNSTABLE_TOKENS = ("rc", "alpha", "beta", "dev", "pre", "preview", "canary", "nightly", "snapshot", "insider")
EXACT_PATCH_RE = re.compile(r"v?([0-9]+)\.([0-9]+)\.([0-9]+)")
DATE_BUILD_SUFFIX_RE = re.compile(r"[-_.](?:19|20)\d{6}(?=$|[-_.])")
TAG_PARTS_RE = re.compile(r"^(?P<prefix>.*?)(?P<version>\d+(?:\.\d+)*)(?P<tail>(?:[-_.].*)?)$")
HEX_COMMIT_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
FLOATING_TAG_NAMES = frozenset({
    "latest", "main", "master", "stable", "edge", "beta", "nightly",
    "nightly-debian", "nightly-pc",
})
FLOATING_TAG_PREFIXES = ("latest-", "nightly-")


def is_floating_tag(name: str) -> bool:
    lowered = name.strip().lower()
    return lowered in FLOATING_TAG_NAMES or lowered.startswith(FLOATING_TAG_PREFIXES)


def _tag_prefix_parts(name: str):
    if is_floating_tag(name):
        return None
    match = TAG_PARTS_RE.match(name)
    if not match:
        return None
    prefix = match.group("prefix")
    if prefix.endswith(("v", "V")):
        prefix = prefix[:-1]
    if prefix and not prefix.endswith(("-", "_", "/")):
        return None
    remainder = name[len(prefix):]
    if HEX_COMMIT_RE.fullmatch(remainder):
        return None
    version_text = match.group("version")
    if "." not in version_text and len(version_text) >= 5:
        return None
    return prefix, version_text, match.group("tail") or ""


def tag_prefix(name: str) -> str:
    parts = _tag_prefix_parts(name)
    return parts[0] if parts else ""


def infer_tag_prefix(tags: list, series: str = "") -> str:
    """Infer a shared non-version prefix such as ``dsh-`` or ``self-hosted/``."""
    if series:
        return series
    counts: dict[str, int] = {}
    total = 0
    for tag in tags:
        if isinstance(tag, dict):
            name = tag.get("name") or tag.get("version")
        else:
            name = tag
        if not isinstance(name, str) or not name:
            continue
        parts = _tag_prefix_parts(name)
        if not parts:
            continue
        total += 1
        counts[parts[0]] = counts.get(parts[0], 0) + 1
    if not counts:
        return ""
    prefix, count = max(counts.items(), key=lambda item: item[1])
    if prefix and count >= 2 and count / total > 0.8:
        return prefix
    return ""


def is_date_build_tag(name: str) -> bool:
    return bool(DATE_BUILD_SUFFIX_RE.search(name))


def display_version(name: str) -> str:
    """Return the upstream-facing version part while keeping the raw tag separate."""
    parts = _tag_prefix_parts(name)
    if not parts:
        return name
    prefix, _version, _tail = parts
    display = name[len(prefix):]
    if display[:1] in {"v", "V"} and display[1:2].isdigit():
        display = display[1:]
    return DATE_BUILD_SUFFIX_RE.sub("", display)


def _numeric_parts(normalized: str) -> tuple[int, ...] | None:
    match = re.match(r"^v?(\d+(?:\.\d+)*)", normalized)
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def is_exact_patch_upgrade(current: str, target: str) -> bool:
    previous, candidate = EXACT_PATCH_RE.fullmatch(current), EXACT_PATCH_RE.fullmatch(target)
    return bool(previous and candidate and previous.groups()[:2] == candidate.groups()[:2]
                and int(candidate[3]) > int(previous[3]) and current.startswith("v") == target.startswith("v"))


def patch_fix_reason(notes: str) -> str | None:
    fence = None
    for line in notes.splitlines():
        if marker := re.match(r"^\s*(`{3,}|~{3,})", line):
            if fence is None:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = None
            continue
        if fence or line.lstrip().startswith(">"):
            continue
        statement = re.sub(r"^[\s>*+\-]+", "", line)
        if re.match(r"(?:security:\s*)?(?:fix(?:ed|es)?|address(?:ed|es)?|patch(?:ed|es)?)\s+"
                    r"(?:\[)?CVE-[0-9]{4}-[0-9]{4,}\b", statement, re.I):
            return "Security fix identified in the upstream release notes"
        if re.match(r"fix(?:ed|es)?\s+(?:(?:a|the)\s+)?(?:data loss|(?:container|server) startup (?:failure|regression))\b",
                    statement, re.I):
            return "Data loss or startup fix identified in the upstream release notes"
    return None


def normalize_tag(name: str, reference: str | None = None) -> str:
    """Return the comparable version part of an image or release tag.

    Handles common official-image variants such as ``11.4-apache``,
    ``7.1-fpm``, ``11-alpine``, ``9.0-cli-ls84`` and
    ``11.4.11-php8.3-apache``. For prefixed numeric tags, ``reference``
    establishes the prefix (for example ``pg18-trixie`` or ``stable-11248``)
    so unrelated numbers in image labels are not mistaken for versions.
    """
    normalized = DATE_BUILD_SUFFIX_RE.sub("", name)
    normalized = re.sub(r"-ls\d+$", "", normalized)
    # Metabase publishes release trains with an ``.x`` patch placeholder,
    # such as ``v0.64.1.x``. Treat it as the numeric release for comparison.
    normalized = re.sub(r"\.x$", "", normalized, flags=re.IGNORECASE)
    if normalized.endswith("-cli"):
        normalized = normalized[:-4]
    try:
        version.parse(normalized)
        return normalized
    except version.InvalidVersion:
        match = VARIANT_SUFFIX_RE.match(normalized)
        if not match and reference:
            reference_match = PREFIXED_VERSION_RE.match(reference)
            if reference_match:
                prefix = reference_match.group(1)
                if normalized.lower().startswith(prefix.lower()):
                    match = VARIANT_SUFFIX_RE.match(normalized[len(prefix):])
        if not match:
            return normalized
        base = match.group(1)
        prerelease = match.group(2)
        number = match.group(3)
        if prerelease:
            if prerelease.lower() in NON_STABLE_CHANNELS:
                return f"{base}.dev{number or '0'}"
            return f"{base}-{prerelease}{number or ''}"
        lowered = normalized.lower()
        if any(
            re.search(rf"(?:^|[._-]){re.escape(token)}(?:[._-]|$)", lowered)
            for token in UNSTABLE_TOKENS
        ):
            return f"{base}.dev0"
        return base


def get_current_versions(edition: list[dict], dist: str = "community"):
    valid_versions = []
    all_versions = []

    for ed in edition:
        if ed.get("dist") != dist:
            continue
        for current in ed.get("version", []):
            all_versions.append(current)
            if str(current).lower() == "latest":
                valid_versions.append("latest")
                continue
            try:
                valid_versions.append(version.parse(normalize_tag(str(current), str(current))))
            except version.InvalidVersion:
                continue

    return valid_versions, all_versions


def _variant_tokens(name: str) -> set[str]:
    if name.lower() == "latest":
        return set()
    tail = re.sub(r"(?<!\d)v?\d+(?:\.\d+)*(?:\.x)?", "", name.lower())
    tail = re.sub(r"(?<=[-_])ls\d+(?=$|[-_])", "", tail)
    return {token for token in re.split(r"[-_.]", tail) if token and not token.isdigit()}


def _tag_version(name: str, reference: str | None = None) -> version.Version:
    if name.lower() == "latest":
        return version.Version("0")
    return version.parse(normalize_tag(name, reference))


def same_minor(name: str, current_version: str) -> bool:
    current = _tag_version(current_version, current_version)
    prefix = tag_prefix(name)
    reference = f"{prefix}0.0" if prefix else current_version
    try:
        candidate = _tag_version(name, reference)
    except version.InvalidVersion:
        return False
    return len(current.release) >= 2 and candidate.release[:2] == current.release[:2]


def variant_score(name: str, current_version: str) -> tuple:
    """Rank variant continuity before version freshness (lower is better)."""
    preferred = _variant_tokens(current_version)
    tokens = _variant_tokens(name)
    # Exact suffix tokens, then partial overlap, then unrelated variants.
    if tokens == preferred:
        return (0, 0, 0)
    shared = len(tokens & preferred)
    return (1 if shared else 2, -shared, len(tokens - preferred))


def prefer_tag_variants(candidates: list, current_version: str, name=lambda item: item[1]) -> list:
    if not candidates:
        return []
    best = min(variant_score(name(item), current_version) for item in candidates)
    return [item for item in candidates if variant_score(name(item), current_version) == best]


def _prefer_variant(tags: list[dict], candidates: list[tuple], current_version: str) -> tuple:
    preferred = _variant_tokens(current_version)
    if not preferred:
        return min(candidates, key=lambda item: (
            item[1].startswith("v") != current_version.startswith("v"),
            len(item[1].split("-")), len(item[1]), item[1],
        ))

    def score(item):
        _version_value, tag_name, _last_updated = item
        tokens = _variant_tokens(tag_name)
        shared = len(tokens & preferred)
        extra = len(tokens - preferred)
        return (-shared, extra)

    best_score = min(score(item) for item in candidates)
    best_group = [item for item in candidates if score(item) == best_score]
    return max(best_group, key=lambda item: (item[2], -len(item[1]), item[1]))


def _tag_reference(tags: list[dict], current_version: str) -> str:
    prefix = infer_tag_prefix(tags)
    if prefix and not current_version.lower().startswith(prefix.lower()):
        return f"{prefix}0.0"
    return current_version


def find_latest_version(tags: list[dict], current_version: str) -> dict | None:
    reference = _tag_reference(tags, current_version)
    current_ver = _tag_version(current_version, current_version)
    allow_prerelease = current_ver.is_prerelease or current_ver.is_devrelease
    candidates = []

    for tag in tags:
        tag_name = tag["name"]
        if is_floating_tag(tag_name):
            continue
        try:
            tag_ver = _tag_version(tag_name, reference)
        except version.InvalidVersion:
            continue

        if (tag_ver.is_prerelease or tag_ver.is_devrelease) and not allow_prerelease:
            continue

        if tag_ver <= current_ver:
            continue

        candidates.append((tag_ver, tag_name, tag["last_updated"]))

    pool = prefer_tag_variants(candidates, current_version)
    if not pool:
        return None

    best_version = max(item[0] for item in pool)
    same_version = [item for item in pool if item[0] == best_version]
    best = _prefer_variant(tags, same_version, current_version)
    return {
        "version": best[1],
        "last_updated": best[2],
    }


def preferred_alias_tag(selected_tag: str, candidates: list[str]) -> str | None:
    """Return an upstream two-part alias for the same variant, if available."""
    prefix = tag_prefix(selected_tag)
    reference = f"{prefix}0.0" if prefix else selected_tag
    try:
        normalized = normalize_tag(selected_tag, reference)
    except version.InvalidVersion:
        return None
    parts = _numeric_parts(normalized)
    if not parts or len(parts) <= 2:
        return None
    variants = _variant_tokens(selected_tag)
    for name in candidates:
        if name == selected_tag:
            continue
        try:
            candidate_parts = _numeric_parts(normalize_tag(name, reference))
        except version.InvalidVersion:
            continue
        if candidate_parts and len(candidate_parts) == 2 and candidate_parts == parts[:2]:
            if _variant_tokens(name) == variants:
                return name
    return None


def select_candidates(tags: list[dict], current_version: str, limit: int = 1) -> dict | None:
    """Keep the old single-candidate API, optionally attaching ranked alternatives."""
    remaining = list(tags)
    selected = []
    count = max(1, min(limit, 3))
    for _ in range(count):
        candidate = find_latest_version(remaining, current_version)
        if candidate is None:
            break
        selected.append(candidate)
        remaining = [tag for tag in remaining if tag["name"] != candidate["version"]]
    if not selected:
        return None
    result = dict(selected[0])
    if count > 1:
        lines = {same_minor(item["version"], current_version) for item in selected}
        if len(lines) == 1:
            other = find_latest_version(
                [tag for tag in remaining if same_minor(tag["name"], current_version) not in lines],
                current_version,
            )
            if other:
                selected = selected[:count - 1] + [other]
        result["candidates"] = selected
    return result


def update_status(current_version: str, candidate: dict | None) -> str:
    """Classify a candidate without assuming that a floating tag covers it."""
    if not candidate:
        return "up-to-date"

    if current_version.lower() == "latest":
        return "update-available"

    candidate_tag = str(candidate.get("version", ""))
    current_prefix = tag_prefix(current_version)
    candidate_prefix = tag_prefix(candidate_tag)
    current_reference = f"{current_prefix}0.0" if current_prefix else current_version
    current = _tag_version(current_version, current_reference)
    latest_reference = f"{candidate_prefix}0.0" if candidate_prefix else current_reference
    latest = _tag_version(candidate_tag, latest_reference)
    if latest <= current:
        return "up-to-date"
    return "update-available"


def plan_version_actions(configured: list[str], lines: list[dict]) -> list[dict]:
    """Compare delivered options with normalized upstream maintenance lines."""
    actions = []
    for line in lines:
        name = line["line"]
        current = [tag for tag in configured if tag == name or (
            tag.startswith(f"{name}.") and tag.removeprefix(f"{name}.").isascii()
            and tag.removeprefix(f"{name}.").isdecimal()
        )]
        evidence = {"line": name, "source": line["source"]}
        if line["supported"] is False:
            actions.extend({
                **evidence, "action": "remove-option", "current": tag,
                **({"blocked_by": "default-replacement-required"} if tag == configured[0] else {}),
            } for tag in current)
        elif line["supported"] is True:
            if not current:
                actions.append({**evidence, "action": "add-option", "target": line["alias"]})
            else:
                actions.extend({**evidence, "action": "upgrade-line", "current": tag, "target": line["latest"]}
                               for tag in current if tag != name and version.Version(tag) < version.Version(line["latest"]))
    return actions
