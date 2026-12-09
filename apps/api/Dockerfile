# GRIDEYE API. Used by the Docker stack (docker-compose.yml at the repository root) and by any container host
# (Render, Fly.io, Railway, Cloud Run). The Vercel deployment does not use this file.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN chmod +x docker-entrypoint.sh && useradd --create-home --uid 10001 grideye
USER grideye

EXPOSE 8000
# Migrates (and seeds when SEED_DEMO=true), then runs CMD.
ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
