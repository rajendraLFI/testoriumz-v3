# syntax=docker/dockerfile:1
# tzv3-web (Task 1.5): the built React app, served by nginx, which also passes /api to
# tzv3-api. Build from the repo root: the pnpm workspace files live there.
#   docker build -f web/Dockerfile .

FROM node:24-slim AS build
WORKDIR /repo
RUN npm install --global --no-fund --no-audit pnpm@11.16.0
# Dependencies first, so a source change does not reinstall them.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY web/package.json web/
RUN pnpm install --frozen-lockfile --filter @tz/web
# pnpm skips an optional package whose download failed, and the build then fails later
# with "Cannot find native binding". Load Vite (and its native parts) now, so a bad
# download stops here with a clear message.
RUN cd web && node -e "import('vite').then(() => console.log('vite and its native parts load'))" \
  || (echo "A native package of Vite is missing: a download failed. Build again." >&2 && exit 1)
COPY web/ web/
RUN pnpm --filter @tz/web run build

FROM nginx:alpine
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /repo/web/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
