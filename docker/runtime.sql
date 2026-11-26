\set ON_ERROR_STOP on
\getenv app_password APP_DB_PASSWORD
\getenv bot_password BOT_DB_PASSWORD
BEGIN;
SELECT 'CREATE ROLE prcoins_app LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'prcoins_app') \gexec
ALTER ROLE prcoins_app PASSWORD :'app_password';
SELECT 'CREATE ROLE prcoins_bot LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'prcoins_bot') \gexec
ALTER ROLE prcoins_bot PASSWORD :'bot_password';
\set runtime_role prcoins_app
\set bot_role prcoins_bot
COMMIT;
\ir runtime_grants.sql
\ir bot_grants.sql
