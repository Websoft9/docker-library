#!/usr/bin/env bash
set -euo pipefail

if [ "${W9_TARGET:-local}" != remote ]; then
  cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
fi
container="$(docker compose ps -q sqlserver)"
: "${container:?SQL Server Compose service is not running}"
tool=""

for candidate in /opt/mssql-tools18/bin/sqlcmd /opt/mssql-tools/bin/sqlcmd; do
  if docker exec "${container}" test -x "${candidate}" >/dev/null 2>&1; then
    tool="${candidate}"
    break
  fi
done

if [ -z "${tool}" ]; then
  echo "sqlcmd not found in ${container}" >&2
  exit 1
fi

deadline=$((SECONDS + 180))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  if docker exec "${container}" sh -ec '
    export SQLCMDPASSWORD="${MSSQL_SA_PASSWORD:?MSSQL_SA_PASSWORD is required}"
    tool="$1"
    "$tool" -S localhost -U sa -Q "SELECT @@VERSION;" -C ||
      "$tool" -S localhost -U sa -Q "SELECT @@VERSION;"
  ' sh "${tool}" >/dev/null 2>&1; then
    echo "SQL Server accepted a local sqlcmd query"
    exit 0
  fi
  sleep 5
done

echo "sqlcmd query did not succeed before timeout" >&2
exit 1
