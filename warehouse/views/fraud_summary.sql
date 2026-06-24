-- =============================================================================
-- fraud_summary — top-level KPI view
-- =============================================================================
-- The single view backing the Executive Dashboard's KPI cards. Power BI (or
-- any BI tool) should connect to this view, not query fact_transactions
-- directly — that keeps the KPI definitions in one place instead of
-- duplicated across every report that needs them.

CREATE OR REPLACE VIEW fraud_summary AS
SELECT
    COUNT(*)                                              AS total_transactions,
    SUM(is_fraud)                                         AS total_fraud,
    ROUND(100.0 * SUM(is_fraud) / COUNT(*), 4)             AS fraud_rate_pct,
    SUM(amount)                                           AS total_volume,
    SUM(amount) FILTER (WHERE is_fraud = 1)                AS fraud_volume,
    ROUND(
        100.0 * SUM(amount) FILTER (WHERE is_fraud = 1) / SUM(amount),
        4
    )                                                       AS fraud_volume_pct,
    ROUND(AVG(amount) FILTER (WHERE is_fraud = 1), 2)       AS avg_fraud_amount,
    ROUND(AVG(amount) FILTER (WHERE is_fraud = 0), 2)       AS avg_normal_amount,
    ROUND(
        AVG(amount) FILTER (WHERE is_fraud = 1)
        / NULLIF(AVG(amount) FILTER (WHERE is_fraud = 0), 0),
        2
    )                                                       AS fraud_to_normal_ratio
FROM fact_transactions;
