# Развёртывание

Нужны Linux-сервер с Docker, Docker Compose 2.24.4 или новее, публичный домен и Telegram-бот. Направьте DNS-запись домена на сервер и откройте TCP-порты 80 и 443. Caddy использует их для HTTPS и автоматического выпуска сертификата. [Документация Caddy](https://caddyserver.com/docs/automatic-https#requirements).

## Настройка и запуск

В корне репозитория создайте `.env` с правами `600`. Укажите следующие значения.

| Переменная | Значение |
| --- | --- |
| `APP_DOMAIN` | Публичный домен без схемы, порта и пути, например `app.example.org` |
| `VITE_BOT_USERNAME` | Имя бота без `@` |
| `BOT_TOKEN` | Токен этого бота из BotFather |
| `POSTGRES_PASSWORD` | Пароль владельца БД |
| `APP_DB_PASSWORD` | Отдельный пароль роли приложения |

Для каждого пароля БД сгенерируйте своё значение командой `openssl rand -hex 32`. Храните `.env` вне Git.

```sh
docker compose -f compose.deploy.yaml up -d --build
docker compose -f compose.deploy.yaml ps -a
```

Сервисы `migrate` и `grants` после подготовки БД завершаются с кодом 0. После выпуска сертификата выполните `curl -fsS https://app.example.org/health/ready`, подставив свой домен. Ожидаемый ответ — `{"status":"ready"}`.

В BotFather укажите `https://<ваш-домен>` в настройках Main Mini App. После подготовки служебных профилей отправьте боту `/start` и откройте приложение по кнопке. Запускайте один экземпляр бота на один токен. [Документация Telegram](https://core.telegram.org/bots/webapps#launching-mini-apps-from-the-main-mini-app).

## Подготовка мероприятия

Добавьте служебных пользователей до их первого входа. Роль закрепляется при создании профиля. Выполните команды в Bash для каждого администратора, организатора и волонтёра.

```bash
read -r -p 'Telegram ID: ' telegram_id
read -r -p 'Роль (admin, organizer, volunteer): ' staff_role
docker compose -f compose.deploy.yaml exec -T db psql -X -U prcoins_owner -d prcoins \
  -v ON_ERROR_STOP=1 -v telegram_id="$telegram_id" -v role="$staff_role" <<'SQL'
WITH staff AS (
    INSERT INTO users(telegram_id, role)
    VALUES (:'telegram_id'::bigint, :'role')
    RETURNING id, role
), entry AS (
    INSERT INTO user_logs(user_id, event, details)
    SELECT id, 'role_assigned', jsonb_build_object('role', role) FROM staff
    RETURNING id, user_id, details
)
INSERT INTO audit_log(action, object_type, object_id, user_log_id, new_values)
SELECT 'role_assigned', 'user', user_id, id, details FROM entry;
SQL
```

Создайте программу и пункты выдачи в интерфейсе организатора или администратора. Для приёма заявок задайте в `post_windows` начало `starts_at` и конец `ends_at` с часовым поясом. Для отдельного срока сторис используйте `story_ends_at`. Награды и лимиты хранятся в `event_settings`. [Схема БД](../packages/db/migrations/versions).

## Обновление

Сделайте [резервную копию БД](database.md#резервная-копия-и-восстановление), обновите файлы проекта и повторите `docker compose -f compose.deploy.yaml up -d --build`. Compose применит миграции и права роли приложения.
