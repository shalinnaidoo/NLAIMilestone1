import json
import os
from typing import Any, Dict, List

import numpy as np
from sentence_transformers import SentenceTransformer

from .config import INDEX_DIR


class LocalVectorIndex:
    def __init__(self):
        emb_path = os.path.join(INDEX_DIR, "embeddings.npz")
        meta_path = os.path.join(INDEX_DIR, "metadata.json")
        if not (os.path.exists(emb_path) and os.path.exists(meta_path)):
            self.vectors = None
            self.ids = []
            self.texts = []
            self.metas = []
            self.model = None
            return
        emb = np.load(emb_path, allow_pickle=True)
        self.vectors = emb["vectors"].astype(np.float32)
        self.ids = emb["ids"].tolist()
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        self.texts = meta["texts"]
        self.metas = meta["metas"]
        self.model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    def available(self) -> bool:
        return self.vectors is not None and self.model is not None

    def query(self, q: str, k: int = 5) -> List[Dict[str, Any]]:
        if not self.available():
            return []
        q_vec = self.model.encode([q])
        a_norm = self.vectors / (np.linalg.norm(self.vectors, axis=1, keepdims=True) + 1e-8)
        b_norm = q_vec / (np.linalg.norm(q_vec, axis=1, keepdims=True) + 1e-8)
        sims = a_norm @ b_norm.T
        sims = sims.reshape(-1)
        top_idx = np.argsort(-sims)[:k]
        results: List[Dict[str, Any]] = []
        for idx in top_idx:
            meta = self.metas[idx]
            results.append({
                "id": self.ids[idx],
                "score": float(sims[idx]),
                "slug": meta.get("slug"),
                "field": meta.get("field"),
                "text": self.texts[idx],
                "source_url": meta.get("source_url"),
            })
        return results



