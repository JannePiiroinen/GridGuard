# syntax=docker/dockerfile:1.7
FROM nginx:1.27-alpine

# MapLibre and the fonts are fetched when the image is built and served from the image, so the
# page looks and works the same with the network cable out. The checksums pin the exact files,
# each the same on unpkg and jsDelivr on 27.11.2026.
ADD --checksum=sha256:be9633c4d870e26fb37f1cfe5c5a77181667114003ea16207ac7850d8da8add1 \
    https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js /usr/share/nginx/html/vendor/maplibre-gl.js
ADD --checksum=sha256:576b085fdd9487a65a19215328c1e086c07ce5bf6da09b666b3806d3d008dae9 \
    https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css /usr/share/nginx/html/vendor/maplibre-gl.css

# Inter (SIL Open Font License 1.1), Latin subset, from @fontsource 5.1.0.
ADD --checksum=sha256:dd05e326cf8eac3b55acecf29c842ed73e6e6dd06491cf47f7e8800680ab3e33 \
    https://unpkg.com/@fontsource/inter@5.1.0/files/inter-latin-400-normal.woff2 /usr/share/nginx/html/vendor/fonts/inter-400.woff2
ADD --checksum=sha256:62553d159189834af73c9a6264704be5b2bee9a08da66a14768d8e5c6ffd2cdb \
    https://unpkg.com/@fontsource/inter@5.1.0/files/inter-latin-600-normal.woff2 /usr/share/nginx/html/vendor/fonts/inter-600.woff2
ADD --checksum=sha256:aac638f7503cebb084ec494cf00f75f7d8260d50c2f4e7820bccabba09626a3a \
    https://unpkg.com/@fontsource/inter@5.1.0/files/inter-latin-700-normal.woff2 /usr/share/nginx/html/vendor/fonts/inter-700.woff2

RUN chmod 755 /usr/share/nginx/html/vendor /usr/share/nginx/html/vendor/fonts \
    && chmod 644 /usr/share/nginx/html/vendor/*.* /usr/share/nginx/html/vendor/fonts/*

COPY index.html event.html field.html sw.js common.css version.js autodemo.js autodemo.css /usr/share/nginx/html/
# Fingrid's whole grid (OpenStreetMap, ODbL) and its measured revisit for the autodemo's closing view (T59).
COPY data/ /usr/share/nginx/html/data/
COPY --chmod=755 40-config.sh /docker-entrypoint.d/40-config.sh
