from __future__ import annotations

from typing import Any, Optional


def _ms(latency_ms: Optional[float]) -> str:
    if latency_ms is None:
        return ""
    return f" {_ms_value(latency_ms)}"


def _ms_value(latency_ms: float) -> str:
    return f"{latency_ms:.0f}ms"


def _dataset(row: dict[str, Any]) -> str:
    name = row.get("dataset_name") or "?"
    version = row.get("dataset_version")
    return f"{name}@{version}" if version else name


def _score_line(score: dict[str, Any]) -> str:
    name = score.get("name") or "?"
    if score.get("error"):
        return f"{name} error: {score.get('error')}"
    if score.get("value") is None:
        reason = score.get("reason") or "skipped"
        return f"{name} skipped ({reason})"
    mark = "pass" if score.get("passed") else "fail"
    reason = f"  {score['reason']}" if score.get("reason") else ""
    return f"{name} {score.get('value')} {mark}{reason}"


def format_runs(runs: list[dict]) -> str:
    """Pretty-print GET /v1/runs rows. No network, no printing."""
    if not runs:
        return "(no runs)"
    lines = []
    for row in runs:
        n_cases = row.get("n_cases")
        n_errors = row.get("n_errors")
        lines.append(
            f"{row.get('run_id')}  [{row.get('status')}]  {_dataset(row)}  "
            f"{n_cases} cases  {n_errors} errors  {row.get('started_at')}"
        )
    return "\n".join(lines)


def format_run(run: dict) -> str:
    """Pretty-print GET /v1/runs/{id} (RunDetail). No network, no printing."""
    name = run.get("name") or run.get("dataset_name") or "run"
    lines = [
        f"{name} [{run.get('status')}]  id={run.get('run_id') or run.get('id')}",
        f"  dataset: {_dataset(run)}",
        f"  started: {run.get('started_at')}",
        f"  ended: {run.get('ended_at')}",
        f"  cases: {run.get('n_cases')}  errors: {run.get('n_errors')}",
    ]
    if run.get("config"):
        lines.append(f"  config: {run.get('config')}")
    if run.get("summary"):
        lines.append(f"  summary: {run.get('summary')}")

    cases = run.get("cases") or []
    if not cases:
        lines.append("  (no cases)")
        return "\n".join(lines)

    for case in cases:
        err = case.get("error")
        mark = "x" if err else "-"
        extra = f"  !! {err}" if err else ""
        latency = _ms(case.get("latency_ms"))
        lines.append(f"  {mark} {case.get('case_id')}{latency}{extra}")
        for score in case.get("scores") or []:
            lines.append(f"      {_score_line(score)}")
    return "\n".join(lines)
