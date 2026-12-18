# DATA-002 · Stand up the legacy ERP

**Sprint:** 1 · **Tag:** `v02-legacy-erp` · **Concept:** know your source system before you extract from it

---

## 1. Context (the story)

Ricardo, the ERP administrator, won't give me access to production until I show that my extraction won't hurt it. That's reasonable. So the first technical ticket is to build a **faithful copy of the ERP** where I can work without risk: same tables, same quirks, realistic data.

> In this portfolio project the "ERP" is simulated. In a real project, this ticket would be getting a development copy of the source database and profiling it.

## 2. The concept

**You can't design a good extraction without understanding how the source system writes its data.** Before writing the pipeline, I need answers to questions like these:

- How do I know which rows changed since yesterday?
- When a sale is cancelled, is the row deleted or updated?
- When a price changes, does the old price survive anywhere?
- Which columns contain personal data?

The answers decide how DATA-004 (extraction), DATA-007 (model) and DATA-010 (snapshots) are built.

## 3. How I implemented it

| Piece | What it does |
|---|---|
| `erp_legacy/docker-compose.yml` | PostgreSQL 16 in Docker, port 5433, persistent volume, health check |
| `erp_legacy/sql/01_schema.sql` | 7 tables in the `erp` schema, `updated_at` trigger, indexes |
| `erp_legacy/sql/02_etl_reader.sh` | `etl_reader` user: read-only, with a 5-minute query timeout |
| `erp_legacy/generator/generate_data.py` | Generates the catalog, 90 days of history, and one new day on demand |

```powershell
docker compose up -d
python generator\generate_data.py seed --days 90
python generator\generate_data.py day
```

### What a seed produces (`--seed 42`, 90 days)

| Item | Volume |
|---|---|
| Branches / products / customers | 4 / 98 / ~310 |
| Sales (`ventas`) | 11,334 |
| Sales lines (`venta_detalle`) | 78,514 |
| Price changes | 118 |
| Cancellations | 115 |
| Total sales / gross margin | ~18 M MXN / ~24% |

The `--seed` parameter makes the data **reproducible**: anyone who clones the repo gets exactly the same numbers (as long as they use the same `--end-date`). That matters when the dbt tests in DATA-009 check specific values.

### The quirks I built in on purpose

A real legacy system is not clean. These behaviors are intentional, and each one is solved in a later ticket:

| ERP behavior | Why it matters | Solved in |
|---|---|---|
| Every update changes `updated_at` (trigger) | It is the watermark for incremental extraction | DATA-004 |
| A cancellation **updates** `ventas.estatus` days after the sale | The extraction for "today" brings sales from previous days | DATA-004, DATA-008 |
| The cancelled sale's lines in `venta_detalle` don't change | To know if a line is cancelled, you have to join it to its header | DATA-007 |
| `productos.precio_venta` is **overwritten** | Without snapshots, price history is lost | DATA-010 |
| `inventario` only holds current stock, with no movements | You can only see changes day over day by comparing snapshots | DATA-010 |
| `clientes` has RFC, phone and email | Personal data that analysts must not see | DATA-006 |
| Some sale lines are lost when stock runs out | Real stockouts: useful for Operations | DATA-007 |
| Table names are in Spanish | A real source system's naming; standardized in staging | DATA-006 |

## 4. How it fits with the other components

```mermaid
flowchart LR
    GEN["generate_data.py<br/>(simulates the business)"] -->|INSERT / UPDATE<br/>as erp_admin| ERP[("ERP<br/>schema erp")]
    ERP -->|SELECT only<br/>as etl_reader| EXT["Extraction<br/>(DATA-004)"]
```

- **The generator** plays the role of the stores and the office: it writes to the ERP as the admin user.
- **The extraction** will connect as `etl_reader`, which can only read. If a bug in my pipeline tries to write, PostgreSQL rejects it:

```
ERROR:  cannot execute DELETE in a read-only transaction
```

## 5. Decisions and rejected alternatives

| Decision | Rejected alternative | Why |
|---|---|---|
| Docker for the ERP | Installing PostgreSQL on Windows | Anyone can reproduce it with one command, and it doesn't collide with my local PostgreSQL (port 5433) |
| `updated_at` maintained by a trigger | Trusting the application to set it | If the application forgets, the incremental extraction silently loses changes. The trigger guarantees it |
| The trigger respects an explicit `updated_at` | Always forcing `now()` | The generator needs to simulate past dates. In production, the application never sends it, so `now()` applies |
| Dedicated read-only user | Reusing the admin user | Principle of least privilege (R3). The ERP admin can audit exactly what the pipeline does |
| `statement_timeout` of 5 minutes on `etl_reader` | No limit | A bad query from the pipeline can't block the ERP for hours |
| Index on `updated_at` in every table | No index | Without it, each incremental extraction is a full table scan on the ERP |
| Python generator with a fixed seed | A static SQL dump | It can keep producing new days, which the incremental pipeline needs to be tested |
| `.gitattributes` forcing LF on `.sh` files | Nothing | Git on Windows can convert the script to CRLF, and then it fails inside the Linux container |

### Known limitation: hard deletes

An `updated_at` watermark **cannot detect rows that are deleted**. In this ERP, cancellations are updates, so it isn't a problem. If the real ERP deleted rows, I'd need another strategy: change data capture (CDC) from the database log, soft deletes, or a periodic full comparison of keys.

## 6. Mistakes and lessons learned

- **First version: 18% of sale lines were lost to stockouts.** Restocking was the same size for every product, so popular products ran out constantly. I scaled the restock size by product popularity, and stockouts dropped below 2%. Lesson: validate that the synthetic data *looks like the business*, not just that the script runs.
- **First version: about 3% of sales were cancelled.** Each sale was eligible for cancellation on 3 consecutive days at 1% per day. I lowered it to about 1%.

- **The "reproducible" data wasn't reproducible.** Running the seed on my laptop gave 11,217 sales; the same seed on another machine gave 11,141. The cause: new customers were assigned a branch with PostgreSQL's `ORDER BY random()`, which ignores the Python seed. One unseeded random call is enough to change everything downstream. I moved that choice into the seeded Python RNG and verified that two runs produce an identical hash of the `ventas` table. Lesson: *test reproducibility by running twice and comparing, don't assume it.*
- **Docker wasn't installed.** `docker` was not recognized in PowerShell. I installed Docker Desktop with `winget install -e --id Docker.DockerDesktop`, rebooted, and had to open the Docker Desktop app before the engine accepted commands (the CLI alone isn't enough: it needs the engine running).
- **PowerShell blocked the virtual environment.** The default execution policy refused to run `Activate.ps1`. I allowed it only for the current session with `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, without lowering the security of the whole machine. Before that, `pip install` had silently gone to the global Python, so I reinstalled inside the venv.

## 7. Interview questions

**Q1. How do you identify which rows changed in a source system that doesn't have CDC?**
> I use a watermark column, usually `updated_at`, and extract the rows greater than the last successful watermark. I first verify that every update really changes that column; here a trigger guarantees it. And I make sure there's an index on it so the extraction doesn't scan the whole table.

**Q2. What are the limitations of watermark-based incremental extraction?**
> It can't see hard deletes, it depends on the source keeping the column up to date, and clock or transaction timing issues can make you miss rows at the boundary. I mitigate the last one with a small overlap window and idempotent, deduplicated loads. For deletes you need CDC, soft deletes or periodic key reconciliation.

**Q3. How do you protect a production source system when you extract from it?**
> A dedicated read-only user with only SELECT, a statement timeout, extraction in a low-traffic window, incremental reads backed by an index, and pulling only the columns I need. The source owner can see and audit exactly what the pipeline does.

---

**LinkedIn:** "Before building a pipeline, I built the legacy system it would read from, quirks included. Here's why cancellations, overwritten prices and missing deletes change the whole design."
**Short video:** "Your incremental extraction is only as good as your `updated_at`." Show an UPDATE without setting `updated_at`, and the trigger setting it anyway.
