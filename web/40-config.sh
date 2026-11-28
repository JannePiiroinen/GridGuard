#!/bin/sh
# Writes the browser's config from the environment when the container starts
# (the nginx image runs every script in /docker-entrypoint.d/). GG_VERSION is the code's version
# (scripts/gg-version, decision T46); without it the screens say "unknown".
set -eu
version=$(printf '%s' "${GG_VERSION:-unknown}" | tr -cd 'A-Za-z0-9#._ +-')
cat > /usr/share/nginx/html/config.js <<EOF
window.GRIDGUARD_CONFIG = { apiUrl: "${API_PUBLIC_URL:-http://localhost:8000}", version: "${version:-unknown}" };
EOF
