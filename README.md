# UPI Fraud Intelligence Data Pipeline

A production-style data engineering pipeline for UPI transaction fraud
detection: config-driven ETL, automated data quality validation, a star
schema warehouse, and a SQL reporting layer feeding a Power BI dashboard.

![Python](https://img.shields.io/badge/Python-3.x-blue)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Warehouse-blue)
![PowerBI](https://img.shields.io/badge/PowerBI-Dashboard-yellow)
![ETL](https://img.shields.io/badge/ETL-Config--Driven-green)

---

## What this is

This started as a data analytics project (EDA + a hand-built risk score over
1M+ simulated UPI transactions) and was restructured into a proper data
engineering pipeline: every transformation is config-driven instead of
hardcoded, every load is validated and logged, the warehouse is a real star
schema instead of one flat table, and the whole thing runs end-to-end with a
single command.

```
python etl/etl_pipeline.py
```

That one command runs extract → validate → transform → risk_engine → load,
writes a data quality report, stages intermediate outputs at every layer,
and populates the warehouse — either PostgreSQL directly, or CSV fallback
files if no database connection is configured.

## Architecture

![Architecture](docs/architecture.png)

Every stage reads its thresholds, paths, and weights from
`config/config.yaml` — nothing is hardcoded inside the ETL scripts. Changing
the night-transaction window or the high-amount cutoff means editing the
config file, not the code. Every stage also logs to `logs/pipeline.log`
through a shared logger (`etl/pipeline_utils.py`), so a single log file
shows the full run history across every component.

## Repository structure

```
UPI-Fraud-Intelligence-Data-Pipeline/
│
├── data/
│   ├── raw/             upi_transactions.csv (1,000-row stratified sample)
│   ├── staging/         validated_transactions.csv — post data-quality-gate
│   ├── processed/       fraud_features.csv — post feature engineering + risk scoring
│   └── warehouse/       fact_transactions.csv + 4 dimension CSVs (Postgres-load fallback)
│
├── config/
│   └── config.yaml      every threshold, path, weight, and DB connection setting
│
├── logs/
│   ├── pipeline.log             full run log from every ETL stage
│   └── data_quality_report.json generated fresh on every run
│
├── etl/
│   ├── pipeline_utils.py   shared config loader + logger
│   ├── extract.py          CSV / JSON / Excel ingestion
│   ├── validate.py         data quality rules + report generation
│   ├── transform.py        feature engineering (hour, night flag, amount buckets, etc.)
│   ├── risk_engine.py      weighted risk scoring (config-driven weights)
│   ├── load_postgres.py    star-schema dimension building + warehouse load
│   └── etl_pipeline.py     master runner — orchestrates all five stages
│
├── warehouse/
│   ├── ddl/                 CREATE TABLE statements: fact_transactions + 4 dims
│   └── views/                fraud_summary, state_risk_summary, device_risk_summary
│
├── analytics/
│   ├── fraud_kpis.sql        Executive Dashboard query set
│   ├── risk_distribution.sql risk model validation queries
│   └── app_analysis.sql      UPI app-level breakdown
│
├── powerbi/
│   ├── Dashboard_Guide.md    exact DAX + per-page visual spec, written for the star schema
│   ├── README_PBIX_NOTE.md
│   └── screenshots/          6 mockup PNGs showing the target dashboard pages
│
├── docs/
│   ├── architecture.png      the diagram above
│   ├── star_schema.png       fact + dimension table ERD
│   └── data_dictionary.md    every field, every derivation, every validated statistic
│
├── requirements.txt
└── README.md
```

## Running it

```bash
pip install -r requirements.txt

# Run the full pipeline (extract through load)
python etl/etl_pipeline.py

# Run through risk scoring only, skip the database load
python etl/etl_pipeline.py --skip-load

# Point at a different source file
python etl/etl_pipeline.py --source data/raw/some_other_file.csv

# Run any single stage standalone, e.g. to inspect validation in isolation
python etl/validate.py data/raw/upi_transactions.csv
```

Database connection comes from environment variables (`PGHOST`, `PGPORT`,
`PGDATABASE`, `PGUSER`, `PGPASSWORD`), falling back to local-dev defaults in
`config.yaml` if unset. If `sqlalchemy`/`psycopg2` aren't installed, or no
Postgres server is reachable, the pipeline still completes — it writes the
fact and dimension tables to `data/warehouse/*.csv` regardless, logs a clear
warning, and exits cleanly rather than crashing.

To stand up the warehouse in a real PostgreSQL instance, run the DDL first:

```bash
psql -d upi_fraud -f warehouse/ddl/dim_date.sql
psql -d upi_fraud -f warehouse/ddl/dim_state.sql
psql -d upi_fraud -f warehouse/ddl/dim_device.sql
psql -d upi_fraud -f warehouse/ddl/dim_app.sql
psql -d upi_fraud -f warehouse/ddl/fact_transactions.sql   # has FKs to the 4 tables above — run last
psql -d upi_fraud -f warehouse/views/fraud_summary.sql
psql -d upi_fraud -f warehouse/views/state_risk_summary.sql
psql -d upi_fraud -f warehouse/views/device_risk_summary.sql

python etl/etl_pipeline.py
```

## Data quality

Every run produces `logs/data_quality_report.json`:

```json
{
  "summary": {
    "rows_processed": 1000,
    "rows_clean": 1000,
    "rows_rejected": 0,
    "rejection_rate_pct": 0.0
  },
  "rejection_reasons": {
    "null_in_stateOrig": 0,
    "invalid_amount_non_positive_or_below_min": 0,
    "invalid_transaction_type": 0,
    "exact_duplicate_rows": 0
  }
}
```

The validation logic was tested against deliberately corrupted data during
development (injected nulls, negative amounts, an invalid type, duplicate
rows) and correctly caught and counted every injected error before being run
against the real dataset — it's not just counting zeros because it never
checks anything. `etl_pipeline.py` also enforces a configurable rejection-rate
gate (`pipeline.fail_on_validation_error_rate_above` in `config.yaml`,
default 5%) — if a run's rejection rate exceeds that threshold, the pipeline
aborts before loading bad data into the warehouse, rather than loading it
silently.

## The risk model

Unchanged in substance from the original analysis, now driven entirely by
`config.yaml` instead of hardcoded constants in `risk_scoring.py`:

```
RiskScore = AmountRiskScore + TypeRiskScore + NightRiskScore + DestEmptiedScore
```

Every weight is backed by a measured fraud-rate lift on the full
1,048,575-row dataset — see `docs/data_dictionary.md` for the complete
evidence table. Headline results:

- **High Risk** bucket (0.63% of volume) → **3.25%** fraud rate → **29.8x** lift
- **Medium + High Risk** (39.1% of volume) → captures **84.4%** of all fraud
- `stateOrig`, `UPIApp`, `deviceType` tested and found non-predictive
  (1.4x–2.2x spread vs. 11.3x–29.8x for the features actually used) —
  deliberately excluded from the score, retained only as warehouse
  dimensions for slicing

## What's genuinely verified vs. what isn't

In the interest of not overstating what's been tested:

- **Verified end-to-end on the real 1,048,575-row dataset**: extract →
  validate → transform → risk_engine. Every number above was reproduced
  exactly by this pipeline, matching the original analysis.
- **Verified for correctness, but via SQLite rather than PostgreSQL**: the
  star schema DDL and the `warehouse/views` and `analytics/*.sql` queries
  were tested against a SQLite database loaded with this pipeline's real
  output (foreign keys, joins, window functions, `FILTER (WHERE ...)`
  clauses all checked). This confirms the schema and query logic are
  structurally sound, but it is not the same as running them against a live
  PostgreSQL server — there's no environment with a running Postgres
  instance available to test against directly. `load_postgres.py` itself is
  written against the real `psycopg2`/SQLAlchemy API and degrades gracefully
  (clear warning, CSV fallback still written) if those packages or a live
  connection aren't available — but the actual `INSERT`/`COPY` path into
  Postgres hasn't been exercised against a real server.
- **Not built**: the actual `UPI_Fraud_Dashboard.pbix`. Power BI Desktop is
  Windows-only and can't run in this build environment — `powerbi/Dashboard_Guide.md`
  has the exact DAX and visual specs to build it directly against the star
  schema, and `powerbi/screenshots/` shows mockups of the target pages.

## Interview talking points

**Why config-driven instead of hardcoded?** Every threshold that defines
"night," "high amount," or a risk category boundary is a business decision,
not a code change. Putting them in `config.yaml` means a fraud analyst can
propose "let's test a 6-hour night window instead of 5" without touching
Python, and the change is one line in a diff instead of buried in a function.

**Why a star schema instead of one flat table?** Three reasons: it matches
how BI tools expect data (Power BI's relationship model is built for star
schemas), it normalizes the 28 states / 15 apps / 10 devices instead of
repeating those strings across a million rows, and it makes the "this
dimension doesn't predict fraud" finding a property of the schema (a
dimension table that exists for filtering, not for the fact table's risk
calculation) rather than just a comment in documentation.

**Why log every stage instead of just printing?** A `print()` statement
disappears when the terminal closes. A structured log line with a timestamp,
level, and stage name is what lets you debug a 2am pipeline failure by
reading `logs/pipeline.log`, and it's the same mechanism a real production
scheduler (Airflow, Dagster, cron + log aggregation) would expect to consume.

**What would you add next?** A real orchestrator (Airflow/Dagster) instead
of a single Python script calling functions in sequence; incremental loads
keyed on a watermark column instead of full reprocessing; and a trained
classifier (see the original analytics README's limitations section) sitting
alongside the rule-based `risk_engine.py` as a second, comparable scoring path.
