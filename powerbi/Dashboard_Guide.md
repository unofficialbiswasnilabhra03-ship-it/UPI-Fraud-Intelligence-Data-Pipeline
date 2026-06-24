# Power BI Dashboard Guide — UPI Fraud Intelligence Data Pipeline

This guide builds `UPI_Fraud_Dashboard.pbix` against the **star schema**
warehouse (`fact_transactions` + `dim_date` / `dim_state` / `dim_device` /
`dim_app`), not a single flat table. If you're coming from an earlier
single-table version of this dashboard, the model setup in Section 2 is the
part that's different — DAX measures need to traverse relationships now
instead of reading columns directly off one table.

Screenshots in `powerbi/screenshots/` show the six target pages. They were
built as mockups before this warehouse existed, so the visual layout is the
target — connect each visual to the star schema fields below rather than to
a flat CSV.

> **Why no `.pbix` is included:** Power BI Desktop is Windows-only and
> `.pbix` is a binary format only that application can write. This guide is
> the build path — follow it in Power BI Desktop, save as
> `UPI_Fraud_Dashboard.pbix`, place it in this folder. ~75–100 minutes for a
> first build (slightly longer than a flat-table version because of the
> relationship setup in Section 2).

---

## 0. Prerequisites

- Power BI Desktop
- A populated PostgreSQL database — run `warehouse/ddl/*.sql` (in order:
  `dim_date.sql`, `dim_state.sql`, `dim_device.sql`, `dim_app.sql`, then
  `fact_transactions.sql`), then `python etl/etl_pipeline.py` to load data
- Alternatively, load directly from `data/warehouse/*.csv` (the fact +
  dimension CSVs `etl/load_postgres.py` always writes, even without a
  Postgres connection) if you want to build the dashboard before setting up
  a database

---

## 1. Connect and build the model

1. **Get Data → PostgreSQL database** (or **Get Data → Folder** if using the
   CSV fallback in `data/warehouse/`), connect to `fact_transactions`,
   `dim_date`, `dim_state`, `dim_device`, `dim_app`.
2. In **Model view**, confirm Power BI auto-detected the four relationships
   (it usually does, from the FK column names). If not, draw them manually:
   - `fact_transactions[date_id]` → `dim_date[date_id]` (many-to-one)
   - `fact_transactions[state_id]` → `dim_state[state_id]` (many-to-one)
   - `fact_transactions[device_id]` → `dim_device[device_id]` (many-to-one)
   - `fact_transactions[app_id]` → `dim_app[app_id]` (many-to-one)
3. Set each relationship's cross-filter direction to **Single** (fact →
   dimension) — this is the standard star-schema pattern and keeps filter
   propagation predictable.
4. Verify column types: `risk_score` (Whole Number), `is_fraud` (Whole
   Number), `amount` (Decimal Number), `hour` on `dim_date` (Whole Number).

---

## 2. DAX measures

Create these on `fact_transactions`. Every measure below assumes the
relationships from Section 1 are in place — that's what lets `[Fraud Rate %]`
recalculate correctly when a report page filters by `dim_state[state_name]`
or any other dimension attribute.

### Core KPIs

```dax
Total Transactions = COUNTROWS(fact_transactions)
```

```dax
Total Fraud = SUM(fact_transactions[is_fraud])
```

```dax
Fraud Rate % = DIVIDE([Total Fraud], [Total Transactions], 0) * 100
```

```dax
Total Volume = SUM(fact_transactions[amount])
```

```dax
Fraud Volume = CALCULATE(SUM(fact_transactions[amount]), fact_transactions[is_fraud] = 1)
```

```dax
Fraud Volume % = DIVIDE([Fraud Volume], [Total Volume], 0) * 100
```

```dax
Avg Fraud Amount = CALCULATE(AVERAGE(fact_transactions[amount]), fact_transactions[is_fraud] = 1)
```

```dax
Avg Normal Amount = CALCULATE(AVERAGE(fact_transactions[amount]), fact_transactions[is_fraud] = 0)
```

```dax
Fraud vs Normal Ratio = DIVIDE([Avg Fraud Amount], [Avg Normal Amount], 0)
```

Expected (full dataset): **1,048,575** transactions, **1,142** fraud,
**0.109%** rate, **₹166.37B** volume, **₹1.36B** fraud volume (**0.82%**),
**7.6x** ratio.

### Risk model validation

```dax
Baseline Fraud Rate % = CALCULATE([Fraud Rate %], ALL(fact_transactions))
```

```dax
High Risk Lift =
VAR HighRate = CALCULATE([Fraud Rate %], fact_transactions[risk_category] = "High Risk")
RETURN DIVIDE(HighRate, [Baseline Fraud Rate %], 0)
```
Expected: **29.8x**

```dax
Pct Fraud Captured Med Plus High =
VAR FraudInMedHigh =
    CALCULATE([Total Fraud], fact_transactions[risk_category] IN { "Medium Risk", "High Risk" })
RETURN DIVIDE(FraudInMedHigh, [Total Fraud], 0) * 100
```
Expected: **84.4%**

```dax
Avg Risk Score Fraud = CALCULATE(AVERAGE(fact_transactions[risk_score]), fact_transactions[is_fraud] = 1)
```
Expected: **46.4**

```dax
Avg Risk Score Normal = CALCULATE(AVERAGE(fact_transactions[risk_score]), fact_transactions[is_fraud] = 0)
```
Expected: **23.4**

### Time-based (via dim_date)

```dax
Night Fraud Rate % =
CALCULATE([Fraud Rate %], dim_date[hour] >= 0 && dim_date[hour] <= 5)
```
Expected: **1.232%** (vs **0.090%** day → **11.3x** lift). Note this measure
filters on `dim_date[hour]`, a dimension column, not a fact column — this is
exactly the kind of measure that silently returns wrong numbers if the
fact-to-dim_date relationship from Section 1 isn't active.

### Non-predictive-dimension range check (State / App / Device page)

```dax
State Fraud Rate Min =
CALCULATE(MINX(VALUES(dim_state[state_name]), [Fraud Rate %]))
```
```dax
State Fraud Rate Max =
CALCULATE(MAXX(VALUES(dim_state[state_name]), [Fraud Rate %]))
```
Swap `dim_state[state_name]` for `dim_device[device_type]` or
`dim_app[upi_app]` for the device/app equivalents. Expected ranges: state
0.069%–0.152%, device 0.091%–0.124%, app 0.081%–0.124% — all narrow, which
is the evidence for keeping these dimensions out of `risk_score`.

---

## 3. Build the pages

Same six pages as the original flat-table version; field sources change to
match the star schema.

### Page 1 — Home
Static landing page, no model dependency. See `screenshots/home.png`.

### Page 2 — Executive Dashboard
- **Slicers**: `fact_transactions[transaction_type]`, `fact_transactions[risk_category]`, `dim_date[hour]`
- **5 KPI cards**: `[Total Transactions]`, `[Total Fraud]`, `[Total Volume]`, `[Fraud Volume]`, `[Fraud vs Normal Ratio]`
- **Bar chart**: axis `fact_transactions[transaction_type]`, values `[Total Transactions]` + `[Total Fraud]`
- **Donut**: legend `fact_transactions[is_fraud]`, values `[Total Transactions]`
- **Table**: `transaction_id`, `transaction_type`, `dim_state[state_name]`, `dim_app[upi_app]`, `dim_device[device_type]`, `risk_score`, `is_fraud` — sorted by `risk_score` descending, Top N = 10. See `screenshots/executive_dashboard.png`.

### Page 3 — Transaction Type
- Bar chart of `[Fraud Rate %]` by `fact_transactions[transaction_type]`
- Clustered column: `[Avg Fraud Amount]` / `[Avg Normal Amount]` filtered to `type IN {CASH_OUT, TRANSFER}`
- Pie: `SUM(amount)` by `transaction_type`, filtered to `is_fraud = 1`. See `screenshots/upi_analysis.png`.

### Page 4 — Time Analysis
- Column chart: fraud count by `dim_date[hour]` (0–23)
- Two KPI cards: `[Night Fraud Rate %]` vs. a equivalent `[Day Fraud Rate %]` measure, with the **11.3x** lift called out

### Page 5 — Risk Analytics
- **4 KPI cards**: `[High Risk Lift]`, `[Pct Fraud Captured Med Plus High]`, High Risk fraud rate, `[Avg Risk Score Fraud]`
- **Horizontal bar**: `[Fraud Rate %]` by `risk_category`, sorted descending
- **Table**: the six-row Risk Factor Lift Table (see `docs/data_dictionary.md` for the exact values — this table is curated, not a single DAX query, since it mixes risk-category and raw-feature lift in one list)
- 3 small visuals: risk category volume pie, avg risk score bar, % fraud captured bar. See `screenshots/risk_dashboard.png`.

### Page 6 — State / App / Device
- **Insight banner**: state the non-predictive finding explicitly using `[State Fraud Rate Min/Max]` etc.
- **Bar charts**: fraud count by `dim_state[state_name]` (Top 10) and by `dim_device[device_type]` (all 10)
- **Scatter/strip plot**: one point per dimension value, sorted by `[Fraud Rate %]`, banded by min/max. See `screenshots/state_analysis.png` and `screenshots/device_analysis.png`.

---

## 4. Final touches

- Theme: blue `#118DFF`, red `#D64550`, amber `#E8A33D`, green `#4AAB7B`, purple `#6B007B` (matches `docs/architecture.png` and `docs/star_schema.png` color coding)
- Page navigation buttons for the persistent top tab bar
- Save as `UPI_Fraud_Dashboard.pbix` in this folder

---

## Appendix — Validated reference numbers

See `docs/data_dictionary.md` Section 6 for the full validated statistics
table. Every number in this guide traces back to that single source.
