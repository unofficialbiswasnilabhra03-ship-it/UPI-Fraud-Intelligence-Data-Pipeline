# Data Dictionary — UPI Fraud Intelligence Data Pipeline

This document describes every field that exists at each layer of the pipeline:
raw source data, the validated/staged data, the feature-engineered + scored
data, and the final star-schema warehouse. It also records the validated
statistics behind every threshold and weight used in `config/config.yaml`,
so the numbers in the risk model are traceable back to evidence rather than
asserted.

---

## 1. Raw source fields (`data/raw/upi_transactions.csv`)

| Field | Type | Description |
|---|---|---|
| `step` | int | Simulated hour counter since the start of the simulation. `hour = step % 24`. |
| `type` | string | Transaction type: `PAYMENT`, `TRANSFER`, `CASH_OUT`, `CASH_IN`, `DEBIT`. |
| `amount` | float | Transaction amount (₹). |
| `nameOrig` | string | Originating account identifier. Used as `transaction_id` downstream. |
| `stateOrig` | string | Indian state of the originating account (28 distinct values). |
| `UPIApp` | string | UPI application used (15 distinct values: PhonePe, Google Pay, Paytm, BHIM, etc). |
| `deviceType` | string | Device used to initiate the transaction (10 distinct values). |
| `oldbalanceOrg` | float | Originating account balance before the transaction. |
| `newbalanceOrig` | float | Originating account balance after the transaction. |
| `nameDest` | string | Destination account identifier. |
| `oldbalanceDest` | float | Destination account balance before the transaction. |
| `newbalanceDest` | float | Destination account balance after the transaction. |
| `isFraud` | int (0/1) | Ground-truth fraud label. |
| `isFlaggedFraud` | int (0/1) | A rules-based flag from the original simulation, not produced by this pipeline. |

---

## 2. Validation layer (`etl/validate.py`)

Validation does not add fields — it partitions rows into clean vs. rejected
and produces `logs/data_quality_report.json`. Rejection reasons checked:

| Reason | Rule |
|---|---|
| `null_in_<column>` | Any of `step`, `type`, `amount`, `stateOrig`, `UPIApp`, `deviceType`, `isFraud` is null |
| `invalid_amount_non_positive_or_below_min` | `amount < 0.01` |
| `invalid_amount_above_max_ceiling` | `amount > 100,000,000` (sanity ceiling, not a real-world cap) |
| `invalid_transaction_type` | `type` not in `{PAYMENT, TRANSFER, CASH_OUT, CASH_IN, DEBIT}` |
| `exact_duplicate_rows` | Row is byte-for-byte identical to an earlier row |

A row can be flagged for more than one reason; all are recorded in
`_reject_reasons` on the rejected-rows DataFrame for audit.

---

## 3. Feature engineering (`etl/transform.py`)

| Field | Type | Derivation | Threshold source |
|---|---|---|---|
| `hour` | int 0-23 | `step % 24` | `config.features.hour_modulus` |
| `HighAmount` | int (0/1) | `1` if `amount > 10,000` | `config.features.high_amount_threshold` |
| `NightTransaction` | int (0/1) | `1` if `0 <= hour <= 5` | `config.features.night_hour_start/end` |
| `AmountCategory` | string | `Low` (<5,000) / `Medium` (<50,000) / `High` (≥50,000) | `config.features.amount_category_bins` |
| `BalanceMismatch` | int (0/1) | `1` if `abs(newbalanceOrig - (oldbalanceOrg - amount)) > 1.0` | `config.features.balance_mismatch_tolerance` |
| `DestEmptied` | int (0/1) | `1` if `oldbalanceDest > 0` and `newbalanceDest == 0` | n/a |

---

## 4. Risk scoring (`etl/risk_engine.py`)

| Field | Type | Derivation |
|---|---|---|
| `AmountRiskScore` | int | 5 / 10 / 15 / 20, by amount bucket (<5K / <50K / <200K / 200K+) |
| `TypeRiskScore` | int | 20 if `type` in `{TRANSFER, CASH_OUT}`, else 0 |
| `NightRiskScore` | int | 50 if `NightTransaction == 1`, else 0 |
| `DestEmptiedScore` | int | 10 if `DestEmptied == 1`, else 0 |
| `RiskScore` | int 0-100 | Sum of the four scores above |
| `RiskCategory` | string | `High Risk` (≥65) / `Medium Risk` (35-64) / `Low Risk` (<35) |

### Why these weights — validated fraud lift on the full 1,048,575-row dataset

| Signal | Fraud rate when flagged | Lift vs. 0.109% baseline |
|---|---|---|
| Night transaction (00:00-05:59) | 1.232% | **11.3x** |
| Type = TRANSFER / CASH_OUT | 0.248% | 2.3x |
| High amount (> ₹10,000) | 0.132% | 1.2x |
| Destination account emptied | 0.041% | 0.4x (weak) |
| Balance mismatch on origin | 0.003% | ~0x (no signal) |

| Category | Volume | Fraud rate | Lift |
|---|---|---|---|
| High Risk | 6,586 (0.63%) | 3.25% | **29.8x** |
| Medium Risk | 403,869 (38.5%) | 0.186% | 1.7x |
| Low Risk | 638,120 (60.9%) | 0.028% | 0.3x |

Medium + High Risk together (39.1% of volume) capture **84.4%** of all fraud.

### Fields deliberately excluded from the risk score

`stateOrig`, `UPIApp`, and `deviceType` were tested for fraud-rate lift and
showed no meaningful difference across categories:

| Dimension | Fraud rate range | Spread |
|---|---|---|
| State (28 values) | 0.069%–0.152% | 2.2x |
| Device (10 values) | 0.091%–0.124% | 1.4x |
| UPI App (15 values) | 0.081%–0.124% | 1.5x |

These are retained in `dim_state`, `dim_device`, and `dim_app` for filtering
and reporting, but are not inputs to `RiskScore` — including them would
manufacture a signal that the data doesn't support.

---

## 5. Warehouse schema (`warehouse/ddl/*.sql`)

See `docs/star_schema.png` for the visual ERD. Summary:

**`fact_transactions`** — one row per transaction
| Column | Type | Notes |
|---|---|---|
| `transaction_id` | VARCHAR(32) | Source `nameOrig` |
| `amount` | NUMERIC(14,2) | |
| `transaction_type` | VARCHAR(16) | |
| `risk_score` | SMALLINT | 0-100 |
| `risk_category` | VARCHAR(16) | High / Medium / Low Risk |
| `is_fraud` | SMALLINT | 0 or 1 |
| `date_id` | INTEGER FK | → `dim_date.date_id` |
| `state_id` | SMALLINT FK | → `dim_state.state_id` |
| `device_id` | SMALLINT FK | → `dim_device.device_id` |
| `app_id` | SMALLINT FK | → `dim_app.app_id` |
| `loaded_at` | TIMESTAMP | Load timestamp, defaults to `NOW()` |

**`dim_date`**: `date_id` (PK), `day`, `month`, `year`, `hour` — simulated day/month/year derived from `step`, not real calendar dates.

**`dim_state`**: `state_id` (PK), `state_name` — 28 values.

**`dim_device`**: `device_id` (PK), `device_type` — 10 values.

**`dim_app`**: `app_id` (PK), `upi_app` — 15 values.

---

## 6. Validated dataset statistics (full 1,048,575-row dataset)

| Metric | Value |
|---|---|
| Total transactions | 1,048,575 |
| Total fraud cases | 1,142 |
| Overall fraud rate | 0.1089% |
| Total volume | ₹166,374,223,863 |
| Fraud volume | ₹1,361,982,240 (0.82% of total) |
| Avg fraud amount | ₹11,92,629 |
| Avg normal amount | ₹1,57,540 |
| Fraud-containing transaction types | CASH_OUT (578 cases), TRANSFER (564 cases) only — zero in PAYMENT, CASH_IN, DEBIT |
| Night txn fraud rate | 1.2322% (11.3x baseline) |

These numbers were computed directly from the source dataset and are the
basis for every threshold in this document and in `config/config.yaml`. If
the pipeline is re-run against new data, re-derive these statistics — don't
assume they transfer unchanged to a different data distribution.
