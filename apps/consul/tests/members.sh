#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
members_output="$(docker compose exec -T consul-server consul members)"

if [[ -z "${members_output}" ]]; then
  echo "consul members returned empty output"
  exit 1
fi

if ! grep -Eq 'alive' <<<"${members_output}"; then
  echo "no alive consul member reported"
  exit 1
fi
