# LOTTY A/B Backend

Задание реализовано как бэкенд приложение на Python фреймворке FastAPI.

## Состав приложения

- **src/main.py** - старт;
- **src/core.py** - константы и утилиты;
- **src/schemas.py** - схемы данных pydantic;
- **src/services.py** - общая логика;
- **src/routers/** - роутинг;
- **src/models.py** - SQLAlchemy модели;
- **src/db.py** - подключение к БД;
- **src/auth.py** - пароль и JWT;
- **tests/test_api.py** - тесты;
- **scripts/** - скрипты проверки качества.

## Запуск

```bash
docker compose up -d --build
```

## Проверка готовности

```bash
curl -i http://localhost/ping
curl -i http://localhost/health
curl -i http://localhost/ready
curl -i http://localhost/metrics
```

Ожидается:

- **/ping** -> **200**;
- **/health** -> **200**;
- **/ready** -> **200**;
- **/metrics** -> текст с метриками вида **name value**.

## Админ по умолчанию

На старте создаётся админ, если его ещё нет:

- **ADMIN_EMAIL=admin@local**;
- **ADMIN_PASSWORD=Admin_12345**.

Значения можно переопределить через переменные окружения.

## Запуск локально (без Docker)

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -r requirements.txt -r requirements-dev.txt
uvicorn src.main:app --host 0.0.0.0 --port 80
```

Сделал два файла зависимостей:

- **requirements.txt** - зависимости для работы сервиса;
- **requirements-dev.txt** - дополнительные зависимости для разработки и проверок (**pytest**, **ruff**).

## Проверки качества

```bash
python -m ruff format src tests
python -m ruff check src tests
python -m pytest -q
python -m pytest --cov=src --cov-report=term-missing -q
```

или через скрипты **PowerShell**, которые сделал для удобства на Windows, можно запускать проверки одной командой:

```powershell
./scripts/lint.ps1
./scripts/format.ps1
./scripts/test.ps1
```

## Что реализовано по задачам

- Пользователи и роли: **ADMIN**, **EXPERIMENTER**, **APPROVER**, **VIEWER**;
- Правило согласования для эксперимента: сколько нужно подтверждений и кто может подтверждать;
- Флаги настроек (**default_value**, типы значений);
- Этапы эксперимента: **draft -> in_review -> approved -> running/paused/finished**;
- Выбор варианта **POST /api/decide**: базовый вариант, веса, простые правила показа;
- Прием событий **POST /api/events**: проверка входных данных, защита от дублей, связь с **decision_id**;
- Отчет **GET /api/experiments/{id}/report**: период, данные по вариантам, выбранные метрики;
- Защитные правила: порог, проверка, действие **pause/rollback**, запись в аудит;
- Итоговое решение по эксперименту: **rollout/rollback/no_effect**;
- Наблюдаемость: **/health**, **/ready**, **/metrics**, JSON-логи HTTP-запросов.

## Документация для сдачи проекта

Документация находится в папке **docs/**.

Список документов:

- **docs/README.md**;
- **docs/Runbook.md**;
- **docs/Демо-сценарии.md**;
- **docs/Архитектура-C4.md**;
- **docs/Отчёт-по-тестам.md**;
- **docs/Эксплуатация-и-наблюдаемость.md**;
- **docs/Матрица-соответствия.md**;
- **docs/Допфича-Learnings-Library.md**.
