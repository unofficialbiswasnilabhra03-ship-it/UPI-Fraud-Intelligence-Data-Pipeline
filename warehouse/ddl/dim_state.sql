-- =============================================================================
-- dim_state — transaction origin state dimension
-- =============================================================================
-- 28 Indian states observed in the source data. Note (see docs/data_dictionary.md
-- and analytics/risk_distribution.sql): state shows no meaningful fraud-rate
-- difference across categories in this dataset (0.069%-0.152% range, a 2.2x
-- spread vs. 11.3x-29.8x for the features that actually drive the risk score).
-- This dimension exists for slicing and geographic reporting, not as a model
-- input — fact_transactions.risk_score does not use state_id in its calculation.

DROP TABLE IF EXISTS dim_state CASCADE;

CREATE TABLE dim_state (
    state_id    SMALLINT PRIMARY KEY,
    state_name  VARCHAR(64) NOT NULL UNIQUE
);

COMMENT ON TABLE dim_state IS
    'Transaction origin state. Tested for fraud-rate lift and found non-predictive; retained for filtering only.';
