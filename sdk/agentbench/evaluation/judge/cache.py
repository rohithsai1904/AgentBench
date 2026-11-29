import hashlib
from typing import Optional


class PromptCache:
    def __init__(self) -> None:
        self._data: dict[str, str] = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(prompt: str, namespace: str = "") -> str:
        return hashlib.sha256(f"{namespace}\0{prompt}".encode("utf-8")).hexdigest()

    def get(self, prompt: str, namespace: str = "") -> Optional[str]:
        reply = self._data.get(self.key(prompt, namespace))
        if reply is None:
            self.misses += 1
        else:
            self.hits += 1
        return reply

    def set(self, prompt: str, namespace: str, reply: str) -> None:
        self._data[self.key(prompt, namespace)] = reply

    def clear(self) -> None:
        self._data.clear()
        self.hits = self.misses = 0

    def __len__(self) -> int:
        return len(self._data)