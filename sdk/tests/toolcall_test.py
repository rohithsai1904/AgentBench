import asyncio
from datetime import datetime, timezone

import pytest

import agentbench
from agentbench.datasets import Record
from agentbench.evaluation.evaluator.ToolArgsMatch import ToolArgsMatch
from agentbench.evaluation.evaluator.ToolCalled import ToolCalled
from agentbench.evaluation.trajectory import ToolCall, tool_calls
from supportagent_test import run_support_agent

T = lambda s: datetime(2026, 11, 28, 10, 0, s, tzinfo=timezone.utc)


def span(name, kind="tool", trace="t1", start=None, **extra):
    return {"name": name, "kind": kind, "trace_id": trace, "start_time": start, **extra}


@pytest.fixture(autouse=True)
def clean():
    agentbench.clear()
    yield
    agentbench.clear()


# ------------------------------------------------------------ the real support agent (in-memory spans)
def test_a_refund_case_returns_both_tools_in_order():
    out = run_support_agent("Refund my headphones", "A-1001")
    assert [c.name for c in tool_calls(out["trace_id"])] == ["lookup_order", "issue_refund"]


def test_the_not_found_case_shows_the_error_on_lookup_order():
    out = run_support_agent("Refund A-9999", "A-9999")
    calls = tool_calls(out["trace_id"])
    assert [c.name for c in calls] == ["lookup_order"]
    assert "A-9999" in calls[0].error


def test_two_traces_do_not_mix():
    a = run_support_agent("Refund", "A-1001")
    b = run_support_agent("Refund", "A-9999")
    assert len(tool_calls(a["trace_id"])) == 2 and len(tool_calls(b["trace_id"])) == 1


def test_inputs_and_outputs_are_captured():
    out = run_support_agent("Refund", "A-1001")
    refund = tool_calls(out["trace_id"])[-1]
    assert refund.name == "issue_refund" and refund.output["status"] == "issued" and refund.start is not None


# ------------------------------------------------------------ explicit sources
def test_only_tool_spans_count_and_they_are_sorted_by_time():
    spans = [span("late", start=T(9)), span("llm", kind="llm", start=T(5)),
             span("agent", kind="agent", start=T(1)), span("early", start=T(2))]
    assert [c.name for c in tool_calls("t1", source=spans)] == ["early", "late"]


def test_other_traces_in_the_source_are_ignored():
    spans = [span("mine", trace="t1", start=T(1)), span("theirs", trace="t2", start=T(2))]
    assert [c.name for c in tool_calls("t1", source=spans)] == ["mine"]


def test_a_callable_source_receives_the_trace_id():
    seen = []
    def fetch(trace_id):
        seen.append(trace_id)
        return [span("x", start=T(1))]
    assert [c.name for c in tool_calls("t1", source=fetch)] == ["x"] and seen == ["t1"]


def test_a_server_style_trace_with_a_nested_tree_is_flattened():
    trace = {"id": "t1", "tree": [{"name": "agent", "kind": "agent", "start_time": "2026-11-28T10:00:00Z", "children": [
        {"name": "lookup", "kind": "tool", "start_time": "2026-11-28T10:00:02Z", "children": [
            {"name": "db", "kind": "function", "start_time": "2026-11-28T10:00:03Z", "children": []}]},
        {"name": "refund", "kind": "tool", "start_time": "2026-11-28T10:00:05Z", "children": []}]}]}
    calls = tool_calls("t1", source=lambda t: trace)
    assert [c.name for c in calls] == ["lookup", "refund"]            # no trace_id on the nodes: still accepted
    assert calls[0].start == datetime(2026, 11, 28, 10, 0, 2, tzinfo=timezone.utc)


def test_a_trace_dict_with_a_flat_spans_list_works_too():
    assert len(tool_calls("t1", source=lambda t: {"spans": [span("a", start=T(1))]})) == 1


def test_naive_and_aware_times_can_be_mixed():
    spans = [span("b", start=datetime(2026, 11, 28, 10, 0, 5)), span("a", start=T(1))]
    assert [c.name for c in tool_calls("t1", source=spans)] == ["a", "b"]


def test_spans_without_a_start_time_go_last_and_keep_their_order():
    spans = [span("x"), span("y"), span("timed", start=T(1))]
    assert [c.name for c in tool_calls("t1", source=spans)] == ["timed", "x", "y"]


# ------------------------------------------------------------ errors and edge cases
def test_error_message_type_or_status_all_become_the_error_text():
    spans = [span("a", start=T(1), error_message="boom"), span("b", start=T(2), error_type="KeyError"),
             span("c", start=T(3), status="error"), span("d", start=T(4), status="ok")]
    assert [c.error for c in tool_calls("t1", source=spans)] == ["boom", "KeyError", "error", None]


def test_no_tool_spans_gives_an_empty_list():
    assert tool_calls("t1", source=[]) == [] and tool_calls("nope") == []
    assert tool_calls("t1", source=lambda t: None) == []


@pytest.mark.parametrize("bad", [None, "", 42])
def test_a_bad_trace_id_is_rejected(bad):
    with pytest.raises(ValueError, match="trace_id"):
        tool_calls(bad)


def test_toolcall_defaults():
    c = ToolCall("x")
    assert (c.input, c.output, c.error, c.start) == (None, None, None, None)


# ------------------------------------------------------------ ToolCalled evaluator
def test_tool_called_scores_from_case_expectations():
    out = run_support_agent("Refund my headphones", "A-1001")
    case = Record("c1", {}, {"expected_tools": ["lookup_order", "issue_refund"]})
    score = asyncio.run(ToolCalled().score(case, out))
    assert score.value == 1.0 and score.passed and score.metadata["missing"] == []


def test_tool_called_partial_credit_and_constructor_tools():
    out = run_support_agent("Refund A-9999", "A-9999")
    case = Record("c1", {}, {})
    score = asyncio.run(ToolCalled(tools=["lookup_order", "issue_refund"]).score(case, out))
    assert score.value == 0.5
    assert score.metadata["missing"] == ["issue_refund"]
    assert "lookup_order" in score.metadata["called"]


def test_tool_called_skips_without_trace_or_expectation():
    case = Record("c1", {}, {"expected_tools": ["lookup_order"]})
    skipped_trace = asyncio.run(ToolCalled().score(case, {"reply": "hi"}))
    assert skipped_trace.status == "skipped"
    skipped_expect = asyncio.run(ToolCalled().score(Record("c2", {}, {}), {"trace_id": "t1"}))
    assert skipped_expect.status == "skipped"


# ------------------------------------------------------------ ToolArgsMatch evaluator
def test_tool_args_match_scores_from_case_expectations():
    out = run_support_agent("Refund my headphones", "A-1001")
    case = Record("c1", {}, {"expected_args": {
        "lookup_order": {"order_id": "A-1001"},
        "issue_refund": {"order_id": "A-1001", "amount": 129.0},
    }})
    score = asyncio.run(ToolArgsMatch().score(case, out))
    assert score.value == 1.0 and score.passed
    assert score.metadata["wrong"] == [] and score.metadata["never_called"] == []


def test_tool_args_match_partial_credit_and_constructor_args():
    out = run_support_agent("Refund A-9999", "A-9999")
    score = asyncio.run(ToolArgsMatch(expected_args={
        "lookup_order": {"order_id": "A-9999"},
        "issue_refund": {"amount": 129.0},
    }).score(Record("c1", {}, {}), out))
    assert score.value == 0.5
    assert score.metadata["never_called"] == ["issue_refund"]
    assert "issue_refund.amount (tool was never called)" in score.metadata["wrong"]


def test_tool_args_match_skips_without_trace_or_expectation():
    case = Record("c1", {}, {"expected_args": {"lookup_order": {"order_id": "A-1001"}}})
    skipped_trace = asyncio.run(ToolArgsMatch().score(case, {"reply": "hi"}))
    assert skipped_trace.status == "skipped"
    skipped_expect = asyncio.run(ToolArgsMatch().score(Record("c2", {}, {}), {"trace_id": "t1"}))
    assert skipped_expect.status == "skipped"