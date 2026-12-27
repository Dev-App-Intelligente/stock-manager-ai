FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    M4_DATASET_DIR=/app/dataset \
    M4_FORECASTS_FILE=/app/results/previsions_m4.csv

WORKDIR /app

COPY inventory_intelligence/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY inventory_intelligence/ ./inventory_intelligence/
COPY results/ /app/results/

EXPOSE 8001

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=3)"

CMD ["uvicorn", "inventory_intelligence.api.app:app", "--host", "0.0.0.0", "--port", "8001"]
