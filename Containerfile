# Podman/OCI image for Python services: exporter, NSE portal, LiteLLM proxy.
FROM docker.io/library/python:3.11-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.container.txt .
RUN pip install --no-cache-dir -r requirements.container.txt

COPY monitoring/ monitoring/
COPY ollama-exporter/ ollama-exporter/
COPY nse-portal/ nse-portal/
COPY db/ db/
COPY litellm/ litellm/
COPY scripts/build-dashboards.py scripts/build-api-dashboard.py scripts/
COPY grafana/dashboards/ grafana/dashboards/

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

EXPOSE 8000 3080 4000

CMD ["python", "ollama-exporter/exporter.py"]
