import re
from collections.abc import Sequence

import pytest

# Words the stand-in model knows. Each is one direction; every other word means nothing to it.
VOCABULARY = ("memory", "reviews", "spaced", "cramming", "forgetting", "salt", "cooking", "learn")


class ByWord:
    """Stands in for the static model: a text points along the known words it contains."""

    def __init__(self) -> None:
        self.encoded: list[str] = []

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        self.encoded += texts
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        words = re.findall(r"[a-z]+", text.lower())
        leading = [float(words.count(known)) for known in VOCABULARY]
        return [*leading, *[0.0] * (256 - len(leading))]


@pytest.fixture
def embedder() -> ByWord:
    return ByWord()
