FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MLFLOW_DISABLE_AGENT_HINT=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 \
    MODEL_DIR=/opt/sentiment STATE_DIR=/var/lib/current
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* && useradd -m runner \
    && mkdir -p /var/lib/current /var/lib/mlflow /opt/sentiment \
    && chown runner /var/lib/current /var/lib/mlflow /opt/sentiment
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache \
    pip install --retries 4 --timeout 120 uv==0.14.0 && \
    UV_HTTP_TIMEOUT=180 UV_CONCURRENT_DOWNLOADS=6 uv pip install --system -r requirements.txt && pip check
COPY pulse/__init__.py pulse/nlp.py pulse/
USER runner
RUN python -m pulse.nlp
COPY pulse/ pulse/
COPY migrations/ migrations/
CMD ["uvicorn","pulse.api:app","--host","0.0.0.0","--port","8000"]
