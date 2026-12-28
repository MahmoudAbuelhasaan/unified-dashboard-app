# STC Unified Audit Dashboards

Web dashboards that parse **STC Unified Quarterly Audit** PDF reports, extract the findings, store them in PostgreSQL, and present them in an editable, filterable table that can be exported to Excel.

There are two report types — **Routing Devices Audit** and **Security/Switching Audit** — and the app serves **both** behind one shared navigation.

The app lives in **`unified-dashboard-app/`**. Both dashboards share the same structure, columns, and API; they differ only in their parser and DB tables.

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
- `/huawei` — Huawei TSS dashboard (risk details Excel + compressed engineering reports)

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

### Create or upgrade the tables

Tables are **not auto-created**. Run `schema.sql` once before first use, and again after pulling schema changes. It is safe to re-run.

**Prod** (the `coap_raw_manualy_uploaded` schema must already exist):

```bash
cd unified-dashboard-app
psql -h <host> -U <user> -d <database> -f schema.sql
```

**Dev** (PowerShell, removes the schema prefix):

```powershell
cd unified-dashboard-app
(Get-Content schema.sql) -replace 'coap_raw_manualy_uploaded\.', '' | psql -h localhost -U <user> -d <database>
```

### Tables

Each dashboard has its own three tables, so their data never mixes.

| Content | Routing | Security | Huawei |
|---|---|---|---|
| Uploads | `uploads` | `security_uploads` | `huawei_uploads` |
| Findings | `findings` | `security_findings` | `huawei_findings` |
| Nodes per finding | `finding_nodes` | `security_finding_nodes` | `huawei_finding_nodes` |

The Huawei tables have the same columns, with these differences:

- `huawei_uploads.filename` and `file_data` hold the risk details Excel.
- `huawei_uploads.archive_name` holds the name of the compressed reports. The archive itself is not stored.
- `finding_ref` is the Risk ID and `lcs_recommendation` is the Risk Description.
- `category`, `severity`, `task_description`, `vendor_recommendation`, `verification_cli` and the nodes come from the engineer reports.

### Relationships

```mermaid
erDiagram
    uploads ||--o{ findings : "upload_id"
    findings ||--o{ finding_nodes : "finding_id"
```

The security and Huawei tables are linked the same way. Foreign keys use `ON DELETE CASCADE`: deleting an upload deletes its findings and their nodes.

### `uploads` / `security_uploads`

One row per uploaded PDF.

| Column | Type | Description |
|---|---|---|
| `id` | SERIAL, PK | Upload ID |
| `filename` | VARCHAR(500), required | Original file name |
| `uploaded_at` | TIMESTAMP | Upload time (UTC) |
| `file_data` | BYTEA | Original PDF; NULL if not stored |

### `findings` / `security_findings`

One row per finding in the PDF.

| Column | Type | Filled by | Description |
|---|---|---|---|
| `id` | SERIAL, PK | Database | Row ID |
| `upload_id` | INTEGER, FK, required | App | Parent upload |
| `finding_ref` | VARCHAR(30) | Parser | Section number, e.g. `4.1.2` |
| `finding_text` | TEXT | Parser | Body text without tables |
| `vendor` | VARCHAR(100) | Parser | Device vendor |
| `domain` | VARCHAR(100) | Parser | Network domain, e.g. `MPLS` |
| `category` | VARCHAR(200) | Parser | `Network Health-Check` or `Configuration Audit` |
| `lcs_recommendation` | TEXT | Parser | Shown as "Subject" |
| `severity` | VARCHAR(50) | Parser | `Critical`, `Major`, `Medium`, `Minor`, `Low` |
| `total_nodes_impacted` | VARCHAR(100) | Parser | Impacted node count |
| `delivered_on` | VARCHAR(100) | Parser | Report date |
| `node_tables` | TEXT | Parser | PDF tables as JSON |
| `task_description` | TEXT | AI | Description of the task |
| `vendor_recommendation` | TEXT | AI | Vendor recommendation |
| `verification_cli` | TEXT | AI | Suggested verification commands |
| `proposed_cli` | TEXT | Not automated | Proposed fix commands |
| `status` | VARCHAR(30) | Nodes | `Pending`, `In Progress`, `Completed` |
| `percentage_progress` | VARCHAR(100) | Nodes | Completed node count |
| `percent_complete` | VARCHAR(100) | Nodes | Completed ÷ total nodes, e.g. `40%` |
| `completion_date` | VARCHAR(100) | Nodes | Set when all nodes are completed |
| `last_modified` | TIMESTAMP | Nodes | Latest node change (UTC) |
| `action_required` | VARCHAR(100) | User | Required action |
| `pending_with` | VARCHAR(100) | User | Who it is waiting on |
| `owner` | VARCHAR(100) | User | Finding owner |
| `comment` | TEXT | User | Free text |

### `finding_nodes` / `security_finding_nodes`

One row per impacted node of a finding. `finding_id` is indexed.

| Column | Type | Description |
|---|---|---|
| `id` | SERIAL, PK | Row ID |
| `finding_id` | INTEGER, FK, required | Parent finding |
| `node_name` | VARCHAR(200), required | Hostname from the PDF tables |
| `ip` | VARCHAR(100) | From the COAP IP lookup; editable |
| `status` | VARCHAR(30) | `Pending`, `In Progress`, `Completed` |
| `modified_at` | TIMESTAMP | Last status or IP edit (UTC) |
| `last_command` | TEXT | Last CLI command run |
| `last_output` | TEXT | Its output; failures start with `ERROR:` |
| `last_run_at` | TIMESTAMP | When it ran (UTC) |

Only the latest command per node is kept.

### How finding status is calculated

The app recalculates a finding whenever one of its nodes is edited:

- All nodes `Completed` → `Completed`
- Any node `In Progress` → `In Progress`
- Otherwise → `Pending`

For a finding with no nodes, users set the status by hand.

---

## Build & deploy

The image pipeline is run manually. From `unified-dashboard-app/`:

- **`build.ps1`** (Windows) / **`build.sh`** (Linux) — build the `pdf-unified-dashboard` image and save it to `pdf-unified-dashboard.tar.gz`.
- **`deploy.sh`** (Linux target) — load the `.tar.gz` with **podman** and run it as container `unified-dashboard` on **port 5051** (`DEV_MODE=false`).

Ports: dev `8000`, prod `5051`.

> When cutting over to the unified app in prod, stop/remove the old `audit-dashboard` and `security-dashboard` containers so you aren't running duplicates against the same tables.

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

