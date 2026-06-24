-- =============================================================================
-- analytics/risk_distribution.sql — risk score model validation queries
-- =============================================================================
-- These are the queries that prove the risk model works: fraud rate by
-- category, lift vs. baseline, and percent of fraud captured per volume
-- bucket. This is the evidence trail for why the model is weighted the way
-- it is in etl/risk_engine.py / config.yaml.

-- 1. Fraud rate and lift by risk category --------------------------------------------
WITH baseline AS (
    SELECT ROUND(100.0 * SUM(is_fraud) / COUNT(*), 4) AS baseline_rate
    FROM fact_transactions
)
SELECT
    f.risk_category,
    COUNT(*)                                            AS total_transactions,
    SUM(f.is_fraud)                                      AS total_fraud,
    ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)          AS fraud_rate_pct,
    ROUND(
        (100.0 * SUM(f.is_fraud) / COUNT(*)) / b.baseline_rate,
        2
    )                                                     AS lift_vs_baseline
FROM fact_transactions f
CROSS JOIN baseline b
GROUP BY f.risk_category, b.baseline_rate
ORDER BY fraud_rate_pct DESC;

-- 2. Percent of fraud captured by Medium+High Risk vs. volume share -----------------------
WITH baseline AS (
    SELECT COUNT(*) AS total_rows, SUM(is_fraud) AS total_fraud FROM fact_transactions
)
SELECT
    CASE WHEN risk_category IN ('Medium Risk', 'High Risk') THEN 'Medium + High Risk' ELSE 'Low Risk' END AS bucket,
    COUNT(*)                                                          AS total_transactions,
    ROUND(100.0 * COUNT(*) / b.total_rows, 2)                          AS pct_of_volume,
    SUM(is_fraud)                                                      AS total_fraud,
    ROUND(100.0 * SUM(is_fraud) / b.total_fraud, 2)                    AS pct_of_all_fraud_captured
FROM fact_transactions
CROSS JOIN baseline b
GROUP BY bucket, b.total_rows, b.total_fraud;

-- 3. Average risk score: fraud vs. normal -------------------------------------------------
SELECT
    CASE WHEN is_fraud = 1 THEN 'Fraud' ELSE 'Normal' END AS outcome,
    ROUND(AVG(risk_score), 2)                              AS avg_risk_score,
    COUNT(*)                                               AS total_transactions
FROM fact_transactions
GROUP BY outcome;

-- 4. Risk category volume distribution (for the donut/pie chart) -----------------------------
SELECT
    risk_category,
    COUNT(*)                                            AS total_transactions,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)   AS pct_of_total_volume
FROM fact_transactions
GROUP BY risk_category;
