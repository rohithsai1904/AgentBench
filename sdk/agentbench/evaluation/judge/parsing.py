import json
import math
from typing import Any, Iterator

_DECODER = json.JSONDecoder()


class JudgeParseError(ValueError):
    """The judge's reply could not be turned into a score. `.raw` holds what it said."""

    def __init__(self, message: str, raw: Any = ""):
        super().__init__(message)
        self.raw = raw


def _json_objects(text: str) -> Iterator[dict]:
    """Yield every {...} object that parses, wherever it sits in the text."""
    i = text.find("{")
    while i != -1:
        try:
            obj, end = _DECODER.raw_decode(text, i)       # parse ONE value starting at position i
        except json.JSONDecodeError:
            i = text.find("{", i + 1)                     # not valid JSON from here, try the next "{"
            continue
        if isinstance(obj, dict):
            yield obj
        i = text.find("{", end)                           # carry on after the object we just read


def _to_number(value: Any, raw: str) -> float:
    if isinstance(value, bool):                            # True would silently become 1
        raise JudgeParseError("score must be a number, got a boolean", raw)
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            raise JudgeParseError(f"score is not a number: {value!r}", raw) from None
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise JudgeParseError(f"score is not a usable number: {value!r}", raw)
    return float(value)


def parse_judgement(text: Any) -> tuple[float, str]:
    if not isinstance(text, str) or not text.strip():
        raise JudgeParseError("the judge's reply was empty", text)

    found = [obj for obj in _json_objects(text) if "score" in obj]
    if not found:
        raise JudgeParseError("no JSON object with a 'score' field found in the reply", text)

    obj = found[0]
    score = _to_number(obj["score"], text)
    if not 1 <= score <= 5:
        raise JudgeParseError(f"score {score:g} is outside the 1-5 range", text)

    reason = obj.get("reason")
    reason = "" if reason is None else str(reason).strip()
    return (score - 1) / 4, reason