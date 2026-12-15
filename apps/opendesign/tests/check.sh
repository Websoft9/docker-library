#!/usr/bin/env bash
set -euo pipefail

base="${BASE_URL:?Missing OpenDesign base URL}"
token="${OD_API_TOKEN:?Missing OpenDesign API token}"
status=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 2 "$base/")
[[ "$status" == 401 ]]
curl -fsS -o /dev/null --max-time 2 -u "open-design:$token" "$base/"
curl -fsS -o /dev/null --max-time 2 -u "open-design:$token" "$base/api/projects"
echo 'OpenDesign requires authentication and serves the project list with valid credentials'