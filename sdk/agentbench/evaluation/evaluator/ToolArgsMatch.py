from __future__ import annotations

from typing import Optional, Sequence

from agentbench.evaluation import Evaluator, register
from agentbench.evaluation.evaluator.FieldMatch import _MISSING, get_path, values_match
from agentbench.evaluation.trajectory import Source, calls_for_output


@register("tool_args_match")
class ToolArgsMatch(Evaluator):
    """Checks arguments by tool name:  {"issue_refund": {"amount": 129.0, "order_id": "A-1001"}}

    Score = matched arguments / expected arguments (like FieldMatch).
    If a tool was called several times, the call that matches best is the one judged.
    """

    default_key = "expected_args"

    def __init__(
        self,
        expected_args: Optional[dict] = None,
        expected_key: Optional[str] = None,
        tolerance: float = 0.0,
        ignore: Sequence[str] = (),
        trace_id_key: str = "trace_id",
        source: Source = None,
        **kw,
    ):
        super().__init__(**kw)
        self.expected_args = expected_args
        self.expected_key = expected_key or self.default_key
        self.tolerance = tolerance
        self.ignore = set(ignore)
        self.trace_id_key = trace_id_key
        self.source = source

    def _wanted(self, case) -> dict:
        expected = self.expected_args
        if expected is None:
            expected = (case.expectations or {}).get(self.expected_key)
        wanted = {
            tool: {
                p: v
                for p, v in (args or {}).items()
                if p.split(".")[0] not in self.ignore and p not in self.ignore
            }
            for tool, args in (expected or {}).items()
        }
        return {tool: args for tool, args in wanted.items() if args}

    async def score(self, case, output):
        wanted = self._wanted(case)
        if not wanted:
            return self.skipped(f"case has no {self.expected_key!r} expectation")

        calls, why = calls_for_output(output, self.trace_id_key, self.source)
        if calls is None:
            return self.skipped(why)

        matched, wrong, never_called = [], [], []
        for tool, args in wanted.items():
            attempts = [c for c in calls if c.name == tool]
            if not attempts:
                never_called.append(tool)
                wrong += [f"{tool}.{path} (tool was never called)" for path in args]
                continue
            best = None
            for call in attempts:
                ok, bad = [], []
                for path, want in args.items():
                    got = get_path(call.input, path)
                    label = f"{tool}.{path}"
                    if got is _MISSING:
                        bad.append(f"{label} (expected {want!r}, argument missing)")
                    elif values_match(got, want, self.tolerance):
                        ok.append(label)
                    else:
                        bad.append(f"{label} (expected {want!r}, got {got!r})")
                if best is None or len(ok) > len(best[1]):
                    best = (len(ok), ok, bad)
            matched += best[1]
            wrong += best[2]

        total = len(matched) + len(wrong)
        reason = f"{len(matched)}/{total} arguments match"
        if wrong:
            reason += "; wrong: " + ", ".join(wrong)
        return self.result(
            len(matched) / total,
            reason,
            matched=matched,
            wrong=wrong,
            never_called=never_called,
        )
