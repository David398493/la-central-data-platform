# snowflake · Infrastructure

**Ticket:** DATA-003

SQL scripts that create the databases, schemas (RAW, STAGING, MARTS), warehouses, roles, grants and the resource monitor that controls cost.

- **Receives:** nothing; runs once (and again with every infrastructure change).
- **Delivers:** the space and permissions where `ingestion/` and `dbt/` work.
