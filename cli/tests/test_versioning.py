from __future__ import annotations

from packaging import version
import pytest

from libs.versioning import (
    display_version, find_latest_version, get_current_versions, infer_tag_prefix, is_floating_tag,
    normalize_tag, plan_version_actions, preferred_alias_tag, select_candidates, tag_prefix, update_status,
)


@pytest.mark.parametrize("current,names,expected", [
    ("v0.64-lts", ["v0.65.2-lts", "v0.66", "v0.67-core"], "v0.65.2-lts"),
    ("v0.64-core", ["v0.65-core", "v0.66-lts", "v0.67"], "v0.65-core"),
    ("1.0-core-alpine", ["1.1-core-alpine", "2.0-core", "3.0"], "1.1-core-alpine"),
    ("1.0-core-alpine", ["1.1-core", "3.0"], "1.1-core"),
    ("1.0-lts", ["1.0-lts", "1.1", "1.2"], "1.2"),
    ("28.1", ["28.2", "29.0-rootless"], "28.2"),
    ("v1.0", ["1.1", "v1.1"], "v1.1"),
])
def test_candidate_prefers_current_variant_before_newest_version(current, names, expected):
    tags = [{"name": name, "last_updated": "2026-10-30"} for name in names]
    assert find_latest_version(tags, current)["version"] == expected


def test_candidate_list_is_ranked_unique_stable_and_capped():
    tags = [{"name": name, "last_updated": "2026-10-30"} for name in [
        "1.1-core-alpine", "1.1-core-alpine", "1.2-core", "1.3", "1.4-other", "2.0-rc1", "1.0-core-alpine",
    ]]
    result = select_candidates(tags, "1.0-core-alpine", limit=10)
    assert result["version"] == "1.1-core-alpine"
    assert [item["version"] for item in result["candidates"]] == ["1.1-core-alpine", "1.2-core", "1.3"]
    assert select_candidates([], "1.0", 3) is None


def test_normalize_tag_strips_ls_build_and_cli_suffixes():
    assert normalize_tag("9.0-cli-ls78") == "9.0"
    assert normalize_tag("8.1.2-cli-ls76") == "8.1.2"
    assert normalize_tag("8.1.2") == "8.1.2"
    assert normalize_tag("version-9.0-cli") == "version-9.0"


@pytest.mark.parametrize(
    "current,tags,expected",
    [
        ("pg18-trixie", ["pg18-trixie", "pg19-trixie", "pg19-alpine"], "pg19-trixie"),
        ("stable-11248", ["stable-11248", "stable-11526"], "stable-11526"),
    ],
)
def test_candidate_matching_supports_prefixed_numeric_tags(current, tags, expected):
    candidates = [{"name": tag, "last_updated": ""} for tag in tags]
    assert find_latest_version(candidates, current)["version"] == expected


def test_latest_current_channel_returns_latest_stable_target():
    tags = [
        {"name": "1.2.0-rc.1", "last_updated": ""},
        {"name": "1.2.0", "last_updated": ""},
        {"name": "1.1.0", "last_updated": ""},
    ]

    assert select_candidates(tags, "latest", limit=3)["version"] == "1.2.0"
    assert update_status("latest", {"version": "1.2.0"}) == "update-available"


def test_normalize_tag_strips_metabase_patch_placeholder():
    assert normalize_tag("v0.64.1.x") == "v0.64.1"
    assert normalize_tag("v0.64.x") == "v0.64"


def test_get_current_versions_accepts_ls_suffixed_tags():
    valid, all_versions = get_current_versions(
        [{"dist": "community", "version": ["9.0-cli-ls78", "latest"]}]
    )

    assert all_versions == ["9.0-cli-ls78", "latest"]
    assert valid == [version.parse("9.0"), "latest"]


def test_find_latest_version_compares_ls_suffixed_tags():
    tags = [
        {"name": "9.0-cli-ls78", "last_updated": "2026-02-01"},
        {"name": "9.0-cli-ls77", "last_updated": "2026-01-01"},
        {"name": "8.1.2", "last_updated": "2026-01-15"},
    ]

    assert find_latest_version(tags, "8.1.2-cli-ls76") == {
        "version": "9.0-cli-ls78",
        "last_updated": "2026-02-01",
    }
    assert find_latest_version(tags, "9.0-cli-ls78") is None


def test_get_current_versions_filters_non_community_and_invalid_versions():
    valid, all_versions = get_current_versions(
        [
            {"dist": "community", "version": ["1.2", "latest", "bad"]},
            {"dist": "enterprise", "version": ["9.9"]},
        ]
    )

    assert all_versions == ["1.2", "latest", "bad"]
    assert valid == [version.parse("1.2"), "latest"]


def test_find_latest_version_prefers_newer_patch_over_minor_alias():
    tags = [
        {"name": "1.2.9", "last_updated": "2026-01-01"},
        {"name": "1.3", "last_updated": "2026-01-02"},
        {"name": "1.3.4", "last_updated": "2026-01-03"},
    ]

    assert find_latest_version(tags, "1.2") == {
        "version": "1.3.4",
        "last_updated": "2026-01-03",
    }


def test_find_latest_version_filters_prereleases_and_older_versions():
    tags = [
        {"name": "1.2rc1", "last_updated": "2026-01-01"},
        {"name": "1.1.9", "last_updated": "2026-01-02"},
        {"name": "1.2", "last_updated": "2026-01-03"},
    ]

    assert find_latest_version(tags, "1.2") is None


def test_find_latest_version_uses_patch_candidates_when_no_minor_candidate_exists():
    tags = [
        {"name": "2.4.1", "last_updated": "2026-01-04"},
        {"name": "2.3.9", "last_updated": "2026-01-03"},
    ]

    assert find_latest_version(tags, "2.3") == {
        "version": "2.4.1",
        "last_updated": "2026-01-04",
    }


def test_update_status_does_not_assume_a_floating_tag_covers_a_patch():
    assert update_status("13.2", {"version": "13.2.4"}) == "update-available"


def test_plan_version_actions_separates_add_upgrade_and_removal():
    lines = [
        {"line": name, "alias": name, "latest": latest, "supported": supported, "source": "index"}
        for name, latest, supported in [("19", "19.0", True), ("18", "18.7", True), ("17", "17.12", True),
                                        ("16", "16.9", None), ("14", "14.25", False)]
    ]
    assert plan_version_actions(["14", "18", "17.1", "16", "latest"], lines) == [
        {"line": "19", "source": "index", "action": "add-option", "target": "19"},
        {"line": "17", "source": "index", "action": "upgrade-line", "current": "17.1", "target": "17.12"},
        {"line": "14", "source": "index", "action": "remove-option", "current": "14",
         "blocked_by": "default-replacement-required"},
    ]
    assert update_status("13.2", {"version": "13.3"}) == "update-available"
    assert update_status("13.2", None) == "up-to-date"


def test_normalize_tag_strips_image_variants_but_preserves_prereleases():
    from packaging import version as packaging_version

    assert normalize_tag("11.4-apache") == "11.4"
    assert normalize_tag("11.4.11-php8.3-apache") == "11.4.11"
    assert normalize_tag("7.1-fpm") == "7.1"
    assert normalize_tag("6-apache") == "6"
    assert normalize_tag("11-alpine") == "11"
    assert normalize_tag("12.0-rc") == "12.0-rc"
    assert normalize_tag("12.0-rc-php8.5-fpm-trixie") == "12.0-rc"
    assert normalize_tag("11.5.0-beta1-apache") == "11.5.0-beta1"
    assert normalize_tag("1.2rc1") == "1.2rc1"
    assert packaging_version.parse(normalize_tag("11.4-apache")) == packaging_version.parse("11.4")


def test_get_current_versions_accepts_image_variant_tags():
    valid, all_versions = get_current_versions(
        [{"dist": "community", "version": ["11.4-apache", "latest"]}]
    )

    assert all_versions == ["11.4-apache", "latest"]
    assert valid == [version.parse("11.4"), "latest"]


def test_normalize_tag_maps_unstable_channels_to_prereleases():
    assert version.parse(normalize_tag("2025.9.6-canary.903")).is_prerelease
    assert version.parse(normalize_tag("7.1.2-nightly")).is_prerelease
    assert version.parse(normalize_tag("1.4.0-snapshot")).is_prerelease
    assert version.parse(normalize_tag("2.0.0-preview.3")).is_prerelease


def test_find_latest_version_ignores_canary_tags():
    tags = [
        {"name": "0.27.4", "last_updated": "2026-09-01"},
        {"name": "2025.9.6-canary.903", "last_updated": "2026-10-20"},
    ]

    assert find_latest_version(tags, "0.27.4") is None


def test_stable_candidates_ignore_canary_tags():
    from libs.sources import _stable_candidates

    tags = [
        {"name": "0.27.4"},
        {"name": "2025.9.6-canary.903"},
        {"name": "0.28.0"},
    ]

    assert _stable_candidates(tags, "0.27.4") == ["0.28.0"]


def test_normalize_tag_treats_named_dev_and_release_channels_as_prereleases():
    assert version.parse(normalize_tag("v19.0.1-dev.gzdunek-updater.3")).is_prerelease
    assert version.parse(normalize_tag("v19.0.1-dev")).is_prerelease
    assert version.parse(normalize_tag("2.0.0-preview.3")).is_prerelease
    assert normalize_tag("11.4.11-php8.3-apache") == "11.4.11"


def test_date_build_suffix_is_not_ranked_as_a_release_version():
    tags = [{"name": name, "last_updated": ""} for name in ["22.6", "23.0-20261215", "23.0"]]

    assert normalize_tag("23.0-20261215") == "23.0"
    assert find_latest_version(tags, "22.6")["version"] == "23.0"


def test_date_only_tags_select_latest_build_and_hide_date_in_display():
    tags = [{"name": name, "last_updated": ""} for name in ["23.0-20261215", "23.1-20261216"]]

    selected = find_latest_version(tags, "22.6")
    assert selected["version"] == "23.1-20261216"
    assert display_version(selected["version"]) == "23.1"


def test_prefixed_prerelease_candidates_follow_current_prerelease_channel():
    tags = [{"name": name, "last_updated": ""} for name in ["dsh-v0.2.0-rc.1", "dsh-v0.3.0-rc.4"]]

    assert infer_tag_prefix(tags) == "dsh-"
    assert tag_prefix("dsh-v0.2.0-rc.1") == "dsh-"
    assert find_latest_version(tags, "0.1.7-rc.2")["version"] == "dsh-v0.3.0-rc.4"
    assert display_version("dsh-v0.3.0-rc.4") == "0.3.0-rc.4"


def test_stable_current_ignores_prerelease_candidates():
    tags = [{"name": name, "last_updated": ""} for name in ["dsh-v0.2.0-rc.1", "dsh-v0.3.0-rc.4"]]

    assert find_latest_version(tags, "0.1.7") is None


def test_floating_tags_are_ignored_during_candidate_selection():
    tags = [{"name": "main", "last_updated": ""}, {"name": "0.12", "last_updated": ""}]

    assert is_floating_tag("main") and is_floating_tag("latest")
    assert find_latest_version(tags, "0.11")["version"] == "0.12"


def test_alias_precision_keeps_exact_discovery_and_prefers_upstream_two_part_alias():
    tags = [
        {"name": "12.0-apache", "last_updated": "2026-01-01"},
        {"name": "12.0.0-apache", "last_updated": "2026-01-02"},
        {"name": "12.0.1-apache", "last_updated": "2026-01-03"},
    ]

    result = select_candidates(tags, "11.5-apache", limit=3)
    assert result["version"] == "12.0.1-apache"
    assert preferred_alias_tag(result["version"], [item["name"] for item in tags]) == "12.0-apache"
