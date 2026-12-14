#!/bin/bash
# Creates the restricted roles. Runs inside the Postgres container on first start,
# and in CI (where PGHOST and PGPASSWORD point psql at the service container).
# No `set -u`: if this file loses its executable bit (e.g. on Windows), the Postgres image
# sources it instead of running it, and -u would leak into the image's entrypoint shell.
# -e: stop at the first command that fails. pipefail: a failure inside a pipe counts too.
set -eo pipefail

# Run the SQL below (the "heredoc" between <<'EOSQL' and EOSQL) with psql.
# ON_ERROR_STOP=1 stops at the first SQL error. The two passwords come from environment
# variables, with local defaults, and are passed in as psql variables (used as :'agent_pw').
psql -v ON_ERROR_STOP=1 \
     --username "${POSTGRES_USER:-copilot}" \
     --dbname "${POSTGRES_DB:-copilot}" \
     -v agent_pw="${AGENT_READER_PASSWORD:-agent_reader}" \
     -v eval_pw="${EVAL_READER_PASSWORD:-eval_reader}" <<'EOSQL'

-- Roles belong to the whole server, not one database, so create them only if missing.
-- (psql variables are not expanded inside DO blocks, hence the separate ALTER ROLE.)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_reader') THEN
        CREATE ROLE agent_reader LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'eval_reader') THEN
        CREATE ROLE eval_reader LOGIN;
    END IF;
END
$$;

-- agent_reader: the only role the MCP servers use. Read-only, investigation schema only.
ALTER ROLE agent_reader WITH LOGIN PASSWORD :'agent_pw';
GRANT USAGE ON SCHEMA investigation TO agent_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA investigation TO agent_reader;
-- DEFAULT PRIVILEGES: tables created in this schema LATER get the same SELECT grant.
ALTER DEFAULT PRIVILEGES IN SCHEMA investigation GRANT SELECT ON TABLES TO agent_reader;
-- Set on the role itself, so every session of this role starts read-only and with a timeout,
-- whatever the client does. mcp_servers/common.py sets the same again (defence in depth).
ALTER ROLE agent_reader SET default_transaction_read_only = on;
ALTER ROLE agent_reader SET statement_timeout = '5s';

-- eval_reader: what the eval runner uses to read ground truth.
ALTER ROLE eval_reader WITH LOGIN PASSWORD :'eval_pw';
GRANT USAGE ON SCHEMA eval, investigation TO eval_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA eval, investigation TO eval_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA eval GRANT SELECT ON TABLES TO eval_reader;
ALTER ROLE eval_reader SET default_transaction_read_only = on;

-- Nobody else gets into eval or ops by default.
REVOKE ALL ON SCHEMA eval FROM PUBLIC;
REVOKE ALL ON SCHEMA ops FROM PUBLIC;
EOSQL
