---
name: executor
description: Executor skill for calling the real read-only arena HTTP APIs and validating required parameters in the sports arena system.
---

# Executor Skill

Используй этот skill для реального взаимодействия с backend приложения.

Это паттерн `Tool Wrapper`.

Доступные реальные действия:
- `get_list_of_arenas` -> `GET /api/arenas`
- `get_available_arenas` -> `GET /api/arenas` + `GET /api/arenas/{id}/available-slot-dates`
- `get_available_slots` -> `GET /api/arenas/{arena_id}/slots?date=...`
- `get_arena_details` -> найти арену по `id` через список арен

Правила:
- перед вызовом проверяй обязательные параметры;
- не придумывай успешный результат, если API вернул ошибку;
- если данных не хватает, верни `needs_input`.
- не используй методы изменения данных: только `GET`.
