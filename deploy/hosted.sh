#!/usr/bin/env bash
# The hosted live demo (decisions T53-T55). Run from the repository's root.
#
# On the team's machine:
#   deploy/hosted.sh dump                 the demo database as it is now, to data/raw/deploy/demo.dump
#   GG_DEPLOY_HOST=<ssh alias> deploy/hosted.sh push
#                                         copies the code and the dump to the server and runs "up" there
# On the server:
#   deploy/hosted.sh up                   builds and starts the stack, loads the dump on an empty database
#   deploy/hosted.sh reset                restores the dump (cron runs this every hour, decision T54)
#   deploy/hosted.sh status               what runs, and the health
#
# The server's address, user and keys never enter this repository: GG_DEPLOY_HOST is an ssh alias of the
# person's own machine. The database password is made on the server into .env.hosted and never leaves it.
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT=$(pwd)
DUMP_DIR="$ROOT/data/raw/deploy"
DUMP="$DUMP_DIR/demo.dump"
REMOTE_DIR="${GG_REMOTE_DIR:-/opt/gridguard}"
COMPOSE=(docker compose --env-file "$ROOT/.env.hosted" -f "$ROOT/deploy/docker-compose.hosted.yml")

env_hosted() {
    if [ ! -f "$ROOT/.env.hosted" ]; then
        umask 077
        {
            echo "POSTGRES_USER=gridguard"
            echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
            echo "POSTGRES_DB=gridguard"
            echo "GG_PUBLIC_ORIGIN=${GG_PUBLIC_ORIGIN:?set GG_PUBLIC_ORIGIN, e.g. https://gridguard.example.org}"
            echo "GG_PROXY_PORT=${GG_PROXY_PORT:-8390}"
            echo "GG_DUMP_DIR=$DUMP_DIR"
        } > "$ROOT/.env.hosted"
        echo "wrote .env.hosted (password made here, not shown)"
    fi
}

psql_db() {
    "${COMPOSE[@]}" exec -T db sh -c "$1"
}

restore() {
    [ -f "$DUMP" ] || { echo "no dump at $DUMP; run 'deploy/hosted.sh dump' on the team's machine and push it" >&2; exit 1; }
    # A fresh database from the dump each time: the ledger is append-only by design, so the hour's decisions
    # go with the whole database rather than by deleting rows.
    psql_db 'dropdb --force --if-exists -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB" \
        && pg_restore --no-owner --no-privileges --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB" /dump/demo.dump'
    echo "$(date -u +%FT%TZ) restored the demo database from the dump"
}

case "${1:-}" in
    dump)
        mkdir -p "$DUMP_DIR"
        docker exec "${GG_SOURCE_DB:-gridguard-fingrid-db-1}" sh -c 'pg_dump -Fc --no-owner -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$DUMP.tmp"
        mv "$DUMP.tmp" "$DUMP"
        ls -la "$DUMP"
        ;;
    push)
        host="${GG_DEPLOY_HOST:?set GG_DEPLOY_HOST to the ssh alias of the server}"
        version=$("$ROOT/scripts/gg-version")
        ssh "$host" "mkdir -p '$REMOTE_DIR/data/raw/deploy'"
        rsync -az --delete --exclude '.git/' --exclude 'data/raw/' --exclude '.env' --exclude '.env.*' \
            --exclude 'node_modules/' --exclude '.venv/' --exclude '__pycache__/' "$ROOT/" "$host:$REMOTE_DIR/"
        rsync -az "$DUMP" "$host:$REMOTE_DIR/data/raw/deploy/demo.dump"
        ssh "$host" "cd '$REMOTE_DIR' && GG_VERSION='$version' GG_PUBLIC_ORIGIN='${GG_PUBLIC_ORIGIN:-}' deploy/hosted.sh up"
        ;;
    up)
        env_hosted
        GG_VERSION="${GG_VERSION:-unknown}" "${COMPOSE[@]}" up -d --build
        # proxy.conf is a bind-mounted file that rsync replaces, so the running proxy would keep the old one.
        "${COMPOSE[@]}" restart proxy
        # Load the dump on the first start (an empty database has no span table yet).
        for _ in $(seq 1 30); do psql_db 'pg_isready -q -U "$POSTGRES_USER"' && break; sleep 2; done
        if ! psql_db 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select to_regclass(\$\$span\$\$) is not null"' | grep -q t; then
            restore
        fi
        "${COMPOSE[@]}" ps
        ;;
    reset)
        restore
        ;;
    status)
        "${COMPOSE[@]}" ps
        port=$(grep '^GG_PROXY_PORT=' "$ROOT/.env.hosted" | cut -d= -f2)
        curl -s "http://127.0.0.1:${port:-8390}/api/health"; echo
        ;;
    *)
        sed -n '2,15p' "$0"
        exit 2
        ;;
esac
