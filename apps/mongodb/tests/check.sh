#!/usr/bin/env bash
set -euo pipefail

port=$(python3 -c 'import sys; from urllib.parse import urlsplit; print(urlsplit(sys.argv[1]).port or 27017)' "${BASE_URL:?BASE_URL is required}")
mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=mongo --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 27017/tcp | grep -Eq ":${port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one MongoDB container publishing port ${port}" >&2
  exit 1
fi
container=${containers[0]}
user="${MONGO_INITDB_ROOT_USERNAME:?MONGO_INITDB_ROOT_USERNAME is required}"
password="${MONGO_INITDB_ROOT_PASSWORD:?MONGO_INITDB_ROOT_PASSWORD is required}"

deadline=$((SECONDS + 180))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  result="$(docker exec "${container}" mongosh --quiet --username "${user}" --password "${password}" --authenticationDatabase admin --eval 'db.runCommand({ ping: 1 }).ok' 2>/dev/null || true)"
  if [ "${result}" = "1" ]; then
    echo "MongoDB accepted an authenticated local ping"
    exit 0
  fi
  sleep 5
done

echo "MongoDB did not accept an authenticated ping before timeout" >&2
exit 1
