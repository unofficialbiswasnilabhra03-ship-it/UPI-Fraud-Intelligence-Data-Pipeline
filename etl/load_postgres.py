"""
etl/load_postgres.py
---------------------
Load stage: builds the star-schema dimension tables (dim_date, dim_state,
dim_device, dim_app) from the scored data, maps each transaction row to its
dimension surrogate keys, and loads the resulting fact_transactions table
into PostgreSQL in batches.

Requires the DDL in warehouse/ddl/ to have been run first (CREATE TABLE
statements for fact_transactions and all four dimensions) — this module
populates tables, it does not create them. See warehouse/ddl/*.sql.

Connection comes from environment variables (PGHOST, PGPORT, PGDATABASE,
PGUSER, PGPASSWORD), falling back to config.yaml's local-dev defaults only
if the corresponding env var is unset.

Run standalone:
    python etl/load_postgres.py
"""

import sys

import pandas as pd

try:
    from sqlalchemy import create_engine
    _SQLALCHEMY_AVAILABLE = True
except ImportError:
    _SQLALCHEMY_AVAILABLE = False

from pipeline_utils import get_logger, load_config

logger = get_logger("load_postgres")


def build_dimensions(df):
    """
    Derive the four dimension tables from the scored fact data.
    Returns a dict of {table_name: DataFrame} plus the original df with
    surrogate foreign keys attached (state_id, device_id, app_id, date_id).
    """
    df = df.copy()

    # --- dim_date: one row per (day-of-step, hour) combination -------------------
    # 'step' is a simulated hour counter; day = step // 24, hour = step % 24.
    df["_day_number"] = df["step"] // 24
    dim_date = (
        df[["_day_number", "hour"]]
        .drop_duplicates()
        .sort_values(["_day_number", "hour"])
        .reset_index(drop=True)
    )
    dim_date["date_id"] = dim_date.index + 1
    dim_date["day"] = dim_date["_day_number"]
    dim_date["month"] = (dim_date["_day_number"] // 30) + 1   # simulated month, 30-day buckets
    dim_date["year"] = 1                                       # single simulated year
    dim_date = dim_date[["date_id", "day", "month", "year", "hour"]]

    # --- dim_state ------------------------------------------------------------------
    states = sorted(df["stateOrig"].dropna().unique())
    dim_state = pd.DataFrame({"state_id": range(1, len(states) + 1), "state_name": states})

    # --- dim_device -------------------------------------------------------------------
    devices = sorted(df["deviceType"].dropna().unique())
    dim_device = pd.DataFrame({"device_id": range(1, len(devices) + 1), "device_type": devices})

    # --- dim_app -----------------------------------------------------------------------
    apps = sorted(df["UPIApp"].dropna().unique())
    dim_app = pd.DataFrame({"app_id": range(1, len(apps) + 1), "upi_app": apps})

    # --- map foreign keys back onto the fact rows ---------------------------------------
    date_key_map = {
        (row["day"], row["hour"]): row["date_id"] for _, row in dim_date.iterrows()
    }
    df["date_id"] = df.apply(lambda r: date_key_map[(r["_day_number"], r["hour"])], axis=1)

    state_key_map = dict(zip(dim_state["state_name"], dim_state["state_id"]))
    df["state_id"] = df["stateOrig"].map(state_key_map)

    device_key_map = dict(zip(dim_device["device_type"], dim_device["device_id"]))
    df["device_id"] = df["deviceType"].map(device_key_map)

    app_key_map = dict(zip(dim_app["upi_app"], dim_app["app_id"]))
    df["app_id"] = df["UPIApp"].map(app_key_map)

    df = df.drop(columns=["_day_number"])

    logger.info(
        f"Built dimensions — dim_date: {len(dim_date):,} rows, "
        f"dim_state: {len(dim_state)}, dim_device: {len(dim_device)}, dim_app: {len(dim_app)}"
    )

    dims = {
        "dim_date": dim_date,
        "dim_state": dim_state,
        "dim_device": dim_device,
        "dim_app": dim_app,
    }
    return dims, df


def build_fact_table(df_with_keys):
    """Select and rename columns into the fact_transactions schema (see
    warehouse/ddl/fact_transactions.sql for the matching CREATE TABLE)."""
    fact_cols = {
        "nameOrig": "transaction_id",   # source data uses nameOrig as the per-transaction ID
        "amount": "amount",
        "type": "transaction_type",
        "RiskScore": "risk_score",
        "RiskCategory": "risk_category",
        "isFraud": "is_fraud",
        "date_id": "date_id",
        "state_id": "state_id",
        "device_id": "device_id",
        "app_id": "app_id",
    }
    missing = [c for c in fact_cols if c not in df_with_keys.columns]
    if missing:
        raise ValueError(f"Cannot build fact table — missing source columns: {missing}")

    fact = df_with_keys[list(fact_cols.keys())].rename(columns=fact_cols)
    fact["is_fraud"] = fact["is_fraud"].astype(int)
    return fact


def get_engine(cfg=None):
    """
    Build a SQLAlchemy engine from config.yaml's database section. The
    config values are already environment-variable-interpolated by
    pipeline_utils.load_config(), so this just assembles the connection URL.
    """
    if not _SQLALCHEMY_AVAILABLE:
        raise ImportError(
            "sqlalchemy is not installed. Install it with "
            "`pip install sqlalchemy psycopg2-binary` to enable PostgreSQL loading. "
            "The pipeline will still write CSV outputs to data/warehouse/ without it."
        )
    cfg = cfg or load_config()
    db = cfg["database"]
    url = f"{db['driver']}://{db['user']}:{db['password']}@{db['host']}:{db['port']}/{db['name']}"
    return create_engine(url)


def load_to_postgres(dims, fact_df, engine=None, cfg=None, chunk_size=None):
    """
    Load all four dimension tables and the fact table into PostgreSQL.
    Dimensions are loaded with if_exists='replace' (they're small, fully
    rebuilt each run); the fact table uses the if_exists strategy from
    config.yaml (default: append), loaded in chunks for large datasets.
    """
    cfg = cfg or load_config()
    db_cfg = cfg["database"]
    engine = engine or get_engine(cfg)
    chunk_size = chunk_size or cfg["pipeline"]["chunk_size"]

    for table_name, dim_df in dims.items():
        logger.info(f"Loading {table_name} ({len(dim_df):,} rows) — if_exists=replace")
        dim_df.to_sql(table_name, engine, if_exists="replace", index=False)

    fact_table = db_cfg["fact_table"]
    if_exists = db_cfg["if_exists"]
    logger.info(
        f"Loading {fact_table} ({len(fact_df):,} rows) in chunks of {chunk_size:,}, "
        f"if_exists={if_exists}"
    )
    fact_df.to_sql(
        fact_table,
        engine,
        if_exists=if_exists,
        index=False,
        chunksize=chunk_size,
        method="multi",
    )
    logger.info(f"Load complete: {fact_table} and {len(dims)} dimension tables written.")


def write_warehouse_csv_fallback(fact_df, dims, cfg=None):
    """
    Always write the fact + dimension tables to data/warehouse/ as CSV,
    independent of whether a live PostgreSQL connection succeeds. This keeps
    the pipeline runnable end-to-end (and the warehouse outputs inspectable)
    in environments without a running Postgres instance — e.g. local dev
    before docker-compose up, or CI.
    """
    from pipeline_utils import resolve_path

    cfg = cfg or load_config()
    warehouse_dir = resolve_path(cfg["paths"]["warehouse_dir"])
    warehouse_dir.mkdir(parents=True, exist_ok=True)

    fact_path = resolve_path(cfg["paths"]["warehouse_fact_file"])
    fact_df.to_csv(fact_path, index=False)
    logger.info(f"Wrote fact table CSV fallback to {fact_path}")

    for name, dim_df in dims.items():
        dim_path = warehouse_dir / f"{name}.csv"
        dim_df.to_csv(dim_path, index=False)
        logger.info(f"Wrote {name} CSV fallback to {dim_path}")


if __name__ == "__main__":
    from extract import extract
    from validate import validate
    from transform import transform
    from risk_engine import score_transactions

    raw_df = extract(sys.argv[1] if len(sys.argv) > 1 else None)
    clean_df, _, _ = validate(raw_df)
    featured_df = transform(clean_df)
    scored_df = score_transactions(featured_df)

    dims, df_with_keys = build_dimensions(scored_df)
    fact_df = build_fact_table(df_with_keys)

    # Always write the CSV fallback so the pipeline is verifiable without Postgres
    write_warehouse_csv_fallback(fact_df, dims)

    try:
        load_to_postgres(dims, fact_df)
    except Exception as e:
        logger.warning(
            f"PostgreSQL load failed or no server reachable ({e}). "
            f"Warehouse CSVs were still written to data/warehouse/ — "
            f"run warehouse/ddl/*.sql against a live Postgres instance and "
            f"re-run this script once a connection is available."
        )
