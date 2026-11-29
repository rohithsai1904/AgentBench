from abc import ABC, abstractmethod
from typing import Sequence, Union


class JudgeClient(ABC):
    """Anything that can answer a prompt with text. LLMJudge only ever calls `complete`."""

    @abstractmethod
    async def complete(self, prompt: str) -> str:
        """Send `prompt` to the judge model and return its reply as plain text."""


class FakeJudge(JudgeClient):
    def __init__(self, replies: Sequence[Union[str, BaseException]], *, repeat_last: bool = False):
        self.replies = list(replies)
        self.repeat_last = repeat_last
        self.prompts: list[str] = []

    @property
    def calls(self) -> int:
        return len(self.prompts)
    
    @property
    def cache_id(self) -> str:
        return type(self).__name__

    async def complete(self, prompt: str) -> str:
        index = len(self.prompts)
        self.prompts.append(prompt)
        if index < len(self.replies):
            reply = self.replies[index]
        elif self.repeat_last and self.replies:
            reply = self.replies[-1]
        else:
            raise RuntimeError(
                f"FakeJudge has no reply left for call #{index + 1} (it was given {len(self.replies)})"
            )
        if isinstance(reply, BaseException):
            raise reply
        return reply