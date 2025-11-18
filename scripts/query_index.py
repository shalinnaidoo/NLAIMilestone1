import json
import os
from typing import Any, Dict, List, Tuple

import numpy as np
from sentence_transformers import SentenceTransformer


def cosine_sim(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a_norm = a / (np.linalg.norm(a, axis=1, keepdims=True) + 1e-8)
    b_norm = b / (np.linalg.norm(b, axis=1, keepdims=True) + 1e-8)
    return a_norm @ b_norm.T


def load_index() -> Tuple[np.ndarray, List[str], List[str], List[Dict[str, Any]]]:
    emb = np.load(os.path.join("data", "index", "embeddings.npz"), allow_pickle=True)
    vectors: np.ndarray = emb["vectors"]
    ids: List[str] = emb["ids"].tolist()
    with open(os.path.join("data", "index", "metadata.json"), "r", encoding="utf-8") as f:
        meta = json.load(f)
    texts: List[str] = meta["texts"]
    metas: List[Dict[str, Any]] = meta["metas"]
    return vectors, ids, texts, metas


def search(query: str, k: int = 5) -> List[Dict[str, Any]]:
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    q_vec = model.encode([query])
    vectors, ids, texts, metas = load_index()
    sims = cosine_sim(vectors, q_vec).reshape(-1)
    top_idx = np.argsort(-sims)[:k]
    results: List[Dict[str, Any]] = []
    for idx in top_idx:
        results.append({
            "id": ids[idx],
            "text": texts[idx],
            "score": float(sims[idx]),
            "metadata": metas[idx],
        })
    return results


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "What is the exit load for Bandhan Large Cap?"
    for r in search(q, k=5):
        print(f"{r['score']:.3f} | {r['metadata'].get('slug')} | {r['metadata'].get('field')} | {r['text']}")



