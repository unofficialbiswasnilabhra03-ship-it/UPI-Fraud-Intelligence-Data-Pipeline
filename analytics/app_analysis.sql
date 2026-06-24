-- =============================================================================
-- analytics/app_analysis.sql — UPI app-level breakdown
-- =============================================================================
-- Queries backing the App slicing view. Per the project's key finding,
-- UPI App shows no meaningful fraud-rate difference across categories
-- (0.081%-0.124% range) -- these queries exist to make that finding
-- checkable against live warehouse data, not just to rank apps by volume.

-- 1. Fraud rate by UPI app, with spread vs. baseline ----------------------------------------
WITH baseline AS (
    SELECT ROUND(100.0 * SUM(is_fraud) / COUNT(*), 4) AS baseline_rate
    FROM fact_transactions
)
SELECT
    a.upi_app,
    COUNT(*)                                            AS total_transactions,
    SUM(f.is_fraud)                                      AS total_fraud,
    ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)          AS fraud_rate_pct,
    ROUND(
        (100.0 * SUM(f.is_fraud) / COUNT(*)) / b.baseline_rate,
        2
    )                                                     AS lift_vs_baseline
FROM fact_transactions f
JOIN dim_app a ON f.app_id = a.app_id
CROSS JOIN baseline b
GROUP BY a.upi_app, b.baseline_rate
ORDER BY total_fraud DESC;

-- 2. Min/max fraud rate spread across all apps (the "non-predictive" check) -------------------
WITH per_app AS (
    SELECT
        a.upi_app,
        ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4) AS fraud_rate_pct
    FROM fact_transactions f
    JOIN dim_app a ON f.app_id = a.app_id
    GROUP BY a.upi_app
)
SELECT
    MIN(fraud_rate_pct)                              AS min_fraud_rate_pct,
    MAX(fraud_rate_pct)                              AS max_fraud_rate_pct,
    ROUND(MAX(fraud_rate_pct) / NULLIF(MIN(fraud_rate_pct), 0), 2) AS spread_ratio,
    COUNT(*)                                          AS total_apps
FROM per_app;

-- 3. Transaction volume share by app (for a pie/bar chart) ---------------------------------------
SELECT
    a.upi_app,
    COUNT(*)                                            AS total_transactions,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)   AS pct_of_total_volume
FROM fact_transactions f
JOIN dim_app a ON f.app_id = a.app_id
GROUP BY a.upi_app
ORDER BY total_transactions DESC;
