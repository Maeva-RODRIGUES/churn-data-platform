# Image officielle MLflow, version alignée sur poetry.lock (mlflow 3.18.0).
# Elle ne contient pas de pilote PostgreSQL : on ajoute psycopg2-binary, même
# version que poetry.lock, pour le backend store postgresql+psycopg2.
FROM ghcr.io/mlflow/mlflow:v3.18.0

RUN pip install --no-cache-dir psycopg2-binary==2.9.12
