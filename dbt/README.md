# dbt · Transformations

**Tickets:** DATA-006 onward

dbt project that turns raw data into trusted models:

- `staging/`: one model per source table. Cleans, renames, casts and masks personal data.
- `marts/`: facts and dimensions with the business rules.
- `snapshots/`: change history (prices).

- **Receives:** tables from `RAW`.
- **Delivers:** `MARTS` tables for reporting.
