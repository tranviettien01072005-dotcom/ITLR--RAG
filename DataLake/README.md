# Data Lakehouse on the Olist E-Commerce Dataset

An end-to-end, fully containerized **Data Lakehouse**: raw operational data is ingested from MySQL into a MinIO-backed Delta Lake, refined through a Medallion architecture (Bronze → Silver → Gold → Platinum) with Spark orchestrated by Dagster, analyzed in Metabase, and served through an ML-powered Streamlit app (sentiment analysis on customer reviews, tracked with MLflow).

## Architecture

```mermaid
flowchart LR
    subgraph Source
        K[Kaggle: Olist dataset] --> M[(MySQL)]
    end

    subgraph Lakehouse["Data Lake (MinIO + Delta Lake)"]
        B[Bronze<br/>raw data] --> S[Silver<br/>cleaned & conformed]
        S --> G[Gold<br/>star schema]
        G --> P[Platinum<br/>business marts]
    end

    M -->|Dagster + Spark| B

    subgraph Serving
        MB[Metabase dashboards]
        ML[MLflow<br/>sentiment model]
        ST[Streamlit app]
    end

    P --> MB
    S --> ML
    ML --> ST

    HM[Hive Metastore] -.catalog.- Lakehouse
    TS[Spark Thrift Server] -.SQL access.- Lakehouse
```

**Stack:** Dagster (orchestration) · Apache Spark 3.3 (processing) · Delta Lake (ACID table format) · MinIO (object storage) · Hive Metastore (catalog) · **Trino** (interactive SQL) · **Kafka + Debezium** (CDC streaming from MySQL) · **dbt** (SQL transformations on Trino) · MySQL (source system) · Metabase (BI) · MLflow (experiment tracking) · Streamlit (app) · Docker Compose (infrastructure)

## Medallion layers & loading strategy

| Layer | Content | Write strategy |
|---|---|---|
| Bronze | Raw data, exactly as extracted from MySQL | `append` — never mutate the source of truth |
| Silver | Cleaned, validated, schema-conformed tables | `overwrite` — rebuilt from Bronze each run |
| Gold | Star schema: dimensions + fact table | `upsert` — update existing keys, insert new ones |
| Platinum | Aggregated business marts (sales cube) | `upsert` |

All lake tables are stored as **Delta/Parquet** on MinIO.

## Quick start

Prerequisites: Docker with ~8 GB RAM available.

```bash
# 1. Configure environment; fill every required credential with a distinct secret.
cp env.example .env

# 2. Start the platform
docker compose up -d --build

# 3. Load the Olist dataset into MySQL (source system simulation)
make mysql_create
make mysql_load
```

Then open the **Dagster UI at http://localhost:3001** and materialize the assets (Bronze → Silver → Gold → Platinum → ML).

Before starting, provision `MINIO_LAKE_USER/PASSWORD` as a MinIO data-plane account with
access to the configured lake bucket and `mlflow` bucket. The bootstrap `mc` service
creates the MLflow bucket, not an administrator-equivalent data account. Trino, Hadoop,
Spark and Dagster use this pair; legacy `MINIO_ACCESS_KEY/SECRET_KEY` remains a paired
Dagster compatibility fallback. Never combine a new username with a legacy secret.
`METASTORE_DB_USER/PASSWORD` configure the MariaDB account used by Hive; root credentials
are separate. Existing volumes need an explicit administrator-led credential rotation;
changing environment variables does not change existing database users.

The Olist SQL pages require `MYSQL_CHATBOT_USER/PASSWORD` with **SELECT-only grants on
approved Olist tables**. They refuse root/admin fallback. The SQL assistant accepts a
conservative reporting subset, wraps results in an outer limit of 200, and executes in
a read-only transaction with MySQL's 5-second SELECT timeout. Unknown/UDF functions,
recursive CTEs and SQL comments are rejected. Use single quotes for text literals.

The optional Streamlit SQL assistant retains its legacy direct `ChatOpenAI` generation
path, separate from ITLR's central LLM client. It is outside the primary production
Compose stack; ITLR's local-only provider routing does not apply to that separate page.
No paid provider call was made during this remediation.

### Service endpoints

| Service | URL / port |
|---|---|
| Dagster (orchestrator UI) | http://localhost:3001 |
| MinIO console | http://localhost:9001 (credentials from `.env`: MINIO_ROOT_USER / MINIO_ROOT_PASSWORD) |
| Trino (SQL engine) | http://localhost:8082 |
| Metabase (BI) | http://localhost:3000 |
| MLflow | http://localhost:7893 |
| Streamlit app | http://localhost:8501 |
| Jupyter (Spark notebook) | http://localhost:8888 |
| Spark master UI | http://localhost:8081 |
| Spark Thrift Server (JDBC) | localhost:10000 |
| Debezium Connect (REST) | http://localhost:8083 |
| Kafka broker | kafka:9092 (inside the compose network) |
| MySQL (source) | localhost:3307 |

## Interactive SQL with Trino

Trino queries every Delta table in the lake through the shared Hive Metastore — no Spark job needed:

```bash
make to_trino
# trino> SELECT * FROM gold.fact_table LIMIT 10;
# trino> SHOW SCHEMAS;   -- bronze, silver, gold, platinum
```

The `lakehouse` catalog is configured in [docker_image/trino/catalog/lakehouse.properties](docker_image/trino/catalog/lakehouse.properties).

## CDC streaming with Kafka + Debezium

Debezium tails the MySQL binlog and streams every insert/update/delete on the `olist` database into Kafka topics (`olist.olist.<table>`):

```bash
# Register the connector (once, after the stack is up)
make register_cdc
make cdc_status

# Watch change events
docker exec kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 --topic olist.olist.orders --from-beginning
```

Connector config lives in [cdc/register-mysql-connector.json](cdc/register-mysql-connector.json).
Provision a dedicated replication/snapshot account and set `MYSQL_CDC_USER/PASSWORD`.
`make register_cdc` renders credentials in memory and PUTs the fixed connector config;
the JSON template contains no password and must not be posted unrendered.

### Streaming CDC into Bronze

The raw Delta sink checkpoints Kafka consumption. The typed `foreachBatch` sink deduplicates
stable event hashes and merges on retry, including retry after a partial multi-table write.
Deletes retain their before-image and `_cdc_deleted=true`; typed Bronze is change history,
not a current-state table. Legacy rows without event IDs cannot be retroactively matched
to raw events; migration adds metadata columns once and preserves those rows.

```bash
make stream_cdc          # raw events -> append-only Delta table bronze.cdc_events
make stream_cdc_tables   # parse payload.after per source table -> bronze.cdc_<table> (typed, schema drift merged)
```

## dbt transformations

The [dbt/](dbt/) project builds Platinum-layer marts on Trino from the Gold star schema (`monthly_revenue`, `revenue_by_category`), with schema tests:

```bash
make dbt_build   # runs dbt build (models + tests) against Trino
```

## Machine learning

Customer review comments (Portuguese) from the Silver layer are cleaned, vectorized with TF-IDF, and classified as positive/negative with Logistic Regression. Runs are tracked in MLflow with artifacts stored on MinIO.

Raw text is split before fitting. A scikit-learn Pipeline keeps TF-IDF inside each
GridSearchCV fold; the refitted classifier and matching vectorizer are logged together.
The performance table below is historical; the revised training path has not been
retrained on the full Olist dataset during this remediation.

Current model performance on the held-out test set (8,196 reviews):

| | precision | recall | f1 |
|---|---|---|---|
| negative | 0.87 | 0.84 | 0.85 |
| positive | 0.91 | 0.93 | 0.92 |
| **accuracy** | | | **0.90** |

The Streamlit app serves the model: browse reviews, predict sentiment for new comments, and chat with the data.

## Project structure

```
├── docker-compose.yaml        # All 16 services
├── docker_image/              # Custom images & config (Spark, Dagster, MLflow, Streamlit, Hive Metastore, Trino)
├── etl_pipeline/              # Dagster code location
│   └── etl_pipeline/
│       ├── assets/            # bronze / silver / gold / platinum / ml / eda assets
│       └── resources/         # MySQL, MinIO, Spark IO managers
├── dbt/                       # dbt project: Platinum marts on Trino
├── cdc/                       # Debezium MySQL connector config
├── app/                       # Streamlit multi-page app
├── dataset/                   # Olist CSV files (loaded into MySQL)
├── load_dataset_into_mysql/   # SQL bootstrap scripts
└── Makefile                   # DB loading / Trino / CDC / dbt shortcuts
```

## Dataset

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) — ~100k orders (2016–2018) across 9 relational tables: orders, order items, payments, reviews, customers, sellers, products, geolocation, and category translations.

The CSVs are **not committed to the repo** (~120MB, gitignored). Download the dataset from Kaggle and extract the 9 CSVs into `DataLake/dataset/` before running `make mysql_load`.

## Roadmap

- [x] Trino for interactive SQL over the lake
- [x] CDC streaming ingestion from MySQL (Debezium + Kafka)
- [x] dbt models for the Platinum layer (on Trino)
- [x] Spark Structured Streaming: CDC topics → Bronze Delta table
- [x] Data quality: Dagster asset checks + unit tests in CI
- [x] Parse raw CDC events into typed Bronze tables
- [ ] Incremental Silver refresh from CDC tables
- [ ] Deploy to cloud free tier with Terraform

## Author

**Tào Việt Đức** — [@taovietducofficial](https://github.com/taovietducofficial) · taovietduc.work@gmail.com

Originally built as my university thesis project, then developed further: repository cleanup and CI, Trino integration, Kafka + Debezium CDC streaming, and the dbt layer, with the roadmap above in progress.

## License

Proprietary — all rights reserved. See [LICENSE](LICENSE).

## ITLR integration

The sibling ITLR application has a bidirectional snapshot bridge for PostgreSQL learning
records and approved educational resources. Configuration, lifecycle, provenance and
verification are documented in [ITLR Data Lake integration](../docs/DATALAKE.md).
The Dagster `sync_itlr_interactions` job uses `ITLR_PG_*` variables independently of
Dagster's metadata database. The standalone bridge can point at this stack's MinIO.

ITLR Silver preserves `lesson_id`, including two lessons completed at the same time.
Gold overwrites the current interaction snapshot so removed progress/status records do
not linger; it is not a durable event log. Source tables are extracted separately, so
Dagster's four-table reads do not claim the bridge's repeatable-read snapshot guarantee.

Remediation checks use real scikit-learn CV plus SQL/CDC/asset control-flow doubles in
`tests/test_datalake_runtime_fixes.py`, `tests/test_datalake_ml.py` and
`tests/test_datalake_security.py`. Spark/Delta, Streamlit/MySQL and the complete stack
have not been started in this remediation; those integration gates remain unverified.

The legacy example `etl_pipeline/etl_pipeline/notebooks/SQL_Data_Analysis.ipynb`
targets a separate AdventureWorks SQL Server through ODBC/pyodbc. Its imports are
commented out; it needs its own SQL Server, driver, credentials and restored imports
before it can be run. It is not the notebook selected by the Dagster EDA asset and is
not mounted in the normal Jupyter work directory. It is retained as an upstream example,
not evidence that the ITLR/DataLake stack has passed end-to-end validation.
