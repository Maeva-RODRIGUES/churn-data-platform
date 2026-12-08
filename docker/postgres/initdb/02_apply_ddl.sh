#!/usr/bin/env bash
# Applies sql/ddl/*.sql in order on the churn database ($POSTGRES_DB), as the CI
# "ddl" job does. sql/ddl is mounted read-only on /sql/ddl by docker-compose.yml.
set -euo pipefail

DDL_DIR=/sql/ddl
shopt -s nullglob
files=("$DDL_DIR"/*.sql)
if (( ${#files[@]} == 0 )); then
    echo "ERROR: no .sql file in $DDL_DIR (check the volume in docker-compose.yml)." >&2
    exit 1
fi

for f in "${files[@]}"; do
    echo "Applying $f"
    psql -v ON_ERROR_STOP=1 -q --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$f"
done
