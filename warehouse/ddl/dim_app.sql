-- =============================================================================
-- dim_app — UPI application dimension
-- =============================================================================
-- 15 UPI apps observed in the source data (PhonePe, Google Pay, Paytm, BHIM,
-- etc). Like dim_state and dim_device, tested for fraud-rate lift and found
-- non-predictive (0.081%-0.124% range, 1.5x spread). Retained for filtering
-- and slicing, not used as a risk_score input.

DROP TABLE IF EXISTS dim_app CASCADE;

CREATE TABLE dim_app (
    app_id    SMALLINT PRIMARY KEY,
    upi_app   VARCHAR(32) NOT NULL UNIQUE
);

COMMENT ON TABLE dim_app IS
    'UPI application used. Tested for fraud-rate lift and found non-predictive; retained for filtering only.';
