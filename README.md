# Домашнее задание 4. Сервис аренды электросамокатов

**ФИО:** Иванов Никита Алексеевич

**Группа:** Б9125-02.03.01сцт

Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL 18. Правила аренды, тарифы, статус по заряду, история и связи из предыдущего задания сохраняются.

## Запуск

```bash
docker compose up -d db
poetry install --no-root
poetry run python3 main.py
```

По умолчанию API слушает `http://127.0.0.1:8080`; Swagger находится на `/docs`. Для другой базы задайте `DATABASE_URL`, для другого порта — `PORT`. HTTP Basic используйте только на localhost для разработки или через HTTPS. Для внешнего подключения настройте HTTPS-прокси; не открывайте HTTP с учётными данными в сеть.

Миграции применяются при запуске. Пример администратора не создаётся автоматически. Оператор сервера заводит его интерактивно:

```bash
poetry run python3 -m app.accounts admin desk-admin --name "Администратор"
```

## API и роли

| Запрос | Доступ |
| --- | --- |
| `GET /ping`, `GET /`, `POST /api/users` | Без учётной записи |
| `POST /api/auth/login`, `GET /api/users/me` | Текущая учётная запись |
| `GET /api/users` | Только администратор |
| `GET, PUT, DELETE /api/users/{id}` | Своя запись или администратор |
| `GET /api/scooters`, `GET /api/scooters/{id}` | Все вошедшие; данные арендатора видны только ему и администратору |
| `POST /api/scooters`, `PUT, DELETE /api/scooters/{id}`, `POST /api/scooters/{id}/charge` | Только администратор |
| `POST /api/scooters/{id}/rent` | Только от своего имени; тело `{}` |
| `POST /api/scooters/{id}/return` | Арендатор или администратор |
| `GET /api/rentals` | Свои поездки; для администратора — все |

Регистрация принимает `name`, `login`, `password` и необязательный `user_type` (`regular` или `vip`). Тариф не даёт прав администратора. Логин регистронезависимый, 3–32 латинских буквы, цифры и знаки `_`, `.`, `-`; первый символ — буква или цифра. Пароль — 8–128 печатных ASCII-символов, хотя бы один из них не пробел. В базе хранится только хэш Argon2id.

```bash
curl -X POST http://127.0.0.1:8080/api/users \
  -H 'Content-Type: application/json' \
  -d '{"name":"Анна","login":"anna-1","password":"example-only-password"}'
curl --user anna-1 -X POST http://127.0.0.1:8080/api/auth/login
curl --user anna-1 http://127.0.0.1:8080/api/rentals
```

`/api/auth/login` проверяет логин и пароль и возвращает профиль. Для последующих запросов передавайте HTTP Basic, токен не требуется. Неверные или отсутствующие учётные данные дают 401, отказ по правам — 403, занятый логин — 409. API не позволяет принимать чужие поездки, менять роль или выбирать другого арендатора. Проверки аренды и возврата выполняются под блокировками PostgreSQL в той же транзакции, что и запись; отказ не сохраняет частичные изменения.

## Переход с задания 3

Миграция `003` добавляет реквизиты учётных записей, не меняя существующие идентификаторы, тарифы, самокаты и поездки. Старые профили не получают автоматически логины или пароли. Оператор после проверки личности вручную привязывает логин к старому ID:

```bash
poetry run python3 -m app.accounts claim 42 anna-legacy
```

Публичная регистрация всегда создаёт новую запись и не может занять старый профиль по имени или ID. Не передавайте пароль в аргументах; для тестового запуска CLI также поддерживает `--password-env ИМЯ_ПЕРЕМЕННОЙ`.

Compose использует отдельный том для PostgreSQL 18. Если данные сейчас в прежнем контейнере PostgreSQL 16, сначала сохраните полный дамп `pg_dump -Fc`, затем восстановите его через `pg_restore` в пустую базу PostgreSQL 18 и только после этого запустите приложение, чтобы применить `003`. Не удаляйте старый том до проверки переноса.

Имя пользователя и модель самоката сохраняются в истории на момент начала аренды. Заряд и расход передаются целыми числами от 0 до 100. Если расход превышает начальный заряд, API возвращает 422, поездка остаётся активной.

## Проверки

```bash
poetry run python3 -m unittest discover tests
TEST_POSTGRES_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/scooter_db \
  poetry run python3 -m unittest discover tests
ADMIN_LOGIN=desk-admin ADMIN_PASSWORD="$TEST_ADMIN_PASSWORD" ./requests.sh
```

Юнит- и API-тестам не нужен запущенный HTTP-сервер. Проверки PostgreSQL используют отдельные схемы и физически разные подключения; для них нужна тестовая база с правом создавать схемы. `requests.sh` выполняется на поднятом экземпляре с тестовым администратором, проверяет роли, владение и отказы без изменения данных. Скрипт создаёт тестовые записи, а завершённая поездка остаётся в журнале. Запускайте его на тестовой базе.

## Домашнее задание 5. CI/CD

[![CI](https://github.com/Argon1x/Scooter-Rental-API/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/Argon1x/Scooter-Rental-API/actions/workflows/ci.yml)

### Запуск из артефакта CI

Нужны Linux x86_64 (например, Ubuntu 24.04), CPython 3.12 и запущенный PostgreSQL 18. В разделе **Actions → CI** откройте успешный запуск, скачайте артефакт `scooter-rental-linux-x86_64-py312` и распакуйте ZIP. Внутри находится `scooter-rental.pyz` с кодом, зависимостями и миграциями. Устанавливать зависимости через pip или скачивать исходники для запуска не требуется.

Для локальной БД из `docker-compose.yml`:

```bash
export DATABASE_URL='postgresql+psycopg2://postgres:postgres@127.0.0.1:5432/scooter_db'
python3.12 scooter-rental.pyz
```

По умолчанию сервер слушает порт 8080 (`PORT` меняет порт). Проверка в другом терминале: `curl http://127.0.0.1:8080/ping`. Миграции применяются к указанной существующей базе при запуске. Для создания администратора укажите ту же `DATABASE_URL` и выполните `python3.12 scooter-rental.pyz accounts admin dispatcher --name "Диспетчер"`. Пароль вводится в терминале. На macOS и Windows приложение можно запустить из исходников, как описано ниже.

### Что проверяет CI

При открытии или обновлении pull request в `main` и при каждом push в `main` GitHub Actions компилирует Python-код и запускает юнит-тесты без БД. Интеграционные тесты поднимают PostgreSQL 18 через Testcontainers: проверяются правила аренды, права по HTTP, сохранность старых данных и параллельные операции. Тестовые базы и схемы изолированы. После проверок CI собирает `.pyz`, стартует его из пустой папки на новой БД и через API проверяет регистрацию и вход.

Если обязательная проверка не прошла, запуск красный и приложение не публикуется. Отчёты выполненных тестов в формате JUnit XML лежат в **Artifacts → junit-…**, в том числе у неуспешного запуска. Обычные и тестовые зависимости зафиксированы с SHA-256; кеш pip зависит от обоих lock-файлов.

Повторить на Linux x86_64 с Python 3.12 и работающим Docker:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: --require-hashes -r ci/test.lock
python -m compileall -q main.py app alembic tests ci
python -m pytest -q tests/unit --junitxml=reports/unit.xml
python -m ci.postgres integration
python -m ci.build
python -m ci.postgres artifact
```
