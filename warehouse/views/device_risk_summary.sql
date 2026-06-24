-- =============================================================================
-- device_risk_summary — fraud rate by device type
-- =============================================================================
-- Mirrors state_risk_summary.sql for device_type. Same purpose: makes the
-- "device is not predictive of fraud" finding queryable, not just documented.

CREATE OR REPLACE VIEW device_risk_summary AS
WITH per_device AS (
    SELECT
        d.device_type,
        COUNT(*)                                     AS total_transactions,
        SUM(f.is_fraud)                               AS total_fraud,
        ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)   AS fraud_rate_pct
    FROM fact_transactions f
    JOIN dim_device d ON f.device_id = d.device_id
    GROUP BY d.device_type
)
SELECT
    device_type,
    total_transactions,
    total_fraud,
    fraud_rate_pct,
    MIN(fraud_rate_pct) OVER ()                       AS min_fraud_rate_pct_all_devices,
    MAX(fraud_rate_pct) OVER ()                       AS max_fraud_rate_pct_all_devices,
    ROUND(
        MAX(fraud_rate_pct) OVER () / NULLIF(MIN(fraud_rate_pct) OVER (), 0),
        2
    )                                                   AS spread_ratio_all_devices
FROM per_device
ORDER BY total_fraud DESC;
