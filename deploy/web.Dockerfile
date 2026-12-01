# 前端镜像：两段构建 —— node 里 `pnpm build`，nginx 里只放静态文件。
# 构建上下文是**仓库根**（见 deploy/docker-compose.yml），所以路径都带 frontend/ 前缀。
FROM node:24-slim AS build

WORKDIR /app

# corepack 用 package.json 里锁的 pnpm 版本（9.15.3）
RUN corepack enable

# 依赖层单独缓存：只改源码时不必重装 node_modules
# 走 npm 镜像：lockfile 里没有钉死 registry URL，这里配了才算数（国内直连 npmjs 很慢）
ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm config set registry "$NPM_REGISTRY" && pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm build


FROM nginx:1.27-alpine

# 静态文件 + 反代 /api（同源，所以不需要 CORS，Cookie 也不用跨站）
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
