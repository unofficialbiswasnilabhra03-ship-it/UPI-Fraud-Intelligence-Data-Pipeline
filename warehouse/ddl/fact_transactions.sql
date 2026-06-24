-- =============================================================================
-- fact_transactions — the central fact table
-- =============================================================================
-- One row per UPI transaction. Foreign keys point at the four dimension
-- tables (date, state, device, app). risk_score and risk_category are
-- computed upstream by etl/risk_engine.py using only amount, transaction_type,
-- and the night-transaction flag — none of the dimension foreign keys here
-- feed the score itself; they exist for slicing the results after the fact.
--
-- Run dim_date.sql, dim_state.sql, dim_device.sql, and dim_app.sql BEFORE this
-- file — the foreign key constraints below depend on those tables existing.

DROP TABLE IF EXISTS fact_transactions CASCADE;

CREATE TABLE fact_transactions (
    transaction_id   VARCHAR(32) NOT NULL,   -- source nameOrig; not guaranteed globally unique across re-runs, so not a PK alone
    amount           NUMERIC(14, 2) NOT NULL,
    transaction_type VARCHAR(16) NOT NULL,
    risk_score       SMALLINT NOT NULL,
    risk_category    VARCHAR(16) NOT NULL,
    is_fraud         SMALLINT NOT NULL CHECK (is_fraud IN (0, 1)),

    date_id          INTEGER NOT NULL REFERENCES dim_date(date_id),
    state_id         SMALLINT NOT NULL REFERENCES dim_state(state_id),
    device_id        SMALLINT NOT NULL REFERENCES dim_device(device_id),
    app_id           SMALLINT NOT NULL REFERENCES dim_app(app_id),

    loaded_at        TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_fact_transactions_date ON fact_transactions (date_id);
CREATE INDEX idx_fact_transactions_state ON fact_transactions (state_id);
CREATE INDEX idx_fact_transactions_device ON fact_transactions (device_id);
CREATE INDEX idx_fact_transactions_app ON fact_transactions (app_id);
CREATE INDEX idx_fact_transactions_risk_category ON fact_transactions (risk_category);
CREATE INDEX idx_fact_transactions_is_fraud ON fact_transactions (is_fraud);

COMMENT ON TABLE fact_transactions IS
    'One row per UPI transaction with computed risk_score/risk_category and FKs to dim_date/state/device/app.';
COMMENT ON COLUMN fact_transactions.risk_score IS
    'Weighted score 0-100 computed from amount, transaction_type, and night-transaction flag only. See etl/risk_engine.py.';
