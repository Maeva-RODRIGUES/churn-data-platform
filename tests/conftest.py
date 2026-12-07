"""Base PostgreSQL jetable pour les tests qui écrivent dans RAW."""

import os
import uuid

import psycopg2
import pytest
from psycopg2 import sql

import check_mpd_conformance as conformance
import raw_sources


def _admin_connection():
    """Connexion à la base POSTGRES_DB, utilisée seulement pour créer et supprimer."""
    try:
        conn = raw_sources.connect()
    except psycopg2.OperationalError as exc:
        message = f"PostgreSQL injoignable ({str(exc).strip()})"
        # GitHub Actions pose CI=true : pas de faux vert si la base manque en CI.
        if os.environ.get("CI") == "true":
            pytest.fail(message)
        pytest.skip(message)
    conn.autocommit = True
    return conn


@pytest.fixture
def scratch_db(monkeypatch):
    """Crée churn_test_<uuid> avec le DDL de sql/ddl, la cible via POSTGRES_DB, puis la supprime."""
    admin = _admin_connection()
    name = f"churn_test_{uuid.uuid4().hex[:12]}"
    with admin.cursor() as cur:
        cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    monkeypatch.setenv("POSTGRES_DB", name)
    try:
        with raw_sources.connect() as conn, conn.cursor() as cur:
            conformance.apply_ddl(cur)
        conn.close()
        yield name
    finally:
        with admin.cursor() as cur:
            cur.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(name)
                )
            )
        admin.close()
