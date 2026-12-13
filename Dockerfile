# Fallback image for Railway: Settings -> Builder -> Dockerfile
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app

COPY license_server.py ./

# Railway mounts the volume at /data; codes are stored there.
RUN mkdir -p /data

EXPOSE 8080

CMD ["python", "license_server.py"]
