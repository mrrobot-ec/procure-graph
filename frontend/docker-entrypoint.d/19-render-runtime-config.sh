#!/bin/sh
set -eu

: "${OPERATOR_API_AUTH_SECRET:?OPERATOR_API_AUTH_SECRET is required for the nginx API proxy}"
case "$OPERATOR_API_AUTH_SECRET" in
  *[!A-Za-z0-9._~+/*=-]*)
    echo "OPERATOR_API_AUTH_SECRET must be a bearer token68 value" >&2
    exit 1
    ;;
esac

# Render only browser-safe settings into the document root.  The operator API
# credential is deliberately absent from this allowlist and remains available
# only to nginx's separate server-configuration template pass.
envsubst '${WEB_API_BASE_URL} ${WEB_FIXTURE_MODE} ${WEB_SSE_BASE_URL}' \
  < /etc/nginx/runtime-config.template.js \
  > /usr/share/nginx/html/runtime-config.js
