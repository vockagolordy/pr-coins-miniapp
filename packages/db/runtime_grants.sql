\set ON_ERROR_STOP on
BEGIN;
GRANT USAGE ON SCHEMA public TO :"runtime_role";
GRANT SELECT ON event_settings, users, activities, program_items, post_windows, qr_codes,
    post_requests, point_transactions, audit_log, user_logs, sessions, idempotency_keys, contest_results, contest_participants
    TO :"runtime_role";
GRANT INSERT, UPDATE ON users, activities, program_items, qr_codes, post_requests, point_transactions,
    sessions, post_windows TO :"runtime_role";
REVOKE SELECT, UPDATE ON post_notices FROM :"runtime_role";
GRANT INSERT ON post_notices TO :"runtime_role";
GRANT SELECT, INSERT, UPDATE ON team_requests TO :"runtime_role";
GRANT SELECT ON support_questions TO :"runtime_role";
GRANT INSERT (user_id, question), UPDATE (answer, answered_by, answered_at, read_at)
    ON support_questions TO :"runtime_role";
GRANT SELECT, INSERT, DELETE ON telegram_launches TO :"runtime_role";
GRANT UPDATE ON event_settings TO :"runtime_role";
GRANT DELETE ON sessions, post_windows TO :"runtime_role";
GRANT INSERT ON audit_log, user_logs, idempotency_keys, contest_results TO :"runtime_role";
GRANT EXECUTE ON FUNCTION public.reset_participant_role(bigint, bigint) TO :"runtime_role";
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO :"runtime_role";
COMMIT;
