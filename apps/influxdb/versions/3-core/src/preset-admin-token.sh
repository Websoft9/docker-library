#!/bin/bash
set -euo pipefail

if [[ ! "${INFLUXDB3_ADMIN_TOKEN:-}" =~ ^apiv3_[A-Za-z0-9_-]+$ ]]; then
  echo "INFLUXDB3_ADMIN_TOKEN must start with apiv3_ and contain only token characters" >&2
  exit 1
fi

umask 077
token_dir=/tmp/influxdb3
token_file="${token_dir}/admin-token.json"
mkdir -p "${token_dir}"
chmod 700 "${token_dir}"
printf '{"token":"%s","name":"_admin","description":"Websoft9 managed admin token"}\n' \
  "${INFLUXDB3_ADMIN_TOKEN}" > "${token_file}"
chmod 600 "${token_file}"

exec /usr/bin/entrypoint.sh "$@"
