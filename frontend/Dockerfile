# Build the PWA, then serve it with nginx (which also proxies /api, /admin, /media to Django).
FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.29-alpine
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY proxy_headers.inc /etc/nginx/conf.d/proxy_headers.inc
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 80
