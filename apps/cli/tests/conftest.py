from collections.abc import Sequence
from pathlib import Path

import pytest

from engram_pipeline import embed


class FlatEmbedder:
    """Stands in for the local model, which tests must never download."""

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0, *[0.0] * 255] for _ in texts]


@pytest.fixture(autouse=True)
def _no_outside_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test away from the real goals file, vault, Pond library and model."""
    monkeypatch.setenv("ENGRAM_GOALS", str(tmp_path / "no-goals.md"))
    monkeypatch.setenv("ENGRAM_POND_LIBRARY", str(tmp_path / "no-pond"))
    monkeypatch.delenv("ENGRAM_VAULT", raising=False)
    monkeypatch.setattr(embed, "Blink", FlatEmbedder)
