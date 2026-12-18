# ingestion · Extraction and load

**Tickets:** DATA-004 (extraction) and DATA-005 (load)

Python scripts that read from the ERP only the records that changed since the last run, write them to Parquet, upload them to a Snowflake stage and run `COPY INTO` into the RAW layer.

- **Receives:** tables from `erp_legacy/` (read-only user).
- **Delivers:** tables in `RAW`, ready for `dbt/` to read.
- **Does not:** apply any business transformation.
