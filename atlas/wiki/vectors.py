"""CPU embeddings and vector candidates for a single local search."""
import sqlite3

import numpy as np
import onnxruntime as ort
import sqlite_vec
from tokenizers import Tokenizer

from .paths import ROOT

DIM = 512
INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


def connect(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        db.enable_load_extension(True)
        try:
            sqlite_vec.load(db)
        finally:
            db.enable_load_extension(False)
        return db
    except BaseException:
        db.close()
        raise


class Encoder:
    def __init__(self):
        self.tokenizer = Tokenizer.from_file(str(ROOT / "model/tokenizer.json"))
        self.tokenizer.no_truncation()
        self.tokenizer.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        # Higher optimization levels fuse fp16 operators incorrectly on some CPUs.
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        opts.log_severity_level = 3
        self.model = ort.InferenceSession(
            str(ROOT / "model/model_fp16.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
        )

    def encode(self, texts):
        n = len(texts)
        tokens = self.tokenizer.encode_batch(texts)
        if any(len(t.ids) > 512 for t in tokens):
            raise ValueError("输入太长，请缩短输入文本。")
        ids = np.asarray([t.ids for t in tokens], dtype=np.int64)
        feed = {
            "input_ids": ids,
            "token_type_ids": np.zeros_like(ids),
            "attention_mask": np.asarray(
                [t.attention_mask for t in tokens], dtype=np.int64
            ),
        }
        v = self.model.run(["last_hidden_state"], feed)[0][:n, 0, :].astype(
            "<f4", copy=True
        )
        norms = np.linalg.norm(v, axis=1, keepdims=True)
        if v.shape != (n, DIM) or not np.all(np.isfinite(norms) & (norms > 0)):
            raise ValueError("Invalid model output")
        return v / norms


def search(db, encoder, query):
    vector = encoder.encode([INSTRUCTION + query])[0].tobytes()
    return db.execute(
        """SELECT rowid FROM vectors WHERE embedding MATCH ? AND k=50
           ORDER BY distance""", (vector,)
    )
