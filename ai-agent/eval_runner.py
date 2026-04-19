import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import planner


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CASES_PATH = BASE_DIR / "evals" / "test_cases.json"
DEFAULT_RESULTS_DIR = BASE_DIR / "evals" / "results"


def load_cases(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def extract_actions(result: dict[str, Any]) -> list[str]:
    return [step.get("action", "") for step in result.get("plan", [])]


def compare_actions(expected: list[str], actual: list[str]) -> dict[str, Any]:
    expected_set = set(expected)
    actual_set = set(actual)
    return {
        "all_expected_present": expected_set.issubset(actual_set),
        "missing_actions": sorted(expected_set - actual_set),
        "unexpected_actions": sorted(actual_set - expected_set),
    }


def run_case(case: dict[str, Any]) -> dict[str, Any]:
    user_input = case["input"]
    result = planner.run_system(user_input)
    actual_actions = extract_actions(result)
    comparison = compare_actions(case.get("expected_actions", []), actual_actions)
    success = comparison["all_expected_present"] and not any(
        step.get("status") == "error" for step in result.get("execution", [])
    )

    return {
        "input": user_input,
        "expected_actions": case.get("expected_actions", []),
        "actual_actions": actual_actions,
        "success": success,
        "comparison": comparison,
        "timings_ms": result.get("observability", {}).get("timings_ms", {}),
        "review_issues": result.get("review", {}).get("issues", []),
        "execution_statuses": [
            {"action": step.get("action"), "status": step.get("status")}
            for step in result.get("execution", [])
        ],
    }


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for result in results if result["success"])
    failed = total - passed
    average_total_ms = 0.0
    totals = [
        result.get("timings_ms", {}).get("total")
        for result in results
        if isinstance(result.get("timings_ms", {}).get("total"), (int, float))
    ]
    if totals:
        average_total_ms = round(sum(totals) / len(totals), 2)

    return {
        "total_cases": total,
        "passed_cases": passed,
        "failed_cases": failed,
        "average_total_ms": average_total_ms,
    }


def save_results(results_dir: Path, payload: dict[str, Any]) -> Path:
    results_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_path = results_dir / f"eval-results-{timestamp}.json"
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Запуск evals для мультиагентной системы")
    parser.add_argument("--cases", default=str(DEFAULT_CASES_PATH), help="Путь к JSON с тест-кейсами")
    parser.add_argument("--quiet", action="store_true", help="Скрыть служебные логи planner.py")
    return parser


def main() -> None:
    args = build_cli().parse_args()
    planner.LOG_ENABLED = not args.quiet

    cases_path = Path(args.cases)
    cases = load_cases(cases_path)
    case_results = [run_case(case) for case in cases]
    summary = summarize(case_results)

    payload = {
        "cases_file": str(cases_path),
        "summary": summary,
        "results": case_results,
    }
    output_path = save_results(DEFAULT_RESULTS_DIR, payload)

    print("Результаты evals:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Подробный файл: {output_path}")


if __name__ == "__main__":
    main()
