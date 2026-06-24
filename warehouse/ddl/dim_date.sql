-- =============================================================================
-- dim_date — date/time dimension
-- =============================================================================
-- One row per (day, hour) combination observed in the source data. The source
-- dataset uses a simulated 'step' counter (hours since the simulation start)
-- rather than real calendar dates, so day/month/year here are derived from
-- step (day = step // 24) rather than being real Gregorian dates. If this
-- pipeline is ever pointed at production UPI data with real timestamps,
-- this table is where to swap in actual DATE/TIMESTAMP columns.

DROP TABLE IF EXISTS dim_date CASCADE;

CREATE TABLE dim_date (
    date_id     INTEGER PRIMARY KEY,
    day         INTEGER NOT NULL,       -- simulated day number (step // 24)
    month       INTEGER NOT NULL,       -- simulated 30-day month bucket
    year        INTEGER NOT NULL,       -- simulated year (constant = 1 for this dataset)
    hour        SMALLINT NOT NULL CHECK (hour BETWEEN 0 AND 23)
);

CREATE INDEX idx_dim_date_day_hour ON dim_date (day, hour);

COMMENT ON TABLE dim_date IS
    'Date/time dimension derived from the simulated step counter. day/month/year are simulated, not calendar dates.';
