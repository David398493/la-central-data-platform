# erp_legacy · The legacy system

**Ticket:** DATA-002 · Full write-up: [docs/01-legacy-erp.md](../docs/01-legacy-erp.md)

Simulates the Abarrotes La Central ERP: a PostgreSQL 16 database running in Docker, plus a Python script that generates realistic business data.

- **Receives:** nothing; it is the origin of everything.
- **Delivers:** transactional tables in the `erp` schema that `ingestion/` reads with the read-only user `etl_reader`.

## Quick start

From this folder (`erp_legacy/`), in PowerShell:

```powershell
# 1. Configure passwords
Copy-Item .env.example .env      # then edit .env and set your own passwords

# 2. Start the ERP (the schema and the read-only user are created automatically)
docker compose up -d
docker compose ps                # wait until the status says "healthy"

# 3. Generate 90 days of history
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python generator\generate_data.py seed --days 90

# 4. Every time you want a new business day
python generator\generate_data.py day
```

Connect with any SQL client: `localhost:5433`, database `erp_lacentral`, schema `erp`.

## Files

| File | Purpose |
|---|---|
| `docker-compose.yml` | PostgreSQL container on port 5433 with a persistent volume |
| `sql/01_schema.sql` | Tables, `updated_at` trigger and indexes |
| `sql/02_etl_reader.sh` | Read-only user for the extraction |
| `generator/generate_data.py` | `seed` (catalog + history) and `day` (one more business day) |
| `.env.example` | Template for the passwords. The real `.env` is never committed |

## Start over from scratch

```powershell
docker compose down -v           # -v deletes the volume: all ERP data is lost
docker compose up -d
```
