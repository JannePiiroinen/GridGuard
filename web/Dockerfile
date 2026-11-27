# syntax=docker/dockerfile:1.7
FROM nginx:1.27-alpine

# MapLibre and the fonts are fetched when the image is built and served from the image, so the
# page looks and works the same with the network cable out. The checksums pin the exact files,
# each the same on unpkg and jsDelivr on 27.11.2026.
ADD --checksum=sha256:be9633c4d870e26fb37f1cfe5c5a77181667114003ea16207ac7850d8da8add1 \
    https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js /usr/share/nginx/html/vendor/maplibre-gl.js
ADD --checksum=sha256:576b085fdd9487a65a19215328c1e086c07ce5bf6da09b666b3806d3d008dae9 \
    https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css /usr/share/nginx/html/vendor/maplibre-gl.css

# IBM Plex (SIL Open Font License 1.1), Latin subset, from @fontsource 5.1.0.
ADD --checksum=sha256:db71f8a28ad8501544fb4e7668e3c6d0b731760b6f20de3525ebaeba597f1922 \
    https://unpkg.com/@fontsource/ibm-plex-sans@5.1.0/files/ibm-plex-sans-latin-400-normal.woff2 /usr/share/nginx/html/vendor/fonts/ibm-plex-sans-400.woff2
ADD --checksum=sha256:31535a91ce3f6b8ed3ddedadab1e49957e2220263a640df1a3f14f6fdfe15eb6 \
    https://unpkg.com/@fontsource/ibm-plex-sans@5.1.0/files/ibm-plex-sans-latin-600-normal.woff2 /usr/share/nginx/html/vendor/fonts/ibm-plex-sans-600.woff2
ADD --checksum=sha256:756026ff72eb76fd971ac4b7504cec55eef62109d2684c2cad8da32170b80b37 \
    https://unpkg.com/@fontsource/ibm-plex-mono@5.1.0/files/ibm-plex-mono-latin-500-normal.woff2 /usr/share/nginx/html/vendor/fonts/ibm-plex-mono-500.woff2

RUN chmod 755 /usr/share/nginx/html/vendor /usr/share/nginx/html/vendor/fonts \
    && chmod 644 /usr/share/nginx/html/vendor/*.* /usr/share/nginx/html/vendor/fonts/*

COPY index.html event.html field.html sw.js common.css /usr/share/nginx/html/
COPY --chmod=755 40-config.sh /docker-entrypoint.d/40-config.sh
