"""
etl/transform.py
-----------------
Transform stage: derives time, amount, and behavioral features from validated
data. Every threshold (the night window, the high-amount cutoff, the amount
bucket edges) is read from config.yaml rather than hardcoded, so changing the
definition of "night" or "high amount" doesn't require touching this file.

Run standalone:
    python etl/transform.py
"""

import sys

import numpy as np
import pandas as pd

from pipeline_utils import get_logger, load_config

logger = get_logger("transform")


def transform(df, cfg=None):
    """
    Add derived features to a validated transactions DataFrame:
        hour, HighAmount, NightTransaction, AmountCategory,
        BalanceMismatch, DestEmptied

    Returns a new DataFrame; does not mutate the input in place.
    """
    cfg = cfg or load_config()
    feat_cfg = cfg["features"]
    df = df.copy()
    rows_in = len(df)
    logger.info(f"Transforming {rows_in:,} rows — deriving time/amount/behavioral features")

    # --- hour of day ---------------------------------------------------------
    df["hour"] = df["step"] % feat_cfg["hour_modulus"]

    # --- HighAmount ------------------------------------------------------------
    df["HighAmount"] = (df["amount"] > feat_cfg["high_amount_threshold"]).astype(int)

    # --- NightTransaction --------------------------------------------------------
    night_start = feat_cfg["night_hour_start"]
    night_end = feat_cfg["night_hour_end"]
    df["NightTransaction"] = (
        (df["hour"] >= night_start) & (df["hour"] <= night_end)
    ).astype(int)

    # --- AmountCategory ----------------------------------------------------------
    bins = feat_cfg["amount_category_bins"]
    df["AmountCategory"] = pd.cut(
        df["amount"],
        bins=[-np.inf, bins["low_max"], bins["medium_max"], np.inf],
        labels=["Low", "Medium", "High"],
        right=False,
    ).astype(str)

    # --- BalanceMismatch -----------------------------------------------------------
    tolerance = feat_cfg["balance_mismatch_tolerance"]
    expected_new_balance = df["oldbalanceOrg"] - df["amount"]
    df["BalanceMismatch"] = (
        (df["newbalanceOrig"] - expected_new_balance).abs() > tolerance
    ).astype(int)

    # --- DestEmptied -----------------------------------------------------------------
    df["DestEmptied"] = (
        (df["oldbalanceDest"] > 0) & (df["newbalanceDest"] == 0)
    ).astype(int)

    logger.info(
        f"Transform complete: {rows_in:,} rows, added 6 features "
        f"(hour, HighAmount, NightTransaction, AmountCategory, BalanceMismatch, DestEmptied)"
    )

    # Quick fraud-lift sanity log per feature — mirrors the EDA that justified
    # each feature's inclusion in the risk model, so a future re-run on new
    # data immediately shows if a signal has drifted.
    if "isFraud" in df.columns and df["isFraud"].sum() > 0:
        baseline_rate = 100 * df["isFraud"].mean()
        for col in ["HighAmount", "NightTransaction", "BalanceMismatch", "DestEmptied"]:
            flagged = df[df[col] == 1]
            if len(flagged) > 0:
                flagged_rate = 100 * flagged["isFraud"].mean()
                lift = flagged_rate / baseline_rate if baseline_rate else 0
                logger.info(f"  Lift check — {col}: {flagged_rate:.4f}% fraud rate ({lift:.1f}x baseline)")

    return df


if __name__ == "__main__":
    from extract import extract
    from validate import validate

    raw_df = extract(sys.argv[1] if len(sys.argv) > 1 else None)
    clean_df, _, _ = validate(raw_df)
    result = transform(clean_df)
    print(result.head())
    print(f"\nShape: {result.shape}")
    print(f"Columns: {list(result.columns)}")
