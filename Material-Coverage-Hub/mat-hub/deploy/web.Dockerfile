# Build context is the repository root (see docker-compose.yml)
FROM node:22-alpine AS build
WORKDIR /ui
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ .
RUN npm run build

FROM nginx:1.27-alpine
# the official image renders /etc/nginx/templates/*.template with envsubst, substituting only defined variables
# (SERVER_NAME), so nginx's own $host / $remote_addr are left alone
COPY deploy/web-nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY deploy/web-nginx/proxy_params.conf /etc/nginx/proxy_params.conf
COPY --from=build /ui/dist /usr/share/nginx/html
EXPOSE 80 443
