---
name: planner
description: Planner skill for generating strict JSON plans in the sports arena multi-agent system using only allowed domain actions and memory context.
---

# Planner Skill

Используй этот skill, когда нужно построить план действий.

Это комбинация паттернов `Tool Wrapper` и `Pipeline`:
- шаги должны идти в разумной последовательности;
- план должен быть строго машиночитаемым;
- если данных недостаточно, нужно остановиться и запросить их.

Открой при необходимости:
- `../arena/references/api-actions.md`
- `../../memory/booking_policy.md`

Правила планирования:
- всегда возвращай JSON-массив;
- даже один шаг должен быть массивом из одного объекта;
- каждый шаг должен иметь поля `action` и `params`;
- если запрос общий, сначала получи список арен;
- если пользователь просит доступные арены на дату, используй `get_available_arenas`;
- если отсутствуют дата или arena_id для получения слотов, используй `request_missing_information`;
- система работает только в режиме чтения.
