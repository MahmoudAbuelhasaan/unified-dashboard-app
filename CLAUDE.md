# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**`unified-dashboard-app/` is the current/deployed app** — one service hosting both dashboards behind a shared nav (see the "Unified Dashboard" section at the end). The two standalone apps below are its predecessors, kept for reference:
- `audit-dashboard-app/` — parses the STC Unified **Routing** Devices Audit report.
- `security-dashbord-app/` — parses the STC Unified **Security** Audit report.

All three share the same code structure, frontend, columns, and API. The differences between the routing and security variants are the parser (domains, running header, node-name patterns) and the DB tables. The sections below ("Running the App", "Database", "Architecture") describe the standalone audit app; "Security Dashboard" covers the security variant's divergences; "Unified Dashboard" covers how both are merged into one service.

## Running the App

```powershell
cd audit-dashboard-app
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

App is then available at `http://localhost:8000`.

**Docker:**
```powershell
cd audit-dashboard-app
docker build -t pdf-audit-dashboard .
docker run -p 8000:8000 pdf-audit-dashboard
```

## Build & Deploy

Two scripts in `audit-dashboard-app/` handle the image pipeline (the user runs these himself):
- `build.ps1` (Windows) — cleans old artifacts/containers, builds the `pdf-audit-dashboard` image, saves it to `pdf-audit-dashboard.tar`, then gzips it to `pdf-audit-dashboard.tar.gz`.
- `deploy.sh` (Linux target) — expects `pdf-audit-dashboard.tar.gz` alongside it, loads the image with **podman**, and runs the container as `audit-dashboard` on **port 5051** with `DEV_MODE=false` and proxies cleared.

(`build.sh` is the bash equivalent of `build.ps1`.)

## Database

The app connects to a **PostgreSQL** database (async, via `asyncpg`). Connection is configured in `app/database.py` and driven by `.env` (loaded with `python-dotenv`):

- `DEV_MODE=true` → builds the URL from `DEV_DB_*` vars (local Docker Desktop Postgres, default schema).
- `DEV_MODE=false` → uses `PROD_DB_URL` (e.g. `postgresql+asyncpg://postgres:...@10.23.90.148:5432/peshdb`).

The `coap_raw_manualy_uploaded` schema is applied **only in prod mode**; in dev mode tables use the default schema. Two tables:
- `uploads` — one row per uploaded PDF
- `findings` — parsed findings rows, FK to `uploads` with cascade delete

Tables are **not auto-created** — they must exist in the database before running. There is no migration tool configured.

## Architecture

The app is a FastAPI backend serving a vanilla JS frontend from `app/static/`.

**Request flow:**
1. User drops a PDF on the frontend → `POST /api/upload`
2. `main.py` saves the PDF to a temp file, calls `parser.extract_audit_findings()`, then deletes the temp file
3. Parser uses `pdfplumber` to read **all pages**, strips running headers/page numbers, and regex-matches finding headers `4.x.y` / `5.x.y.z` followed by a severity line. The severity separator is tolerant — it accepts either `Severity | <level>` or `Severity ... : <level>` (e.g. `Severity of this audit Gap: Critical`), where `<level>` is `Critical|Major|Medium|Low`
4. Each match becomes a `Finding` row, with several fields inferred during parsing (see below)
5. Frontend renders findings in a table; fields are edited via `PUT /api/findings/{id}`

**Parser scope (`app/parser.py`):** Despite the `igw` name, it extracts findings across all domains and both audit types:
- **Section 4.x.y** → category `Network Health-Check`; **section 5.x.y.z** → category `Configuration Audit`
- Domain derived from the second section number (`1`→IGW, `2`→SDN/DCGW/BNG, `3`→VII, `4`→MPLS, `5`→NorthStar)
- **Vendor** detected from cover-page text (Juniper/Cisco/Huawei/Nokia; defaults to Juniper)
- **total_nodes_impacted** = count of unique hostnames matched in the finding's text block

The page handling is now format-tolerant (reads everything), but section numbering and the `Severity |` header layout are still coupled to the STC Unified Routing Audit report format.

**API endpoints (`app/main.py`):**
- `GET /` and `GET /edit/{finding_id}` — serve `index.html` / `edit.html`
- `POST /api/upload` — parse and store a PDF (422 if no findings found)
- `GET /api/uploads`, `DELETE /api/uploads/{id}` — list uploads (with finding counts) / delete an upload + its findings
- `GET /api/findings` (optional `?upload_id=`), `GET/PUT/DELETE /api/findings/{id}` — list/fetch/partial-update/delete findings

**Frontend:** No build step. `app/static/app.js` is plain ES6, `index.html` is the dashboard, `edit.html` is the per-finding edit form, plus `style.css` and `coap1.png`. The `API` constant in `app.js` is empty — all fetch calls are relative to the current origin.

**Fields (`app/database.py`, `app/schemas.py`):**
- Inferred by the parser on upload: `vendor`, `domain`, `category`, `lcs_recommendation`, `severity`, `total_nodes_impacted`
- Always empty on upload, filled in by users: `action_required`, `percentage_progress`, `percent_complete`, `delivered_on`, `completion_date`, `pending_with`, `comment`
- All fields are editable via `PUT /api/findings/{id}` (`FindingUpdate` is a partial update — only provided fields change).

## Security Dashboard (`security-dashbord-app/`)

A copy of `audit-dashboard-app/` adapted for the **STC Unified Security Audit Report**. Everything above applies, with these differences:

- **Ports:** dev `uvicorn ... --port 8001`; prod container on **5052** (Dockerfile `EXPOSE`/`CMD`, `deploy.sh` `PORT`). Image/container names are `pdf-security-dashboard` / `security-dashboard` (build.ps1, build.sh, deploy.sh).
- **DB tables:** `security_uploads` and `security_findings` (same `coap_raw_manualy_uploaded` schema in prod / default schema in dev) — kept separate so routing and security findings never mix. `schema.sql` has the `CREATE TABLE` DDL; run it once (tables are not auto-created). Same two-table shape and cascade-delete as the audit app.
- **Parser (`app/parser.py`):** same `4.x` (Network Health-Check) / `5.x` (Configuration Audit) section logic and `Severity | <level>` matching, plus:
  - Severity alternation also accepts **`Minor`** (the security report uses it, e.g. finding 5.1.8).
  - Domains keyed by sub-section: `1` → `Gi, SDN, IMS, Gp, OAM Firewalls` (5.1: `Gi, SDN, OAM, IMS, Gp Firewalls`), `2` → `QFXs/EX4300/EX4200`.
  - Running header stripped is `STC Unified Security ... Audit Report`.
  - Hostname regex matches SRX/QFX/EX firewalls & switches (e.g. `ViiSEG-SRX5800-MSL-DEF-1`, `QFX5100-…`) instead of the routing node prefixes.
- A correct April-2026 security report yields **32 findings** (14 in section 4, 18 in section 5).

## Unified Dashboard (`unified-dashboard-app/`) — current app

One FastAPI service hosting **both** dashboards behind a shared nav. This supersedes the two standalone apps.

```powershell
cd unified-dashboard-app
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Dev `--port 8000`; prod container on **5050** (image/container `pdf-unified-dashboard` / `unified-dashboard`). Run `schema.sql` once — it creates **all four** tables (`uploads`/`findings` + `security_uploads`/`security_findings`); the app does not auto-create them.

**Layout — each dashboard and its tools live in its own folder; shared/main files sit at `app/` top level:**
- `app/audit/` and `app/security/` — each has `parser.py`, `models.py` (its own table pair), and `routes.py` (a thin call to the shared factory).
- `app/main.py`, `app/database.py`, `app/schemas.py`, `app/crud.py` — shared. `app/static/` (one `app.js`, `style.css`, `coap1.png`) and `app/templates/` (`landing.html`, `index.html`, `edit.html`) are shared too.

**How it routes:**
- `app/crud.py` `make_crud_router(section, Upload, Finding, parser, msg)` builds the CRUD API under `/api/<section>`. Mounted twice → `/api/audit/*` and `/api/security/*`.
- `app/database.py` holds the single async engine + one declarative `Base`; both folders' models register on it. `SCHEMA`/`fk_target()` apply the prod schema vs dev default-schema logic.
- Pages: `/` is a landing page with a card per dashboard; `/audit` and `/security` serve the dashboard; `/audit/edit/{id}` / `/security/edit/{id}` serve the edit form. `main.py` renders the shared templates by string-replacing placeholders (`__SECTION__`, `__API_BASE__`, `__SECTION_BASE__`, `__TITLE__`, `__NAV__`) — there is no template engine.
- The shared `app.js`/`edit.html` read injected `window.API_BASE` (e.g. `/api/audit`) and `window.SECTION_BASE` (e.g. `/audit`), so all fetches and edit links are section-scoped. The nav bar (`.main-nav` in `style.css`) switches between dashboards and highlights the active one.

To add a third dashboard: add an `app/<name>/` folder (parser + models + a `routes.py` calling the factory), include its router in `main.py`, and add an entry to the `SECTIONS` dict.

**Column filtering + Excel export (unified app only):**
- **Filtering** is client-side in `app.js`. `loadFindings()` stores `allFindings`, then `buildFilterRow()` adds a second sticky `<tr class="filter-row">` in the table header with a control per column — a dropdown (distinct values) for `vendor`/`domain`/`category`/`severity`/`action_required` (`SELECT_FILTERS`), a "contains" text input for the rest. `applyFilters()` recomputes `currentFiltered` (AND across columns; exact match for selects, substring for text) and re-renders. `positionFilterRow()` keeps the filter row stuck just below the header. A "Clear" button in the actions column resets all filters.
- **Excel export** is server-side so it works offline. `POST /api/<section>/export` (`crud.py`, body `ExportRequest{ids?, upload_id?}`) builds an `.xlsx` with `openpyxl` using `EXPORT_COLUMNS` (same columns/labels as the table). The "Download Excel" button sends the **currently-filtered** finding ids in display order, so the file matches exactly what's on screen; the server preserves that order. With no `ids` it exports all (optionally scoped to `upload_id`). Requires `openpyxl` (in requirements.txt).
