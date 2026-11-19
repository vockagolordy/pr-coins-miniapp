# Пиар-коины

Техническая проба этапа 2 для Telegram Mini App. На стартовом экране видна доступность API и PostgreSQL. Бизнес-правила и экраны ролей относятся к следующим этапам.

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
