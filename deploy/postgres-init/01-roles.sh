#!/bin/sh
# Runs once, when the database volume is first created.
# Two roles: the OWNER runs migrations; the APP role is what the web app and scheduler use.
# Migration audit/0003 then removes UPDATE/DELETE/TRUNCATE on the audit table from the app role.
set -eu
: "${DB_OWNER_PASSWORD:?}" "${DB_APP_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v db="$POSTGRES_DB" -v owner_pw="$DB_OWNER_PASSWORD" -v app_pw="$DB_APP_PASSWORD" <<'SQL'
CREATE ROLE verify_owner LOGIN PASSWORD :'owner_pw';
CREATE ROLE verify_app   LOGIN PASSWORD :'app_pw';

ALTER DATABASE :"db" OWNER TO verify_owner;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO verify_owner, verify_app;

ALTER SCHEMA public OWNER TO verify_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO verify_app;

-- Every table the owner creates later is readable and writable by the app role,
-- but the app can never create, alter, drop or truncate tables.
ALTER DEFAULT PRIVILEGES FOR ROLE verify_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO verify_app;
ALTER DEFAULT PRIVILEGES FOR ROLE verify_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO verify_app;
SQL
