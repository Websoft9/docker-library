#!/usr/bin/env bash
set -euo pipefail

port="${BASE_URL##*:}"
port="${port%%/*}"
if [[ ! "$port" =~ ^[0-9]+$ ]]; then
  echo 'Pass --base-url with the published TimescaleDB TCP port' >&2
  exit 1
fi
mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=timescaledb --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 5432/tcp 2>/dev/null | grep -Eq ":${port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one TimescaleDB container publishing port ${port}" >&2
  exit 1
fi
container=${containers[0]}

for attempt in 1 2 3; do
  if docker exec "$container" sh -ec 'pg_isready -t 2 -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null; then
    break
  fi
  [[ "$attempt" != 3 ]] || exit 1
  sleep 8
done

fixture="w9_timescale_${BASHPID}_${RANDOM}"
docker exec -i "$container" sh -ec 'export PGPASSWORD="$POSTGRES_PASSWORD" PGCONNECT_TIMEOUT=2; psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At' <<SQL | grep -x fixture-ok >/dev/null
BEGIN;
CREATE TABLE ${fixture} (time timestamptz NOT NULL, value text);
SELECT create_hypertable('${fixture}', 'time');
INSERT INTO ${fixture} VALUES (now(), 'fixture-ok');
SELECT value FROM ${fixture};
ROLLBACK;
SQL
echo 'TimescaleDB authenticated, wrote and read a hypertable row, and rolled back the fixture'
