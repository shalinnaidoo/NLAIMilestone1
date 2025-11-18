from typing import Optional, Tuple

import google.generativeai as genai

from .config import GOOGLE_API_KEY


def _ensure_client():
    if not GOOGLE_API_KEY:
        return None
    try:
        genai.configure(api_key=GOOGLE_API_KEY)
        return genai.GenerativeModel("gemini-2.0-flash")
    except Exception:
        return None


def llm_available() -> bool:
    """
    Returns True if a Google API key is present and a Gemini model can be constructed.
    """
    return _ensure_client() is not None


def parse_intent_with_gemini(query: str) -> Optional[Tuple[Optional[str], Optional[str]]]:
    """
    Use Gemini to map free-form question to (slug, field) when possible.
    Field options: expense_ratio, exit_load, minimum_sip, minimum_lumpsum, lock_in_period, risk, benchmark, nav, aum, faq.
    Return (slug, field) or (None, None) if not confident.
    """
    model = _ensure_client()
    if not model:
        return None
    
    # Available schemes
    available_schemes = [
        "bandhan-large-cap-growth--D207-GR",
        "bandhan-flexi-cap-growth--D203-GR",
        "bandhan-elss-tax-saver-growth--D223-GR"
    ]
    
    # Field mapping hints
    field_hints = {
        "expense_ratio": ["expense ratio", "ter", "total expense ratio", "charges"],
        "exit_load": ["exit load", "redemption charge", "exit fee"],
        "minimum_sip": ["minimum sip", "minimum investment sip", "sip amount", "minimum monthly"],
        "minimum_lumpsum": ["minimum lumpsum", "minimum investment", "one time investment", "lump sum"],
        "lock_in_period": ["lock in", "lock-in", "lock period", "lockin"],
        "risk": ["risk", "riskometer", "risk level", "risk category"],
        "benchmark": ["benchmark", "index"],
        "nav": ["nav", "net asset value", "price"],
        "aum": ["aum", "assets under management", "fund size"],
        "faq": ["how to", "what is", "can i", "explain", "tell me about"]
    }
    
    system = (
        f"You extract a mutual fund scheme slug and a field name from user questions.\n"
        f"Available schemes: {', '.join(available_schemes)}\n"
        f"Field options: expense_ratio, exit_load, minimum_sip, minimum_lumpsum, lock_in_period, risk, benchmark, nav, aum, faq.\n"
        f"Field mapping hints:\n"
        f"- expense_ratio: expense ratio, TER, charges\n"
        f"- exit_load: exit load, redemption charge\n"
        f"- minimum_sip: minimum SIP, SIP amount, monthly investment\n"
        f"- minimum_lumpsum: minimum lumpsum, one-time investment\n"
        f"- lock_in_period: lock-in, lock period\n"
        f"- risk: risk, riskometer, risk level\n"
        f"- benchmark: benchmark, index\n"
        f"- nav: NAV, net asset value, price\n"
        f"- aum: AUM, assets under management\n"
        f"- faq: general questions, how-to questions\n"
        f"Match scheme names from the query (e.g., 'Bandhan Large Cap' -> 'bandhan-large-cap-growth--D207-GR').\n"
        f"If the question asks about a general FAQ topic, use field 'faq'.\n"
        f"Output JSON: {{\"slug\": <string|null>, \"field\": <string|null>}}."
    )
    prompt = f"{system}\nQuestion: {query}"
    try:
        resp = model.generate_content(prompt)
        text = resp.text or ""
        # Very small parser: look for \"slug\": and \"field\":
        import json as _json
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            data = _json.loads(text[start:end])
            return data.get("slug"), data.get("field")
    except Exception:
        return None
    return None


