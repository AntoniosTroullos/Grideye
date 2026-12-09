# GRIDEYE simulation worker (PyPSA). Build context: apps/, because the model reads
# apps/api/app/reference/power_plants.json (grideye_sim/data.py); Dockerfile.dockerignore keeps the context small.
# Used by the Docker stack (docker-compose.yml at the repository root); GitHub Actions runs the same package without it.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv/sim

COPY sim/requirements.txt .
RUN pip install -r requirements.txt

COPY api/app/reference/power_plants.json /srv/api/app/reference/power_plants.json
COPY sim/ .
RUN useradd --create-home --uid 10001 grideye
USER grideye

CMD ["python", "-m", "grideye_sim.worker"]
