FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8001 \
    OUTBOX_PATH=/data/inspection-outbox.sqlite3

WORKDIR /app

COPY server.py settings.py vision.py dashboard.py outbox.py ./

RUN mkdir -p /data \
    && useradd --uid 10001 --create-home app \
    && chown -R app:app /app /data

USER app

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8001') + '/health', timeout=2).read()"

CMD ["python", "server.py"]
