#!/usr/bin/env bash
set -euo pipefail

config_dir=/usr/share/wazuh-indexer/config/opensearch-security
target="$config_dir/internal_users.yml"
cp /wazuh-internal-users.yml "$target"

if [[ ${WAZUH_INIT_INDEXER_CREDENTIALS:-false} == true ]]; then
    data_dir=/var/lib/wazuh-indexer
    [[ -d "$data_dir" && -r "$data_dir" && -x "$data_dir" ]]
    existing_data=$(find "$data_dir" -mindepth 1 -maxdepth 1 -print -quit)
    if [[ -z $existing_data ]]; then
        tool_dir=/usr/share/wazuh-indexer/plugins/opensearch-security/tools
        export JAVA_HOME=/usr/share/wazuh-indexer/jdk
        admin_hash=$(bash "$tool_dir/hash.sh" -p "${INDEXER_PASSWORD:?}")
        dashboard_hash=$(bash "$tool_dir/hash.sh" -p "${DASHBOARD_PASSWORD:?}")
        bcrypt_pattern='^\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$'
        [[ $admin_hash =~ $bcrypt_pattern && $dashboard_hash =~ $bcrypt_pattern ]]
        temporary=$(mktemp "$config_dir/.internal_users.XXXXXX")
        trap 'rm -f "$temporary"' EXIT
        ADMIN_HASH="$admin_hash" DASHBOARD_HASH="$dashboard_hash" awk '
            /^[^[:space:]#]/ { account = $0 }
            /^[[:space:]]+hash:/ && account == "admin:" {
                $0 = "  hash: \"" ENVIRON["ADMIN_HASH"] "\""
                admin_count++
            }
            /^[[:space:]]+hash:/ && account == "kibanaserver:" {
                $0 = "  hash: \"" ENVIRON["DASHBOARD_HASH"] "\""
                dashboard_count++
            }
            { print }
            END { if (admin_count != 1 || dashboard_count != 1) exit 1 }
        ' /wazuh-internal-users.yml > "$temporary"
        mv -f "$temporary" "$target"
        trap - EXIT
    fi
fi

exec /entrypoint.sh "$@"