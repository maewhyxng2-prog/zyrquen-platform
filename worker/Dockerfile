FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
ARG DOCKER_GID=998
RUN groupadd --gid ${DOCKER_GID} docker && useradd --uid 10002 --create-home --shell /usr/sbin/nologin --groups docker worker && mkdir -p /var/lib/zyrquen-worker /srv/zyrquen-workspaces && chown -R 10002:10002 /var/lib/zyrquen-worker
EXPOSE 8080
CMD ["uvicorn", "app:APP", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
