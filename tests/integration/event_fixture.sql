\set ON_ERROR_STOP on
BEGIN;
INSERT INTO users(telegram_id,role,full_name,registered_at) VALUES
    (990001,'admin','Тестовый админ',now()),
    (990002,'organizer','Тестовый организатор',now()),
    (990003,'volunteer','Тестовый волонтёр',now()),
    (990004,'participant','Тестовый участник',now()),
    (990005,'participant',NULL,NULL);
WITH events AS (
    INSERT INTO user_logs(user_id,event,details)
    SELECT id,'role_assigned',jsonb_build_object('role',role) FROM users WHERE telegram_id BETWEEN 990001 AND 990005
    RETURNING id,user_id,details
)
INSERT INTO audit_log(action,object_type,object_id,user_log_id,new_values)
SELECT 'role_assigned','user',user_id,id,details FROM events;

INSERT INTO post_windows(starts_at,ends_at) VALUES
    ('2026-11-28 10:00+03','2026-11-28 17:00+03'),
    ('2026-11-29 10:00+03','2026-11-29 14:00+03'),
    ('2026-12-01 11:00+03','2026-12-01 14:00+03');
UPDATE post_windows SET story_ends_at='2026-12-01 13:00+03' WHERE starts_at='2026-12-01 11:00+03';
INSERT INTO program_items(title,description,location,speaker,starts_at,ends_at) VALUES
    ('Демо: PR-кампания','Разбор учебного проекта','Зал А','Тестовый спикер',
    '2026-11-28 10:00+03','2026-11-28 10:45+03'),
    ('Демо: перерыв','Перерыв в программе','Фойе',NULL,'2026-11-28 10:45+03','2026-11-28 11:00+03');
INSERT INTO activities(program_item_id,kind,title,description,reward)
SELECT p.id,a.kind,a.title,'Демонстрационный пункт',a.reward
FROM program_items p CROSS JOIN (VALUES ('visit','Посещение',10),('question','Вопрос',5)) a(kind,title,reward)
WHERE p.title='Демо: PR-кампания';
INSERT INTO activities(kind,title,description,reward) VALUES ('tour','Экскурсия','Самостоятельный пункт',15);
INSERT INTO qr_codes(code) VALUES ('demo-spare');
INSERT INTO qr_codes(code,activity_id,assigned_by,assigned_at,status)
SELECT 'demo-visit',a.id,u.id,now(),'closed' FROM activities a CROSS JOIN users u
WHERE a.kind='visit' AND u.telegram_id=990002;
INSERT INTO audit_log(actor_id,action,object_type,object_id,new_values)
SELECT assigned_by,'qr_assigned','qr',id,jsonb_build_object('activity_id',activity_id,'reward',10)
FROM qr_codes WHERE code='demo-visit';
COMMIT;
