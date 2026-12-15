#!/usr/bin/env bash
set -euo pipefail

python3 - <<'PY'
import base64
import json
import os
import urllib.request

user = os.environ['COUCHDB_USER']
credentials = f"{user}:{os.environ['COUCHDB_PASSWORD']}".encode()
request = urllib.request.Request(
    os.environ['BASE_URL'].rstrip('/') + '/_session',
    headers={'Authorization': 'Basic ' + base64.b64encode(credentials).decode()},
)
with urllib.request.urlopen(request, timeout=10) as response:
    context = json.load(response)['userCtx']
if context['name'] != user or '_admin' not in context['roles']:
    raise SystemExit('CouchDB did not identify the authenticated administrator')
PY
