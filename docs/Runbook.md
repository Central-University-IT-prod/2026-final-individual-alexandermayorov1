# Запуск

## 1. Начальные условия (B1-1)

Что нужно:

- Docker Desktop, и проверить работу **docker compose**;
- Python 3.12 и более новые для запуска;
- Проверить, свободен ли порт 80.

## 2. Переменные окружения

Переменные имеют значения по умолчанию, но можно задать другие опционально:

- **DB_URL**;
- **APP_SECRET** это JWT токен не короче 32 символов;
- **TOKEN_HOURS** время жизни токена;
- **ADMIN_EMAIL** по умолчанию **admin@local**;
- **ADMIN_PASSWORD** по умолчанию **Admin_12345**.

## 3. Запуск (B1-2, B1-3)

Из корня моего репозитория **alexandermayorov1**:

```bash
docker compose up -d --build
```

## 4. Проверка готовности (B1-4, B9-1, B9-2)

```bash
curl -i http://localhost/ping
curl -i http://localhost/health
curl -i http://localhost/ready
```

Ожидаем:

- **HTTP/1.1 200** для всех этих эндпойнтов;
- для **/ready** тело ответа **{"status":"ok","ready":true}**.

Замеры на моём ПК показали время от старта **docker compose up -d --build** до **GET /ready = 200** около **4 секунд**.

## 5. Проверка сквозного сценария (B1-5)

Вариант проверки:

```bash
python -m pytest -q tests/test_api.py::test_main_flow
```

Тест делает сквозной поток:

- создаёт флаг;
- создаёт и запускает эксперимент;
- вызывает **POST /api/decide**;
- отправляет событие **POST /api/events**;
- получает отчёт **GET /api/experiments/{id}/report**.

Ожидаем, что тест проходит (**1 passed**).

## 6. Базовая проверка метрик

```bash
curl http://localhost/metrics
```

Пример валидного ответа:

```text
decide_default_total 1.0
event_exposure_total 1.0
http_requests_total 19.0
```

## 7. Остановить приложение

```bash
docker compose down
```
