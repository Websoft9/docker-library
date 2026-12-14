#!/usr/bin/env bash
# Elasticsearch first boot can take over a minute, and custom cases are not
# auto-retried by the harness, so poll the cluster health endpoint here.
set -u

base="${BASE_URL:-https://localhost:9200}"
pass="${ELASTIC_PASSWORD:?Missing Elasticsearch password}"

code=""
for _ in $(seq 1 30); do
  code="$(curl -k -s --max-time 2 -o /dev/null -w '%{http_code}' -u "elastic:${pass}" "${base}/_cluster/health" 2>/dev/null || true)"
  if [ "${code}" = "200" ]; then
    echo "elasticsearch cluster health ok"
    exit 0
  fi
  sleep 5
done

echo "elasticsearch cluster health returned HTTP ${code}" >&2
exit 1
