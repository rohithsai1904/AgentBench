import asyncio
from typing import Any, Optional

from .client import JudgeClient


class AnthropicJudge(JudgeClient):
    def __init__(self, client: Optional[Any] = None, *, model: str = "claude-sonnet-5-5",
                 max_tokens: int = 300, temperature: float = 0.0):
        if client is None:
            import anthropic                      # imported here so the package works without it
            client = anthropic.Anthropic()
        self._client = client
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature            # 0 = the most repeatable judge
    
    @property
    def cache_id(self) -> str:
        return f"anthropic:{self.model}:t={self.temperature}:max={self.max_tokens}"

    async def complete(self, prompt: str) -> str:
        def call() -> str:                        # the SDK call blocks, so keep it off the event loop
            response = self._client.messages.create(
                model=self.model, max_tokens=self.max_tokens, temperature=self.temperature,
                messages=[{"role": "user", "content": prompt}],
            )
            return "".join(b.text for b in response.content if getattr(b, "type", "text") == "text")

        return await asyncio.to_thread(call)