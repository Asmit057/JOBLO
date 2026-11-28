# One image for the API, the Celery worker and Celery beat.
# Stage 1 builds the Angular dashboard; stage 2 is Python + Playwright Chromium (forms, PDF resumes).

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx ng build --configuration production

FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    FRONTEND_DIST=/app/frontend/dist/frontend/browser
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt
# Playwright's bundled Node driver needs libatomic1, which python:slim lacks.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 appuser
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser alembic ./alembic
COPY --chown=appuser:appuser app ./app
COPY --from=frontend --chown=appuser:appuser /frontend/dist ./frontend/dist
RUN mkdir -p /app/storage && chown -R appuser:appuser /app /ms-playwright

USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
