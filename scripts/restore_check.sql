\set ON_ERROR_STOP on
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL DateStyle TO 'ISO, YMD';

SELECT version_num FROM alembic_version ORDER BY version_num;

SELECT u.id, coalesce(sum(t.amount) FILTER (WHERE t.status = 'completed'), 0) AS balance
FROM users u LEFT JOIN point_transactions t ON t.user_id = u.id
GROUP BY u.id ORDER BY u.id;

-- Include every column so edits to reasons, actors and timestamps affect the comparison.
SELECT id, encode(sha256(convert_to(to_jsonb(t)::text, 'UTF8')), 'hex')
FROM point_transactions t ORDER BY id;
SELECT id, encode(sha256(convert_to(to_jsonb(l)::text, 'UTF8')), 'hex')
FROM user_logs l ORDER BY id;
SELECT id, encode(sha256(convert_to(to_jsonb(a)::text, 'UTF8')), 'hex')
FROM audit_log a ORDER BY id;
SELECT id, role, access_disabled FROM users ORDER BY id;
SELECT code, encode(sha256(convert_to(to_jsonb(r)::text, 'UTF8')), 'hex')
FROM team_requests r ORDER BY code;
COMMIT;
