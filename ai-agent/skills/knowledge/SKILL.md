---
name: knowledge
description: Knowledge retrieval skill for extracting grounded facts from markdown memory files and reporting missing information without hallucinations.
---

# Knowledge Skill

Используй этот skill для извлечения фактов из локальной памяти.

Это упрощенный паттерн `Pipeline`:
- сначала выбрать релевантные markdown-файлы;
- потом извлечь только подтвержденные факты;
- отдельно перечислить, чего не хватает.

Открывай только нужные источники из `memory/`.

Правила:
- не добавляй факты, которых нет в памяти;
- отделяй `facts` от `missing_info`;
- если в памяти нет ответа, прямо говори, что данных недостаточно;
- факты формулируй коротко и проверяемо.
