#!/bin/sh
set -eu

REALM_MARKER="/data/.realm-created"
ZULIP_MANAGE="/home/zulip/deployments/current/manage.py"

if [ -f "${REALM_MARKER}" ]; then
  exit 0
fi

if [ -z "${ZULIP_REALM_NAME:-}" ] || [ -z "${ZULIP_ADMIN_EMAIL:-}" ] || [ -z "${ZULIP_ADMIN_PASSWORD:-}" ]; then
  echo "Skipping default Zulip organization creation because required ZULIP_REALM_* or ZULIP_ADMIN_* settings are missing."
  exit 0
fi

if su zulip -c "${ZULIP_MANAGE} list_realms | awk 'NR > 2 && \$2 != \"zulipinternal\" { found = 1 } END { exit found ? 0 : 1 }'"; then
  touch "${REALM_MARKER}"
  exit 0
fi

password_file="$(mktemp)"
cleanup() {
  rm -f "${password_file}"
}
trap cleanup EXIT INT TERM
printf '%s' "${ZULIP_ADMIN_PASSWORD}" > "${password_file}"
chown zulip:zulip "${password_file}"
chmod 600 "${password_file}"

echo "Creating default Zulip organization \"${ZULIP_REALM_NAME}\" and owner ${ZULIP_ADMIN_EMAIL} ..."
su zulip -c "${ZULIP_MANAGE} create_realm \"${ZULIP_REALM_NAME}\" \"${ZULIP_ADMIN_EMAIL}\" \"${ZULIP_ADMIN_FULL_NAME:-Administrator}\" --string-id \"${ZULIP_REALM_STRING_ID:-}\" --password-file \"${password_file}\""
touch "${REALM_MARKER}"
