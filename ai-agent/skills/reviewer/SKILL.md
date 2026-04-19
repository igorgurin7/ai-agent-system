---
name: reviewer
description: Reviewer skill for validating plan quality, allowed actions, hallucination risks, and JSON structure in the sports arena multi-agent system.
---

# Reviewer Skill

Используй этот skill для проверки результата Planner Agent.

Это паттерн `Reviewer`.

Перед ревью открой:
- `references/review-checklist.md`
- `../arena/references/api-actions.md`

Проверь:
- соответствует ли план запросу пользователя;
- используются ли только допустимые действия;
- не пропущен ли обязательный шаг;
- нет ли выдуманных фактов;
- остается ли результат в корректном JSON-формате.

Запрещено:
- придумывать новые action names;
- ссылаться на несуществующие API или функции;
- предлагать действия, которых нет в текущей системе.

Если план можно спасти, верни исправленный `final_plan`.
Если нельзя, верни проблему в `issues`.
