import json
import os
from typing import Any, Dict, Optional

from .config import DATA_JSON_DIR


KNOWN_FIELDS = {
    "expense_ratio": ("scheme", "expense_ratio"),
    "exit_load": ("other_information", "exit_load"),
    "min_sip": ("other_information", "minimum_sip"),
    "minimum_sip": ("other_information", "minimum_sip"),
    "min_lumpsum": ("other_information", "minimum_lumpsum"),
    "minimum_lumpsum": ("other_information", "minimum_lumpsum"),
    "lock_in": ("other_information", "lock_in_period"),
    "lock_in_period": ("other_information", "lock_in_period"),
    "risk": ("scheme", "risk"),
    "benchmark": ("scheme", "benchmark"),
    "nav": ("scheme", "nav"),
    "aum": ("scheme", "aum"),
    "objective": ("fund_objective",),
    "fund_objective": ("fund_objective",),
    "top_holdings": ("top_holdings",),
    "industry_exposure": ("top_industry_exposure",),
    "faq": None,  # Special handling for FAQs
}


def load_json(slug: str) -> Optional[Dict[str, Any]]:
    path = os.path.join(DATA_JSON_DIR, f"{slug}.json")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def extract_field(slug: str, field: str, query: Optional[str] = None) -> Optional[str]:
    data = load_json(slug)
    if not data:
        return None
    
    # Special handling for FAQ field - search FAQs for matching question
    if field == "faq":
        faqs = data.get("faqs") or []
        if not faqs:
            return None
        # If query provided, try to find best matching FAQ
        if query:
            query_lower = query.lower()
            # Simple keyword matching - find FAQ with most matching keywords
            best_match = None
            best_score = 0
            for qa in faqs:
                q = qa.get("question", "").lower()
                score = sum(1 for word in query_lower.split() if len(word) > 3 and word in q)
                if score > best_score:
                    best_score = score
                    best_match = qa
            if best_match:
                return best_match.get("answer")
        # Return first FAQ if no query
        if faqs:
            return faqs[0].get("answer")
        return None
    
    mapping = KNOWN_FIELDS.get(field)
    if not mapping:
        return None
    ref = data
    for key in mapping:
        if isinstance(ref, dict):
            ref = ref.get(key)
        else:
            ref = None
        if ref is None:
            break
    # Convert collections to concise lines
    if isinstance(ref, list):
        if field == "top_holdings":
            return "; ".join([f"{h.get('name')} {h.get('weight')}" for h in ref if h.get("name") and h.get("weight")])
        if field == "industry_exposure":
            return "; ".join([f"{s.get('sector')} {s.get('weight')}" for s in ref if s.get("sector") and s.get("weight")])
        return None
    if isinstance(ref, str):
        return ref
    return None


def get_source_and_date(slug: str) -> Optional[tuple[str, str]]:
    data = load_json(slug)
    if not data:
        return None
    url = data.get("source_url") or ""
    fetched_at = data.get("fetched_at") or ""
    date = fetched_at[:10] if fetched_at else ""
    return url, date



