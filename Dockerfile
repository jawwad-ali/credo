# syntax=docker/dockerfile:1

# ============================================================================
# Stage 1 — builder: install dependencies into an isolated virtualenv.
# Build tools stay in this stage and never reach the runtime image.
# ============================================================================
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy only the dependency manifest first so this layer is cached and deps are
# not reinstalled on every source change.
COPY requirements.txt ./
RUN pip install -r requirements.txt

# ============================================================================
# Stage 2 — runtime: minimal image with just the venv and the app code,
# running as a non-root user.
# ============================================================================
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Pick up Debian security patches (e.g. OpenSSL) on top of the base image.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# Dedicated unprivileged user — never run the app as root.
RUN groupadd --system app \
    && useradd --system --gid app --home-dir /app --shell /sbin/nologin app

# Nothing here runs Perl, and Debian's perl-base draws Critical findings from the
# image scan, so it goes. It is marked "essential" (apt and dpkg scripts use it),
# which is why this is forced and comes after every package step.
RUN dpkg --purge --force-remove-essential --force-depends perl-base

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY app ./app
COPY notification_service ./notification_service
COPY alembic ./alembic
COPY alembic.ini ./

USER app

EXPOSE 8000

# Liveness probe baked into the image (works in Docker, Compose, and K8s).
# Uses stdlib urllib so we need not install curl into the slim image.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request, sys; r = urllib.request.urlopen('http://localhost:8000/healthz'); sys.exit(0 if r.status == 200 else 1)"]

# Exec form so uvicorn is PID 1 and receives SIGTERM directly for graceful shutdown.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
