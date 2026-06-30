-- ──────────────────────────────────────────────────────────────────────────
-- Tables for the Security Audit Dashboard.
-- These are SEPARATE from the routing audit dashboard's uploads/findings tables
-- so the two dashboards never mix data.
--
-- PROD (DEV_MODE=false): tables live in the coap_raw_manualy_uploaded schema.
-- DEV  (DEV_MODE=true):  run the same statements WITHOUT the schema prefix
--                        (just security_uploads / security_findings).
-- Run once before starting the app — the app does NOT auto-create tables.
-- ──────────────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.security_uploads (
    id          SERIAL PRIMARY KEY,
    filename    VARCHAR(500) NOT NULL,
    uploaded_at TIMESTAMP DEFAULT (now() AT TIME ZONE 'utc')
);

CREATE TABLE IF NOT EXISTS coap_raw_manualy_uploaded.security_findings (
    id                   SERIAL PRIMARY KEY,
    upload_id            INTEGER NOT NULL
                             REFERENCES coap_raw_manualy_uploaded.security_uploads(id)
                             ON DELETE CASCADE,

    -- Parsed from PDF
    vendor               VARCHAR(100) DEFAULT '',
    domain               VARCHAR(100) DEFAULT '',
    category             VARCHAR(200) DEFAULT '',
    lcs_recommendation   TEXT         DEFAULT '',
    severity             VARCHAR(50)  DEFAULT '',
    action_required      VARCHAR(100) DEFAULT '',

    -- Editable (empty on upload)
    total_nodes_impacted VARCHAR(100) DEFAULT '',
    percentage_progress  VARCHAR(100) DEFAULT '',
    percent_complete     VARCHAR(100) DEFAULT '',
    delivered_on         VARCHAR(100) DEFAULT '',
    completion_date      VARCHAR(100) DEFAULT '',
    pending_with         VARCHAR(100) DEFAULT '',
    comment              TEXT         DEFAULT ''
);
