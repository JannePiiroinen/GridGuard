#!/bin/sh
# Writes the browser's config from the environment when the container starts
# (the nginx image runs every script in /docker-entrypoint.d/).
set -eu
cat > /usr/share/nginx/html/config.js <<EOF
window.GRIDGUARD_CONFIG = { apiUrl: "${API_PUBLIC_URL:-http://localhost:8000}" };
EOF
