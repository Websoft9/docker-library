#!/usr/bin/env bash
set -eu

if [ "${W9_TARGET:-local}" != remote ] && [ ! -f .libs-instance.json ]; then
  cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
fi

container="$(docker compose ps -q oracle)"
: "${container:?Oracle Enterprise Compose service is not running}"

deadline=$((SECONDS + 900))
while [ "$SECONDS" -lt "$deadline" ]; do
  if result="$(docker exec -i "$container" sqlplus -s / as sysdba 2>/dev/null <<'SQL'
whenever sqlerror exit failure
set heading off feedback off pagesize 0
select 'ORACLE_PDB_READY' from v$pdbs where open_mode = 'READ WRITE';
exit success
SQL
)" && grep -q '^ORACLE_PDB_READY[[:space:]]*$' <<<"$result"; then
    printf '%s\n' 'Oracle Enterprise has a read-write pluggable database.'
    exit 0
  fi
  sleep 10
done

printf '%s\n' 'Oracle Enterprise SQL did not become ready before timeout.' >&2
exit 1