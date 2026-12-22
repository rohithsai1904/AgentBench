"""Compare two evaluation runs, paired by case_id."""
from __future__ import annotations

import warnings
from typing import Optional

from .results import CaseResult, RunResult, Score


def _by_id(run: RunResult) -> dict[str, CaseResult]:
    return {case.case_id: case for case in run.cases}


def _evaluator_names(run_a: RunResult, run_b: RunResult) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for run in (run_a, run_b):
        for name in run.config.get("evaluators") or []:
            if name not in seen:
                seen.add(name)
                names.append(name)
        for case in run.cases:
            for score in case.scores:
                if score.name not in seen:
                    seen.add(score.name)
                    names.append(score.name)
    return names


def _mean(values: list[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _bucket(score_a: Optional[Score], score_b: Optional[Score]) -> str:
    """Where this paired case goes. Skip/error are never treated as a score of 0."""
    if score_a is None or score_b is None:
        return "missing"
    if score_a.status == "error" or score_b.status == "error":
        return "errored"
    if score_a.status == "skipped" or score_b.status == "skipped":
        return "skipped"
    if score_b.value > score_a.value:
        return "improved"
    if score_b.value < score_a.value:
        return "regressed"
    return "unchanged"


def compare(run_a: RunResult, run_b: RunResult) -> dict:
    """Diff two runs on shared case ids.

    Per evaluator: mean of each run (scored pairs only), delta (b − a), and case-id
    lists for improved / regressed / unchanged / missing / errored / skipped.
    """
    warn_msgs: list[str] = []
    if run_a.dataset_version != run_b.dataset_version:
        msg = (
            "comparing runs from different dataset versions: "
            f"{run_a.dataset_name}@{run_a.dataset_version} vs "
            f"{run_b.dataset_name}@{run_b.dataset_version}; reporting shared case ids only"
        )
        warn_msgs.append(msg)
        warnings.warn(msg, UserWarning, stacklevel=2)

    cases_a = _by_id(run_a)
    cases_b = _by_id(run_b)
    seen: set[str] = set()
    shared_ids: list[str] = []
    for case in run_a.cases:
        if case.case_id in cases_b and case.case_id not in seen:
            seen.add(case.case_id)
            shared_ids.append(case.case_id)

    evaluators = {}
    for name in _evaluator_names(run_a, run_b):
        buckets = {
            "improved": [],
            "regressed": [],
            "unchanged": [],
            "missing": [],
            "errored": [],
            "skipped": [],
        }
        paired_a: list[float] = []
        paired_b: list[float] = []
        for case_id in shared_ids:
            score_a = cases_a[case_id].score_for(name)
            score_b = cases_b[case_id].score_for(name)
            kind = _bucket(score_a, score_b)
            buckets[kind].append(case_id)
            if kind in ("improved", "regressed", "unchanged"):
                paired_a.append(score_a.value)
                paired_b.append(score_b.value)
        mean_a = _mean(paired_a)
        mean_b = _mean(paired_b)
        evaluators[name] = {
            "mean_a": mean_a,
            "mean_b": mean_b,
            "delta": None if mean_a is None or mean_b is None else mean_b - mean_a,
            **buckets,
        }

    return {"shared_ids": shared_ids, "warnings": warn_msgs, "evaluators": evaluators}
