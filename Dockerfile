# Stage 1: Build NIGHTWATCH React + TypeScript SPA for same-origin /api serving
FROM node:22-slim AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
ENV VITE_API_BASE_URL=""
RUN npm run build

# Stage 2: Lean Python 3.12 runtime serving FastAPI API + compiled SPA assets
FROM python:3.12-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000 \
    NIGHT_SHIFT_DB_PATH=/tmp/night_shift.db \
    NIGHT_SHIFT_FRONTEND_DIST=/app/frontend/dist

COPY requirements-render.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements-render.txt

COPY src/ ./src/
COPY backend/ ./backend/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 10000

# Single Uvicorn worker avoids duplicating the in-memory analytics cache on 512 MB Render Free tier.
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]

