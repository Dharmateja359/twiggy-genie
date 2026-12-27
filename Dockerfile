# syntax=docker/dockerfile:1
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY backend/ backend/
COPY dataset/ dataset/
COPY --from=web /web/dist frontend/dist
RUN useradd -m app && chown -R app /app
USER app
WORKDIR /app/backend
ENV APP_ENV=production FRONTEND_DIST=/app/frontend/dist DATASET_DIR=/app/dataset
EXPOSE 8000
# secrets (JWT_SECRET, DATABASE_URL, GEMINI_API_KEY) are injected at runtime, never baked into the image
CMD ["sh", "-c", "python -m alembic upgrade head && python -m scripts.seed_database && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
