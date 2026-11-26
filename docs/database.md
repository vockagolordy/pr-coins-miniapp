# База данных

PostgreSQL хранит данные одного мероприятия. [Миграции Alembic](../packages/db/migrations/versions) описывают схему и ограничения. На подключениях приложения используется часовой пояс `Europe/Moscow`.

- Баланс рассчитывается по действующим начислениям. Аннулирование сохраняет операцию в истории.
- Начисление и связанные записи журналов сохраняются в одной транзакции.
- Итоги фиксируются один раз. Публикация открывает участникам сохранённые результаты.

## Миграции и права

При [развёртывании](deployment.md) сервис `migrate` применяет миграции от владельца БД, а `grants` выдаёт [права роли приложения](../packages/db/runtime_grants.sql). API и бот используют эту отдельную роль. Она может читать и дополнять журналы.

## Резервная копия и восстановление

Создайте архив из корня репозитория. Он содержит персональные данные и сессии. Храните копию с ограниченным доступом отдельно от сервера приложения.

```sh
umask 077
archive="prcoins-$(date +%Y%m%d-%H%M%S).dump"
docker compose -f compose.deploy.yaml exec -T db \
  pg_dump -U prcoins_owner -d prcoins -Fc > "$archive.part" &&
  mv -- "$archive.part" "$archive"
```

Для восстановления подготовьте `.env` на новом экземпляре по [инструкции развёртывания](deployment.md). Запустите PostgreSQL с пустым томом, восстановите архив и затем запустите приложение. Подставьте путь к выбранному архиву.

```sh
docker compose -f compose.deploy.yaml up -d --wait db &&
docker compose -f compose.deploy.yaml exec -T db \
  pg_restore -U prcoins_owner -d prcoins --no-acl --single-transaction --exit-on-error \
  < /path/to/prcoins.dump &&
docker compose -f compose.deploy.yaml up -d --build
```

После восстановления Compose применит миграции и выдаст права роли приложения.
