\set ON_ERROR_STOP on
\getenv app_password APP_DB_PASSWORD
BEGIN;
SELECT 'CREATE ROLE prcoins_app LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'prcoins_app') \gexec
ALTER ROLE prcoins_app PASSWORD :'app_password';
\set runtime_role prcoins_app
COMMIT;
\ir runtime_grants.sql
