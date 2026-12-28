# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**The app is `unified-dashboard-app/`** — one FastAPI service hosting **two dashboards** behind a shared nav:
- **Routing** dashboard (`/audit`) — parses the STC Unified **Routing** Devices Audit report.
- **Security** dashboard (`/security`) — parses the STC Unified **Security** Audit report.

Both dashboards share the same frontend, columns, and API; they differ only in their parser (domains, running header, node-name patterns) and their DB tables. (Two standalone predecessor apps, `audit-dashboard-app/` and `security-dashbord-app/`, were removed once merged into this service.)

## Running the App

```powershell
cd unified-dashboard-app
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Then open `http://localhost:8000`: `/` is a landing page, `/audit` and `/security` are the dashboards, and the header nav switches between them.

**Docker:**
```powershell
cd unified-dashboard-app
docker build -t pdf-unified-dashboard .
docker run -p 5051:5051 pdf-unified-dashboard
```

## Build & Deploy

Scripts in `unified-dashboard-app/` handle the image pipeline (the user runs these himself):
- `build.ps1` (Windows) / `build.sh` (Linux) — clean old artifacts/containers, build the `pdf-unified-dashboard` image, save it to `pdf-unified-dashboard.tar`, then gzip it to `pdf-unified-dashboard.tar.gz`.
- `deploy.sh` (Linux target) — expects `pdf-unified-dashboard.tar.gz` alongside it, loads the image with **podman**, and runs the container as `unified-dashboard` on **port 5051** with `DEV_MODE=false` and proxies cleared. It does **not** remove the old image (old images become dangling).

Ports: dev `8000`, prod `5051`.

## Database

PostgreSQL (async, via `asyncpg`). Connection is configured in `app/database.py` and driven by `.env` (loaded with `python-dotenv`):

- `DEV_MODE=true` → builds the URL from `DEV_DB_*` vars (local Postgres, **default schema**).
- `DEV_MODE=false` → uses `PROD_DB_URL` (e.g. `postgresql+asyncpg://postgres:...@10.23.90.148:5432/peshdb`), tables in the **`coap_raw_manualy_uploaded`** schema.

`app/database.py` exposes `SCHEMA` and `fk_target()` which apply the prod-schema vs dev-default-schema logic; both folders' models use them.

Four tables (the two dashboards keep separate tables so routing and security findings never mix):
- `uploads` / `findings` — Routing dashboard
- `security_uploads` / `security_findings` — Security dashboard

Each pair is one row per uploaded PDF + parsed finding rows (FK with cascade delete). Tables are **not auto-created** — run `schema.sql` once before first use (it uses `CREATE TABLE IF NOT EXISTS`, so it's safe to re-run). `schema.sql` is written for prod (schema-qualified); for dev, run the same statements without the `coap_raw_manualy_uploaded.` prefix. There is no migration tool.

## Architecture

FastAPI backend serving a vanilla-JS frontend. **Each dashboard and its tools live in their own folder; shared/main files sit at `app/` top level:**
- `app/audit/` and `app/security/` — each has `parser.py`, `models.py` (its own table pair), and `routes.py` (a thin call to the shared factory).
- `app/main.py`, `app/database.py`, `app/schemas.py`, `app/crud.py` — shared. `app/static/` (one `app.js`, `style.css`, `coap1.png`) and `app/templates/` (`landing.html`, `index.html`, `edit.html`) are shared too. No build step on the frontend.

**Routing & request flow:**
- `app/crud.py` `make_crud_router(section, Upload, Finding, parser, msg)` builds the CRUD + export API under `/api/<section>`. It's mounted twice → `/api/audit/*` and `/api/security/*`.
- Upload flow: drop a PDF → `POST /api/<section>/upload` → `main`/router saves it to a temp file, calls the section's `extract_audit_findings()`, stores rows, deletes the temp file (422 if no findings).
- API per section: `POST /api/<section>/upload`; `GET /api/<section>/uploads`, `DELETE /api/<section>/uploads/{id}`; `GET /api/<section>/findings` (optional `?upload_id=`), `GET/PUT/DELETE /api/<section>/findings/{id}`; `POST /api/<section>/export` (Excel).
- Pages: `/` landing; `/audit` & `/security` dashboards; `/<section>/edit/{id}` finding details/edit form (opened by clicking a table row; no inline editing); `/<section>/nodes/{id}` nodes page (`nodes.html`).
- **PDF tables:** `app/pdf_tables.py` stores each PDF table (≥2 rows & cols) while reading pages and drops a `[[TABLE:n]]` marker in the text; the parser attaches tables in a finding's block as JSON in the deferred `node_tables` column. Served by `GET /api/<section>/findings/{id}/tables`.
- **Nodes:** each finding has node rows (`finding_nodes` / `security_finding_nodes`): name, IP, status (`Pending`/`In Progress`/`Completed`), `modified_at`, last command/output. Created on upload from hostname-looking cells in the PDF tables (`node_names_from_tables`), or lazily on first `GET /api/<section>/findings/{id}/nodes` for older findings. IPs come from the COAP `get_device_ip` API (`app/nodes.py` `lookup_ips`, `NODE_IP_API_URL`).
- **Finding status is derived from its nodes** (`crud._refresh_finding`, on every node change): all Completed → Completed; any In Progress → In Progress; else Pending. `percentage_progress` = completed node count, `percent_complete` = completed ÷ nodes, `last_modified` = max node `modified_at`. Main table also shows `uploaded_at` (joined from the upload); headers sort on click.
- **Nodes page** (4 sections): command box + "Submit & Run" on checked nodes (`POST /api/<section>/nodes/{id}/run`, one request per node, 5 in parallel); AI proposed CLI (`proposed_cli`); node list with status dropdown / editable IP / progress / last modified (`PUT /api/<section>/nodes/{id}`); output of the clicked node. `app/nodes.py` `run_on_node` SSHes via the jump server with `asyncssh` (logins in `.env`: `JUMP_*`, `DEVICE_*`), one command per line. Any command is allowed and there is no auth; each run is logged.
- **AI finding details:** `app/enrichment.py` `analyze_findings` calls the TSS AI bulk-analysis API (`TSS_AI_URL`, `TSS_AI_API_KEY` in `.env`) in batches of 5, one call at a time, ≥7 s apart (API: 10 calls/min, 1 concurrent, 2048 output tokens). It fills `task_description`, `vendor_recommendation`, `verification_cli`. Runs in the background after upload (`crud._start_enrich`) and via `POST /api/<section>/enrich?upload_id=` (the "AI Analyze" button); only findings with an empty `task_description` are sent. `proposed_cli` is not filled by this API. `main.py` renders the shared templates by string-replacing placeholders (`__SECTION__`, `__API_BASE__`, `__SECTION_BASE__`, `__TITLE__`, `__NAV__`) — there is no template engine.
- **UI follows the COAP UI Kit v1.4** (`C:\Users\...\Desktop\COAP UI Kit`). `static/coap-theme.css` is the kit's shared CSS (don't edit per app); `static/style.css` holds only app additions; `static/shell.js` has theme toggle, mobile menu, `showToast`, `confirmDialog` and helpers (`escapeHtml`, `formatDateTime`, `statusPill`, `severityPill`). `main.py` builds the shell (dark app rail + mini-app menu + header with breadcrumb) and injects it via `__HEAD__`, `__SHELL_OPEN__`, `__SHELL_CLOSE__`; the last crumb has `id="crumb"`. The nodes page uses the kit's operational workspace (summary / node grid / inspector).
- The shared `app.js`/`edit.html` read injected `window.API_BASE` (e.g. `/api/audit`) and `window.SECTION_BASE` (e.g. `/audit`), so all fetches and edit links are section-scoped. The nav bar (`.main-nav` in `style.css`) switches dashboards and highlights the active one.

**Parser scope (`app/<section>/parser.py`):** both expose `extract_audit_findings(pdf_path)` and share the same shape — `pdfplumber` reads **all pages**, strips running headers/page numbers, and regex-matches finding headers `4.x.y` / `5.x.y.z` followed by a severity line. The severity separator is tolerant — `Severity | <level>` or `Severity ... : <level>` (e.g. `Severity of this audit Gap: Critical`). **Section 4.x** → category `Network Health-Check`; **5.x** → `Configuration Audit`. **Vendor** is detected from cover-page text (Juniper/Cisco/Huawei/Nokia; defaults to Juniper). **total_nodes_impacted** = count of unique hostnames matched in the finding's text block. The two parsers differ in:

- **Routing (`app/audit/parser.py`)** — running header `STC Unified Routing Audit Report`; severity `Critical|Major|Medium|Low`; domains by sub-section `1`→IGW, `2`→SDN/DCGW/BNG, `3`→VII, `4`→MPLS, `5`→NorthStar; hostname regex matches routing node prefixes (PE/JD/RY/… , CorePTX10K, BNG, DCGW, SDN).
- **Security (`app/security/parser.py`)** — running header `STC Unified Security ... Audit Report`; severity alternation also accepts **`Minor`** (used by finding 5.1.8); domains by sub-section `1` → `Gi, SDN, IMS, Gp, OAM Firewalls` (5.1: `Gi, SDN, OAM, IMS, Gp Firewalls`), `2` → `QFXs/EX4300/EX4200`; hostname regex matches SRX/QFX/EX firewalls & switches (e.g. `ViiSEG-SRX5800-MSL-DEF-1`, `QFX5100-…`). A correct April-2026 security report yields **32 findings** (14 in section 4, 18 in section 5).

**Fields (`app/<section>/models.py`, `app/schemas.py`):**
- Inferred by the parser on upload: `finding_ref` (section number, e.g. `4.1.2`; shown as "ID", sorts naturally), `finding_text` (the finding's body text via `pdf_tables.prose_text`: table contents between `[[TABLE:n]]`…`[[/TABLE]]` and captions removed), `vendor`, `domain`, `category`, `lcs_recommendation`, `severity`, `total_nodes_impacted`.
- Always empty on upload, filled in by users: `action_required`, `percentage_progress`, `percent_complete`, `delivered_on`, `completion_date`, `pending_with`, `comment`.
- All fields except `status`/`last_modified`/`percent_complete` are editable via `PUT /api/<section>/findings/{id}` (`FindingUpdate` is a partial update — only provided fields change). Editing is on the details page; bulk-edit is in `app.js`. `action_required` is kept in the DB/edit form but not shown in the main table.

## Menu tabs

The menu and landing page show one tab per vendor (`VENDORS` in `main.py`): **Juniper** (`audit` + `security`, with a Routing / Security switch on top of the dashboard) and **Huawei**. URLs, APIs and tables stay per section. A new section must be added to both `SECTIONS` and `VENDORS`.

## Huawei TSS dashboard (`/huawei`, `app/huawei/`)

- No PDF. `POST /api/huawei/upload` takes `risk_file` (.xlsx) + `archive` (.rar/.zip/.7z). The shared factory is called with `parser=None`, which leaves out its PDF upload route; `huawei/routes.py` adds its own.
- `huawei/parser.py`: extracts only `*Engineers Report*.xlsx` with bsdtar (Windows `System32\tar.exe`; `libarchive-tools` in the Docker image). One finding per risk row (sheets `MPLS`, `IGW`), matched on Risk Description = `Inspection Item` in sheet `Issue Summary(Aggregation)`, comparing letters and digits only.
- Reports are chosen by the risk's domain: `MPLS` → `STC_MPLS`; `IGW` → `STC_IGW` + `STC_IGW-CE Switches`. Nodes are unique NE names. Unmatched risks are kept with 0 nodes.
- Tables `huawei_uploads` / `huawei_findings` / `huawei_finding_nodes`.
- Frontend: own `templates/huawei.html` + `static/huawei.js` (upload only) on top of the shared `app.js`, which reads optional `window.KPI_FIELD`, `FILE_LABEL`, `UPLOAD_HINT`. The details and nodes pages are shared; `SECTIONS["huawei"]["labels"]` in `main.py` swaps their PDF wording. No AI analysis button.

## Column filtering + Excel export

- **Filtering** is client-side in `app.js`. `loadFindings()` stores `allFindings`, then `buildFilterRow()` adds a second sticky `<tr class="filter-row">` in the table header with a control per column — a dropdown (distinct values) for `vendor`/`domain`/`category`/`severity`/`action_required` (`SELECT_FILTERS`), a "contains" text input for the rest. `applyFilters()` recomputes `currentFiltered` (AND across columns; exact match for selects, substring for text) and re-renders. `positionFilterRow()` keeps the filter row stuck just below the header. A "Clear" button in the actions column resets all filters.
- **Excel export** is server-side so it works offline. `POST /api/<section>/export` (`crud.py`, body `ExportRequest{ids?, upload_id?}`) builds an `.xlsx` with `openpyxl` using `EXPORT_COLUMNS` (same columns/labels as the table). The "Download Excel" button sends the **currently-filtered** finding ids in display order, so the file matches exactly what's on screen; the server preserves that order. With no `ids` it exports all (optionally scoped to `upload_id`). Requires `openpyxl` (in requirements.txt).

## Adding a third dashboard

Add an `app/<name>/` folder (parser + models + a `routes.py` calling the factory), include its router in `main.py`, and add an entry to the `SECTIONS` dict. Add its table DDL to `schema.sql`.
