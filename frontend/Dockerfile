# syntax=docker/dockerfile:1
# PaperDesk web — production image (Next.js standalone output).
# Stage 1 installs dependencies and builds. Stage 2 copies only the standalone server, the static
# assets and the public folder, runs as a non-root user, and carries no source tree or dev deps.

FROM node:20-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:20-slim AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
RUN groupadd --system --gid 10001 paperdesk \
 && useradd --system --uid 10001 --gid paperdesk --home-dir /app --shell /usr/sbin/nologin paperdesk
COPY --from=build --chown=paperdesk:paperdesk /app/.next/standalone ./
COPY --from=build --chown=paperdesk:paperdesk /app/.next/static ./.next/static
COPY --from=build --chown=paperdesk:paperdesk /app/public ./public
USER paperdesk
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/login').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.js"]
