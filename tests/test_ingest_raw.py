"""Ingestion RAW par lots successifs (D43) : ajout, tout ou rien, en-têtes contrôlés."""

import re
import shutil
from pathlib import Path

import pytest

import ingest_raw
import raw_sources

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "data"
RAW_TABLES = [table for table, _ in raw_sources.RAW_SOURCES.values()]


def fixture_rows(relative_path: str) -> int:
    with (FIXTURES / relative_path).open(encoding="utf-8") as f:
        return sum(1 for _ in f) - 1  # en-tête ; aucun champ multiligne dans le jeu


EXPECTED_ROWS = {
    table: fixture_rows(path) for path, (table, _) in raw_sources.RAW_SOURCES.items()
}


def raw_counts() -> dict[str, int]:
    with raw_sources.connect() as conn, conn.cursor() as cur:
        counts = {}
        for table in RAW_TABLES:
            cur.execute(f"SELECT count(*) FROM {table}")
            counts[table] = cur.fetchone()[0]
    conn.close()
    return counts


def loaded_at_batches() -> set:
    with raw_sources.connect() as conn, conn.cursor() as cur:
        cur.execute(
            " UNION ".join(f"SELECT DISTINCT _loaded_at FROM {t}" for t in RAW_TABLES)
        )
        batches = {row[0] for row in cur.fetchall()}
    conn.close()
    return batches


def copy_fixtures(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    shutil.copytree(FIXTURES, data_dir)
    return data_dir


def rewrite_header(path: Path, transform) -> None:
    header, rest = path.read_text(encoding="utf-8").split("\n", 1)
    path.write_text(transform(header) + "\n" + rest, encoding="utf-8")


# --- Contrôle des en-têtes, sans base ---


def test_fixture_headers_are_complete():
    raw_sources.check_sources(FIXTURES, require_all_columns=True)


def test_check_sources_rejects_missing_file(tmp_path):
    data_dir = copy_fixtures(tmp_path)
    (data_dir / "raw" / "telco_satisfaction.csv").unlink()
    with pytest.raises(raw_sources.RawSourceError, match="telco_satisfaction.csv"):
        raw_sources.check_sources(data_dir)


def test_check_sources_rejects_unexpected_column(tmp_path):
    data_dir = copy_fixtures(tmp_path)
    rewrite_header(data_dir / "raw" / "telco.csv", lambda h: h + ",extra_col")
    with pytest.raises(raw_sources.RawSourceError, match="extra_col"):
        raw_sources.check_sources(data_dir)


def test_missing_column_is_rejected_only_when_required(tmp_path):
    data_dir = copy_fixtures(tmp_path)
    csv_path = data_dir / "raw" / "telco.csv"
    lines = csv_path.read_text(encoding="utf-8").splitlines()
    # Retire la dernière colonne (zipcode) de chaque ligne.
    csv_path.write_text(
        "\n".join(line.rsplit(",", 1)[0] for line in lines) + "\n", encoding="utf-8"
    )
    raw_sources.check_sources(data_dir)  # conformité : comportement inchangé
    with pytest.raises(raw_sources.RawSourceError, match="zipcode"):
        raw_sources.check_sources(data_dir, require_all_columns=True)


# --- Ingestion sur une base jetable ---


def test_two_runs_append_two_batches(scratch_db, caplog):
    caplog.set_level("INFO", logger="ingest_raw")

    assert ingest_raw.main(["--data-dir", str(FIXTURES)]) == 0
    assert raw_counts() == EXPECTED_ROWS
    assert ingest_raw.main(["--data-dir", str(FIXTURES)]) == 0
    assert raw_counts() == {table: 2 * n for table, n in EXPECTED_ROWS.items()}

    assert len(loaded_at_batches()) == 2
    for table, n_rows in EXPECTED_ROWS.items():
        assert re.search(rf"{re.escape(table)}\s+{n_rows} lignes", caplog.text)


def test_missing_file_loads_nothing(scratch_db, tmp_path, caplog):
    data_dir = copy_fixtures(tmp_path)
    (data_dir / "processed" / "census_zcta_2022.csv").unlink()

    assert ingest_raw.main(["--data-dir", str(data_dir)]) == 1
    assert "census_zcta_2022.csv" in caplog.text
    assert set(raw_counts().values()) == {0}


def test_unexpected_column_loads_nothing(scratch_db, tmp_path, caplog):
    data_dir = copy_fixtures(tmp_path)
    # Dernier fichier de RAW_SOURCES : les trois premiers passent le contrôle.
    rewrite_header(
        data_dir / "processed" / "census_zcta_2022.csv", lambda h: h + ",extra_col"
    )

    assert ingest_raw.main(["--data-dir", str(data_dir)]) == 1
    assert "colonnes inattendues ['extra_col']" in caplog.text
    assert set(raw_counts().values()) == {0}


def test_rejected_row_rolls_back_previous_tables(scratch_db, tmp_path, caplog):
    data_dir = copy_fixtures(tmp_path)
    # Une ligne de census sans fin de champ quoté : COPY échoue sur le dernier fichier,
    # après le chargement des trois premiers dans la même transaction.
    with (data_dir / "processed" / "census_zcta_2022.csv").open("a") as f:
        f.write('"90099,1,2\n')

    assert ingest_raw.main(["--data-dir", str(data_dir)]) == 1
    assert "Aucune ligne chargée" in caplog.text
    assert set(raw_counts().values()) == {0}
