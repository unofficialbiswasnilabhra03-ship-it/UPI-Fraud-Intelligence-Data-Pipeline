-- =============================================================================
-- dim_device — device type dimension
-- =============================================================================
-- 10 device types observed in the source data (phones, tablets, laptops,
-- desktops, POS terminals, web browser). Like dim_state, this was tested for
-- fraud-rate lift and found non-predictive (0.091%-0.124% range, 1.4x spread).
-- Retained for filtering/slicing, not used as a risk_score input.

DROP TABLE IF EXISTS dim_device CASCADE;

CREATE TABLE dim_device (
    device_id    SMALLINT PRIMARY KEY,
    device_type  VARCHAR(32) NOT NULL UNIQUE
);

COMMENT ON TABLE dim_device IS
    'Originating device type. Tested for fraud-rate lift and found non-predictive; retained for filtering only.';
