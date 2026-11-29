from __future__ import annotations

from typing import Any, Optional, Sequence, Union

from agentbench.evaluation import Evaluator, register
from agentbench.evaluation.trajectory import Source, calls_for_output


def _names(value: Any, what: str) -> Optional[list[str]]:
    """'a' -> ['a'];  ['a', 'b'] -> ['a', 'b'];  None -> None."""
    if value is None:
        return None
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)) and all(isinstance(v, str) for v in value):
        return list(value)
    raise TypeError(f"{what} must be a tool name or a list of tool names, got {value!r}")


@register("tool_called")
class ToolNotCalled(Evaluator):
    default_key = "expected_tools"

    def __init__(
        self,
        tools: Union[str, Sequence[str], None] = None,
        expected_key: Optional[str] = None,
        trace_id_key: str = "trace_id",
        source: Source = None,
        **kw,
    ):
        super().__init__(**kw)
        self.tools = _names(tools, "tools")
        self.expected_key = expected_key or self.default_key
        self.trace_id_key = trace_id_key
        self.source = source

    def _wanted(self, case) -> list[str]:
        if self.tools is not None:
            return self.tools
        return _names((case.expectations or {}).get(self.expected_key), self.expected_key) or []

    async def score(self, case, output):
        unwanted = self._wanted(case)
        if not unwanted:
            return self.skipped(f"case has no {self.expected_key!r} expectation")

        calls, why = calls_for_output(output, self.trace_id_key, self.source)
        if calls is None:
            return self.skipped(why)

        called = {c.name for c in calls}
        
        present = [t for t in unwanted if t in called]
        
        value = (len(unwanted) - len(present)) / len(unwanted)
        
        reason = (
            "all expected tools were called"
            if not present
            else f"never called: {', '.join(present)} (tools called: {sorted(called) or 'none'})"
        )
        
        return self.result(value, reason, called=sorted(called), present=present)
