from typing import Any, Optional

from agentbench.evaluation import Evaluator, Score, register
from agentbench.evaluation.judge.client import JudgeClient
from agentbench.evaluation.judge.cache import PromptCache
from agentbench.evaluation.judge.parsing import JudgeParseError, parse_judgement
from agentbench.evaluation.judge.prompt import DEFAULT_RUBRIC, build_prompt

RETRY_REMINDER = (
    "\n\nYour previous reply could not be read as a score. "
    'Reply with ONLY the JSON object {"score": <integer 1-5>, "reason": "..."}.'
)


@register("llm_judge")
class LLMJudge(Evaluator):
    def __init__(self, client: JudgeClient, rubric: str = DEFAULT_RUBRIC, retries: int = 2,
                 reference_key: Optional[str] = "answer", output_key: Optional[str] = None,cache: Optional[PromptCache] = None, **kw):
        super().__init__(**kw)
        
        if not callable(getattr(client, "complete", None)):
            raise TypeError("client needs an async complete(prompt) method (a JudgeClient)")
        if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
            raise ValueError(f"retries must be an integer >= 0, got {retries!r}")
        if not isinstance(rubric, str) or not rubric.strip():
            raise ValueError("rubric must be a non-empty string")
        
        self.client = client
        self.rubric = rubric
        self.retries = retries
        self.reference_key = reference_key     
        self.output_key = output_key
        self.cache = cache

    async def score(self, case, output: Any) -> Score:
        
        judged = output
        if self.output_key is not None:
            judged = output.get(self.output_key) if isinstance(output, dict) else None

        reference = (case.expectations or {}).get(self.reference_key) if self.reference_key else None
        prompt = build_prompt(case.inputs, judged, reference=reference, rubric=self.rubric)
        namespace = self.client.cache_id if hasattr(self.client, "cache_id") else type(self.client).__name__
        
        
        
        for attempt in range(1, self.retries + 2):
            attempts = attempt
            
            ask = prompt if attempt == 1 else prompt + RETRY_REMINDER
            
            reply = self.cache.get(ask, namespace) if self.cache is not None else None
            
            from_cache = reply is not None
            if reply is None:
                reply = await self.client.complete(ask)
            
            try:
                value, reason = parse_judgement(reply)
            except JudgeParseError as exc:
                continue
            if self.cache is not None and not from_cache:
                self.cache.set(ask, namespace, reply)            # stored only AFTER it parsed
            return self.result(value, reason, attempts=attempts, raw=reply,
                            judge_score=round(value * 4 + 1, 2), cached=from_cache)