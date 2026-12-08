"""Sources RAW et chargement par COPY, communs à ingest_raw.py et check_mpd_conformance.py.

Le chargement n'ouvre ni ne valide de transaction : c'est l'appelant qui décide
(tout ou rien). Les fichiers sont tous contrôlés avant le premier COPY.
"""

import csv
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"

# Fichier source (relatif au dossier de données) -> (table RAW, correspondance
# colonne source -> colonne RAW)
RAW_SOURCES = {
    "raw/telco.csv": (
        "raw.telco",
        {
            "customerID": "customer_id",
            "gender": "gender",
            "SeniorCitizen": "senior_citizen",
            "Partner": "partner",
            "Dependents": "dependents",
            "tenure": "tenure",
            "PhoneService": "phone_service",
            "MultipleLines": "multiple_lines",
            "InternetService": "internet_service",
            "OnlineSecurity": "online_security",
            "OnlineBackup": "online_backup",
            "DeviceProtection": "device_protection",
            "TechSupport": "tech_support",
            "StreamingTV": "streaming_tv",
            "StreamingMovies": "streaming_movies",
            "Contract": "contract",
            "PaperlessBilling": "paperless_billing",
            "PaymentMethod": "payment_method",
            "MonthlyCharges": "monthly_charges",
            "TotalCharges": "total_charges",
            "Churn": "churn",
            "zipcode": "zipcode",
        },
    ),
    "raw/telco_satisfaction.csv": (
        "raw.telco_satisfaction",
        {
            "customerID": "customer_id",
            "nb_appels_support": "nb_appels_support",
            "duree_moy_appel_min": "duree_moy_appel_min",
            "score_satisfaction": "score_satisfaction",
            "nps_score": "nps_score",
            "motif_contact_principal": "motif_contact_principal",
            "derniere_interaction_jours": "derniere_interaction_jours",
            "incident_facturation": "incident_facturation",
        },
    ),
    "raw/telco_noisy_feedback_prep.csv": (
        "raw.telco_noisy_feedback",
        {
            "": "source_index",
            "Unnamed: 0": "source_index_2",
            "customerID": "customer_id",
            "gender": "gender",
            "SeniorCitizen": "senior_citizen",
            "Partner": "partner",
            "Dependents": "dependents",
            "tenure": "tenure",
            "PhoneService": "phone_service",
            "MultipleLines": "multiple_lines",
            "InternetService": "internet_service",
            "OnlineSecurity": "online_security",
            "OnlineBackup": "online_backup",
            "DeviceProtection": "device_protection",
            "TechSupport": "tech_support",
            "StreamingTV": "streaming_tv",
            "StreamingMovies": "streaming_movies",
            "Contract": "contract",
            "PaperlessBilling": "paperless_billing",
            "PaymentMethod": "payment_method",
            "MonthlyCharges": "monthly_charges",
            "TotalCharges": "total_charges",
            "Churn": "churn",
            "CustomerFeedback": "customer_feedback",
            "feedback_length": "feedback_length",
            "sentiment": "sentiment",
            "HasFeedback": "has_feedback",
        },
    ),
    # Cache produit par le notebook 3.0 en attendant le script d'ingestion Census (P4)
    "processed/census_zcta_2022.csv": (
        "raw.census_zcta",
        {
            "zipcode": "zipcode",
            "revenu_median": "revenu_median",
            "age_median": "age_median",
            "population_totale": "population_totale",
            "superficie_m2": "superficie_m2",
            "densite_population": "densite_population",
        },
    ),
}


class RawSourceError(Exception):
    """Fichier source absent ou en-tête non conforme à RAW_SOURCES."""


def connect():
    load_dotenv(PROJECT_ROOT / ".env")
    return psycopg2.connect(
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ.get("POSTGRES_DB", "churn"),
        user=os.environ.get("POSTGRES_USER", "churn"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
    )


def read_header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as f:
        return next(csv.reader(f), [])


def check_sources(data_dir: Path, require_all_columns: bool = False) -> None:
    """Lève RawSourceError au premier fichier absent ou en-tête non conforme.

    Une colonne inconnue est toujours refusée. Avec ``require_all_columns``,
    une colonne attendue absente l'est aussi (sinon COPY la chargerait à NULL).
    """
    for relative_path, (_, columns) in RAW_SOURCES.items():
        path = data_dir / relative_path
        if not path.exists():
            raise RawSourceError(f"Fichier source introuvable : {path}")
        header = read_header(path)
        unknown = [name for name in header if name not in columns]
        if unknown:
            raise RawSourceError(f"{path.name} : colonnes inattendues {unknown}")
        if require_all_columns:
            missing = [name for name in columns if name not in header]
            if missing:
                raise RawSourceError(f"{path.name} : colonnes manquantes {missing}")


def load_raw(cur, data_dir: Path, require_all_columns: bool = False) -> dict[str, int]:
    """Ajoute les fichiers sources aux tables RAW, renvoie les lignes chargées par table."""
    check_sources(data_dir, require_all_columns)
    loaded = {}
    for relative_path, (table, columns) in RAW_SOURCES.items():
        path = data_dir / relative_path
        with path.open(encoding="utf-8", newline="") as f:
            header = next(csv.reader(f))
            f.seek(0)
            target = ", ".join(columns[name] for name in header)
            cur.copy_expert(
                f"COPY {table} ({target}) FROM STDIN WITH (FORMAT csv, HEADER true)", f
            )
        loaded[table] = cur.rowcount
    return loaded
