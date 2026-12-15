#!/usr/bin/env bash
set -euo pipefail

port=$(python3 -c 'import sys; from urllib.parse import urlsplit; url=urlsplit(sys.argv[1]); print(url.port or (443 if url.scheme == "https" else 80))' "${BASE_URL:?BASE_URL is required}")
mapfile -t containers < <(docker ps --filter label=com.docker.compose.service=app --format '{{.ID}}' | while read -r candidate; do
  if docker port "$candidate" 4444/tcp 2>/dev/null | grep -Eq ":${port}$"; then
    printf '%s\n' "$candidate"
  fi
done)
if [[ ${#containers[@]} != 1 ]]; then
  echo "Expected one Selenium container publishing port ${port}" >&2
  exit 1
fi
container=${containers[0]}
password="${SE_VNC_PASSWORD:?SE_VNC_PASSWORD is required}"

code="$(docker exec "$container" curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:7900/ || true)"
if [ "${code}" != "200" ]; then
  echo "noVNC admin console returned HTTP ${code}" >&2
  exit 1
fi

actual="$(docker exec "${container}" printenv SE_VNC_PASSWORD 2>/dev/null || true)"
if [ -z "${actual}" ]; then
  echo "SE_VNC_PASSWORD is not set; the admin console is unprotected" >&2
  exit 1
fi
if [ "${actual}" != "${password}" ]; then
  echo "SE_VNC_PASSWORD does not match the package password" >&2
  exit 1
fi

echo "noVNC admin console reachable and configured password matches"

python3 - "$BASE_URL" <<'PY'
import json
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

base_url = sys.argv[1].rstrip("/")

def request(path, method="GET", body=None):
  data = json.dumps(body).encode() if body is not None else None
  req = Request(base_url + path, data=data, method=method, headers={"Content-Type": "application/json"})
  with urlopen(req, timeout=30) as response:
    return json.load(response)["value"]

session = request("/session", "POST", {"capabilities": {"alwaysMatch": {"browserName": "chrome"}}})
session_path = "/session/" + quote(session["sessionId"], safe="")
try:
  request(session_path + "/url", "POST", {"url": "data:text/html,<title>WebDriver%20fixture</title>"})
  if request(session_path + "/title") != "WebDriver fixture":
    raise SystemExit("WebDriver did not read the expected browser title")
finally:
  request(session_path, "DELETE")
print("WebDriver created a Chrome session and read the page title")
PY
