#!/usr/bin/env bash
set -euo pipefail

port=$(python3 -c 'import sys; from urllib.parse import urlsplit; url=urlsplit(sys.argv[1]); print(url.port or (443 if url.scheme == "https" else 80))' "${BASE_URL:?BASE_URL is required}")
mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=grafana --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 3000/tcp 2>/dev/null | grep -Eq ":${port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one Grafana container publishing port ${port}" >&2
  exit 1
fi
container=${containers[0]}
stale_plugin="/var/lib/grafana/plugins/grafana-simple-json-datasource"

if docker exec "$container" test -d "$stale_plugin"; then
  echo "Unsupported stale plugin remains in the Grafana plugins volume: $stale_plugin" >&2
  echo "Remove that directory once before validating an existing instance." >&2
  exit 1
fi

started_at="$(docker inspect -f '{{.State.StartedAt}}' "$container")"
logs="$(docker logs --since "$started_at" "$container" 2>&1 || true)"

if grep -Eiq 'Plugin validation failed|angular plugins are not supported|Refusing to initialize plugin' <<<"$logs"; then
  echo "Grafana reported an unsupported plugin during this container startup." >&2
  grep -Ei 'Plugin validation failed|angular plugins are not supported|Refusing to initialize plugin' <<<"$logs" >&2
  exit 1
fi

echo "No unsupported plugin validation errors during the current startup."
