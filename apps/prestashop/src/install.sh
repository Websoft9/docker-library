#!/bin/sh
set -eu

sed '
/^[[:space:]]*runuser .*index_cli\.php/ i\
        websoft9_admin_alias=\
        if [ -d "$PS_FOLDER_ADMIN" ] && [ ! -e admin-dev ] && [ ! -L admin-dev ]; then\
            ln -s -- "$PS_FOLDER_ADMIN" admin-dev\
            websoft9_admin_alias=admin-dev\
            trap '\''rm -f -- "$websoft9_admin_alias"'\'' EXIT\
        fi
/^[[:space:]]*rm -r \/var\/www\/html\/\$PS_FOLDER_INSTALL\/$/ c\
            rm -rf -- "/var/www/html/$PS_FOLDER_INSTALL/"\
            if [ -n "$websoft9_admin_alias" ]; then\
                rm -f -- "$websoft9_admin_alias"\
                trap - EXIT\
            fi
' /tmp/docker_run.sh > /tmp/websoft9-docker-run.sh
exec /bin/sh /tmp/websoft9-docker-run.sh