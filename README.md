# STC Unified Audit Dashboards

Web dashboards that parse **STC Unified Quarterly Audit** PDF reports, extract the findings, store them in PostgreSQL, and present them in an editable, filterable table that can be exported to Excel.

There are two report types — **Routing Devices Audit** and **Security/Switching Audit** — and the current app serves **both** behind one shared navigation.

---

## Apps in this repo

| Folder | Purpose | Status |
|---|---|---|
| **`unified-dashboard-app/`** | One service hosting **both** dashboards behind a shared nav. | **Current / deployed** |
| `audit-dashboard-app/` | Standalone Routing audit dashboard. | Predecessor (kept for reference) |
| `security-dashbord-app/` | Standalone Security audit dashboard. | Predecessor (kept for reference) |

All three share the same structure, columns, and API. New work should go in **`unified-dashboard-app/`**.

---

## Quick start (local dev)

Requires Python 3.11+ and a local PostgreSQL.

```powershell
cd unified-dashboard-app
pip install -r requirements.txt

# 1. Create the tables once (dev: run schema.sql WITHOUT the schema prefix; see Database below)
# 2. Run:
uvicorn app.main:app --reload --port 8000
```

Then open <http://localhost:8000>:

- `/` — landing page; pick a dashboard
- `/audit` — Routing Devices Audit dashboard
- `/security` — Security Audit dashboard

The nav bar in the header switches between dashboards.

---

## Features

- **Upload & parse** — drop a PDF; the parser extracts every finding (section `4.x` → Network Health-Check, `5.x` → Configuration Audit) with vendor, domain, severity, and impacted-node count inferred automatically.
- **Editable table** — double-click a cell to edit inline, or open the per-finding edit form. Bulk-edit a column across selected rows.
- **Column filtering** — a filter row under the header: dropdowns for Vendor / Domain / Category / Severity / Action Required, and "contains" search for the rest. Filters combine and apply instantly.
- **Excel export** — the **Download Excel** button produces a real `.xlsx` of exactly the currently-filtered rows, in the order shown (generated server-side, works offline).

---

## Database

PostgreSQL (async via `asyncpg`), configured in `app/database.py` and driven by `.env`:

- `DEV_MODE=true` → local dev DB from `DEV_DB_*` vars, **default schema**.
- `DEV_MODE=false` → `PROD_DB_URL`, tables in the **`coap_raw_manualy_uploaded`** schema.

Tables are **not auto-created** — run `unified-dashboard-app/schema.sql` once before first use. It creates all four tables with `CREATE TABLE IF NOT EXISTS` (safe to re-run):

- `uploads` / `findings` — Routing dashboard
- `security_uploads` / `security_findings` — Security dashboard (kept separate so the two never mix)

`schema.sql` is written for **prod** (schema-qualified). For **dev**, run the same statements without the `coap_raw_manualy_uploaded.` prefix.

---

## Build & deploy

The image pipeline is run manually. From `unified-dashboard-app/`:

- **`build.ps1`** (Windows) / **`build.sh`** (Linux) — build the `pdf-unified-dashboard` image and save it to `pdf-unified-dashboard.tar.gz`.
- **`deploy.sh`** (Linux target) — load the `.tar.gz` with **podman** and run it as container `unified-dashboard` on **port 5050** (`DEV_MODE=false`).

Ports: dev `8000`, prod `5050`. (The old standalone apps used 5051 / 5052.)

> When cutting over to the unified app in prod, stop/remove the old `audit-dashboard` (5051) and `security-dashboard` (5052) containers so you aren't running duplicates against the same tables.

---

## Project layout (unified app)

```
unified-dashboard-app/
├── app/
│   ├── main.py          # mounts both dashboards, landing + nav, page templating
│   ├── database.py      # shared async engine + Base
│   ├── schemas.py       # shared Pydantic schemas
│   ├── crud.py          # shared CRUD + Excel-export router factory
│   ├── audit/           # Routing dashboard: parser.py, models.py, routes.py
│   ├── security/        # Security dashboard: parser.py, models.py, routes.py
│   ├── static/          # shared app.js, style.css, coap1.png
│   └── templates/       # shared landing.html, index.html, edit.html
├── schema.sql · Dockerfile · build.ps1 · build.sh · deploy.sh · requirements.txt
```

See **`CLAUDE.md`** for detailed architecture and parser notes.
