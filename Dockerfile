# syntax=docker/dockerfile:1

# Build stage: install the pinned, hash-checked dependencies into a virtualenv.
# `--require-hashes` makes pip refuse any package that is not in requirements.txt.
FROM python:3.12-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --require-hashes -r /tmp/requirements.txt

# Runtime stage: the virtualenv and the code. No build tools, no tests, no .env.
FROM python:3.12-slim
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BUILDING_DATA_PATH=/app/building_data(1).json \
    ALEMBIC_CONFIG=/app/alembic.ini

# A fixed, unprivileged user. The code stays owned by root, so the process can read
# it and cannot change it.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY building_data(1).json ./

USER app
EXPOSE 8000

# The API only serves requests. Migrations and the one-time seed run as a separate
# step: `python -m app.cli init` (the `init` service in docker-compose.yml).
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
