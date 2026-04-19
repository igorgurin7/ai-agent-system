import argparse
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests


BASE_DIR = Path(__file__).resolve().parent
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:2b")
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost")
DEFAULT_MEMORY_DIR = BASE_DIR / "memory"
DEFAULT_SKILLS_DIR = BASE_DIR / "skills"

LOG_ENABLED = True
METRICS: dict[str, Any] = {
    "system_runs_total": 0,
    "system_errors_total": 0,
    "llm_requests_total": 0,
    "api_requests_total": 0,
    "request_missing_information_total": 0,
}

ALLOWED_ACTIONS = {
    "get_list_of_arenas",
    "get_available_arenas",
    "get_available_slots",
    "get_arena_details",
    "request_missing_information",
}


def log_event(event: str, **payload: Any) -> None:
    if not LOG_ENABLED:
        return

    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **payload,
    }
    print(json.dumps(entry, ensure_ascii=False))


def record_metric(name: str, increment: int = 1) -> None:
    current = METRICS.get(name, 0)
    if isinstance(current, (int, float)):
        METRICS[name] = current + increment


def set_metric(name: str, value: Any) -> None:
    METRICS[name] = value


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_skill(skill_name: str) -> str:
    return load_text(DEFAULT_SKILLS_DIR / skill_name / "SKILL.md")


def list_memory_documents() -> list[Path]:
    return sorted(DEFAULT_MEMORY_DIR.glob("*.md"))


def tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-zA-Zа-яА-Я0-9_]+", text.lower()))


def retrieve_memory(query: str, top_k: int = 2) -> list[dict[str, str]]:
    query_tokens = tokenize(query)
    ranked: list[tuple[int, Path, str]] = []

    for path in list_memory_documents():
        content = load_text(path)
        score = len(query_tokens & tokenize(content))
        ranked.append((score, path, content))

    ranked.sort(key=lambda item: item[0], reverse=True)
    selected = [item for item in ranked if item[0] > 0][:top_k]

    if not selected:
        selected = ranked[:1]

    return [
        {
            "file": path.name,
            "score": str(score),
            "content": content.strip(),
        }
        for score, path, content in selected
    ]


def extract_json_block(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def call_llm(prompt: str, system: str, expect_json: bool = False) -> str:
    payload: dict[str, Any] = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "think": False,
    }
    if expect_json:
        payload["format"] = "json"

    record_metric("llm_requests_total")
    log_event("llm_request", model=OLLAMA_MODEL, expect_json=expect_json)

    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=90)
        response.raise_for_status()
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError(
            "Не удалось подключиться к Ollama. Проверь, запущен ли локальный сервер."
        ) from exc
    except requests.exceptions.Timeout as exc:
        raise RuntimeError("LLM отвечает слишком долго. Попробуй более короткий запрос.") from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Ошибка при вызове LLM: {exc}") from exc

    data = response.json()
    result = data.get("response", "")
    log_event(
        "llm_response",
        chars=len(result),
        prompt_eval_count=data.get("prompt_eval_count"),
        eval_count=data.get("eval_count"),
    )
    return result


def parse_user_context(user_input: str) -> dict[str, Any]:
    lowered = user_input.lower()
    today = date.today()

    parsed: dict[str, Any] = {
        "date": None,
        "arena_id": None,
        "wants_slots": False,
        "wants_arenas": False,
        "wants_available_arenas": False,
    }

    if "послезавтра" in lowered:
        parsed["date"] = (today + timedelta(days=2)).isoformat()
    elif "завтра" in lowered:
        parsed["date"] = (today + timedelta(days=1)).isoformat()
    elif "сегодня" in lowered:
        parsed["date"] = today.isoformat()

    date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", user_input)
    if date_match:
        parsed["date"] = date_match.group(1)

    parsed["wants_slots"] = any(word in lowered for word in ["слот", "слоты", "время", "свободн"])
    parsed["wants_arenas"] = any(word in lowered for word in ["арен", "манеж", "площад"])
    parsed["wants_available_arenas"] = (
        parsed["wants_arenas"]
        and not parsed["wants_slots"]
        and any(word in lowered for word in ["доступ", "свобод"])
    )

    arena_match = re.search(
        r"(?:arena|арен\w*|мане[жд]\w*)\s*#?\s*(\d+)",
        lowered,
    )
    if arena_match:
        parsed["arena_id"] = int(arena_match.group(1))

    return parsed


def apply_planner_fallback(plan: list[dict[str, Any]], user_context: dict[str, Any]) -> list[dict[str, Any]]:
    if not plan:
        return plan

    if user_context.get("wants_available_arenas") and user_context.get("date"):
        has_available_arenas_step = any(step["action"] == "get_available_arenas" for step in plan)
        if not has_available_arenas_step:
            return [
                {
                    "action": "get_available_arenas",
                    "params": {"date": user_context["date"]},
                }
            ]

    if user_context.get("wants_slots"):
        has_slots_step = any(step["action"] == "get_available_slots" for step in plan)
        if not has_slots_step:
            if user_context.get("arena_id") and user_context.get("date"):
                return [
                    {
                        "action": "get_available_slots",
                        "params": {
                            "arena_id": user_context["arena_id"],
                            "date": user_context["date"],
                        },
                    }
                ]
            return [
                {
                    "action": "request_missing_information",
                    "params": {
                        "question": "Чтобы показать свободные слоты, нужны arena_id и date."
                    },
                }
            ]

    if user_context.get("wants_arenas"):
        if not any(step["action"] == "get_list_of_arenas" for step in plan):
            return [{"action": "get_list_of_arenas", "params": {}}]

    return plan


def build_deterministic_plan(user_context: dict[str, Any]) -> list[dict[str, Any]] | None:
    if user_context.get("wants_available_arenas"):
        if user_context.get("date"):
            return [
                {
                    "action": "get_available_arenas",
                    "params": {"date": user_context["date"]},
                }
            ]
        return [
            {
                "action": "request_missing_information",
                "params": {
                    "question": "Чтобы показать доступные арены, нужна дата."
                },
            }
        ]

    if user_context.get("wants_slots"):
        if user_context.get("arena_id") and user_context.get("date"):
            return [
                {
                    "action": "get_available_slots",
                    "params": {
                        "arena_id": user_context["arena_id"],
                        "date": user_context["date"],
                    },
                }
            ]
        return [
            {
                "action": "request_missing_information",
                "params": {
                    "question": "Чтобы показать свободные слоты, нужны arena_id и date."
                },
            }
        ]

    return None


def ensure_plan_list(candidate: Any) -> list[dict[str, Any]]:
    if isinstance(candidate, dict):
        candidate = [candidate]
    if not isinstance(candidate, list):
        raise RuntimeError("Planner вернул не список и не объект.")

    normalized: list[dict[str, Any]] = []
    for item in candidate:
        if not isinstance(item, dict):
            continue
        action = item.get("action")
        if action not in ALLOWED_ACTIONS:
            normalized.append(
                {
                    "action": "request_missing_information",
                    "params": {
                        "question": f"Недопустимое или неизвестное действие: {action}"
                    },
                }
            )
            continue
        params = item.get("params", {})
        if not isinstance(params, dict):
            params = {}
        normalized.append({"action": action, "params": params})

    if not normalized:
        raise RuntimeError("Planner не вернул ни одного валидного шага.")
    return normalized


def normalize_plan_or_fallback(candidate: Any, fallback: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    try:
        return ensure_plan_list(candidate), None
    except RuntimeError as exc:
        return fallback, str(exc)


def enrich_plan_with_user_context(plan: list[dict[str, Any]], user_context: dict[str, Any]) -> list[dict[str, Any]]:
    enriched = []
    for step in plan:
        params = dict(step.get("params", {}))
        if step["action"] == "get_available_slots":
            if not params.get("date") and user_context.get("date"):
                params["date"] = user_context["date"]
            if not params.get("arena_id") and user_context.get("arena_id"):
                params["arena_id"] = user_context["arena_id"]
        enriched.append({"action": step["action"], "params": params})
    return enriched


def planner_agent(
    user_input: str,
    memory_context: list[dict[str, str]],
    user_context: dict[str, Any],
) -> list[dict[str, Any]]:
    system = """
Ты Planner Agent в мультиагентной системе поиска спортивных арен.

Твоя задача: построить план действий для Executor.

Верни только JSON.
Формат: массив объектов.

Каждый объект обязан иметь:
- action
- params

Допустимые действия:
- get_list_of_arenas
- get_available_arenas
- get_available_slots
- get_arena_details
- request_missing_information

Правила:
- система работает только в режиме чтения
- если не хватает данных для получения слотов, используй request_missing_information
- не выдумывай несуществующие действия
- не добавляй текст вне JSON
- даже если шаг один, все равно верни массив
""".strip()

    skill = load_skill("planner")
    prompt = (
        f"{skill}\n\n"
        f"Контекст памяти:\n{json.dumps(memory_context, ensure_ascii=False, indent=2)}\n\n"
        f"Извлеченные параметры запроса:\n{json.dumps(user_context, ensure_ascii=False, indent=2)}\n\n"
        f"Запрос пользователя:\n{user_input}"
    )
    raw = call_llm(prompt, system, expect_json=True)
    parsed = json.loads(extract_json_block(raw))
    planned = enrich_plan_with_user_context(ensure_plan_list(parsed), user_context)
    return apply_planner_fallback(planned, user_context)


def knowledge_agent(user_input: str, memory_context: list[dict[str, str]]) -> dict[str, Any]:
    system = """
Ты Knowledge Agent.
Твоя задача: извлечь только факты из базы знаний и не придумывать новые.
Верни только JSON объект.
""".strip()

    skill = load_skill("knowledge")
    prompt = (
        f"{skill}\n\n"
        f"Фрагменты памяти:\n{json.dumps(memory_context, ensure_ascii=False, indent=2)}\n\n"
        f"Запрос пользователя:\n{user_input}\n\n"
        "Верни JSON вида {\"facts\": [...], \"missing_info\": [...]}."
    )
    raw = call_llm(prompt, system, expect_json=True)
    parsed = json.loads(extract_json_block(raw))
    parsed.setdefault("facts", [])
    parsed.setdefault("missing_info", [])
    return parsed


def reviewer_agent(
    user_input: str,
    plan: list[dict[str, Any]],
    knowledge_result: dict[str, Any],
    user_context: dict[str, Any],
) -> dict[str, Any]:
    system = """
Ты Reviewer Agent.
Проверь, что план корректен, реалистичен и не содержит галлюцинаций.
Верни только JSON объект.

Строгие правила:
- используй только названия действий из списка: get_list_of_arenas, get_available_slots, get_arena_details, request_missing_information
- используй только названия действий из списка: get_list_of_arenas, get_available_arenas, get_available_slots, get_arena_details, request_missing_information
- никогда не предлагай другие имена действий
- не упоминай несуществующие API, функции или методы
- если план неидеален, описывай проблему только через разрешенные действия текущей системы
""".strip()

    skill = load_skill("reviewer")
    prompt = (
        f"{skill}\n\n"
        f"Запрос пользователя:\n{user_input}\n\n"
        f"План:\n{json.dumps(plan, ensure_ascii=False, indent=2)}\n\n"
        f"Факты:\n{json.dumps(knowledge_result, ensure_ascii=False, indent=2)}\n\n"
        f"Разрешенные действия:\n{json.dumps(sorted(ALLOWED_ACTIONS), ensure_ascii=False)}\n\n"
        "Верни JSON вида "
        "{\"approved\": true|false, \"issues\": [], \"final_plan\": [...]}."
    )
    raw = call_llm(prompt, system, expect_json=True)
    parsed = json.loads(extract_json_block(raw))
    parsed.setdefault("approved", False)
    parsed.setdefault("issues", [])
    parsed.setdefault("final_plan", plan)

    normalized_plan, normalization_issue = normalize_plan_or_fallback(parsed["final_plan"], plan)
    parsed["final_plan"] = apply_planner_fallback(normalized_plan, user_context)
    if normalization_issue:
        parsed["issues"].append(
            f"Reviewer вернул невалидный final_plan, использован исходный план Planner: {normalization_issue}"
        )

    return parsed


def build_headers() -> dict[str, str]:
    return {"Content-Type": "application/json"}


def api_request(method: str, path: str, *, params: dict[str, Any] | None = None) -> Any:
    url = f"{API_BASE_URL.rstrip('/')}{path}"
    record_metric("api_requests_total")
    log_event("api_request", method=method, url=url, params=params or {})

    try:
        response = requests.request(
            method=method,
            url=url,
            headers=build_headers(),
            params=params,
            timeout=30,
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Ошибка при вызове API {url}: {exc}") from exc

    if response.status_code == 204 or not response.text.strip():
        return None
    return response.json()


def require_fields(params: dict[str, Any], fields: list[str]) -> list[str]:
    return [field for field in fields if params.get(field) in (None, "", [])]


def execute_plan(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    load_skill("executor")
    execution_results: list[dict[str, Any]] = []
    known_arenas: list[dict[str, Any]] | None = None

    for step in plan:
        action = step["action"]
        params = dict(step.get("params", {}))

        try:
            if action == "get_list_of_arenas":
                data = api_request("GET", "/api/arenas")
                known_arenas = data
                execution_results.append({"action": action, "status": "ok", "data": data})
            elif action == "get_available_arenas":
                missing = require_fields(params, ["date"])
                if missing:
                    execution_results.append(
                        {
                            "action": action,
                            "status": "needs_input",
                            "missing_fields": missing,
                            "message": "Для получения доступных арен нужна date.",
                        }
                    )
                    continue

                if known_arenas is None:
                    known_arenas = api_request("GET", "/api/arenas")

                available_arenas = []
                for arena in known_arenas:
                    available_dates = api_request(
                        "GET",
                        f"/api/arenas/{arena['id']}/available-slot-dates",
                    )
                    normalized_dates = {str(item) for item in (available_dates or [])}
                    if params["date"] in normalized_dates:
                        available_arenas.append(arena)

                execution_results.append({"action": action, "status": "ok", "data": available_arenas})
            elif action == "get_arena_details":
                missing = require_fields(params, ["arena_id"])
                if missing:
                    execution_results.append(
                        {
                            "action": action,
                            "status": "needs_input",
                            "missing_fields": missing,
                            "message": "Нужен идентификатор арены.",
                        }
                    )
                    continue

                if known_arenas is None:
                    known_arenas = api_request("GET", "/api/arenas")

                arena = next(
                    (item for item in known_arenas if item.get("id") == params["arena_id"]),
                    None,
                )
                execution_results.append({"action": action, "status": "ok", "data": arena})
            elif action == "get_available_slots":
                missing = require_fields(params, ["arena_id", "date"])
                if missing:
                    execution_results.append(
                        {
                            "action": action,
                            "status": "needs_input",
                            "missing_fields": missing,
                            "message": "Для получения слотов нужны arena_id и date.",
                        }
                    )
                    continue

                raw_slots = api_request(
                    "GET",
                    f"/api/arenas/{params['arena_id']}/slots",
                    params={"date": params["date"]},
                )
                available_slots = [slot for slot in raw_slots if slot.get("status") == "AVAILABLE"]
                execution_results.append({"action": action, "status": "ok", "data": available_slots})
            elif action == "request_missing_information":
                execution_results.append(
                    {
                        "action": action,
                        "status": "needs_input",
                        "message": params.get("question", "Нужно уточнение от пользователя."),
                    }
                )
                record_metric("request_missing_information_total")
            else:
                execution_results.append(
                    {
                        "action": action,
                        "status": "error",
                        "message": "Неизвестное действие executor.",
                    }
                )
        except RuntimeError as exc:
            execution_results.append({"action": action, "status": "error", "message": str(exc)})

    return execution_results


def format_human_output(result: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"Запрос: {result['user_input']}")

    issues = result.get("review", {}).get("issues", [])
    if issues:
        lines.append("")
        lines.append("Замечания review:")
        for issue in issues:
            lines.append(f"- {issue}")

    lines.append("")
    lines.append("План:")
    for index, step in enumerate(result.get("plan", []), start=1):
        lines.append(f"{index}. {step['action']} {json.dumps(step.get('params', {}), ensure_ascii=False)}")

    lines.append("")
    lines.append("Результат выполнения:")

    execution = result.get("execution", [])
    if not execution:
        lines.append("- Ничего не выполнено.")
        return "\n".join(lines)

    for step in execution:
        action = step.get("action")
        status = step.get("status")

        if status == "needs_input":
            lines.append(f"- {action}: нужно уточнение. {step.get('message', '')}")
            continue

        if status == "error":
            lines.append(f"- {action}: ошибка. {step.get('message', '')}")
            continue

        data = step.get("data")
        if action == "get_list_of_arenas" and isinstance(data, list):
            lines.append(f"- Найдено арен: {len(data)}")
            for arena in data[:5]:
                name = arena.get("name", "Без названия")
                address = arena.get("address", "Адрес не указан")
                lines.append(f"  {arena.get('id')}. {name} — {address}")
        elif action == "get_available_arenas" and isinstance(data, list):
            lines.append(f"- Доступных арен: {len(data)}")
            for arena in data:
                name = arena.get("name", "Без названия")
                address = arena.get("address", "Адрес не указан")
                lines.append(f"  {arena.get('id')}. {name} — {address}")
        elif action == "get_arena_details":
            if data:
                lines.append(
                    f"- Арена {data.get('id')}: {data.get('name', 'Без названия')} — {data.get('address', 'Адрес не указан')}"
                )
            else:
                lines.append("- Арена не найдена.")
        elif action == "get_available_slots" and isinstance(data, list):
            lines.append(f"- Доступных слотов: {len(data)}")
            for slot in data:
                lines.append(
                    f"  {slot.get('startTime', '?')} - {slot.get('endTime', '?')} ({slot.get('status', 'UNKNOWN')})"
                )
        else:
            lines.append(f"- {action}: выполнено.")

    return "\n".join(lines)


def run_system(user_input: str) -> dict[str, Any]:
    record_metric("system_runs_total")
    started_at = time.perf_counter()
    log_event("system_start", user_input=user_input)
    memory_context = retrieve_memory(user_input)
    user_context = parse_user_context(user_input)
    log_event("memory_selected", files=[item["file"] for item in memory_context])

    knowledge_started = time.perf_counter()
    knowledge_result = knowledge_agent(user_input, memory_context)
    knowledge_duration_ms = round((time.perf_counter() - knowledge_started) * 1000, 2)

    deterministic_plan = build_deterministic_plan(user_context)
    if deterministic_plan is not None:
        plan = deterministic_plan
        planner_duration_ms = 0.0
        review = {
            "approved": True,
            "issues": ["Использован детерминированный план для запроса про слоты."],
            "final_plan": deterministic_plan,
        }
        reviewer_duration_ms = 0.0
    else:
        planner_started = time.perf_counter()
        plan = planner_agent(user_input, memory_context, user_context)
        planner_duration_ms = round((time.perf_counter() - planner_started) * 1000, 2)

        reviewer_started = time.perf_counter()
        review = reviewer_agent(user_input, plan, knowledge_result, user_context)
        reviewer_duration_ms = round((time.perf_counter() - reviewer_started) * 1000, 2)

    executor_started = time.perf_counter()
    execution = execute_plan(review["final_plan"])
    executor_duration_ms = round((time.perf_counter() - executor_started) * 1000, 2)

    total_duration_ms = round((time.perf_counter() - started_at) * 1000, 2)

    if any(step.get("status") == "error" for step in execution):
        record_metric("system_errors_total")

    set_metric("last_run_total_duration_ms", total_duration_ms)
    set_metric("last_run_knowledge_duration_ms", knowledge_duration_ms)
    set_metric("last_run_planner_duration_ms", planner_duration_ms)
    set_metric("last_run_reviewer_duration_ms", reviewer_duration_ms)
    set_metric("last_run_executor_duration_ms", executor_duration_ms)

    result = {
        "user_input": user_input,
        "parsed_context": user_context,
        "knowledge": knowledge_result,
        "plan": review["final_plan"],
        "review": {
            "approved": review["approved"],
            "issues": review["issues"],
        },
        "execution": execution,
        "observability": {
            "model": OLLAMA_MODEL,
            "api_base_url": API_BASE_URL,
            "memory_files": [item["file"] for item in memory_context],
            "agent_count": 4,
            "mode": "read_only",
            "timings_ms": {
                "knowledge": knowledge_duration_ms,
                "planner": planner_duration_ms,
                "reviewer": reviewer_duration_ms,
                "executor": executor_duration_ms,
                "total": total_duration_ms,
            },
            "metrics_snapshot": dict(METRICS),
        },
    }
    log_event("system_done", approved=review["approved"], steps=len(result["plan"]))
    return result


def build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Минимальная мультиагентная система для поиска арен и слотов")
    parser.add_argument("--input", dest="user_input", help="Запрос пользователя")
    parser.add_argument("--pretty", action="store_true", help="Печатать результат в красивом формате")
    parser.add_argument("--quiet", action="store_true", help="Скрыть служебные JSON-логи")
    parser.add_argument("--human", action="store_true", help="Печатать человекочитаемый результат")
    return parser


def main() -> None:
    global LOG_ENABLED

    parser = build_cli()
    args = parser.parse_args()
    LOG_ENABLED = not args.quiet

    user_input = args.user_input or input("Введите запрос: ").strip()
    if not user_input:
        raise SystemExit("Пустой запрос.")

    result = run_system(user_input)
    if args.human:
        print(format_human_output(result))
    elif args.pretty:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
