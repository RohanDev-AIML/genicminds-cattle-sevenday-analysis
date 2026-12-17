# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/home/app/.cache/matplotlib \
    WEATHER_ENABLED=false \
    HOME=/home/app
WORKDIR /app
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app \
    && mkdir -p /home/app/.cache/matplotlib \
    && chown -R 10001:10001 /home/app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY api.py transform.py charts.py render.py ./

# Explicit test target: docker build --target test -t cattle-analytics-test:2.1 .
FROM base AS test
COPY requirements-dev.txt ./
RUN python -m pip install --no-cache-dir -r requirements-dev.txt
COPY test_transform.py test_api_v21.py test_hardening.py sample_request.json ./
USER 10001:10001
RUN python -m pytest -q -p no:cacheprovider

# Default runtime has no test tools or sample data.
FROM base AS runtime
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
