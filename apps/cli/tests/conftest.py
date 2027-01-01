from collections.abc import Sequence
from pathlib import Path

import pytest

from engram_pipeline import embed


class FlatEmbedder:
    """Stands in for the local model, which tests must never download."""

    def passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.query(text) for text in texts]

    def query(self, text: str) -> list[float]:
        return [1.0, *[0.0] * 383]


@pytest.fixture(autouse=True)
def _no_outside_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the real goals file, vault, Pond library, model and API."""
    monkeypatch.setenv("ENGRAM_GOALS", str(tmp_path / "no-goals.md"))
    monkeypatch.setenv("ENGRAM_POND_LIBRARY", str(tmp_path / "no-pond"))
    monkeypatch.delenv("ENGRAM_VAULT", raising=False)
    monkeypatch.setattr(embed, "BgeSmall", FlatEmbedder)
