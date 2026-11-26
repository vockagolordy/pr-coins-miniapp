\set ON_ERROR_STOP on
BEGIN;
GRANT USAGE ON SCHEMA public TO :"bot_role";
GRANT SELECT (id, post_request_id, chat_id, message, attempts, finished_at, next_attempt)
    ON post_notices TO :"bot_role";
GRANT UPDATE (attempts, delivered, finished_at, next_attempt) ON post_notices TO :"bot_role";
COMMIT;

