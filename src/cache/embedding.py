import hashlib
import platform
from functools import partial
from pathlib import Path

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_FILE = (
    "onnx/model_qint8_arm64.onnx" if platform.machine().lower() in {"arm64", "aarch64"}
    else "onnx/model.onnx"
)
ASSET_SHA256 = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "onnx/model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    "onnx/model_qint8_arm64.onnx": "4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474",
}
DIMENSION = 384


def preload_model(directory: str | None = None) -> tuple[str, str]:
    download = partial(hf_hub_download, MODEL_ID, revision=MODEL_REVISION, token=False)
    paths = []
    for asset in ("tokenizer.json", MODEL_FILE):
        path = Path(directory) / asset if directory else Path(download(asset))
        with path.open("rb") as contents:
            digest = hashlib.file_digest(contents, "sha256").hexdigest()
        if digest != ASSET_SHA256[asset]:
            raise ValueError(f"Pinned embedding artifact checksum mismatch: {asset}")
        paths.append(str(path))
    return paths[0], paths[1]


class MiniLM:
    def __init__(self, directory: str | None = None):
        ort.disable_telemetry_events()
        tokenizer_path, model_path = preload_model(directory)
        self.tokenizer = Tokenizer.from_file(tokenizer_path)
        self.tokenizer.enable_truncation(max_length=256)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.runtime = ort.InferenceSession(
            model_path, sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.encode("What is the company password reset procedure?")

    def encode(self, text: str) -> bytes:
        tokens = self.tokenizer.encode(text)
        mask = np.array([tokens.attention_mask], dtype=np.int64)
        outputs = self.runtime.run(None, {
            "input_ids": np.array([tokens.ids], dtype=np.int64),
            "attention_mask": mask,
            "token_type_ids": np.array([tokens.type_ids], dtype=np.int64),
        })
        hidden = outputs[0][0]
        vector = (hidden * mask[0, :, None]).sum(axis=0) / mask.sum()
        norm = np.linalg.norm(vector)
        if vector.shape != (DIMENSION,) or not np.isfinite(norm) or norm == 0:
            raise ValueError("Unexpected MiniLM output")
        return np.asarray(vector / norm, dtype="<f4").tobytes()


if __name__ == "__main__":
    MiniLM()
