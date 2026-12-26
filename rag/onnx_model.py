"""Light e5 for the public API: the int8 ONNX file of the same model, without torch.

Only used with EMBEDDING_BACKEND=onnx, to embed questions; the books are indexed with
torch. The files come from rag/fetch_model.py
"""

from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

from config import ROOT, get_env

DEFAULT_DIR = "models/e5-small-onnx"
MODEL_FILE = "model.onnx"
TOKENIZER_FILE = "tokenizer.json"
MAX_TOKENS = 512
onnxruntime.disable_telemetry_events()  # no usage statistics sent to Microsoft


def model_dir() -> Path:
    """ONNX_MODEL_DIR (relative to the project) if set, else models/e5-small-onnx."""
    return ROOT / get_env("ONNX_MODEL_DIR", DEFAULT_DIR)


def mean_pooling(hidden: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Average the token vectors of each text, padding excluded."""
    return (hidden * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)


class OnnxModel:
    """Same encode() as SentenceTransformer, for the few options this project uses."""

    def __init__(self) -> None:
        folder = model_dir()
        self.tokenizer = Tokenizer.from_file(str(folder / TOKENIZER_FILE))
        self.tokenizer.enable_truncation(MAX_TOKENS)
        pad_id = self.tokenizer.token_to_id("<pad>")
        self.tokenizer.enable_padding(pad_id=pad_id, pad_token="<pad>")
        self.session = onnxruntime.InferenceSession(
            str(folder / MODEL_FILE), providers=["CPUExecutionProvider"]
        )
        self.inputs = {item.name for item in self.session.get_inputs()}

    def encode(
        self, texts: list[str], normalize_embeddings: bool = True, batch_size: int = 32
    ) -> np.ndarray:
        """Return one vector per text, unit-length by default."""
        batches = [texts[i : i + batch_size] for i in range(0, len(texts), batch_size)]
        vectors = np.concatenate([self.encode_batch(batch) for batch in batches])
        if normalize_embeddings:
            vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors

    def encode_batch(self, texts: list[str]) -> np.ndarray:
        """Tokenize, run the network, average the token vectors."""
        encodings = self.tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in encodings], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        return mean_pooling(self.session.run(None, feed)[0], mask)
