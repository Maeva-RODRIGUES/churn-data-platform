# Image officielle Airflow 3.4.0 (Python 3.13, comme la CI), plus un venv dbt séparé.
# dbt-core 1.11 exige pathspec<0.13 alors que les contraintes d'Airflow 3.4.0 imposent
# pathspec 1.1.1 : dbt ne peut pas partager l'environnement Python d'Airflow.
# Versions dbt alignées sur poetry.lock. Les tâches appellent /opt/dbt-venv/bin/dbt.
FROM apache/airflow:3.4.0-python3.13

USER root
# PIP_USER=false : l'image active les installations --user, refusées dans un venv.
RUN python -m venv /opt/dbt-venv \
    && PIP_USER=false /opt/dbt-venv/bin/pip install --no-cache-dir \
        dbt-core==1.11.15 \
        dbt-postgres==1.10.2 \
        dbt-adapters==1.24.2
USER airflow
