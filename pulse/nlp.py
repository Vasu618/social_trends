"""Local English-only inference. Never send public post text to a model API."""

import hashlib
import os
import re
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime as ort
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
from tokenizers import Tokenizer

ROOT = Path(os.getenv("MODEL_DIR", ".state/sentiment"))
BASE = (
    "https://huggingface.co/Xenova/distilbert-base-uncased-finetuned-sst-2-english/"
    "resolve/0b6928efcb76139cae2c6881d49cda67fe119f42/"
)
FILES = {
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "onnx/model_quantized.onnx": "79b45c7fd8c2673aa53615aba07caeb2de798f63a95a2393a365982429c94f7f",
}
STOP = ENGLISH_STOP_WORDS.union(
    [
        "just",
        "like",
        "don",
        "really",
        "know",
        "que",
        "para",
        "una",
        "las",
        "los",
        "por",
        "con",
        "est",
        "les",
        "des",
        "das",
        "der",
        "und",
        "die",
        "não",
        "mais",
        "não",
        "com",
        "uma",
        "pra",
    ]
)


def weights():
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        file = ROOT / Path(name).name
        if not file.exists():
            temp = file.with_suffix(".part")
            with urllib.request.urlopen(BASE + name, timeout=150) as response:
                temp.write_bytes(response.read())
            if hashlib.sha256(temp.read_bytes()).hexdigest() != digest:
                raise ValueError("model download checksum mismatch")
            temp.replace(file)
        if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError("model checksum mismatch")


def terms(text):
    return sorted(
        {
            word
            for word in re.findall(r"(?<!\w)#?[^\W\d_][\w]{2,29}\b", text.casefold())
            if word not in STOP and not any(c.isdigit() for c in word)
        }
    )[:60]


class Sentiment:
    def __init__(self):
        weights()
        self.tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=96)
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(ROOT / "model_quantized.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )

    def classify(self, texts):
        results = []
        for i in range(0, len(texts), 16):
            enc = self.tokenizer.encode_batch(texts[i : i + 16])
            logits = self.model.run(
                None,
                {
                    "input_ids": np.asarray([e.ids for e in enc], dtype=np.int64),
                    "attention_mask": np.asarray(
                        [e.attention_mask for e in enc], dtype=np.int64
                    ),
                },
            )[0]
            results.extend(
                "positive" if x else "negative" for x in logits.argmax(axis=1)
            )
        return results


if __name__ == "__main__":
    weights()
