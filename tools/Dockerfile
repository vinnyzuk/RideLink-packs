FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends osmium-tool && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir shapely==2.0.6
