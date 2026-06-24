"""
etl/validate.py
----------------
Validation stage: checks raw data against the rules in config.yaml, separates
clean rows from rejected ones, and produces a Data Quality Report (JSON) that
records exactly what was wrong and how much of it there was.

Design choice: rejected rows are *removed from the row count that proceeds
downstream* but never silently discarded without a trace — every rejection
reason is counted in the report, and the full set of rejected rows (with a
reason column) is available via validate()'s return value for audit.

Run standalone:
    python etl/validate.py
"""

import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from pipeline_utils import get_logger, load_config, resolve_path

logger = get_logger("validate")


def validate(df, cfg=None):
    """
    Validate a raw transactions DataFrame.

    Returns
    -------
    clean_df : pd.DataFrame
        Rows that passed every check, with duplicates dropped.
    rejected_df : pd.DataFrame
        Rows that failed at least one check, with a `_reject_reasons` column
        listing every rule each row violated (a row can fail more than one).
    report : dict
        Data quality report — see _build_report() for the schema.
    """
    cfg = cfg or load_config()
    rules = cfg["validation"]
    rows_in = len(df)
    logger.info(f"Validating {rows_in:,} rows against rules in config.yaml")

    issues = pd.DataFrame(index=df.index)

    # --- 1. Required columns present at all -------------------------------
    missing_cols = [c for c in rules["required_columns"] if c not in df.columns]
    if missing_cols:
        logger.error(f"Missing required columns: {missing_cols}")
        raise ValueError(
            f"Source data is missing required columns: {missing_cols}. "
            f"Cannot validate row-level rules without them."
        )

    # --- 2. Null checks on required-non-null columns -----------------------
    null_mask = pd.Series(False, index=df.index)
    for col in rules["reject_nulls_in"]:
        col_null = df[col].isna()
        issues[f"null_{col}"] = col_null
        null_mask |= col_null

    # --- 3. Amount range -----------------------------------------------------
    amount_too_low = df["amount"] < rules["amount_min"]
    amount_too_high = df["amount"] > rules["amount_max"]
    issues["invalid_amount_low"] = amount_too_low
    issues["invalid_amount_high"] = amount_too_high

    # --- 4. Type whitelist ----------------------------------------------------
    invalid_type = ~df["type"].isin(rules["allowed_types"])
    issues["invalid_type"] = invalid_type & ~df["type"].isna()  # null type already caught above

    # --- 5. Exact duplicate rows ----------------------------------------------
    dup_mask = pd.Series(False, index=df.index)
    if rules.get("drop_exact_duplicates", True):
        dup_mask = df.duplicated(keep="first")
        issues["duplicate_row"] = dup_mask

    # --- Assemble reject mask + per-row reasons -------------------------------
    reject_mask = issues.any(axis=1)

    def _reasons_for_row(row_issues):
        return [col for col, flagged in row_issues.items() if flagged]

    rejected_df = df[reject_mask].copy()
    if len(rejected_df) > 0:
        rejected_df["_reject_reasons"] = issues[reject_mask].apply(_reasons_for_row, axis=1)

    clean_df = df[~reject_mask].copy()

    report = _build_report(df, issues, reject_mask, rules)

    logger.info(
        f"Validation complete: {len(clean_df):,} clean rows, "
        f"{len(rejected_df):,} rejected ({report['summary']['rejection_rate_pct']}%)"
    )
    for reason, count in report["rejection_reasons"].items():
        if count > 0:
            logger.info(f"  - {reason}: {count:,}")

    return clean_df, rejected_df, report


def _build_report(df, issues, reject_mask, rules):
    rows_in = len(df)
    rows_rejected = int(reject_mask.sum())
    rows_clean = rows_in - rows_rejected

    null_reasons = {
        col.replace("null_", "null_in_"): int(issues[col].sum())
        for col in issues.columns
        if col.startswith("null_")
    }

    reasons = {
        **null_reasons,
        "invalid_amount_non_positive_or_below_min": int(issues["invalid_amount_low"].sum()),
        "invalid_amount_above_max_ceiling": int(issues["invalid_amount_high"].sum()),
        "invalid_transaction_type": int(issues["invalid_type"].sum()),
        "exact_duplicate_rows": int(issues["duplicate_row"].sum()) if "duplicate_row" in issues else 0,
    }

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "rows_processed": rows_in,
            "rows_clean": rows_clean,
            "rows_rejected": rows_rejected,
            "rejection_rate_pct": round(100 * rows_rejected / rows_in, 4) if rows_in else 0.0,
        },
        "rejection_reasons": reasons,
        "rules_applied": {
            "amount_min": rules["amount_min"],
            "amount_max": rules["amount_max"],
            "allowed_types": rules["allowed_types"],
            "required_non_null_columns": rules["reject_nulls_in"],
            "duplicates_checked": rules.get("drop_exact_duplicates", True),
        },
    }
    return report


def save_report(report, path=None, cfg=None):
    cfg = cfg or load_config()
    out_path = resolve_path(path) if path else resolve_path(cfg["paths"]["data_quality_report"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)
    logger.info(f"Data quality report written to {out_path}")
    return out_path


if __name__ == "__main__":
    from extract import extract

    raw_df = extract(sys.argv[1] if len(sys.argv) > 1 else None)
    clean, rejected, rpt = validate(raw_df)
    save_report(rpt)
    print(json.dumps(rpt, indent=2))
