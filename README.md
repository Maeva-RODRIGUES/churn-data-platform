# Churn Data Platform

[![CI](https://github.com/Maeva-RODRIGUES/churn-data-platform/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/Maeva-RODRIGUES/churn-data-platform/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Plateforme de données pour analyser et prédire le désabonnement (*churn*) de clients télécom :
ingestion des sources, modèle de données PostgreSQL, enrichissement géographique (US Census)
et contrôle de conformité aux data contracts.

## Architecture

Les données traversent quatre couches, chacune dans son schéma PostgreSQL :

| Couche | Rôle | État |
|---|---|---|
| `raw` | Copie fidèle des fichiers sources, colonnes `TEXT`, aucune correction | en place |
| `staging` | Nettoyage et règles de correction (dbt) | en place (vues dbt) |
| `core` | Modèle de référence typé : clés, domaines, bornes, cohérence | en place, alimenté par dbt |
| `mart` | Tables d'analyse et de features (dbt) | à venir |

Le détail du modèle physique et des contraintes est dans [`sql/README.md`](sql/README.md).

## Structure du dépôt

```
data/            sources (non versionnées) : raw/ et processed/
dbt/             projet dbt : raw → staging → core (voir dbt/README.md)
dags/            DAG Airflow (stack_smoke_test : contrôle de la pile Docker)
docker/          initialisation PostgreSQL (postgres/initdb), images MLflow (mlflow/) et Airflow (airflow/)
notebooks/       exploration et enrichissement (1.0, 2.0, 3.0)
scripts/         ingest_raw.py : chargement des sources dans RAW (lots successifs)
                 check_mpd_conformance.py : contrôle des données contre le MPD
                 raw_sources.py : sources RAW et COPY, communs aux deux scripts
sql/ddl/         DDL PostgreSQL : schémas, couche raw, couche core
tests/           tests unitaires et jeu de données synthétique (fixtures/)
```

## Démarrage

Prérequis : Python 3.12 à 3.14, [Poetry](https://python-poetry.org/) 2.x, Docker.

```bash
poetry install --with dev         # dépendances
poetry run pre-commit install     # contrôles automatiques avant chaque commit
cp .env.example .env              # renseigner les *_PASSWORD (et CENSUS_API_KEY)
docker compose up -d              # PostgreSQL 16 : bases churn, airflow, mlflow
```

Au premier démarrage, `docker/postgres/initdb/` crée les bases `airflow` et `mlflow`, chacune propriété d'un rôle dédié, puis applique `sql/ddl/` sur `churn`. Ces scripts ne s'exécutent que sur un volume vide. Pour un volume créé avant, ou après un échec de l'initialisation (mot de passe manquant) : `docker compose down -v` puis `docker compose up -d`, ce qui efface la base de développement.

### Serveur MLflow

```bash
docker compose --profile orchestration up -d   # PostgreSQL + serveur MLflow 3.18.0
```

Le service `mlflow` démarre seulement avec le profil `orchestration`. Il attend que PostgreSQL soit prêt, puis écrit ses métadonnées dans la base `mlflow` et ses artefacts dans le volume `mlartifacts`. Les artefacts passent par le serveur en HTTP, donc le client n'a besoin que de l'URL. `MLFLOW_DB_PASSWORD` doit être alphanumérique, car il entre sans encodage dans l'URI de connexion.

`MLFLOW_TRACKING_URI` dépend de l'endroit d'où part l'appel :

- depuis l'hôte : `http://localhost:5000` (port `MLFLOW_PORT`) ;
- depuis un conteneur du réseau Compose : `http://mlflow:5000`.

Le service a un healthcheck sur `/health` : un service qui en dépend peut attendre `condition: service_healthy`.

### Airflow 3

Le même profil `orchestration` lance Airflow 3.4.0 avec LocalExecutor. Il ne lance ni Redis, ni worker Celery, ni Flower, ni triggerer.

| Service | Rôle |
|---|---|
| `airflow-init` | migre la base `airflow`, crée l'admin (`AIRFLOW_ADMIN_USER`, `AIRFLOW_ADMIN_PASSWORD`), puis s'arrête |
| `airflow-apiserver` | interface web et API sur `http://localhost:8080` (port `AIRFLOW_PORT`) |
| `airflow-scheduler` | planifie et exécute les tâches |
| `airflow-dag-processor` | lit les DAG de `dags/` |

Avant le premier démarrage, `.env` doit définir `AIRFLOW_ADMIN_PASSWORD`, `AIRFLOW_FERNET_KEY` et `AIRFLOW_JWT_SECRET`. Les commandes pour générer les deux clés sont dans `.env.example`. `AIRFLOW_DB_PASSWORD` doit être alphanumérique, comme `MLFLOW_DB_PASSWORD`. Compose lit ces variables même sans le profil : sans elles, `docker compose up -d` échoue aussi.

- `dags/`, `dbt/`, `scripts/`, `sql/` et `data/` sont montés en lecture seule. Les journaux vont dans le volume `airflow-logs`.
- dbt tourne dans son propre environnement Python, `/opt/dbt-venv`, car dbt-core 1.11 et Airflow 3.4.0 demandent des versions incompatibles de `pathspec`. Une tâche l'appelle avec `/opt/dbt-venv/bin/dbt`. Ses fichiers `target/` et `logs/` vont dans `/tmp/dbt`.
- Dans les conteneurs Airflow, `POSTGRES_HOST=postgres` et `POSTGRES_PORT=5432` sont fixés par `docker-compose.yml`. Le `POSTGRES_PORT` de `.env` ne change que le port publié sur l'hôte. `MLFLOW_TRACKING_URI` y vaut `http://mlflow:5000`.
- Le DAG `stack_smoke_test`, à lancer à la main, vérifie que dbt joint PostgreSQL (`dbt debug`) et que MLflow répond.

### Données

Les jeux de données ne sont pas versionnés. Source principale :
[Telco Customer Churn](https://www.kaggle.com/datasets/blastchar/telco-customer-churn),
jeu d'exemple IBM (IBM Sample Data Sets) republié sur Kaggle par BlastChar. Licence Kaggle :
« Data files © Original Authors », sans licence ouverte : les droits restent à leurs auteurs.
Le jeu est utilisé ici dans un cadre pédagogique, avec citation de la source, et n'est pas redistribué.

Les fichiers enrichis par IA générative (satisfaction, verbatims) sont des dérivés de ce jeu :
ils ne sont pas versionnés non plus.

- `data/raw/` : fichiers extraits de `data-enrichi.zip`
- `data/processed/census_zcta_2022.csv` : produit par le notebook 3.0 (clé API Census requise)

### Charger les données dans RAW

```bash
poetry run python scripts/ingest_raw.py                                # data/
poetry run python scripts/ingest_raw.py --data-dir tests/fixtures/data # jeu synthétique
```

Chaque exécution ajoute un lot aux tables `raw.*`, horodaté par `_loaded_at`, sans jamais les vider. STAGING retient la dernière version par clé. Le chargement est en une transaction : si un fichier manque ou si un en-tête diffère du contrat (colonne inattendue ou manquante), rien n'est chargé et le code de sortie vaut 1. Le journal indique le nombre de lignes chargées par table.

Le script alimente 4 des 5 tables RAW. `raw.census_zcta` vient du cache `data/processed/census_zcta_2022.csv` produit par le notebook 3.0. `raw.census_api_responses`, qui garde les réponses brutes de l'API Census en JSONB, n'a pas encore d'alimentation : elle attend le script d'ingestion Census (appels API avec `CENSUS_API_KEY`), prévu en P4. Aucun modèle dbt ne la lit pour l'instant.

`scripts/check_mpd_conformance.py` vide `raw.*` et `core.*` : ne pas le lancer sur une base alimentée par `ingest_raw.py`, il effacerait l'historique des lots.

### Contrôler les données

```bash
poetry run python scripts/check_mpd_conformance.py                  # données brutes
poetry run python scripts/check_mpd_conformance.py --staging-rules  # avec les règles STAGING
```

Le script vide les tables `raw.*` et `core.*` : à lancer uniquement sur une base de développement.

## Qualité et tests

```bash
poetry run pytest                 # tests unitaires
poetry run ruff check .           # lint
poetry run ruff format .          # formatage
poetry run dbt build --project-dir dbt --profiles-dir dbt   # modèles et tests dbt
```

Pour `dbt build`, le DDL doit être appliqué avant et les variables `POSTGRES_*` exportées.

Sans les vraies données, le contrôle de conformité peut tourner sur le jeu synthétique :
`--data-dir tests/fixtures/data` (voir [`tests/fixtures/data/README.md`](tests/fixtures/data/README.md)).

## Contribuer

- `main` : version stable · `develop` : intégration · `feature/*` : une branche par sujet
- Une PR vers `develop` (puis `develop` → `main`) ; aucun push direct sur `main` ni `develop`.
- Merge possible quand :
  - la CI est verte : `lint`, `notebooks`, `dependencies`, `ddl`, `tests` ;
  - l'autre contributeur a approuvé la PR ;
  - les conversations sont résolues.
- Les notebooks sont versionnés sans leurs sorties (`nbstripout`, appliqué par pre-commit).
- Dependabot ouvre chaque semaine les PR de mise à jour des dépendances.

## Auteurs

- Maëva RODRIGUES ([@Maeva-RODRIGUES](https://github.com/Maeva-RODRIGUES))
- Alexandre Gire ([@Alexvruu](https://github.com/Alexvruu))

## Licence

Code sous licence [MIT](LICENSE). La licence MIT ne couvre pas les données : le jeu Telco Customer Churn (IBM, via Kaggle) et ses dérivés restent soumis aux droits de leurs auteurs (voir [Données](#données)).
