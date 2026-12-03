#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

deadline=$((SECONDS + 180))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  result="$(docker compose exec -T redis sh -ec 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli ping' 2>/dev/null || true)"
  if [ "${result}" = "PONG" ]; then
    echo "Redis accepted an authenticated local ping"
    exit 0
  fi
  sleep 5
done

echo "Redis did not accept an authenticated ping before timeout" >&2
exit 1
