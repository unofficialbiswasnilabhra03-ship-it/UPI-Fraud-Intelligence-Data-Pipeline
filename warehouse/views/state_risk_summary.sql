-- =============================================================================
-- state_risk_summary — fraud rate by origin state
-- =============================================================================
-- Backs the State / App / Device dashboard page. Deliberately includes
-- min/max/spread columns computed via window functions so the "state is not
-- predictive" finding is queryable directly, not just asserted in documentation.

CREATE OR REPLACE VIEW state_risk_summary AS
WITH per_state AS (
    SELECT
        s.state_name,
        COUNT(*)                                     AS total_transactions,
        SUM(f.is_fraud)                               AS total_fraud,
        ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 4)   AS fraud_rate_pct
    FROM fact_transactions f
    JOIN dim_state s ON f.state_id = s.state_id
    GROUP BY s.state_name
)
SELECT
    state_name,
    total_transactions,
    total_fraud,
    fraud_rate_pct,
    MIN(fraud_rate_pct) OVER ()                       AS min_fraud_rate_pct_all_states,
    MAX(fraud_rate_pct) OVER ()                       AS max_fraud_rate_pct_all_states,
    ROUND(
        MAX(fraud_rate_pct) OVER () / NULLIF(MIN(fraud_rate_pct) OVER (), 0),
        2
    )                                                   AS spread_ratio_all_states
FROM per_state
ORDER BY total_fraud DESC;
