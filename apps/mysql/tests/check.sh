#!/usr/bin/env bash
set -euo pipefail

if [ "${W9_TARGET:-local}" != remote ]; then
  cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
fi
container="$(docker compose ps -q mysql)"
: "${container:?MySQL Compose service is not running}"

deadline=$((SECONDS + 180))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  result="$(docker exec "${container}" sh -ec '
    export MYSQL_PWD="${MYSQL_ROOT_PASSWORD:?MYSQL_ROOT_PASSWORD is required}"
    mysql --user=root --batch --skip-column-names --execute="SELECT 1"
  ' 2>/dev/null || true)"
  if [ "${result}" = "1" ]; then
    echo "MySQL accepted an authenticated SQL query"
    exit 0
  fi
  sleep 5
done

echo "MySQL did not accept an authenticated SQL query before timeout" >&2
exit 1
