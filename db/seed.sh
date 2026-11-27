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

for f in db/seed/*.sql; do
    echo "seed: $(basename "$f")"
    docker compose exec -T db sh -c 'psql -q -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$f"
done
