# Skills и паттерны

В этой учебной системе skills распределены так:

- `skills/arena` -> `Tool Wrapper`
- `skills/planner` -> `Tool Wrapper + Pipeline`
- `skills/knowledge` -> `Pipeline`
- `skills/reviewer` -> `Reviewer`
- `skills/executor` -> `Tool Wrapper`

Паттерн `Generator` можно добавить позже для автоматической сборки отчета или шаблона архитектурного документа.

Паттерн `Inversion` можно добавить позже для агента, который сперва собирает все требования у пользователя, а только потом строит систему.

Текущая версия системы намеренно работает в режиме `read-only`.
