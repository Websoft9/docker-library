#!/usr/bin/env bash
set -euo pipefail

web_port=$(python3 -c 'import sys; from urllib.parse import urlsplit; url = urlsplit(sys.argv[1]); print(url.port or (443 if url.scheme == "https" else 80))' "${BASE_URL:?BASE_URL is required}")
mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=rethinkdb --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 8080/tcp | grep -Eq ":${web_port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one RethinkDB container publishing web port ${web_port}" >&2
  exit 1
fi
container=${containers[0]}
port=28015

deadline=$((SECONDS + 180))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  if docker exec "${container}" timeout 10 bash -c "exec 3<>/dev/tcp/127.0.0.1/${port}" 2>/dev/null; then
    echo "RethinkDB driver port accepted a connection"
    exit 0
  fi
  sleep 5
done

echo "RethinkDB driver port did not accept a connection before timeout" >&2
exit 1
