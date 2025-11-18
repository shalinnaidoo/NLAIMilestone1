import glob
import json
import os
import re
from typing import Any, Dict, List, Tuple

import numpy as np
from sentence_transformers import SentenceTransformer


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def load_json_files(pattern: str) -> List[Tuple[str, Dict[str, Any]]]:
    files = glob.glob(pattern)
    items: List[Tuple[str, Dict[str, Any]]] = []
    for path in files:
        with open(path, "r", encoding="utf-8") as f:
            try:
                data = json.load(f)
                items.append((path, data))
            except Exception:
                continue
    return items


def to_fact_chunks(slug: str, data: Dict[str, Any]) -> List[Dict[str, Any]]:
    chunks: List[Dict[str, Any]] = []
    src = data.get("source_url")
    fetched_at = data.get("fetched_at")
    content_hash = data.get("content_hash")
    scheme = data.get("scheme", {})
    other = data.get("other_information", {})

    def add_chunk(text: str, field: str, extra: Dict[str, Any] = None):
        if not text:
            return
        meta = {
            "slug": slug,
            "field": field,
            "source_url": src,
            "fetched_at": fetched_at,
            "content_hash": content_hash,
        }
        if extra:
            meta.update(extra)
        chunks.append({
            "text": normalize_ws(text),
            "metadata": meta,
            "id": f"{slug}:{field}:{abs(hash(text))%10_000_000}",
        })

    # Core fields
    if scheme.get("name"):
        add_chunk(f"{scheme['name']} — NAV: {scheme.get('nav')}.", "nav")
    if scheme.get("aum"):
        add_chunk(f"AUM: {scheme['aum']}.", "aum")
    if scheme.get("expense_ratio"):
        add_chunk(f"Expense ratio (TER): {scheme['expense_ratio']}.", "expense_ratio")
    if scheme.get("risk"):
        add_chunk(f"Risk: {scheme['risk']}.", "risk")
    if scheme.get("benchmark"):
        add_chunk(f"Benchmark: {scheme['benchmark']}.", "benchmark")

    # Other information
    if other.get("minimum_sip"):
        add_chunk(f"Minimum SIP: {other['minimum_sip']}.", "minimum_sip")
    if other.get("minimum_lumpsum"):
        add_chunk(f"Minimum lumpsum: {other['minimum_lumpsum']}.", "minimum_lumpsum")
    if other.get("additional_lumpsum"):
        add_chunk(f"Additional lumpsum: {other['additional_lumpsum']}.", "additional_lumpsum")
    if other.get("portfolio_turnover"):
        add_chunk(f"Portfolio turnover: {other['portfolio_turnover']}.", "portfolio_turnover")
    if other.get("lock_in_period"):
        add_chunk(f"Lock-in period: {other['lock_in_period']}.", "lock_in_period")
    if other.get("exit_load"):
        add_chunk(f"Exit load: {other['exit_load']}.", "exit_load")

    # Objective
    if data.get("fund_objective"):
        add_chunk(f"Fund objective: {data['fund_objective']}", "fund_objective")

    # Managers
    managers = data.get("fund_managers") or []
    if managers:
        add_chunk("Fund managers: " + ", ".join(managers), "fund_managers")

    # Top holdings
    holdings = data.get("top_holdings") or []
    if holdings:
        top = "; ".join([f"{h.get('name')} {h.get('weight')}" for h in holdings if h.get("name") and h.get("weight")])
        if top:
            add_chunk(f"Top holdings: {top}.", "top_holdings")

    # Industry exposure
    exposure = data.get("top_industry_exposure") or []
    if exposure:
        top = "; ".join([f"{s.get('sector')} {s.get('weight')}" for s in exposure if s.get("sector") and s.get("weight")])
        if top:
            add_chunk(f"Top industry exposure: {top}.", "top_industry_exposure")

    # FAQs (include Q and A)
    faqs = data.get("faqs") or []
    for qa in faqs:
        q = qa.get("question")
        a = qa.get("answer")
        if q and a:
            add_chunk(f"Q: {q}\nA: {a}", "faq")

    return chunks


def main():
    # Choose embedding model (local by default). You can switch to API-based embeddings if desired.
    model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")

    class LocalEmbedder:
        def __call__(self, input: List[str]) -> List[List[float]]:
            return model.encode(input, normalize_embeddings=True).tolist()

    embedder = LocalEmbedder()

    items = load_json_files(os.path.join("data", "json", "*.json"))
    all_ids: List[str] = []
    all_texts: List[str] = []
    all_metas: List[Dict[str, Any]] = []

    for path, data in items:
        slug = os.path.splitext(os.path.basename(path))[0]
        chunks = to_fact_chunks(slug, data)
        for ch in chunks:
            all_ids.append(ch["id"])
            all_texts.append(ch["text"])
            all_metas.append(ch["metadata"])

    if not all_ids:
        print("No chunks to index.")
        return

    # Compute embeddings and write to disk (npz + metadata json)
    vectors = np.array(embedder(all_texts), dtype=np.float32)
    os.makedirs(os.path.join("data", "index"), exist_ok=True)
    np.savez(os.path.join("data", "index", "embeddings.npz"), vectors=vectors, ids=np.array(all_ids, dtype=object))
    with open(os.path.join("data", "index", "metadata.json"), "w", encoding="utf-8") as f:
        json.dump({"ids": all_ids, "texts": all_texts, "metas": all_metas}, f, ensure_ascii=False, indent=2)
    print(f"Indexed {len(all_ids)} chunks into data/index (embeddings.npz, metadata.json).")


if __name__ == "__main__":
    main()


