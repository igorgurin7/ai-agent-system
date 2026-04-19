---
name: arena
description: Skill for working with the arena-service domain actions, allowed read-only API operations, and arena-slot lookup constraints for the sports arena multi-agent system.
---

# Arena Skill

Используй этот skill как обертку над доменными действиями `arena-service`.

Это паттерн `Tool Wrapper`:
- он ограничивает набор допустимых действий;
- он задает смысл каждого действия;
- он запрещает придумывать API, которых нет.

Перед планированием или проверкой открой:
- `references/api-actions.md`

Правила:
- используй только действия из reference-файла;
- если данных не хватает, выбирай `request_missing_information`;
- не утверждай, что слот свободен, пока система не получила его через отдельный шаг.
- не планируй и не выполняй создание бронирований.
