-- Runs once, on the first start of the database container.
-- Three schemas keep the boundaries obvious:
--   investigation  what agents may read (through the agent_reader role)
--   eval           ground truth for scoring; agents can never read it
--   ops            what the app writes: cases, decisions, final reports

-- pgvector: adds the `vector` column type and similarity search, used for the guidance chunks.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS investigation;
CREATE SCHEMA IF NOT EXISTS eval;
CREATE SCHEMA IF NOT EXISTS ops;

-- ---------------------------------------------------------------- investigation

-- One row per account. account_id = '<bank id>-<account number>'.
CREATE TABLE investigation.accounts (
    account_id      TEXT PRIMARY KEY,
    bank_id         TEXT NOT NULL,
    account_number  TEXT NOT NULL
);

-- IBM "Transactions for Anti-Money Laundering", without the label column.
-- txn_id is the 1-based row number in the source CSV.
-- Amounts keep 8 decimal places, the smallest unit of Bitcoin (one satoshi). Bitcoin amounts in
-- the data have up to 6; with only 2, about 50,000 of them would be stored as 0.00.
CREATE TABLE investigation.transactions (
    txn_id              BIGINT PRIMARY KEY,
    ts                  TIMESTAMP NOT NULL,
    from_account        TEXT NOT NULL,
    to_account          TEXT NOT NULL,
    amount_paid         NUMERIC(24, 8) NOT NULL,
    payment_currency    TEXT NOT NULL,
    amount_received     NUMERIC(24, 8) NOT NULL,
    receiving_currency  TEXT NOT NULL,
    payment_format      TEXT NOT NULL
);
-- Every tool looks up one account in a time window, so index (account, time) in both
-- directions. Without these, each query would scan millions of rows.
CREATE INDEX transactions_from_ts ON investigation.transactions (from_account, ts);
CREATE INDEX transactions_to_ts ON investigation.transactions (to_account, ts);

-- Synthetic know-your-customer profiles (scripts/generate_profiles.py).
CREATE TABLE investigation.customers (
    account_id               TEXT PRIMARY KEY,
    full_name                TEXT NOT NULL,
    country                  TEXT NOT NULL,
    occupation               TEXT NOT NULL,
    -- In US dollars, converted at rates taken from the data (scripts/generate_profiles.py).
    expected_monthly_volume  NUMERIC(24, 2) NOT NULL,
    risk_rating              TEXT NOT NULL CHECK (risk_rating IN ('low', 'medium', 'high')),
    onboarded_on             DATE NOT NULL
);

-- Watchlist shaped like the Consolidated Canadian Autonomous Sanctions List.
CREATE TABLE investigation.watchlist (
    entry_id  TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    aliases   TEXT[] NOT NULL DEFAULT '{}',
    country   TEXT,
    program   TEXT,
    source    TEXT NOT NULL DEFAULT 'synthetic'
);

-- The alert queue. The expected outcome lives in eval.alert_truth, not here.
CREATE TABLE investigation.alerts (
    alert_id      TEXT PRIMARY KEY,
    account_id    TEXT NOT NULL,
    window_start  TIMESTAMP NOT NULL,
    window_end    TIMESTAMP NOT NULL,
    reason        TEXT NOT NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT now()
);

-- FINTRAC guidance, one indicator per chunk. 384 dimensions = BAAI/bge-small-en-v1.5.
-- Change the dimension here if you change EMBEDDING_MODEL.
CREATE TABLE investigation.guidance_chunks (
    chunk_id    TEXT PRIMARY KEY,
    source_url  TEXT NOT NULL,
    title       TEXT NOT NULL,
    section     TEXT,
    text        TEXT NOT NULL,
    embedding   vector(384) NOT NULL
);
-- HNSW index: fast approximate "nearest neighbour" search using cosine distance (the `<=>`
-- operator in guidance_server.py).
CREATE INDEX guidance_chunks_embedding ON investigation.guidance_chunks
    USING hnsw (embedding vector_cosine_ops);

-- ---------------------------------------------------------------- eval (labels)

-- The laundering label of every transaction, kept apart from investigation.transactions.
CREATE TABLE eval.transaction_labels (
    txn_id         BIGINT PRIMARY KEY,
    is_laundering  BOOLEAN NOT NULL
);

-- One row per laundering attempt in the IBM pattern file.
-- n_rows: how many transactions the pattern file lists for the attempt. An attempt is complete
-- only if all of them were loaded, i.e. matched in eval.attempt_transactions. Attempts that run
-- past the loader's cutoff date are incomplete, and build_alerts.py does not use them.
CREATE TABLE eval.laundering_attempts (
    attempt_id   INTEGER PRIMARY KEY,
    typology     TEXT NOT NULL,
    description  TEXT,
    n_rows       INTEGER NOT NULL
);

-- Which transactions belong to which laundering attempt.
CREATE TABLE eval.attempt_transactions (
    attempt_id  INTEGER NOT NULL REFERENCES eval.laundering_attempts (attempt_id),
    txn_id      BIGINT NOT NULL,
    PRIMARY KEY (attempt_id, txn_id)
);

-- The right answer for each alert, and its split: dev (for tuning) or final (held out).
CREATE TABLE eval.alert_truth (
    alert_id       TEXT PRIMARY KEY,
    split          TEXT NOT NULL CHECK (split IN ('dev', 'final')),
    is_laundering  BOOLEAN NOT NULL,
    typology       TEXT
);

-- ---------------------------------------------------------------- ops (app writes)

-- Audit trail: cases, every human decision (a case can have several), and the final report
-- with the ledger it cites. The app does not write these yet: that is a Week 5 task.
CREATE TABLE ops.cases (
    case_id     TEXT PRIMARY KEY,
    alert_id    TEXT NOT NULL,
    status      TEXT NOT NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT now(),
    updated_at  TIMESTAMP NOT NULL DEFAULT now()
);

CREATE TABLE ops.decisions (
    case_id     TEXT NOT NULL REFERENCES ops.cases (case_id),
    decided_at  TIMESTAMP NOT NULL DEFAULT now(),
    action      TEXT NOT NULL CHECK (action IN ('escalate', 'close', 'more_work')),
    note        TEXT,
    decided_by  TEXT NOT NULL
);

CREATE TABLE ops.case_reports (
    case_id     TEXT PRIMARY KEY REFERENCES ops.cases (case_id),
    report      JSONB NOT NULL,
    ledger      JSONB NOT NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT now()
);
