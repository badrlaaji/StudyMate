"""Download the light e5 (ONNX int8) of the public API, when the API starts.

It is not in the deployed bundle: the host accepts 225 MB, the model alone is 135 MB.
Usage, to fill the folder in advance: uv run python -m rag.fetch_model
"""

import hashlib
from pathlib import Path

import httpx

from rag.onnx_model import MODEL_FILE, TOKENIZER_FILE, model_dir

# Fixed revision of the official repository (MIT licence), checked by SHA-256.
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
BASE_URL = f"https://huggingface.co/intfloat/multilingual-e5-small/resolve/{REVISION}"
FILES = {
    MODEL_FILE: (
        "onnx/model_qint8_avx512_vnni.onnx",
        "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    ),
    TOKENIZER_FILE: (
        "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
}
TIMEOUT_S = 120.0


def is_valid(path: Path, sha256: str) -> bool:
    """True if the file is there and is exactly the expected one."""
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == sha256


def fetch(name: str, folder: Path) -> None:
    """Download one file unless it is already there, then check it."""
    remote, sha256 = FILES[name]
    path = folder / name
    if is_valid(path, sha256):
        print(f"{name}: already there")
        return
    folder.mkdir(parents=True, exist_ok=True)
    url = f"{BASE_URL}/{remote}"
    response = httpx.get(url, follow_redirects=True, timeout=TIMEOUT_S)
    path.write_bytes(response.raise_for_status().content)
    if not is_valid(path, sha256):
        path.unlink()
        raise RuntimeError(f"{name}: wrong SHA-256, file deleted.")
    print(f"{name}: {path.stat().st_size / 1e6:.0f} MB")


def fetch_model() -> None:
    """Download the model and its tokenizer into the folder read by OnnxModel."""
    for name in FILES:
        fetch(name, model_dir())


if __name__ == "__main__":
    fetch_model()
