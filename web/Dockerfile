FROM nginx:1.27-alpine

COPY index.html /usr/share/nginx/html/index.html
COPY --chmod=755 40-config.sh /docker-entrypoint.d/40-config.sh
