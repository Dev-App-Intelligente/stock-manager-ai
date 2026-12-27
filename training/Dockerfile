FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    DATASET_DIR=/data/dataset

WORKDIR /app

COPY requirements-forecasting.txt ./requirements-forecasting.txt
RUN pip install --no-cache-dir -r requirements-forecasting.txt

COPY forecasting/ ./forecasting/
COPY scripts/ ./scripts/
COPY params.yaml ./params.yaml
COPY dvc.yaml ./dvc.yaml

CMD ["python", "-m", "scripts.run_ml_pipeline", "--dataset-dir", "/data/dataset", "--export-dir", "/output"]
