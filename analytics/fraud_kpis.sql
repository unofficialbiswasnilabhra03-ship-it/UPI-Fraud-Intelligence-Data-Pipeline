-- =============================================================================
-- analytics/fraud_kpis.sql — headline KPIs for the Executive Dashboard
-- =============================================================================
-- These queries read from the warehouse/views layer (not fact_transactions
-- directly) so the KPI definitions stay consistent with whatever Power BI
-- or any other BI tool is also reading.

-- 1. Top-level summary (single row) ------------------------------------------------
SELECT * FROM fraud_summary;

-- 2. Fraud rate and volume by transaction type ----------------------------------------
SELECT
    transaction_type,
    COUNT(*)                                            AS total_transactions,
    SUM(is_fraud)                                        AS total_fraud,
    ROUND(100.0 * SUM(is_fraud) / COUNT(*), 4)            AS fraud_rate_pct,
    SUM(amount)                                          AS total_volume,
    SUM(amount) FILTER (WHERE is_fraud = 1)               AS fraud_volume
FROM fact_transactions
GROUP BY transaction_type
ORDER BY total_fraud DESC;

-- 3. Fraud rate by hour of day (joins dim_date for the hour) ----------------------------
SELECT
    dt.hour,
    COUNT(*)                                            AS total_transactions,
    SUM(f.is_fraud)                                      AS total_fraud,
    ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)          AS fraud_rate_pct
FROM fact_transactions f
JOIN dim_date dt ON f.date_id = dt.date_id
GROUP BY dt.hour
ORDER BY dt.hour;

-- 4. Night vs. day fraud rate comparison -----------------------------------------------
SELECT
    CASE WHEN dt.hour BETWEEN 0 AND 5 THEN 'Night (00:00-05:59)' ELSE 'Day' END AS period,
    COUNT(*)                                            AS total_transactions,
    SUM(f.is_fraud)                                      AS total_fraud,
    ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)          AS fraud_rate_pct
FROM fact_transactions f
JOIN dim_date dt ON f.date_id = dt.date_id
GROUP BY period;

-- 5. Top 10 highest-risk individual transactions ----------------------------------------
SELECT
    f.transaction_id,
    f.amount,
    f.transaction_type,
    s.state_name,
    a.upi_app,
    d.device_type,
    f.risk_score,
    f.is_fraud
FROM fact_transactions f
JOIN dim_state s ON f.state_id = s.state_id
JOIN dim_app a ON f.app_id = a.app_id
JOIN dim_device d ON f.device_id = d.device_id
ORDER BY f.risk_score DESC, f.amount DESC
LIMIT 10;
