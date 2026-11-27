# PostgreSQL 16 with PostGIS 3 from the Debian packages of the official image's own
# PGDG repository, so the image is native on both arm64 and amd64 (decision T35).
FROM postgres:16-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        postgresql-16-postgis-3 \
        postgresql-16-postgis-3-scripts \
    && rm -rf /var/lib/apt/lists/*

# The migrations in db/migrations are mounted as /docker-entrypoint-initdb.d by
# docker-compose.yml and run once, in file-name order, on an empty data volume.
