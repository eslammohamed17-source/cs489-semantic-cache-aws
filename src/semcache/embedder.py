import os
import time

import numpy as np


class Embedder:
    """Sentence-transformer wrapper returning L2-normalized float32 vectors (cosine = dot product)."""

    def __init__(self, model_name: str, device: str = "cpu"):
        import torch
        from sentence_transformers import SentenceTransformer

        torch.set_num_threads(os.cpu_count() or 1)
        t = time.perf_counter()
        self.model = SentenceTransformer(model_name, device=device)
        self.load_s = time.perf_counter() - t
        self.name = model_name
        self.dim = self.model.get_sentence_embedding_dimension()

    def encode(self, texts, batch_size: int = 128, show_progress: bool = False) -> np.ndarray:
        v = self.model.encode(list(texts), batch_size=batch_size, normalize_embeddings=True,
                              convert_to_numpy=True, show_progress_bar=show_progress)
        return np.ascontiguousarray(v, dtype=np.float32)

    def encode_one(self, text: str) -> np.ndarray:
        return self.encode([text], batch_size=1)[0]
