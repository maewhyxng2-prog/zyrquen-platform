# Immutable Production Image for ZYRQUEN Active Runtime
# Single active stack: Vite + React SPA (dist/) -> Express (server.ts, port 3000) -> Python 3.11 Native Worker
FROM node:22-bookworm-slim

ENV NODE_ENV=production \
    PORT=3000 \
    ZYRQUEN_DATA_DIR=/data/zyrquen

WORKDIR /app

# Bake Python 3.11+ runtime into the immutable image at build time (no runtime apt-get)
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 ca-certificates && \
    rm -rf /var/lib/apt/lists/*

# Install exact locked npm dependencies
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# Copy active application sources and compile frontend + Python bytecode
COPY index.html metadata.json firebase-applet-config.json tsconfig.json vite.config.ts server.ts ./
COPY src ./src
COPY public ./public
COPY python_core ./python_core
COPY apps ./apps
COPY tools ./tools
COPY resume_10056/CODING_PIPELINE_V2 ./resume_10056/CODING_PIPELINE_V2

RUN npm run build && \
    python3 -m compileall -q python_core && \
    mkdir -p /data/zyrquen

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/api/health').then((r) => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"

CMD ["node", "server.ts"]
