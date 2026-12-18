# La Central Data Platform

> **Portfolio project.** "Abarrotes La Central" is a fictional company. The story, the people and the data are simulated, but the problems, the decisions and the code are those of a real cloud migration project.

## The story

Abarrotes La Central is a Mexican grocery distributor that supplies around 300 neighborhood stores from 4 branches. Its entire operation runs on a **legacy ERP built on PostgreSQL**, hosted on a server in the office.

Reports are produced with heavy SQL queries run directly against the ERP at night. That causes three problems:

- The sales report that leadership asks for arrives **two days late**, in Excel, and every department has its own version of "sales".
- The queries slow down the ERP, and the branches complain first thing in the morning.
- Nobody trusts the inventory numbers.

The company hires a **Data Engineer** (me) to build its first cloud data platform. This repository tells the story of that project **ticket by ticket**, from kickoff to delivery.

## Architecture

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
    BI["Reports<br/>Finance / Operations"]
    GH["GitHub +<br/>GitHub Actions"]

    ERP -->|1 reads the day's changes| PY
    PY -->|2 writes| PQ
    PQ -->|3 PUT| STG
    STG -->|4 COPY INTO| RAW
    DBT -->|5 cleans and standardizes| STGM
    DBT -->|6 models| MARTS
    RAW -.-> STGM -.-> MARTS
    MARTS --> BI
    GH -.->|orchestrates and tests| PY
    GH -.->|orchestrates and tests| DBT
```

What each component does, and how data moves between them, is explained in [docs/00-kickoff-and-architecture.md](docs/00-kickoff-and-architecture.md).

## Project backlog

Each ticket is one concept. Each one has its own page in `docs/`, its own Git tag, and an explanation of why it was built that way.

| Ticket | Topic | Key concept | Status |
|---|---|---|---|
| DATA-001 | Kickoff and architecture | Requirements, data flow, design decisions | ✅ |
| DATA-002 | Stand up the legacy ERP | PostgreSQL in Docker, simulated data with Python | ⬜ |
| DATA-003 | Prepare Snowflake | Roles, warehouses, resource monitors | ⬜ |
| DATA-004 | Extraction | Incremental loads by last-updated timestamp, Parquet | ⬜ |
| DATA-005 | Load into Snowflake | Stages, `COPY INTO`, RAW layer | ⬜ |
| DATA-006 | dbt project | Sources, staging, conventions | ⬜ |
| DATA-007 | Dimensional model | Facts and dimensions (marts) | ⬜ |
| DATA-008 | Performance | Incremental models | ⬜ |
| DATA-009 | Data quality | Tests and contracts | ⬜ |
| DATA-010 | Price history | Snapshots (SCD Type 2) | ⬜ |
| DATA-011 | Documentation | dbt docs and lineage | ⬜ |
| DATA-012 | Automation | Orchestration and CI/CD with GitHub Actions | ⬜ |
| DATA-013 | Cost | Credit monitoring and warehouse sizing | ⬜ |
| DATA-014 | Delivery | Final report and retrospective | ⬜ |

## Repository structure

```
la-central-data-platform/
├── docs/            # One page per ticket: what, why, how, mistakes, interview questions
├── erp_legacy/      # The "legacy system": PostgreSQL + data generator (DATA-002)
├── ingestion/       # Extraction from PostgreSQL and load into Snowflake (DATA-004, DATA-005)
├── snowflake/       # Infrastructure SQL: roles, warehouses, databases (DATA-003)
├── dbt/             # Transformations: staging and marts (DATA-006 onward)
└── .github/         # Orchestration and CI workflows (DATA-012)
```

## Stack

PostgreSQL · Python · Snowflake · dbt · GitHub Actions · Docker
