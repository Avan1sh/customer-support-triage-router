# syntax=docker/dockerfile:1

# The agent workspace, built on its own so Node.js stays out of the final image.
FROM node:22-slim AS web
WORKDIR /store
COPY store/package.json store/package-lock.json ./
RUN npm ci
COPY store/ ./
RUN npm run build:workspace

# Slim Python base - small, official, matches our dev Python (3.13).
FROM python:3.13-slim

# PYTHONDONTWRITEBYTECODE: don't litter .pyc files
# PYTHONUNBUFFERED: stream logs immediately (don't buffer stdout)
# PYTHONPATH: so 'import app...' works without juggling env vars at runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# 1) Copy ONLY requirements first, then install. This is Docker LAYER CACHING:
#    as long as requirements.txt is unchanged, this expensive layer is reused
#    even when you edit application code -> rebuilds become seconds, not minutes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m compileall -q /usr/local/lib/python3.13
#    The base image ships Python's own library uncompiled, and it would be compiled
#    again on every start. On a small server that takes a good part of a minute.

# 2) Run as a NON-ROOT user - if the app is compromised, the attacker isn't root.
RUN useradd --create-home appuser && mkdir -p /app/store && chown -R appuser /app
USER appuser

# 3) Bake the embedding model into the image so the container never downloads
#    it at runtime (works offline; fast first request). It is cached in the
#    user's home folder, so this has to run as the user that serves the app.
RUN python -c "from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2; ONNXMiniLM_L6_V2()(['warm up'])"

# 4) Now copy the app code (changes here don't bust the cached layers above).
COPY app/ ./app/
COPY scripts/ ./scripts/
COPY data/knowledge/ ./data/knowledge/
COPY --from=web /store/dist ./web

EXPOSE 8000

# Docker can poll this to know whether the container is actually serving.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:' + os.getenv('PORT', '8000') + '/health')" || exit 1

# 0.0.0.0 (not 127.0.0.1) so the server is reachable from OUTSIDE the container.
# Hosts such as Render choose the port through $PORT.
CMD ["sh", "-c", "exec python -m uvicorn app.api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
