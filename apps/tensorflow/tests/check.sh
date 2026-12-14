#!/usr/bin/env bash
set -euo pipefail

port=$(python3 -c 'import sys; from urllib.parse import urlsplit; url=urlsplit(sys.argv[1]); print(url.port or (443 if url.scheme == "https" else 80))' "${BASE_URL:?BASE_URL is required}")
mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=tensorflow --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 8888/tcp 2>/dev/null | grep -Eq ":${port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one TensorFlow container publishing port ${port}" >&2
  exit 1
fi

docker exec "${containers[0]}" python -c 'from urllib.request import urlopen; assert urlopen("http://127.0.0.1:6006/", timeout=5).status == 200'
echo "TensorBoard is reachable inside the TensorFlow container"
