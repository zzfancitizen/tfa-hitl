# Development container for App Foundation Agent
FROM docker-hub.common.cdn.repositories.cloud.sap/python:3.13

RUN apt-get update && apt-get install -y --no-install-recommends \
    git curl vim && rm -rf /var/lib/apt/lists/*

ENV PIP_INDEX_URL=https://int.repositories.cloud.sap/artifactory/api/pypi/proxy-3rd-party-pypi/simple

RUN pip install --no-cache-dir --upgrade pip

WORKDIR /workspace
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
CMD ["bash"]
