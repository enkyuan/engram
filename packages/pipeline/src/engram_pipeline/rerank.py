"""Put search results in a better order on this machine, with a model that reads each one."""

from collections.abc import Sequence
from typing import Protocol

from engram_core.errors import NotConfiguredError

MODEL = "Alibaba-NLP/gte-reranker-modernbert-base"
MAX_TOKENS = 512  # for a query and a passage together; excerpts are far shorter


class Reranker(Protocol):
    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """Return one score per passage: the higher, the better it answers `query`.

        A score above 0 says the passage does answer it; at 0 or below, that it does not.
        """
        ...


class CrossEncoder:
    """gte-reranker-modernbert-base: it reads a query and a passage together and scores the pair.

    It is a transformer, not a static model, so it is far slower than the embedder and is
    only ever given a few dozen passages. ONNX Runtime runs it on the CPU. The model, about
    600 MB, is downloaded once, the first time it is needed.
    """

    def __init__(self) -> None:
        self._loaded = None

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        import numpy as np

        tokenizer, session = self._load()
        pairs = tokenizer.encode_batch([(query, passage) for passage in passages])
        inputs = {
            "input_ids": np.array([pair.ids for pair in pairs], dtype=np.int64),
            "attention_mask": np.array([pair.attention_mask for pair in pairs], dtype=np.int64),
        }
        try:
            [logits] = session.run(None, inputs)
        except Exception as error:
            # ONNX Runtime raises its own errors when a run fails, such as out of memory.
            raise NotConfiguredError(f"the {MODEL} model could not run ({error})") from error
        return logits.reshape(-1).tolist()

    def _load(self):
        if self._loaded is None:
            import onnxruntime
            from huggingface_hub import hf_hub_download
            from tokenizers import Tokenizer

            try:
                tokenizer = Tokenizer.from_file(hf_hub_download(MODEL, "tokenizer.json"))
                session = onnxruntime.InferenceSession(
                    hf_hub_download(MODEL, "onnx/model.onnx"), providers=["CPUExecutionProvider"]
                )
            except Exception as error:
                # The loader raises whatever the download did: no network, no disk, a bad file.
                raise NotConfiguredError(
                    f"could not load the {MODEL} model ({error}); it needs the network once"
                ) from error
            # As shipped, the tokenizer pads every passage to 8,000 tokens, which takes
            # gigabytes of memory. Pad to the longest passage in the batch instead.
            tokenizer.enable_truncation(max_length=MAX_TOKENS)
            tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
            self._loaded = (tokenizer, session)
        return self._loaded
