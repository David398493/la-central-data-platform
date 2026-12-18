#!/bin/bash
# Creates the read-only user that the extraction (DATA-004) will use.
# Requirement R3: the pipeline can read the ERP, but never change it.
# Runs once, when the Docker volume is created for the first time.
set -e

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" \
     --dbname "$POSTGRES_DB" \
     -v reader_pwd="$ETL_READER_PASSWORD" \
     -v db="$POSTGRES_DB" <<-'EOSQL'
    CREATE ROLE etl_reader WITH LOGIN PASSWORD :'reader_pwd';
    GRANT CONNECT ON DATABASE :"db" TO etl_reader;
    GRANT USAGE ON SCHEMA erp TO etl_reader;
    GRANT SELECT ON ALL TABLES IN SCHEMA erp TO etl_reader;
    ALTER DEFAULT PRIVILEGES IN SCHEMA erp GRANT SELECT ON TABLES TO etl_reader;
    -- Protect the ERP from runaway queries.
    ALTER ROLE etl_reader SET statement_timeout = '5min';
    ALTER ROLE etl_reader SET default_transaction_read_only = on;
EOSQL
