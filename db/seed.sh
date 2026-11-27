#!/usr/bin/env bash
# Applies the seed rows in db/seed/ to the Compose database, in file-name order.
#
#   db/seed.sh
#
# Needs the stack running (docker compose up) and the line loaded (gg-grid). Each file is safe to
# run again: it does nothing when its rows are already there.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here/.."

# .sql files run in the database container, .py files in the api container (psycopg, DATABASE_URL).
for f in db/seed/*.sql db/seed/*.py; do
    [ -e "$f" ] || continue
    echo "seed: $(basename "$f")"
    case "$f" in
        *.sql) docker compose exec -T db sh -c 'psql -q -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$f" ;;
        *.py)  docker compose exec -T api python - < "$f" ;;
    esac
done
