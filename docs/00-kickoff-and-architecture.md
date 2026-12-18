# DATA-001 · Kickoff and architecture

**Sprint:** 0 · **Tag:** `v01-kickoff` · **Concept:** understand the problem before writing any code

---

## 1. Context (the story)

It's my first week at Abarrotes La Central. Before touching any code, the IT lead sets up a kickoff meeting with the three people who will use the platform, or suffer from it:

| Person | Role | What they need | What worries them |
|---|---|---|---|
| **Laura Méndez** | Finance Director | Sales and margin by branch, product and day, **ready by 8:00 am** | "Every department brings me a different sales number." |
| **Jorge Salas** | Operations Manager | Inventory by branch and product turnover | "I don't know which products are sitting in the warehouse." |
| **Ricardo Núñez** | ERP Administrator (IT) | Nobody takes down the ERP | "Your queries can't run during store hours, and customer data is sensitive." |

> All of them are fictional characters.

## 2. Requirements

The meeting produces these requirements, each with an acceptance criterion:

| # | Requirement | Acceptance criterion |
|---|---|---|
| R1 | Daily sales and margin report | Previous-day sales tables are ready before 8:00 am |
| R2 | A single version of "sales" | There is **one** documented sales model, with its business definition |
| R3 | Don't impact the ERP | Extraction runs between 1:00 and 5:00 am and only reads records that changed |
| R4 | Protect personal data | Customer tax IDs (RFC) and phone numbers are not visible to analysts |
| R5 | Reliable inventory | Stock levels reconcile with the ERP; if they don't, an automated test raises an alert |
| R6 | Controlled cost | There is a monthly Snowflake credit cap with alerts |
| R7 | Know what happened to prices | You can look up the price a product had on any given date |

R7 came up almost at the end of the meeting, when Laura asked: *"And if a price changes, do I lose the historical margin?"* That kind of requirement changes the design if you don't catch it in time.

## 3. The architecture and how the components interact

```mermaid
flowchart LR
    ERP[("Legacy ERP<br/>PostgreSQL")]
    PY["Extraction<br/>Python"]
    PQ["Parquet<br/>files"]
    subgraph SF["Snowflake"]
        STG["Internal stage"]
        RAW[("RAW")]
        STGM[("STAGING")]
        MARTS[("MARTS")]
    end
    DBT["dbt"]
    BI["Reports"]
    GH["GitHub Actions"]

    ERP -->|1| PY -->|2| PQ -->|3 PUT| STG -->|4 COPY INTO| RAW
    DBT -->|5| STGM
    DBT -->|6| MARTS
    RAW -.-> STGM -.-> MARTS --> BI
    GH -.-> PY
    GH -.-> DBT
```

### A normal night, step by step

1. **1:00 am:** GitHub Actions kicks off the pipeline.
2. **Extraction:** a Python script connects to the ERP and reads **only** the records with an `updated_at` later than the last run (R3).
3. **Files:** the script writes those records to **Parquet** files, one file per table per day.
4. **Upload:** the script uploads the files to a Snowflake **internal stage** with `PUT`.
5. **Load:** a `COPY INTO` loads the files into the **RAW** layer tables, without transforming anything.
6. **Transformation:** when the load finishes, `dbt build` runs:
   - **STAGING:** cleans, renames, casts types and masks personal data (R4).
   - **MARTS:** builds the facts and dimensions that Finance and Operations consume (R1, R2).
   - The **tests** run. If something doesn't reconcile, the pipeline fails and sends an alert (R5).
7. **Before 8:00 am:** the reports read from MARTS.

### The contract between components

The key to understanding this architecture is that **each component has a single responsibility** and hands a well-defined output to the next one. If something fails, you know exactly where to look.

| Component | Responsibility | Receives | Delivers | What it does **not** do |
|---|---|---|---|---|
| **ERP (PostgreSQL)** | Day-to-day business operations | Sales from the stores | Transactional tables | Heavy reporting (not anymore) |
| **Extraction (Python)** | Pull the day's changes without impacting the ERP | Read-only connection | Parquet files | Transform or clean |
| **Internal stage** | Landing zone for files inside Snowflake | Parquet files | Files ready to load | Store queryable data |
| **RAW** | Faithful copy of what arrived, with a load timestamp | Files from the stage | Raw tables | Change the data |
| **dbt → STAGING** | Clean and standardize, one model per source table | RAW tables | Clean views | Business rules |
| **dbt → MARTS** | Business rules and dimensional model | Staging models | Fact and dimension tables | Read directly from RAW |
| **GitHub Actions** | Orchestrate, test and deploy | Code on `main` | Executed pipeline, CI on every change | Data logic |

### Why ELT and not ETL?

I come from years of ETL with Informatica and DataStage, where data is transformed **before** it is loaded. Here I do the opposite, **ELT**: I load the raw data and transform it **inside** Snowflake with dbt.

- If a business rule changes, I re-run dbt on top of RAW. **I don't have to extract from the ERP again** (protects R3).
- Transformations are SQL versioned in Git, with tests and documentation.
- Snowflake compute scales; the ERP server doesn't.

## 4. Decisions and rejected alternatives

| Decision | Rejected alternative | Why |
|---|---|---|
| Snowflake as the data warehouse | A PostgreSQL read replica for reporting | A replica doesn't solve "one version of the truth" and doesn't scale; Snowflake separates compute and storage and is pay-per-use (R6) |
| Incremental extraction by `updated_at` | Full copy every night | A full copy loads the ERP and gets slower as data grows (R3) |
| Parquet as the intermediate format | CSV | Parquet keeps data types, compresses better and Snowflake reads it natively |
| Untouchable RAW layer | Transform on load | If I get a rule wrong, I can rebuild everything without bothering the ERP again |
| dbt for transformations | Stored procedures | Versioning, tests, documentation and lineage built in |
| GitHub Actions for orchestration | Airflow | For a daily, linear pipeline, Airflow is too much infrastructure. If the project grows, it can be migrated |

## 5. The ERP data model (what we are migrating)

Tables in the legacy system. They are built in DATA-002:

| Table | What it holds | Important detail |
|---|---|---|
| `sucursales` (branches) | The 4 branches | Rarely changes |
| `clientes` (customers) | Grocery stores that buy from us | Contains tax ID and phone number (R4) |
| `categorias` (categories) | Product categories | |
| `productos` (products) | Catalog with current price | **The price is overwritten** when it changes (R7) |
| `ventas` (sales) | Header of each sale | Date, customer, branch |
| `venta_detalle` (sale lines) | Products in each sale | Quantity, sale price, cost |
| `inventario` (inventory) | Stock by branch and product | Updated with every movement |

> The ERP keeps its original Spanish table names, as a real legacy system would. Renaming them to English happens in the STAGING layer, which is one of the jobs of that layer.

## 6. Mistakes and lessons learned

*Filled in when the ticket is closed. Example of what goes here: "At first I didn't ask about price history; if I hadn't caught it at kickoff, the margin model would have been wrong."*

## 7. Interview questions

**Q1. Why did you choose ELT over ETL for this project?**
> Loading raw data first and transforming inside Snowflake lets me rebuild any model from the RAW layer without re-extracting from the source system. That protects the legacy ERP, keeps transformations as version-controlled SQL with tests, and uses the warehouse's elastic compute instead of an ETL server.

**Q2. How do you avoid impacting the source system during extraction?**
> I extract incrementally using an `updated_at` watermark, run in a fixed night window, and use a read-only database user. Only changed rows leave the ERP, and all heavy processing happens in Snowflake.

**Q3. What is the purpose of each layer: RAW, STAGING and MARTS?**
> RAW is an untouched copy of what arrived, so I can always replay. STAGING is one cleaned model per source table: renaming, casting types and masking PII, with no business logic. MARTS holds the business logic as facts and dimensions that analysts consume. Each layer only reads from the previous one.
