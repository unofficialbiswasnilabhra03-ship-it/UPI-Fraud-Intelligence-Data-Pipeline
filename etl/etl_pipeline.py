"""
etl/etl_pipeline.py
--------------------
Master pipeline runner. Orchestrates every stage in order:

    extract -> validate -> transform -> risk_engine -> load

Each stage's output is also written to disk at the corresponding layer
(data/staging, data/processed, data/warehouse) so the pipeline is
inspectable and resumable stage-by-stage, not just a black box that either
fully succeeds or fully fails.

Usage:
    python etl/etl_pipeline.py
    python etl/etl_pipeline.py --source data/raw/some_other_file.csv
    python etl/etl_pipeline.py --skip-load        # run through risk scoring only
"""

import argparse
import sys
import time

from extract import extract
from validate import validate, save_report
from transform import transform
from risk_engine import score_transactions
from load_postgres import (
    build_dimensions,
    build_fact_table,
    load_to_postgres,
    write_warehouse_csv_fallback,
)
from pipeline_utils import get_logger, load_config, resolve_path

logger = get_logger("etl_pipeline")


def run(source_path=None, skip_load=False):
    cfg = load_config()
    start = time.time()
    logger.info("=" * 70)
    logger.info("UPI Fraud Intelligence Data Pipeline — run started")
    logger.info("=" * 70)

    # --- EXTRACT --------------------------------------------------------------
    logger.info("[1/5] EXTRACT")
    raw_df = extract(source_path)

    # --- VALIDATE ---------------------------------------------------------------
    logger.info("[2/5] VALIDATE")
    clean_df, rejected_df, report = validate(raw_df, cfg)
    save_report(report, cfg=cfg)

    max_rejection_rate = cfg["pipeline"]["fail_on_validation_error_rate_above"]
    actual_rate = report["summary"]["rejection_rate_pct"] / 100
    if actual_rate > max_rejection_rate:
        logger.error(
            f"Validation rejection rate {actual_rate:.2%} exceeds configured "
            f"threshold {max_rejection_rate:.2%}. Aborting pipeline before load."
        )
        raise RuntimeError(
            f"Data quality gate failed: {actual_rate:.2%} of rows rejected "
            f"(threshold: {max_rejection_rate:.2%}). See the data quality "
            f"report at {cfg['paths']['data_quality_report']} for details."
        )

    staging_path = resolve_path(cfg["paths"]["staging_file"])
    staging_path.parent.mkdir(parents=True, exist_ok=True)
    clean_df.to_csv(staging_path, index=False)
    logger.info(f"Staged {len(clean_df):,} validated rows to {staging_path}")

    # --- TRANSFORM -----------------------------------------------------------------
    logger.info("[3/5] TRANSFORM")
    featured_df = transform(clean_df, cfg)

    # --- RISK ENGINE ------------------------------------------------------------------
    logger.info("[4/5] RISK ENGINE")
    scored_df = score_transactions(featured_df, cfg)

    processed_path = resolve_path(cfg["paths"]["processed_file"])
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    scored_df.to_csv(processed_path, index=False)
    logger.info(f"Wrote {len(scored_df):,} scored rows to {processed_path}")

    # --- LOAD --------------------------------------------------------------------------
    if skip_load:
        logger.info("[5/5] LOAD — skipped (--skip-load passed)")
    else:
        logger.info("[5/5] LOAD")
        dims, df_with_keys = build_dimensions(scored_df)
        fact_df = build_fact_table(df_with_keys)
        write_warehouse_csv_fallback(fact_df, dims, cfg)
        try:
            load_to_postgres(dims, fact_df, cfg=cfg)
        except Exception as e:
            logger.warning(
                f"PostgreSQL load failed or unreachable ({e}). Warehouse CSVs "
                f"were written to data/warehouse/ regardless — re-run load_postgres.py "
                f"once a database connection is available."
            )

    elapsed = time.time() - start
    logger.info("=" * 70)
    logger.info(f"Pipeline run complete in {elapsed:.1f}s")
    logger.info(
        f"  Raw rows in:      {len(raw_df):,}\n"
        f"                    Clean rows:       {len(clean_df):,}\n"
        f"                    Rejected rows:    {len(rejected_df):,}\n"
        f"                    Final scored rows: {len(scored_df):,}"
    )
    logger.info("=" * 70)

    return scored_df


def main():
    parser = argparse.ArgumentParser(description="Run the UPI Fraud Intelligence ETL pipeline")
    parser.add_argument("--source", default=None, help="Path to a raw source file (overrides config.yaml)")
    parser.add_argument("--skip-load", action="store_true", help="Run extract through risk scoring, skip the load stage")
    args = parser.parse_args()

    try:
        run(source_path=args.source, skip_load=args.skip_load)
    except Exception:
        logger.exception("Pipeline run failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
