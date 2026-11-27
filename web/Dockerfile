# syntax=docker/dockerfile:1.7
FROM nginx:1.27-alpine

# MapLibre is fetched when the image is built and served from the image, so the map still
# loads with the network cable out. The checksums pin the exact files (MapLibre GL JS 4.7.1,
# the same on unpkg and jsDelivr on 27.11.2026).
ADD --checksum=sha256:be9633c4d870e26fb37f1cfe5c5a77181667114003ea16207ac7850d8da8add1 \
    https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js /usr/share/nginx/html/vendor/maplibre-gl.js
ADD --checksum=sha256:576b085fdd9487a65a19215328c1e086c07ce5bf6da09b666b3806d3d008dae9 \
    https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css /usr/share/nginx/html/vendor/maplibre-gl.css
RUN chmod 644 /usr/share/nginx/html/vendor/*

COPY index.html /usr/share/nginx/html/index.html
COPY --chmod=755 40-config.sh /docker-entrypoint.d/40-config.sh
