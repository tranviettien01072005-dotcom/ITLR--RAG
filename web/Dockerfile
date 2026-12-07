# Web build and runtime images. Run migration/catalog sync as explicit release jobs.
ARG NODE_IMAGE=node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
FROM ${NODE_IMAGE} AS patched
# Freeze the signed security index along with the base image for reproducible upgrades.
RUN --mount=type=tmpfs,target=/var/lib/apt/lists <<'SH'
set -eu
echo 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg check-valid-until=no] http://snapshot.debian.org/archive/debian-security/20261207T000000Z/ bookworm-security main' > /tmp/security.list
apt_snapshot() { apt-get -o Dir::Etc::sourcelist=/tmp/security.list -o Dir::Etc::sourceparts=- "$@"; }
apt_snapshot -o APT::Update::Error-Mode=any update
printf '%s  %s\n' 'ae07932db5a5eb9b38b1e3f89ebce0c264aeed5ad9627313ec212f5a0a977d1e' /var/lib/apt/lists/*_InRelease | sha256sum -c -
DEBIAN_FRONTEND=noninteractive apt_snapshot -y --no-install-recommends upgrade
rm /tmp/security.list
SH

FROM patched AS builder
WORKDIR /app
# Cài full deps trước (cache theo package*.json).
COPY package*.json ./
RUN npm ci
COPY . .
# Biên dịch TS -> dist/, rồi copy thủ công các asset KHÔNG qua tsc:
# views (.ejs), public (.css/.js), schema.sql — đường dẫn runtime là __dirname (=dist/).
RUN npm run build

# ── Image runtime gọn ──────────────────────────────────────────────────────────
FROM patched AS runtime
# Set NODE_ENV=production only behind HTTPS; secrets are required in every mode.
WORKDIR /app
# Chỉ cài dependencies production (bỏ tsx/typescript/@types) -> image nhỏ hơn nhiều.
COPY package*.json ./
RUN npm ci --omit=dev && npm cache clean --force
COPY --from=builder /app/dist ./dist
COPY docker-entrypoint.sh ./
# sed: gỡ CR nếu file bị checkout dạng CRLF trên Windows (tránh lỗi "/bin/sh^M").
RUN sed -i 's/\r$//' docker-entrypoint.sh && chmod +x docker-entrypoint.sh

EXPOSE 3000

# Readiness checks PostgreSQL; RAG health is monitored separately.
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
  CMD node -e "fetch('http://127.0.0.1:3000/ready', {signal: AbortSignal.timeout(4000)}).then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

USER node

CMD ["sh", "./docker-entrypoint.sh"]
