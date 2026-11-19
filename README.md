# Пиар-коины

Telegram Mini App форума «Пиар-коины». На стартовом экране видна доступность API и PostgreSQL. Бизнес-правила и экраны ролей относятся к следующим этапам.

## Локальный запуск в PowerShell

Из корня репозитория, с Python 3.14, uv, Node 24, npm и Docker Compose v2. Для первого запуска укажите локальный пароль из латинских букв и цифр. При повторном запуске с тем же volume используйте прежний пароль.

```powershell
$env:POSTGRES_PASSWORD = Read-Host 'Пароль локальной тестовой БД'
$env:DATABASE_URL = "postgresql+asyncpg://probe:$($env:POSTGRES_PASSWORD)@127.0.0.1:55432/prcoins"
docker compose up -d --wait db
python -m uv sync --locked
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m alembic current
.\.venv\Scripts\python -m tests.integration.probe_transaction
.\.venv\Scripts\python -m uvicorn apps.api.main:app
```

Для уже запущенного локального PostgreSQL 17 укажите его адрес в `DATABASE_URL` и пропустите запуск Compose. Пользователю технической БД нужны права на создание таблицы версии Alembic и временных таблиц.

Во втором терминале:

```powershell
cd apps/web
npm.cmd ci
npm.cmd run build
npm.cmd run dev
```

Откройте адрес Vite из терминала. Экран должен показать «API и база данных доступны». Vite передаёт запросы /health локальному API на порту 8000. После остановки БД обновите страницу: статус должен измениться на «Сервис не готов». Остановить локальную БД с сохранением данных можно командой `docker compose stop db` из корня.

## Что проверяет проба

- Alembic фиксирует начальную ревизию 0001. Предметные таблицы проектируются на этапе 5.
- Интеграционная проверка сохраняет тестовое начисление и запись журнала в одной транзакции. Для второго начисления БД отклоняет запись журнала без обязательной причины. Проверка читает обе таблицы после отката. Данные существуют только во временных таблицах до закрытия соединения.
- GET /health/live проверяет процесс. GET /health/ready выполняет запрос к БД и возвращает 503 при потере подключения.
- Точные зависимости находятся в uv.lock и apps/web/package-lock.json. Для пробы использованы Python 3.14.5, Node 24.15.0, npm 11.12.1 и локальный PostgreSQL 17.6.

## Образы для следующей проверки в Linux

Зафиксированные манифесты образов (19 ноября 2026). Локальная проба выполняется нативно. Сборка и запуск контейнерного комплекта остаются отдельной проверкой.

| Компонент | Образ |
| --- | --- |
| PostgreSQL | См. compose.yaml |
| Сборка клиента | `node:24-bookworm-slim@sha256:dc26ae92c9fb15cf6b1d63e20f0944b2efe0f115b20e00be48fb23fceb061c54` |
| API и бот | `python:3.14-slim-bookworm@sha256:3fe1a0b6c2d6b2ebb572906cdabeca75aeb558c0c17db5ffefbcf8094871c32b` |
| HTTPS | `caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0` |

## Серверное окружение и бот (этап 4.1)

Для чистого рабочего каталога выполните команды в разделе «Локальный запуск в PowerShell» до запуска Uvicorn включительно. При отсутствии uv установите его командой `py -3.14 -m pip install uv==0.11.14`. Используйте отдельные пароль БД и токен тестового бота. API, миграции и бот используют одно виртуальное окружение из uv.lock. PostgreSQL запускается через Compose или как отдельная локальная БД. На каждом подключении API использует Europe/Moscow.

### API и тестовые роли

Чтобы включить тестовые профили, остановите обычный Uvicorn и в том же терминале запустите один локальный процесс:

```powershell
$env:APP_ENV = 'local-test'
$env:ENABLE_LOCAL_SESSIONS = '1'
.\.venv\Scripts\python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

Из второго терминала проверьте четыре профиля. Новый POST заменяет тестовую cookie текущего клиента. GET читает роль из подписанной cookie. Для будущего клиентского каркаса локальный адрес Vite — http://127.0.0.1:5173.

```powershell
$api = 'http://127.0.0.1:8000'
Invoke-RestMethod "$api/health/live"
Invoke-RestMethod "$api/health/ready"
foreach ($role in 'participant','volunteer','organizer','admin') {
    $body = @{role=$role} | ConvertTo-Json
    Invoke-RestMethod "$api/api/v1/local/session" -Method Post -Body $body -ContentType 'application/json' -Headers @{'X-Local-Demo'='1'} -SessionVariable localProfile
    Invoke-RestMethod "$api/api/v1/local/me" -WebSession $localProfile
}
```

Успешный ответ обоих запросов содержит `role`. Тестовая cookie действует час или до перезапуска процесса API. Ключ подписи генерируется при запуске. Профили доступны исключительно под префиксом /api/v1/local и не создают пользователей в БД. Для тестового сервера и рабочего запуска используйте `APP_ENV=staging` или `production` и `ENABLE_LOCAL_SESSIONS=0`. В этих окружениях локальные маршруты возвращают 404, а попытка включить их прерывает запуск.

В техническом JSON-журнале API есть время МСК, шаблон маршрута, HTTP-метод, статус, длительность и request_id. Тот же идентификатор приходит в X-Request-ID. Команда запуска выше отключает дублирующий access-log Uvicorn.

### Бот-стартер

В отдельном PowerShell из корня репозитория задайте выданный для тестового бота токен и HTTPS-адрес Mini App. Команда Read-Host ниже рассчитана на Windows PowerShell 5.1 и PowerShell 7.

```powershell
$secret = Read-Host 'Токен тестового бота' -AsSecureString
$env:BOT_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password
$env:MINI_APP_URL = Read-Host 'HTTPS-адрес Mini App'
.\.venv\Scripts\python -m apps.bot.main
```

Бот использует long polling. В личном чате /start показывает кнопку «Открыть Пиар-коины». Для каждого токена запускайте один процесс бота. Остановить его можно через Ctrl+C и снова запустить той же командой.

### Повторная проверка

При доступном `DATABASE_URL` запустите из корня:

```powershell
.\.venv\Scripts\python -m tests.integration.probe_server
```

Проверка поднимает отдельные процессы API на свободных loopback-портах, проверяет четыре роли, отказ при чужом Origin и Host, недействительность сессии после перезапуска и конфигурацию production. Затем она передаёт /start настоящему диспетчеру aiogram и проверяет ответ с кнопкой через имитацию транспорта. Токен Telegram для этого прогона не нужен. Для ручной проверки восстановления БД выполните `docker compose restart db`, дождитесь готовности и повторите запрос к /health/ready.
