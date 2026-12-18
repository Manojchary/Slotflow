# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
RUN useradd --system --create-home --uid 10001 app

# Local development and checks. The source folder is mounted by Docker Compose.
FROM base AS dev
COPY requirements-dev.lock ./
RUN pip install --require-hashes -r requirements-dev.lock
COPY . .
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "app"]

# Installs the runtime packages apart, so that the final image needs no installer.
FROM base AS packages
COPY requirements.lock ./
RUN python -m venv --without-pip /opt/venv \
    && pip --python /opt/venv/bin/python install --require-hashes -r requirements.lock

# Deployable image. The API, worker, scheduler and migrations use it with different commands.
FROM base AS runtime
# Safe unless told otherwise: login cookies need HTTPS and the example signing key is refused.
ENV APP_ENV=deployed \
    PATH=/opt/venv/bin:$PATH
# The base image can be a few days behind Debian's security updates.
RUN apt-get update \
    && apt-get upgrade --yes \
    && rm -rf /var/lib/apt/lists/* \
    && pip uninstall --yes --root-user-action=ignore pip
COPY --from=packages /opt/venv /opt/venv
COPY alembic.ini ./
COPY app ./app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]
# Keep idle connections longer than the load balancer does (60 seconds). Otherwise it can send a
# request on one that is just being closed, and the customer gets an error.
# After SIGTERM, running requests get 20 seconds to finish. ECS waits 30 before it kills.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--timeout-keep-alive", "75", "--timeout-graceful-shutdown", "20"]
