#!/bin/bash

set -a

# create umami user
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" <<-EOSQL
    CREATE USER umami WITH PASSWORD '${POSTGRES_UMAMI_PASSWORD}' SUPERUSER;
EOSQL