#!/bin/sh
set -eu

fail() {
	printf 'RabbitMQ node identity: %s\n' "$1" >&2
	exit 1
}

if [ "${1:-}" != rabbitmq-server ] || [ -n "${RABBITMQ_NODENAME:-}${RABBITMQ_USE_LONGNAME:-}${RABBITMQ_MNESIA_DIR:-}${RABBITMQ_MNESIA_BASE:-}${RABBITMQ_CONF_ENV_FILE:-}" ]; then
	exec docker-entrypoint.sh "$@"
fi

base=/var/lib/rabbitmq/mnesia
local_host=$(hostname -s)
local_node=rabbit@$local_host
node=
if [ -d "$base" ]; then
	for directory in "$base"/rabbit@*; do
		[ -d "$directory" ] || continue
		case "$directory" in *-plugins-expand) continue ;; esac
		[ -z "$node" ] || fail 'multiple node directories; set the original RABBITMQ_NODENAME explicitly'
		node=${directory##*/}
	done
	contents=$(ls -A "$base")
	[ -n "$node" ] || [ -z "$contents" ] || fail 'nonempty data directory without a recognized node; verify the original configuration'
fi

if [ -n "$node" ] && [ "$node" != "$local_node" ]; then
	old_host=${node#rabbit@}
	case "$old_host" in
		''|*[!A-Za-z0-9-]*) fail 'unsupported hostname in existing node; set the original hostname and node explicitly' ;;
	esac
	[ "$(id -u)" -eq 0 ] || fail 'set the original hostname and node explicitly for a non-root container'
	conf=/etc/rabbitmq/rabbitmq-env.conf
	setting="NODENAME=$node"
	[ ! -e "$conf" ] || [ "$(cat "$conf")" = "$setting" ] || fail 'existing rabbitmq-env.conf must be preserved; configure the original hostname explicitly'
	if ! getent hosts "$old_host" | grep -q "^127\.0\.0\.1[[:space:]]"; then
		printf '127.0.0.1 %s\n' "$old_host" >> /etc/hosts
	fi
	printf '%s\n' "$setting" > "$conf"
fi

exec docker-entrypoint.sh "$@"