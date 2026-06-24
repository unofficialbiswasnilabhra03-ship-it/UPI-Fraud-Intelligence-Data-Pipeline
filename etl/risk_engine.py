"""
etl/risk_engine.py
-------------------
Risk scoring stage: computes a weighted RiskScore (0-100) and a RiskCategory
label from the engineered features, using weights defined in config.yaml.

Every weight here was chosen because it showed measured fraud lift on this
dataset during EDA (see docs/data_dictionary.md) — not assumed importance.
state, deviceType, and UPIApp are deliberately excluded from this score
because they showed no meaningful lift; including them would manufacture a
signal that isn't there.

Run standalone:
    python etl/risk_engine.py
"""

import sys

import pandas as pd

from pipeline_utils import get_logger, load_config

logger = get_logger("risk_engine")


def _amount_score(amount, bins):
    for b in bins:
        if b["max_amount"] is None or amount < b["max_amount"]:
            return b["score"]
    return bins[-1]["score"]


def score_transactions(df, cfg=None):
    """
    Add RiskScore and RiskCategory columns to a feature-engineered DataFrame.
    Requires: type, amount, NightTransaction, DestEmptied (from transform.py).
    """
    cfg = cfg or load_config()
    model_cfg = cfg["risk_model"]
    df = df.copy()
    rows_in = len(df)
    logger.info(f"Scoring {rows_in:,} rows with the weighted risk model")

    bins = model_cfg["amount_score_bins"]
    df["AmountRiskScore"] = df["amount"].apply(lambda a: _amount_score(a, bins))

    high_risk_types = set(model_cfg["high_risk_types"])
    type_high = model_cfg["type_score"]["high_risk"]
    type_other = model_cfg["type_score"]["other"]
    df["TypeRiskScore"] = df["type"].apply(
        lambda t: type_high if t in high_risk_types else type_other
    )

    night_flagged = model_cfg["night_score"]["flagged"]
    night_not = model_cfg["night_score"]["not_flagged"]
    df["NightRiskScore"] = df["NightTransaction"] * (night_flagged - night_not) + night_not

    dest_flagged = model_cfg["dest_emptied_score"]["flagged"]
    dest_not = model_cfg["dest_emptied_score"]["not_flagged"]
    df["DestEmptiedScore"] = df["DestEmptied"] * (dest_flagged - dest_not) + dest_not

    df["RiskScore"] = (
        df["AmountRiskScore"]
        + df["TypeRiskScore"]
        + df["NightRiskScore"]
        + df["DestEmptiedScore"]
    )

    thresholds = model_cfg["category_thresholds"]

    def _category(score):
        if score >= thresholds["high_risk_min"]:
            return "High Risk"
        elif score >= thresholds["medium_risk_min"]:
            return "Medium Risk"
        return "Low Risk"

    df["RiskCategory"] = df["RiskScore"].apply(_category)

    logger.info("Risk scoring complete. Category distribution:")
    for cat, count in df["RiskCategory"].value_counts().items():
        logger.info(f"  - {cat}: {count:,} ({100*count/rows_in:.2f}%)")

    if "isFraud" in df.columns and df["isFraud"].sum() > 0:
        _log_validation(df)

    return df


def _log_validation(df):
    """Log the same validation metrics used to justify this model in the
    original EDA, so every pipeline run re-confirms the model still works on
    whatever data it was just given."""
    baseline_rate = 100 * df["isFraud"].mean()
    total_fraud = df["isFraud"].sum()

    high_risk = df[df["RiskCategory"] == "High Risk"]
    if len(high_risk) > 0:
        hr_rate = 100 * high_risk["isFraud"].mean()
        lift = hr_rate / baseline_rate if baseline_rate else 0
        logger.info(
            f"  Validation — High Risk: {len(high_risk):,} txns, "
            f"{hr_rate:.4f}% fraud rate, {lift:.1f}x baseline lift"
        )

    med_high = df[df["RiskCategory"].isin(["Medium Risk", "High Risk"])]
    if total_fraud > 0:
        pct_captured = 100 * med_high["isFraud"].sum() / total_fraud
        pct_volume = 100 * len(med_high) / len(df)
        logger.info(
            f"  Validation — Medium+High Risk: {pct_volume:.1f}% of volume "
            f"captures {pct_captured:.1f}% of all fraud"
        )


if __name__ == "__main__":
    from extract import extract
    from transform import transform
    from validate import validate

    raw_df = extract(sys.argv[1] if len(sys.argv) > 1 else None)
    clean_df, _, _ = validate(raw_df)
    featured_df = transform(clean_df)
    scored_df = score_transactions(featured_df)
    print(scored_df[["amount", "type", "RiskScore", "RiskCategory"]].head(10))
