from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Iterator, Optional, Union


@dataclass
class ToolCall:
    name: str
    input: Any = None
    output: Any = None
    error: Optional[str] = None
    start: Optional[datetime] = None


def _get(span: Any, field: str, default: Any = None) -> Any:
    """Read a field from a Span object OR from a dict (a trace that came back from the server)."""
    if isinstance(span, dict):
        return span.get(field, default)
    return getattr(span, field, default)


def _as_time(value: Any) -> Optional[datetime]:
    """datetime or ISO string -> timezone-aware datetime (naive ones are taken as UTC)."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _walk(node: Any) -> Iterator[Any]:
    """Yield a span and, below it, all of its children (the server returns spans as a tree)."""
    yield node
    for child in (_get(node, "children") or []):
        yield from _walk(child)


def _flatten(raw: Any) -> list:
    """Whatever the source returned -> a flat list of spans."""
    if raw is None:
        return []
    if isinstance(raw, dict) and ("spans" in raw or "tree" in raw):      # a whole trace from the server
        raw = raw.get("spans") if raw.get("spans") is not None else raw.get("tree")
    if isinstance(raw, dict) or not isinstance(raw, Iterable) or isinstance(raw, (str, bytes)):
        raw = [raw]
    return [span for root in raw for span in _walk(root)]


def _default_spans() -> list:
    import agentbench                              # looked up at call time: the list is refilled as traces end
    spans = agentbench.finished_spans
    return list(spans() if callable(spans) else spans)


Source = Union[None, Iterable[Any], Callable[[str], Any]]


def tool_calls(trace_id: str, source: Source = None) -> list[ToolCall]:
    """The tool calls of ONE trace, oldest first.

        tool_calls(out["trace_id"])                              # spans the SDK kept in memory
        tool_calls(tid, source=my_list_of_spans)                 # any list of Span objects or dicts
        tool_calls(tid, source=lambda t: client.get_trace(t))    # fetched from the server

    An empty list means "no tool calls found" (the agent made none, or the trace is unknown).
    """
    if not isinstance(trace_id, str) or not trace_id:
        raise ValueError(f"trace_id must be a non-empty string, got {trace_id!r}")

    raw = _default_spans() if source is None else (source(trace_id) if callable(source) else source)

    calls = []
    for span in _flatten(raw):
        if _get(span, "kind") != "tool":
            continue
        owner = _get(span, "trace_id")
        if owner is not None and owner != trace_id:
            continue
        message = _get(span, "error_message") or _get(span, "error_type")
        if not message and _get(span, "status") == "error":
            message = "error"
        calls.append(ToolCall(
            name=_get(span, "name"),
            input=_get(span, "input"),
            output=_get(span, "output"),
            error=message or None,
            start=_as_time(_get(span, "start_time")),
        ))

    calls.sort(key=lambda c: (c.start is None, c.start))        # spans without a time keep their order, last
    return calls


def calls_for_output(
    output: Any,
    trace_id_key: str = "trace_id",
    source: Source = None,
) -> tuple[Optional[list[ToolCall]], str]:
    """Tool calls for the trace named in `output`, or `(None, reason)` if it has none."""
    if not isinstance(output, dict):
        return None, f"output is {type(output).__name__}, not a dict"
    if trace_id_key not in output:
        return None, f"output has no {trace_id_key!r} field"
    trace_id = output[trace_id_key]
    if not isinstance(trace_id, str) or not trace_id:
        return None, f"{trace_id_key} must be a non-empty string, got {trace_id!r}"
    return tool_calls(trace_id, source=source), ""