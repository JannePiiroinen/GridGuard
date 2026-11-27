#!/usr/bin/env bash
# Applies the migrations to a fresh database in a throwaway PostGIS container and runs the tests.
#
#   db/test.sh
#
# DB_TEST_IMAGE chooses the image (default: the multi-arch image tested on 27.11.2026).
# The container is removed on exit, also when a test fails.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
image="${DB_TEST_IMAGE:-imresamu/postgis:17-3.6}"
name="gridguard-db-test-$$"

cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$name" -e POSTGRES_PASSWORD=test-only "$image" >/dev/null

# The image first runs a temporary server without TCP for its own setup, so wait on TCP:
# that answers only when the real server is up.
ready=0
for _ in $(seq 1 90); do
    if docker exec "$name" pg_isready -h 127.0.0.1 -U postgres -q 2>/dev/null; then
        ready=1
        break
    fi
    sleep 1
done
if [ "$ready" -ne 1 ]; then
    echo "db/test.sh: the database did not start within 90 s" >&2
    docker logs "$name" 2>&1 | tail -20 >&2
    exit 1
fi

run_sql() {
    docker exec -i -e PGPASSWORD=test-only "$name" \
        psql -h 127.0.0.1 -U postgres -v ON_ERROR_STOP=1 -q -t -f -
}

for f in "$here"/migrations/*.sql; do
    echo "migrate: $(basename "$f")"
    run_sql < "$f"
done

for f in "$here"/tests/*.sql; do
    echo "test: $(basename "$f")"
    run_sql < "$f"
done
