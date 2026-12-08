#!/usr/bin/env bash
# Creates the airflow and mlflow databases next to churn ($POSTGRES_DB), each one
# owned by a dedicated role. Run once by the postgres image, on an empty volume.
set -euo pipefail

: "${AIRFLOW_DB_USER:=airflow}"
: "${MLFLOW_DB_USER:=mlflow}"

missing=()
[[ -n "${AIRFLOW_DB_PASSWORD:-}" ]] || missing+=(AIRFLOW_DB_PASSWORD)
[[ -n "${MLFLOW_DB_PASSWORD:-}" ]] || missing+=(MLFLOW_DB_PASSWORD)
if (( ${#missing[@]} )); then
    # The data directory already exists at this point: a plain restart would skip the
    # init scripts, hence the volume reset in the message.
    echo "ERROR: ${missing[*]} must be set in .env (see .env.example)," \
        "then run: docker compose down -v && docker compose up -d" >&2
    exit 1
fi

create_database() {
    local role="$1" password="$2"
    # Values go through psql variables: :"role" quotes an identifier, :'password' a literal.
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
        -v role="$role" -v password="$password" <<'SQL'
CREATE ROLE :"role" LOGIN PASSWORD :'password';
CREATE DATABASE :"role" OWNER :"role";
SQL
    echo "Database $role created, owned by role $role."
}

create_database "$AIRFLOW_DB_USER" "$AIRFLOW_DB_PASSWORD"
create_database "$MLFLOW_DB_USER" "$MLFLOW_DB_PASSWORD"
