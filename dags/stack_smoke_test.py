"""Contrôle de la pile Docker : dbt joint PostgreSQL et MLflow répond.

Lancement manuel seulement (schedule=None). Utile après un premier démarrage ou un
changement de docker-compose.yml : les deux tâches doivent réussir.
"""

import os
import urllib.request

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, task

with DAG(dag_id="stack_smoke_test", schedule=None, catchup=False, tags=["infra"]):
    # dbt tourne dans son venv (voir docker/airflow/Dockerfile). DBT_PROJECT_DIR,
    # DBT_PROFILES_DIR et les POSTGRES_* viennent de docker-compose.yml.
    dbt_debug = BashOperator(
        task_id="dbt_debug", bash_command="/opt/dbt-venv/bin/dbt debug"
    )

    @task
    def mlflow_health() -> str:
        url = os.environ["MLFLOW_TRACKING_URI"].rstrip("/") + "/health"
        with urllib.request.urlopen(url, timeout=10) as response:
            body = response.read().decode()
        if body.strip() != "OK":
            raise RuntimeError(f"{url} a répondu {body!r}")
        return body

    mlflow_health()
