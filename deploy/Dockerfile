FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8080

COPY app/ ./app/
COPY data/catalog.json ./data/catalog.json
COPY static/ ./static/

EXPOSE 8080

CMD ["python3", "-m", "app.server"]
