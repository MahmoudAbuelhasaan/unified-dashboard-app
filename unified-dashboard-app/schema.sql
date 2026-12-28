-- ──────────────────────────────────────────────────────────────────────────
-- Tables for the Unified Dashboard service (all dashboards in one service).
-- Each dashboard keeps SEPARATE tables so their data never mixes:
--   uploads / findings / finding_nodes   → Routing Audit dashboard
--   security_*                           → Security Audit dashboard
--   huawei_*                             → Huawei TSS dashboard
--
-- PROD (DEV_MODE=false): tables live in the coap_raw_manualy_uploaded schema.
-- DEV  (DEV_MODE=true):  run the same statements WITHOUT the schema prefix.
-- Run once before starting the app — the app does NOT auto-create tables.
-- ──────────────────────────────────────────────────────────────────────────

-- ===== Routing Audit =====
CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.uploads (
    id          SERIAL PRIMARY KEY,
    filename    VARCHAR(500) NOT NULL,
    uploaded_at TIMESTAMP DEFAULT (now() AT TIME ZONE 'utc'),
    file_data   BYTEA
);

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.findings (
    id                   SERIAL PRIMARY KEY,
    upload_id            INTEGER NOT NULL
                             REFERENCES coap_raw_manualy_uploaded.uploads(id) ON DELETE CASCADE,
    vendor               VARCHAR(100) DEFAULT '',
    domain               VARCHAR(100) DEFAULT '',
    category             VARCHAR(200) DEFAULT '',
    lcs_recommendation   TEXT         DEFAULT '',
    severity             VARCHAR(50)  DEFAULT '',
    action_required      VARCHAR(100) DEFAULT '',
    total_nodes_impacted VARCHAR(100) DEFAULT '',
    percentage_progress  VARCHAR(100) DEFAULT '',
    percent_complete     VARCHAR(100) DEFAULT '',
    delivered_on         VARCHAR(100) DEFAULT '',
    completion_date      VARCHAR(100) DEFAULT '',
    pending_with         VARCHAR(100) DEFAULT '',
    comment              TEXT         DEFAULT '',
    node_tables          TEXT         DEFAULT ''
);

-- ===== Security Audit =====
CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.security_uploads (
    id          SERIAL PRIMARY KEY,
    filename    VARCHAR(500) NOT NULL,
    uploaded_at TIMESTAMP DEFAULT (now() AT TIME ZONE 'utc'),
    file_data   BYTEA
);

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.security_findings (
    id                   SERIAL PRIMARY KEY,
    upload_id            INTEGER NOT NULL
                             REFERENCES coap_raw_manualy_uploaded.security_uploads(id) ON DELETE CASCADE,
    vendor               VARCHAR(100) DEFAULT '',
    domain               VARCHAR(100) DEFAULT '',
    category             VARCHAR(200) DEFAULT '',
    lcs_recommendation   TEXT         DEFAULT '',
    severity             VARCHAR(50)  DEFAULT '',
    action_required      VARCHAR(100) DEFAULT '',
    total_nodes_impacted VARCHAR(100) DEFAULT '',
    percentage_progress  VARCHAR(100) DEFAULT '',
    percent_complete     VARCHAR(100) DEFAULT '',
    delivered_on         VARCHAR(100) DEFAULT '',
    completion_date      VARCHAR(100) DEFAULT '',
    pending_with         VARCHAR(100) DEFAULT '',
    comment              TEXT         DEFAULT '',
    node_tables          TEXT         DEFAULT ''
);

-- ===== Upgrade existing tables (safe to re-run) =====
-- node_tables = JSON list of the PDF tables under each finding.
ALTER TABLE coap_raw_manualy_uploaded.findings          ADD COLUMN IF NOT EXISTS node_tables TEXT DEFAULT '';
ALTER TABLE coap_raw_manualy_uploaded.security_findings ADD COLUMN IF NOT EXISTS node_tables TEXT DEFAULT '';

-- Finding details (from the finding-details API) + status derived from its nodes.
ALTER TABLE coap_raw_manualy_uploaded.findings
    ADD COLUMN IF NOT EXISTS task_description      TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS vendor_recommendation TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS verification_cli      TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS proposed_cli          TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS status                VARCHAR(30) DEFAULT 'Pending',
    ADD COLUMN IF NOT EXISTS last_modified         TIMESTAMP;

ALTER TABLE coap_raw_manualy_uploaded.security_findings
    ADD COLUMN IF NOT EXISTS task_description      TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS vendor_recommendation TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS verification_cli      TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS proposed_cli          TEXT        DEFAULT '',
    ADD COLUMN IF NOT EXISTS status                VARCHAR(30) DEFAULT 'Pending',
    ADD COLUMN IF NOT EXISTS last_modified         TIMESTAMP;

-- Parsed from the PDF: finding ID (section number) + its body text.
ALTER TABLE coap_raw_manualy_uploaded.findings
    ADD COLUMN IF NOT EXISTS finding_ref  VARCHAR(30) DEFAULT '',
    ADD COLUMN IF NOT EXISTS finding_text TEXT        DEFAULT '';

ALTER TABLE coap_raw_manualy_uploaded.security_findings
    ADD COLUMN IF NOT EXISTS finding_ref  VARCHAR(30) DEFAULT '',
    ADD COLUMN IF NOT EXISTS finding_text TEXT        DEFAULT '';

-- Owner of the finding (user-entered).
ALTER TABLE coap_raw_manualy_uploaded.findings          ADD COLUMN IF NOT EXISTS owner VARCHAR(100) DEFAULT '';
ALTER TABLE coap_raw_manualy_uploaded.security_findings ADD COLUMN IF NOT EXISTS owner VARCHAR(100) DEFAULT '';

-- ===== Nodes per finding (status, IP, last command run) =====
CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.finding_nodes (
    id           SERIAL PRIMARY KEY,
    finding_id   INTEGER NOT NULL
                     REFERENCES coap_raw_manualy_uploaded.findings(id) ON DELETE CASCADE,
    node_name    VARCHAR(200) NOT NULL,
    ip           VARCHAR(100) DEFAULT '',
    status       VARCHAR(30)  DEFAULT 'Pending',
    modified_at  TIMESTAMP,
    last_command TEXT         DEFAULT '',
    last_output  TEXT         DEFAULT '',
    last_run_at  TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_finding_nodes_finding_id
    ON coap_raw_manualy_uploaded.finding_nodes (finding_id);

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.security_finding_nodes (
    id           SERIAL PRIMARY KEY,
    finding_id   INTEGER NOT NULL
                     REFERENCES coap_raw_manualy_uploaded.security_findings(id) ON DELETE CASCADE,
    node_name    VARCHAR(200) NOT NULL,
    ip           VARCHAR(100) DEFAULT '',
    status       VARCHAR(30)  DEFAULT 'Pending',
    modified_at  TIMESTAMP,
    last_command TEXT         DEFAULT '',
    last_output  TEXT         DEFAULT '',
    last_run_at  TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_security_finding_nodes_finding_id
    ON coap_raw_manualy_uploaded.security_finding_nodes (finding_id);

-- ===== Huawei TSS =====
CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.huawei_uploads (
    id           SERIAL PRIMARY KEY,
    filename     VARCHAR(500) NOT NULL,
    archive_name VARCHAR(500) DEFAULT '',
    uploaded_at  TIMESTAMP DEFAULT (now() AT TIME ZONE 'utc'),
    file_data    BYTEA
);

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.huawei_findings (
    id                    SERIAL PRIMARY KEY,
    upload_id             INTEGER NOT NULL
                              REFERENCES coap_raw_manualy_uploaded.huawei_uploads(id) ON DELETE CASCADE,
    finding_ref           VARCHAR(30)  DEFAULT '',
    domain                VARCHAR(100) DEFAULT '',
    lcs_recommendation    TEXT         DEFAULT '',
    vendor                VARCHAR(100) DEFAULT '',
    category              VARCHAR(200) DEFAULT '',
    severity              VARCHAR(50)  DEFAULT '',
    task_description      TEXT         DEFAULT '',
    vendor_recommendation TEXT         DEFAULT '',
    verification_cli      TEXT         DEFAULT '',
    total_nodes_impacted  VARCHAR(100) DEFAULT '',
    node_tables           TEXT         DEFAULT '',
    finding_text          TEXT         DEFAULT '',
    proposed_cli          TEXT         DEFAULT '',
    action_required       VARCHAR(100) DEFAULT '',
    delivered_on          VARCHAR(100) DEFAULT '',
    pending_with          VARCHAR(100) DEFAULT '',
    comment               TEXT         DEFAULT '',
    owner                 VARCHAR(100) DEFAULT '',
    status                VARCHAR(30)  DEFAULT 'Pending',
    percentage_progress   VARCHAR(100) DEFAULT '',
    percent_complete      VARCHAR(100) DEFAULT '',
    completion_date       VARCHAR(100) DEFAULT '',
    last_modified         TIMESTAMP
);

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.huawei_finding_nodes (
    id           SERIAL PRIMARY KEY,
    finding_id   INTEGER NOT NULL
                     REFERENCES coap_raw_manualy_uploaded.huawei_findings(id) ON DELETE CASCADE,
    node_name    VARCHAR(200) NOT NULL,
    ip           VARCHAR(100) DEFAULT '',
    status       VARCHAR(30)  DEFAULT 'Pending',
    modified_at  TIMESTAMP,
    last_command TEXT         DEFAULT '',
    last_output  TEXT         DEFAULT '',
    last_run_at  TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_huawei_finding_nodes_finding_id
    ON coap_raw_manualy_uploaded.huawei_finding_nodes (finding_id);
