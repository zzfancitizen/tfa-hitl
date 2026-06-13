FROM docker-hub.common.cdn.repositories.cloud.sap/python:3.13-slim

WORKDIR /app

COPY requirements.txt .

ENV PIP_INDEX_URL=https://int.repositories.cloud.sap/artifactory/api/pypi/proxy-3rd-party-pypi/simple

RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True \
    LITELLM_TELEMETRY=False

EXPOSE 9000

CMD ["python", "app/main.py", "--host", "0.0.0.0", "--port", "9000"]
