FROM node:24-alpine AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime

USER root
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY runtime-config.template.js /etc/nginx/runtime-config.template.js
COPY docker-entrypoint.d/19-render-runtime-config.sh /docker-entrypoint.d/19-render-runtime-config.sh
COPY --from=build --chown=101:101 /app/dist /usr/share/nginx/html
RUN chmod 755 /docker-entrypoint.d/19-render-runtime-config.sh \
    && chown -R 101:101 /etc/nginx/conf.d /etc/nginx/templates /usr/share/nginx/html

ENV WEB_API_BASE_URL=/api \
    WEB_FIXTURE_MODE=0 \
    WEB_SSE_BASE_URL=/api \
    NGINX_ENVSUBST_FILTER=OPERATOR_API_AUTH_SECRET \
    NGINX_ENVSUBST_OUTPUT_DIR=/etc/nginx/conf.d

EXPOSE 8080
USER 101:101

HEALTHCHECK --interval=5s --timeout=3s --retries=20 CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1
