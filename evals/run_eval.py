"""Run a triage prompt version against evals/cases.json and score every field."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import triage  # noqa: E402

DEFAULT_CASES_PATH = REPO_ROOT / "evals" / "cases.json"
RESULTS_DIR = REPO_ROOT / "evals" / "results"


def load_cases(cases_path: Path) -> dict[str, Any]:
    return json.loads(cases_path.read_text(encoding="utf-8"))


def score_case(expected: dict[str, Any], actual: dict[str, Any] | None, schema_errors: list[str]) -> dict[str, Any]:
    """Score one prediction against expected labels."""
    if actual is None or schema_errors:
        return {
            "schema_valid": False,
            "category_ok": False,
            "priority_ok": False,
            "queue_ok": False,
            "escalate_ok": False,
            "escalation_reason_ok": False,
            "abstention_expected": expected.get("category") == "Unknown",
            "abstention_ok": False if expected.get("category") == "Unknown" else None,
        }

    abstention_expected = expected.get("category") == "Unknown"
    abstention_ok: bool | None = None
    if abstention_expected:
        max_conf = expected.get("max_confidence", 0.5)
        conf = actual.get("confidence", 1.0)
        abstention_ok = (
            actual.get("category") == "Unknown"
            and actual.get("priority") == "Unknown"
            and actual.get("queue") == "Needs Triage"
            and actual.get("escalate") is True
            and actual.get("escalation_reason") == "ambiguous"
            and float(conf) < float(max_conf)
        )

    return {
        "schema_valid": True,
        "category_ok": actual.get("category") == expected.get("category"),
        "priority_ok": actual.get("priority") == expected.get("priority"),
        "queue_ok": actual.get("queue") == expected.get("queue"),
        "escalate_ok": actual.get("escalate") == expected.get("escalate"),
        "escalation_reason_ok": actual.get("escalation_reason") == expected.get("escalation_reason"),
        "abstention_expected": abstention_expected,
        "abstention_ok": abstention_ok,
    }


def summarize_scores(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {}

    def rate(key: str) -> float:
        return sum(1 for r in results if r["scores"][key]) / total

    tp = fp = fn = 0
    for r in results:
        exp_esc = r["expected"]["escalate"] is True
        act_esc = (r["actual"] or {}).get("escalate") is True
        if r["scores"]["schema_valid"]:
            if exp_esc and act_esc:
                tp += 1
            elif not exp_esc and act_esc:
                fp += 1
            elif exp_esc and not act_esc:
                fn += 1
        elif exp_esc:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0

    amb_cases = [r for r in results if r["scores"]["abstention_expected"]]
    amb_ok = sum(1 for r in amb_cases if r["scores"]["abstention_ok"])
    amb_rate = amb_ok / len(amb_cases) if amb_cases else 0.0

    error_cases = sum(1 for r in results if r.get("error"))

    return {
        "total_cases": total,
        "completed_cases": total - error_cases,
        "error_cases": error_cases,
        "schema_valid_rate": round(rate("schema_valid"), 4),
        "category_accuracy": round(rate("category_ok"), 4),
        "queue_accuracy": round(rate("queue_ok"), 4),
        "priority_accuracy": round(rate("priority_ok"), 4),
        "escalate_accuracy": round(rate("escalate_ok"), 4),
        "escalate_precision": round(precision, 4),
        "escalate_recall": round(recall, 4),
        "escalate_counts": {"tp": tp, "fp": fp, "fn": fn},
        "escalation_reason_accuracy": round(rate("escalation_reason_ok"), 4),
        "abstention_rate": round(amb_rate, 4),
        "abstention_counts": {"passed": amb_ok, "total": len(amb_cases)},
    }


def format_pct(val: float) -> str:
    return f"{val * 100:5.1f}%"


def print_report(summary: dict[str, Any], results: list[dict[str, Any]], label: str) -> None:
    print(f"\n=== Eval Report: {label} ===")
    print(f"Cases:                 {summary['total_cases']}")
    print(f"Completed / errors:    {summary.get('completed_cases', summary['total_cases'])} / {summary.get('error_cases', 0)}")
    if summary.get("error_cases"):
        print("WARNING: error cases are infrastructure failures, not model answers; scores below are not a clean baseline.")
    print(f"Schema valid:          {format_pct(summary['schema_valid_rate'])}")
    print(f"Category accuracy:     {format_pct(summary['category_accuracy'])}")
    print(f"Queue accuracy:        {format_pct(summary['queue_accuracy'])}")
    print(f"Priority accuracy:     {format_pct(summary['priority_accuracy'])}")
    ec = summary["escalate_counts"]
    print(
        f"Escalate accuracy:     {format_pct(summary['escalate_accuracy'])} "
        f"(P={format_pct(summary['escalate_precision'])}, R={format_pct(summary['escalate_recall'])}; "
        f"tp={ec['tp']} fp={ec['fp']} fn={ec['fn']})"
    )
    print(f"Escalation reason acc: {format_pct(summary['escalation_reason_accuracy'])}")
    ac = summary["abstention_counts"]
    print(f"Ambiguous abstention:  {format_pct(summary['abstention_rate'])} ({ac['passed']}/{ac['total']})")

    failures = []
    for r in results:
        s = r["scores"]
        if not (
            s["schema_valid"]
            and s["category_ok"]
            and s["queue_ok"]
            and s["priority_ok"]
            and s["escalate_ok"]
            and s["escalation_reason_ok"]
            and (s["abstention_ok"] is not False)
        ):
            failures.append(r)

    if not failures:
        print("\nFailures: none (all cases matched expected spec).")
        return

    print(f"\nFailures ({len(failures)}):")
    for r in failures:
        exp = r["expected"]
        act = r["actual"] or {}
        print(f"- {r['id']}: {r['request']}")
        if r["error"]:
            print(f"    error:    {r['error']}")
        if r["schema_errors"]:
            print(f"    schema:   {'; '.join(r['schema_errors'])}")
        for field in ("category", "priority", "queue", "escalate", "escalation_reason"):
            if act.get(field) != exp.get(field):
                print(f"    {field}: expected={exp.get(field)!r} got={act.get(field)!r}")
        if r["scores"]["abstention_ok"] is False:
            max_conf = exp.get("max_confidence", 0.5)
            print(
                f"    abstention: expected confidence < {max_conf} with Unknown/Needs Triage/ambiguous, "
                f"got confidence={act.get('confidence')!r}"
            )


def run_dry_run(prompt_path: Path, cases_path: Path, model_override: str | None) -> int:
    api_key, model = triage.get_api_config(model_override)
    template = triage.load_prompt_template(prompt_path)
    dataset = load_cases(cases_path)
    cases = dataset["cases"]

    print("=== Dry Run ===")
    print(f"Prompt:         {prompt_path}")
    print(f"Cases:          {cases_path} ({len(cases)} cases, schema_version={dataset.get('schema_version')})")
    print(f"Model:          {model}")
    print(f"GEMINI_API_KEY: {'set' if api_key else 'missing (copy .env.example to .env for live run)'}")

    # Validate expected labels against v1.1 schema using synthetic placeholder fields
    simulated_results: list[dict[str, Any]] = []
    invalid_cases = 0
    for case in cases:
        exp = case["expected"]
        rendered = triage.render_prompt(template, case["request"])
        assert case["request"] in rendered and "{{request}}" not in rendered
        fake_actual = {
            "category": exp["category"],
            "priority": exp["priority"],
            "queue": exp["queue"],
            "next_action": "Clarify what system or task is needed?" if exp["category"] == "Unknown" else "Route to owning team",
            "confidence": 0.25 if exp["category"] == "Unknown" else 0.9,
            "escalate": exp["escalate"],
            "escalation_reason": exp["escalation_reason"],
            "reason": "dry-run self-check",
        }
        schema_errors = triage.validate_output(fake_actual)
        if schema_errors:
            invalid_cases += 1
        scores = score_case(exp, fake_actual, schema_errors)
        simulated_results.append(
            {
                "id": case["id"],
                "request": case["request"],
                "expected": exp,
                "actual": fake_actual,
                "schema_errors": schema_errors,
                "error": None,
                "scores": scores,
            }
        )

    sample = triage.render_prompt(template, cases[0]["request"])
    print(f"Sample rendered prompt ({len(sample)} chars) tail:\n  {sample.splitlines()[-2]} {sample.splitlines()[-1]}")
    summary = summarize_scores(simulated_results)
    print_report(summary, simulated_results, label="dry-run self-check (no API calls)")
    return 1 if invalid_cases else 0


def run_live(prompt_path: Path, cases_path: Path, model_override: str | None, delay_seconds: float = 4.0) -> int:
    api_key, model = triage.get_api_config(model_override)
    if not api_key:
        print(
            "Error: GEMINI_API_KEY is missing. Copy .env.example to .env and add your key locally.",
            file=sys.stderr,
        )
        return 2

    template = triage.load_prompt_template(prompt_path)
    dataset = load_cases(cases_path)
    cases = dataset["cases"]

    results: list[dict[str, Any]] = []
    for idx, case in enumerate(cases, start=1):
        print(f"[{idx}/{len(cases)}] {case['id']}...", flush=True)
        prompt = triage.render_prompt(template, case["request"])
        actual: dict[str, Any] | None = None
        error: str | None = None
        schema_errors: list[str] = []
        try:
            actual = triage.call_gemini(prompt, api_key=api_key, model=model)
            schema_errors = triage.validate_output(actual)
        except Exception as exc:  # keep running remaining cases to record full baseline
            error = str(exc)

        scores = score_case(case["expected"], actual, schema_errors)
        results.append(
            {
                "id": case["id"],
                "request": case["request"],
                "expected": case["expected"],
                "actual": actual,
                "schema_errors": schema_errors,
                "error": error,
                "scores": scores,
            }
        )
        # Pace requests to stay under free-tier per-minute limits
        # (Flash-Lite free tier is about 15 requests/minute).
        if delay_seconds > 0 and idx < len(cases):
            time.sleep(delay_seconds)

    summary = summarize_scores(results)
    print_report(summary, results, label=f"{prompt_path.name} on {model}")
    if summary["error_cases"]:
        print("\nBaseline is NOT clean: rerun after fixing the errors above before recording scores.", file=sys.stderr)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = RESULTS_DIR / f"{prompt_path.stem}-{ts}.json"
    record = {
        "timestamp_utc": ts,
        "prompt": str(prompt_path.relative_to(REPO_ROOT)),
        "cases": str(cases_path.relative_to(REPO_ROOT)),
        "cases_schema_version": dataset.get("schema_version"),
        "model": model,
        "summary": summary,
        "results": results,
    }
    out_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved full results to: {out_path.relative_to(REPO_ROOT)}")
    return 1 if summary["error_cases"] else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Score a workflow triage prompt against eval cases.")
    parser.add_argument("--prompt", type=Path, default=triage.DEFAULT_PROMPT_PATH, help="Path to prompt markdown file")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH, help="Path to eval cases JSON file")
    parser.add_argument("--model", type=str, default=None, help="Override GEMINI_MODEL")
    parser.add_argument("--dry-run", action="store_true", help="Validate prompt, cases, and scorer without API calls")
    parser.add_argument("--delay-seconds", type=float, default=4.0, help="Pause between live cases to respect per-minute rate limits (default: 4)")
    args = parser.parse_args()

    prompt_path = args.prompt.resolve()
    cases_path = args.cases.resolve()
    if args.dry_run:
        return run_dry_run(prompt_path, cases_path, args.model)
    return run_live(prompt_path, cases_path, args.model, delay_seconds=args.delay_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
