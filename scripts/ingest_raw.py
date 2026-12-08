"""Ingestion des fichiers sources dans le schéma RAW, par lots successifs (D43).

Chaque exécution AJOUTE un lot aux tables raw.* (COPY, jamais de TRUNCATE) :
RAW garde l'historique, STAGING retient la dernière version par clé.
Toutes les lignes d'un lot partagent le même ``_loaded_at`` (now() de la transaction).

Une transaction par exécution : si un fichier manque, si un en-tête ne correspond
pas à RAW_SOURCES (colonne inattendue ou manquante) ou si PostgreSQL refuse une
ligne, rien n'est chargé.

Prérequis : DDL appliqué (sql/ddl). Connexion : variables POSTGRES_* (.env).

Usage :
    poetry run python scripts/ingest_raw.py
    poetry run python scripts/ingest_raw.py --data-dir tests/fixtures/data

Code de sortie : 0 si le lot est chargé, 1 sinon.
"""

import argparse
import logging
import sys
from pathlib import Path

import psycopg2

from raw_sources import DATA_DIR, RawSourceError, connect, load_raw

log = logging.getLogger("ingest_raw")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DATA_DIR,
        help="dossier contenant raw/ et processed/ (défaut : data/)",
    )
    args = parser.parse_args(argv)

    try:
        conn = connect()
    except psycopg2.Error as exc:
        log.error("Connexion PostgreSQL impossible : %s", str(exc).strip())
        return 1
    try:
        # Le bloc with valide la transaction en sortie normale, l'annule sur exception.
        with conn, conn.cursor() as cur:
            loaded = load_raw(cur, args.data_dir, require_all_columns=True)
            cur.execute("SELECT now()")
            batch_at = cur.fetchone()[0]
    except RawSourceError as exc:
        log.error("%s. Aucune ligne chargée.", exc)
        return 1
    except psycopg2.Error as exc:
        log.error("Chargement refusé par PostgreSQL : %s", str(exc).strip())
        log.error("Aucune ligne chargée.")
        return 1
    finally:
        conn.close()

    for table, n_rows in loaded.items():
        log.info("%-26s %7d lignes", table, n_rows)
    log.info("Lot chargé : _loaded_at = %s", batch_at.isoformat())
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
