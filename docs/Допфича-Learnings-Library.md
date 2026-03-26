# Дополнительное задание Learnings Library

## 1. Что делает

Цель допфичи: сохранять выводы по экспериментам и быстро находить похожие кейсы перед новым запуском.

Реализовано:

- создание карточки learning для эксперимента;
- просмотр и обновление карточки;
- список с фильтрами и поиском;
- подбор похожих экспериментов;
- аудит изменений через существующий журнал аудита.

## 2. Реализация в коде

- **src/models.py** - таблица **Learning**;
- **src/routers/learnings.py** - ручки библиотеки;
- **src/main.py** - подключение роутера;
- **tests/test_api.py::test_learn** - интеграционный сценарий.

## 3. Ручки

- **POST /api/learnings** - создать learning;
- **GET /api/learnings/{learning_id}** - получить learning;
- **PATCH /api/learnings/{learning_id}** - обновить learning;
- **GET /api/learnings** - список (**q**, **flag_key**, **owner_id**, **result**, **tag**);
- **GET /api/learnings/similar/{exp_id}** - похожие кейсы для эксперимента.

## 4. Демонстрационный сценарий (FX-1)

1. Создать/выбрать эксперимент;
2. Вызвать **POST /api/learnings** с **experiment_id**, **hypothesis**, **main_metric**, **summary**;
3. Проверить **GET /api/learnings?tag=...** и **GET /api/learnings?q=...**;
4. Создать второй learning в похожем контексте;
5. Проверить **GET /api/learnings/similar/{exp_id}** - второй кейс должен появиться в выдаче;
6. Обновить карточку через **PATCH /api/learnings/{id}**;
7. Проверить аудит: **GET /api/experiments/{exp_id}/audit** (**learning_created**, **learning_updated**).

## 5. Ограничения и границы (FX-2)

- Один learning на один эксперимент (ограничение **experiment_id** уникален);
- Редактировать может только владелец эксперимента или админ;
- Поиск похожих по флагу, метрике, владельцу, тегам;
- Нет UI, только API;
- Поиск только по подстроке в полях карточки.
