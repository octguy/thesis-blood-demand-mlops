# Grafana with the SQLite data source baked in: nothing is downloaded when the container starts.
# Plain Dockerfile features only, so it builds with or without BuildKit. How to upgrade: docs/ci-cd.md.
FROM alpine:3.20@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc AS plugin
# One zip holds the binaries of every platform (identical for arm64 and amd64, same checksum). The checksum is
# verified here; Grafana also checks the plugin's own signed manifest, so the extracted files are left untouched.
ARG PLUGIN_VERSION=4.1.3
ARG PLUGIN_SHA256=bab71b796ecbb230bfe0fa66c32cde8693f4e014db24724c9c14702ff653d7ee
RUN wget -q -O /plugin.zip "https://grafana.com/api/plugins/frser-sqlite-datasource/versions/${PLUGIN_VERSION}/download?os=linux&arch=amd64" \
    && echo "${PLUGIN_SHA256}  /plugin.zip" | sha256sum -c - \
    && unzip -q /plugin.zip -d /plugins

FROM grafana/grafana:12.4.18@sha256:89a5cff883122647a8e6bedd628d747264cc657c0bdedc04e9e281388bff8dcc
# Outside /var/lib/grafana, which is a volume in Compose and would hide the plugin.
COPY --from=plugin --chown=472:0 /plugins /opt/grafana-plugins
ENV GF_PATHS_PLUGINS=/opt/grafana-plugins
# Grafana otherwise downloads its own default apps at start and asks grafana.com for plugin updates.
ENV GF_PLUGINS_PREINSTALL_DISABLED=true \
    GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES=false
# Dates read the same for everyone: 15 Jan on the axes, 2019-01-15 in full.
ENV GF_DATE_FORMATS_USE_BROWSER_LOCALE=false \
    GF_DATE_FORMATS_FULL_DATE="YYYY-MM-DD HH:mm:ss" \
    GF_DATE_FORMATS_INTERVAL_SECOND="HH:mm:ss" \
    GF_DATE_FORMATS_INTERVAL_MINUTE="HH:mm" \
    GF_DATE_FORMATS_INTERVAL_HOUR="D MMM HH:mm" \
    GF_DATE_FORMATS_INTERVAL_DAY="D MMM" \
    GF_DATE_FORMATS_INTERVAL_MONTH="MMM YYYY" \
    GF_DATE_FORMATS_INTERVAL_YEAR="YYYY"
USER root
RUN apk upgrade --no-cache busybox busybox-binsh ssl_client libcrypto3 libssl3
COPY entrypoint.sh /bloodcast-entrypoint.sh
RUN chmod 0755 /bloodcast-entrypoint.sh
USER 472
ENTRYPOINT ["/bloodcast-entrypoint.sh"]
