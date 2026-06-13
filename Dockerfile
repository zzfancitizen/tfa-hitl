# Fixed Asset Master Data Agent Dockerfile
 
FROM docker-hub.common.repositories.cloud.sap/python:3.13
 
# Artifactory credentials as build arguments (used during build only)
# ARG ARTIFACTORY_USER
# ARG ARTIFACTORY_TOKEN
 
# REQUIRED: Use SAP internal artifactory for all pip installs (3rd party packages)
ENV PIP_INDEX_URL=https://int.repositories.cloud.sap/artifactory/api/pypi/proxy-3rd-party-pypi/simple

WORKDIR /app

COPY requirements.txt .

RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY config/ ./config/
COPY .well-known/ ./.well-known/
COPY app.yaml ./app.yaml

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 5000

CMD ["python", "app/main.py", "--host", "0.0.0.0", "--port", "5000"]
