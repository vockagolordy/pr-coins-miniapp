\set ON_ERROR_STOP on
\encoding UTF8
BEGIN;
SET LOCAL search_path TO public, pg_temp;

-- Keep concurrent seed runs atomic. The marker also preserves changes made during manual testing.
SELECT pg_advisory_xact_lock(321740008);
DO $$
BEGIN
    IF current_database() NOT IN ('prcoins_test', 'prcoins_test_verify') THEN
        RAISE EXCEPTION 'Use a separate migrated test database named prcoins_test or prcoins_test_verify';
    END IF;
END $$;

SELECT EXISTS (
    SELECT FROM audit_log WHERE action='test_fixture_seeded' AND object_type='event' AND object_id=1
) AS already_seeded \gset
\if :already_seeded
    \echo Test data has already been loaded.
\else
    DO $$
    BEGIN
        IF EXISTS (SELECT FROM users) OR EXISTS (SELECT FROM program_items)
            OR EXISTS (SELECT FROM activities) OR EXISTS (SELECT FROM qr_codes)
            OR EXISTS (SELECT FROM post_windows) OR EXISTS (SELECT FROM contest_results) THEN
            RAISE EXCEPTION 'The test dataset requires a fresh migrated database';
        END IF;
    END $$;

    WITH profiles(telegram_id,role,full_name) AS (
        VALUES
            (990001,'admin','Тестовый администратор'),
            (990002,'organizer','Тестовый организатор'),
            (990003,'volunteer','Тестовый волонтёр'),
            (990004,'participant','Иванова Анна Сергеевна'),
            (990005,NULL,NULL),
            (990006,'participant','Петров Михаил Олегович'),
            (990007,'participant','Соколова Ирина Андреевна'),
            (990008,'participant','Орлов Артём Игоревич'),
            (990009,'participant','Крылова Мария Павловна'),
            (990010,'participant','Лебедев Роман Никитич'),
            (990011,'participant','Никитина Елена Юрьевна'),
            (990012,'participant','Морозов Данил Алексеевич'),
            (990013,'participant','Волкова Ольга Викторовна'),
            (990014,'participant','Зайцев Павел Иванович'),
            (990015,'participant','Козлова Алиса Ильинична'),
            (990016,'participant','Новиков Иван Денисович')
    ), added AS (
        INSERT INTO users(telegram_id,role,full_name,created_at,registered_at)
        SELECT telegram_id,role,full_name,now()-interval '4 days',
            CASE WHEN role IS NOT NULL THEN now()-interval '3 days' END
        FROM profiles ORDER BY telegram_id RETURNING id,role,registered_at
    ), events AS (
        INSERT INTO user_logs(user_id,actor_id,event,created_at,reason,details)
        SELECT a.id,CASE WHEN e.action='registered' THEN a.id END,e.action,a.registered_at,
            'Тестовые данные',jsonb_build_object('role',a.role)
        FROM added a CROSS JOIN (VALUES ('role_assigned'),('registered')) e(action)
        WHERE a.registered_at IS NOT NULL
        RETURNING id,user_id,actor_id,event,reason,created_at,details
    )
    INSERT INTO audit_log(actor_id,action,object_type,object_id,created_at,reason,new_values,user_log_id)
    SELECT actor_id,event,'user',user_id,created_at,reason,details,id FROM events;

    INSERT INTO program_items(title,description,location,speaker,starts_at,ends_at)
    VALUES ('Тест: PR-кампания','Разбор учебного проекта','Зал А','Тестовый спикер',
        now()-interval '30 minutes',now()+interval '30 minutes');

    WITH points(kind,title,reward,code,status,starts,ends) AS (
        VALUES
            ('visit','Посещение',10,'demo-visit','open',now()-interval '1 day',now()+interval '7 days'),
            ('question','Вопрос спикеру',5,'demo-question','scheduled',now()+interval '1 day',now()+interval '2 days'),
            ('tour','Экскурсия',15,'demo-tour','closed',NULL,NULL),
            ('npk','Секция НПК',10,'demo-npk','scheduled',now()-interval '2 days',now()-interval '1 day')
    ), activities_added AS (
        INSERT INTO activities(program_item_id,kind,title,description,reward)
        SELECT CASE WHEN kind IN ('visit','question') THEN (SELECT id FROM program_items) END,
            kind,title,'Тестовый пункт выдачи',reward FROM points
        RETURNING id,kind,reward
    ), codes_added AS (
        INSERT INTO qr_codes(code,activity_id,assigned_by,assigned_at,status,starts_at,ends_at)
        SELECT p.code,a.id,u.id,now()-interval '3 days',p.status,p.starts,p.ends
        FROM activities_added a JOIN points p USING (kind) CROSS JOIN users u WHERE u.telegram_id=990002
        UNION ALL
        SELECT 'demo-spare',NULL,NULL,NULL,'free',NULL,NULL
        RETURNING *
    )
    INSERT INTO audit_log(actor_id,action,object_type,object_id,created_at,new_values)
    SELECT u.id,'qr_created','qr',q.id,now()-interval '3 days',jsonb_build_object('code',q.code)
    FROM codes_added q CROSS JOIN users u WHERE u.telegram_id=990002
    UNION ALL
    SELECT assigned_by,'qr_assigned','qr',id,assigned_at,to_jsonb(codes_added)
    FROM codes_added WHERE activity_id IS NOT NULL;

    INSERT INTO post_windows(starts_at,ends_at,story_ends_at)
    VALUES (now()-interval '1 hour',now()+interval '7 days',now()+interval '6 days');

    WITH credits(telegram_id,amount,status) AS (
        VALUES (990004,30,'completed'),(990006,20,'completed'),(990008,30,'completed'),
            (990009,15,'completed'),(990010,10,'completed'),(990011,5,'completed'),
            (990012,2,'cancelled'),(990013,1,'completed'),(990014,1,'completed')
    ), added AS (
        INSERT INTO point_transactions(user_id,amount,source,status,author_id,reason,created_at,
            cancelled_by,cancelled_at,cancel_reason)
        SELECT recipient.id,c.amount,'manual',c.status,staff.id,'Тестовое начисление',now()-interval '2 hours',
            CASE WHEN c.status='cancelled' THEN staff.id END,
            CASE WHEN c.status='cancelled' THEN now()-interval '1 hour' END,
            CASE WHEN c.status='cancelled' THEN 'Тестовая отмена' END
        FROM credits c JOIN users recipient USING (telegram_id) CROSS JOIN users staff
        WHERE staff.telegram_id=990002
        RETURNING *
    ), events AS (
        INSERT INTO user_logs(user_id,actor_id,event,created_at,reason,details)
        SELECT a.user_id,a.author_id,'manual_award',a.created_at,a.reason,jsonb_build_object('transaction_id',a.id)
        FROM added a
        UNION ALL
        SELECT a.user_id,a.cancelled_by,'cancel_award',a.cancelled_at,a.cancel_reason,jsonb_build_object('transaction_id',a.id)
        FROM added a WHERE a.status='cancelled'
        RETURNING *
    )
    INSERT INTO audit_log(actor_id,action,object_type,object_id,created_at,reason,user_log_id,transaction_id,new_values)
    SELECT e.actor_id,e.event,'user',e.user_id,e.created_at,e.reason,e.id,a.id,
        jsonb_build_object('amount',a.amount,'status',CASE WHEN e.event='cancel_award' THEN 'cancelled' ELSE 'completed' END)
    FROM events e JOIN added a ON a.id=(e.details->>'transaction_id')::bigint;

    WITH blocked AS (
        UPDATE users SET blocked=true WHERE telegram_id=990006 RETURNING id
    ), events AS (
        INSERT INTO user_logs(user_id,actor_id,event,reason)
        SELECT b.id,u.id,'participant_blocked','Тестовая блокировка'
        FROM blocked b CROSS JOIN users u WHERE u.telegram_id=990002
        RETURNING *
    )
    INSERT INTO audit_log(actor_id,action,object_type,object_id,reason,user_log_id,old_values,new_values)
    SELECT actor_id,event,'user',user_id,reason,id,'{"blocked":false}','{"blocked":true}' FROM events;

    INSERT INTO audit_log(action,object_type,object_id,reason)
    VALUES ('test_fixture_seeded','event',1,'Начальный набор для ручного тестирования');
\endif
COMMIT;

SELECT count(*) FILTER (WHERE role='participant') AS participants,
    count(*) FILTER (WHERE role IS NULL) AS unregistered,
    count(*) FILTER (WHERE role IN ('admin','organizer','volunteer')) AS staff
FROM users;
SELECT count(*) AS user_logs FROM user_logs;
SELECT count(*) AS audit_events FROM audit_log;
SELECT code, CASE WHEN status IN ('scheduled','open') THEN
    CASE WHEN now()<starts_at THEN 'scheduled' WHEN now()>=ends_at THEN 'expired' ELSE 'open' END
    ELSE status END AS current_status
FROM qr_codes ORDER BY code;

