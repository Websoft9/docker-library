#!/bin/sh
set -eu

data_dir="${POCKETBASE_DIR:-/pb_data}"
http_port="${POCKETBASE_PORT:-8090}"

mkdir -p "${data_dir}"

if [ ! -f "${data_dir}/data.db" ] && [ -n "${POCKETBASE_ADMIN_EMAIL:-}" ] && [ -n "${POCKETBASE_ADMIN_PASSWORD:-}" ]; then
  /usr/local/bin/pocketbase superuser create "${POCKETBASE_ADMIN_EMAIL}" "${POCKETBASE_ADMIN_PASSWORD}" --dir="${data_dir}" || true
fi

exec /usr/local/bin/pocketbase serve --http="0.0.0.0:${http_port}" --dir="${data_dir}"
