FROM node:22-alpine AS build
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN corepack enable && pnpm install --frozen-lockfile
COPY . .
ARG VITE_API_BASE_URL=""
ARG VITE_AUTH_MODE=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL VITE_AUTH_MODE=$VITE_AUTH_MODE
RUN pnpm run build

FROM nginx:1.27-alpine AS frontend
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80

FROM frontend AS tailnet-owner
COPY --chmod=644 nginx.tailnet-main.conf /etc/nginx/nginx.conf
COPY --chmod=755 nginx-tailnet-start.sh /usr/local/bin/mil-owner-web
COPY --chmod=644 nginx.tailnet-owner.conf /etc/nginx/conf.d/default.conf

FROM frontend AS standard
