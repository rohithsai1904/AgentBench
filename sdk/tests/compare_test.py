import warnings

import pytest

from agentbench.evaluation import compare
from agentbench.evaluation.results import CaseResult, RunResult, Score


def _score(name, value=None, *, error=None, skipped=False):
    if error:
        return Score.errored(name, error)
    if skipped or value is None:
        return Score.skipped(name, "n/a")
    return Score(name=name, value=value, passed=value >= 0.5)


def _run(version, cases, *, name="d", evaluators=None):
    names = evaluators or sorted({s.name for c in cases for s in c.scores})
    return RunResult(
        dataset_name=name,
        dataset_version=version,
        config={"evaluators": names},
        cases=cases,
    )


def _case(case_id, *scores):
    return CaseResult(case_id=case_id, scores=list(scores))


def test_pairs_by_case_id_and_reports_shared_ids_only():
    a = _run("v1", [
        _case("x", _score("m", 0.0)),
        _case("y", _score("m", 1.0)),
        _case("gone", _score("m", 1.0)),
    ])
    b = _run("v1", [
        _case("y", _score("m", 1.0)),
        _case("x", _score("m", 1.0)),
        _case("new", _score("m", 0.0)),
    ])
    out = compare(a, b)
    assert out["shared_ids"] == ["x", "y"]
    row = out["evaluators"]["m"]
    assert row["improved"] == ["x"]
    assert row["unchanged"] == ["y"]
    assert row["regressed"] == []
    assert "gone" not in row["improved"] + row["regressed"] + row["unchanged"]
    assert "new" not in row["improved"] + row["regressed"] + row["unchanged"]


def test_warns_when_dataset_versions_differ():
    a = _run("v1", [_case("x", _score("m", 1.0))])
    b = _run("v2", [_case("x", _score("m", 1.0)), _case("y", _score("m", 0.0))])
    with pytest.warns(UserWarning, match="different dataset versions"):
        out = compare(a, b)
    assert out["shared_ids"] == ["x"]
    assert out["warnings"]
    assert out["evaluators"]["m"]["unchanged"] == ["x"]


def test_means_and_delta_use_only_paired_scored_cases():
    a = _run("v1", [
        _case("up", _score("m", 0.0)),
        _case("down", _score("m", 1.0)),
        _case("same", _score("m", 0.5)),
    ])
    b = _run("v1", [
        _case("up", _score("m", 1.0)),
        _case("down", _score("m", 0.0)),
        _case("same", _score("m", 0.5)),
    ])
    row = compare(a, b)["evaluators"]["m"]
    assert row["mean_a"] == pytest.approx(0.5)
    assert row["mean_b"] == pytest.approx(0.5)
    assert row["delta"] == pytest.approx(0.0)
    assert row["improved"] == ["up"]
    assert row["regressed"] == ["down"]
    assert row["unchanged"] == ["same"]


def test_errored_and_skipped_are_own_buckets_never_zero():
    a = _run("v1", [
        _case("skip", _score("m", skipped=True)),
        _case("err", _score("m", error="boom")),
        _case("scored_vs_skip", _score("m", 0.0)),
        _case("scored_vs_err", _score("m", 1.0)),
    ])
    b = _run("v1", [
        _case("skip", _score("m", 1.0)),
        _case("err", _score("m", 0.0)),
        _case("scored_vs_skip", _score("m", skipped=True)),
        _case("scored_vs_err", _score("m", error="later")),
    ])
    row = compare(a, b)["evaluators"]["m"]
    assert set(row["skipped"]) == {"skip", "scored_vs_skip"}
    assert set(row["errored"]) == {"err", "scored_vs_err"}
    assert row["improved"] == row["regressed"] == row["unchanged"] == []
    assert row["mean_a"] is None and row["mean_b"] is None and row["delta"] is None


def test_error_wins_over_skipped():
    a = _run("v1", [_case("x", _score("m", skipped=True))])
    b = _run("v1", [_case("x", _score("m", error="boom"))])
    row = compare(a, b)["evaluators"]["m"]
    assert row["errored"] == ["x"]
    assert row["skipped"] == []


def test_missing_evaluator_score_is_not_a_zero():
    a = _run("v1", [_case("x", _score("m", 0.0))], evaluators=["m", "n"])
    b = _run("v1", [_case("x", _score("m", 1.0))], evaluators=["m", "n"])
    out = compare(a, b)
    assert out["evaluators"]["n"]["missing"] == ["x"]
    assert out["evaluators"]["n"]["mean_a"] is None
    assert out["evaluators"]["m"]["improved"] == ["x"]
    assert out["evaluators"]["m"]["delta"] == pytest.approx(1.0)


def test_same_version_does_not_warn():
    a = _run("v1", [_case("x", _score("m", 1.0))])
    b = _run("v1", [_case("x", _score("m", 1.0))])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        compare(a, b)
