#!/usr/bin/env bash
set -euo pipefail

port="${BASE_URL##*:}"
port="${port%%/*}"
if [[ ! "$port" =~ ^[0-9]+$ ]]; then
  echo 'Pass --base-url with the published InfluxDB HTTP port' >&2
  exit 1
fi

mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=influxdb --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 2>/dev/null | grep -Eq ":${port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one InfluxDB container publishing port ${port}" >&2
  exit 1
fi
container="${containers[0]}"
base="http://127.0.0.1:${port}"
fixture="w9check${BASHPID}${RANDOM}"
result_file="$(mktemp)"
trap 'rm -f -- "$result_file"' EXIT

if token="$(docker exec "$container" printenv INFLUXDB3_ADMIN_TOKEN 2>/dev/null)"; then
  [[ -n "$token" ]] || { echo 'InfluxDB 3 Core admin token is empty' >&2; exit 1; }
  database="w9_${fixture}"
  curl -fsS -o /dev/null -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
    --data "{\"db\":\"${database}\"}" "${base}/api/v3/configure/database"
  cleanup() {
    rm -f -- "$result_file"
    curl -sS -o /dev/null -X DELETE -H "Authorization: Bearer $token" \
      "${base}/api/v3/configure/database?db=${database}" || true
  }
  trap cleanup EXIT
  curl -fsS -o /dev/null -X POST -H "Authorization: Bearer $token" \
    -H 'Content-Type: text/plain; charset=utf-8' \
    --data-binary "w9_check,host=node1 value=42.5" \
    "${base}/api/v3/write_lp?db=${database}&precision=second"
  curl -fsS -G -o "$result_file" -H "Authorization: Bearer $token" \
    --data-urlencode "db=${database}" \
    --data-urlencode 'q=select host, value from w9_check' \
    --data-urlencode 'format=json' \
    "${base}/api/v3/query_sql"
  grep -q '"host":"node1"' "$result_file"
  grep -q '"value":42.5' "$result_file"
  echo 'InfluxDB 3 Core authenticated, wrote and queried a temporary database'
  exit 0
fi

token="$(docker exec "$container" printenv DOCKER_INFLUXDB_INIT_ADMIN_TOKEN)"
org="$(docker exec "$container" printenv DOCKER_INFLUXDB_INIT_ORG)"
bucket="$(docker exec "$container" printenv DOCKER_INFLUXDB_INIT_BUCKET)"
[[ -n "$token" && -n "$org" && -n "$bucket" ]] || {
  echo 'InfluxDB 2.x init credentials are incomplete' >&2
  exit 1
}
curl -fsS -o "$result_file" -H "Authorization: Token $token" "${base}/api/v2/orgs"
grep -q "\"name\": \"${org}\"" "$result_file" || grep -q "\"name\":\"${org}\"" "$result_file"
curl -fsS -o /dev/null -X POST -H "Authorization: Token $token" \
  -H 'Content-Type: text/plain; charset=utf-8' \
  --data-binary "w9_check,fixture=${fixture} value=42.5" \
  "${base}/api/v2/write?org=${org}&bucket=${bucket}&precision=s"
query="from(bucket:\"${bucket}\") |> range(start: -1h) |> filter(fn: (r) => r._measurement == \"w9_check\" and r.fixture == \"${fixture}\")"
curl -fsS -o "$result_file" -X POST -H "Authorization: Token $token" \
  -H 'Content-Type: application/vnd.flux' \
  --data-binary "$query" \
  "${base}/api/v2/query?org=${org}"
grep -q "${fixture}" "$result_file"
grep -q '42.5' "$result_file"
echo 'InfluxDB 2.x authenticated, wrote and queried a temporary series'
