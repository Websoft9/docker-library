#!/usr/bin/env bash
set -uo pipefail

base="${BASE_URL:-https://localhost:9001}"
user="${Umbraco__CMS__Unattended__UnattendedUserEmail:?Missing Umbraco administrator email}"
password="${Umbraco__CMS__Unattended__UnattendedUserPassword:?Missing Umbraco administrator password}"
deadline=$((SECONDS + 300))
code="000"

while [ "$SECONDS" -lt "$deadline" ]; do
  code=$(curl -k -s -o /dev/null -w "%{http_code}" --max-time 15 "${base}/umbraco/" || true)
  case "$code" in
    200|301|302)
      break
      ;;
  esac
  sleep 5
done

if [ "$code" != "200" ] && [ "$code" != "301" ] && [ "$code" != "302" ]; then
  echo "umbraco backoffice ${base}/umbraco/ -> ${code} (timeout)"
  exit 1
fi
echo "umbraco backoffice ${base}/umbraco/ -> ${code}"

headers_file="$(mktemp)"
trap 'rm -f "$headers_file"' EXIT

login_code=$(python3 -c 'import json, sys; print(json.dumps({"username": sys.argv[1], "password": sys.argv[2]}))' "$user" "$password" | \
  curl -k -s -o /dev/null -D "$headers_file" -w "%{http_code}" --max-time 2 \
  -X POST "${base}/umbraco/management/api/v1/security/back-office/login" \
  -H 'Content-Type: application/json' \
  --data-binary @- || true)

if [ "$login_code" != "200" ]; then
  echo "umbraco admin login -> ${login_code}"
  exit 1
fi

if ! grep -qi '^Set-Cookie: UMB_UCONTEXT=' "$headers_file"; then
  echo "umbraco admin login -> 200 but UMB_UCONTEXT cookie missing"
  exit 1
fi

echo "umbraco admin login -> ${login_code}"
