import uvicorn
import logging
from datetime import datetime
from fastapi import FastAPI, HTTPException, Query
from typing import Optional

from .json_loader import extract_field, get_source_and_date
from .models import Answer, SearchResponse
from .vector_search import LocalVectorIndex
from .llm_google import parse_intent_with_gemini, llm_available
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger(__name__)

app = FastAPI(title="MF Facts-only FAQ Assistant")
index = LocalVectorIndex()

# Configure logging
logging.basicConfig(level=logging.INFO)


def is_advice_question(query: str) -> bool:
    """
    Detect if a query is asking for investment advice or recommendations.
    Returns True if the query appears to be seeking advice.
    """
    if not query:
        return False
    
    query_lower = query.lower().strip()
    
    # Keyword-based detection for common advice patterns
    advice_keywords = [
        "should i", "should you", "should we",
        "what should", "what would you",
        "is it good to", "is it worth", "is it better",
        "recommend", "recommendation", "suggest",
        "advice", "what do you think",
        "buy or sell", "should i buy", "should i sell",
        "should i invest", "should i purchase",
        "is it a good investment", "is it worth investing",
        "which is better", "which one should",
        "tell me what to", "what would you do",
        "do you think i should", "do you recommend",
        "opinion", "your opinion", "what's your opinion",
        "portfolio advice", "investment advice",
    ]
    
    # Check for advice keywords
    for keyword in advice_keywords:
        if keyword in query_lower:
            return True
    
    # Use LLM for more nuanced detection if available
    from .llm_google import _ensure_client
    model = _ensure_client()
    if model:
        try:
            prompt = f"""Determine if the following question is asking for investment advice, recommendations, or opinions about whether to buy/sell/invest.

Question: "{query}"

Answer with ONLY "yes" or "no" - nothing else.

A question is asking for advice if it:
- Asks "should I" or "should you"
- Asks for recommendations or suggestions
- Asks for opinions on whether to invest/buy/sell
- Asks "is it good/worth it" in the context of investing
- Asks "which is better" for investment decisions

A question is NOT asking for advice if it:
- Asks for factual information (expense ratio, exit load, minimum SIP, etc.)
- Asks "what is" or "how to" for factual procedures
- Asks about fund details, holdings, or objective
- Asks about lock-in periods, charges, or other factual data"""
            resp = model.generate_content(prompt)
            response_text = resp.text.strip().lower() if resp.text else ""
            if "yes" in response_text:
                logger.info(f"LLM detected advice question: {query}")
                return True
        except Exception as e:
            logger.warning(f"LLM advice detection failed, using keyword fallback: {e}")
    
    return False


def normalize_field_name(field: Optional[str], query: Optional[str] = None) -> Optional[str]:
    """Normalize field names from common variations."""
    if not field:
        return None
    field_lower = field.lower()
    
    # Direct mappings
    field_map = {
        "expense_ratio": ["expense_ratio", "ter", "expense ratio", "total expense ratio"],
        "exit_load": ["exit_load", "exit load", "redemption charge"],
        "minimum_sip": ["minimum_sip", "min_sip", "minimum sip", "sip amount", "monthly investment"],
        "minimum_lumpsum": ["minimum_lumpsum", "min_lumpsum", "minimum lumpsum", "lump sum", "one time investment"],
        "lock_in_period": ["lock_in_period", "lock_in", "lock-in", "lock period"],
        "risk": ["risk", "riskometer", "risk level"],
        "benchmark": ["benchmark", "index"],
        "nav": ["nav", "net asset value", "price"],
        "aum": ["aum", "assets under management", "fund size"],
        "faq": ["faq", "question", "answer"],
    }
    
    for canonical, variations in field_map.items():
        if field_lower in variations:
            return canonical
    
    # If query provided and field is ambiguous, try to infer
    if query and field_lower in ["minimum investment", "minimum", "min investment"]:
        query_lower = query.lower()
        if "sip" in query_lower or "monthly" in query_lower:
            return "minimum_sip"
        elif "lumpsum" in query_lower or "lump sum" in query_lower or "one time" in query_lower:
            return "minimum_lumpsum"
        # Default to SIP if ambiguous
        return "minimum_sip"
    
    return field

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5510", "http://localhost:5510"],
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok", "index": index.available(), "llm": llm_available()}


@app.get("/search", response_model=SearchResponse)
def search(q: str = Query(..., description="Free-form query"), k: int = 5):
    results = index.query(q, k=k)
    return {"results": results}


@app.get("/answer", response_model=Answer)
def answer(
    slug: Optional[str] = Query(None),
    field: Optional[str] = Query(None),
    q: Optional[str] = Query(None, description="Free-form question if slug/field not provided"),
):
    # Guardrail: Check if query is asking for investment advice
    query_to_check = q or ""
    if query_to_check and is_advice_question(query_to_check):
        logger.info(f"Refusing advice question: {query_to_check}")
        # Return polite refusal with educational link
        educational_link = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=1&smid=1"
        refusal_message = (
            "I provide only factual information about mutual fund schemes, not investment advice. "
            "For investment decisions, please consult a registered investment advisor or financial planner. "
            "You can learn more about mutual fund investing from SEBI's investor education resources."
        )
        
        # Use a default scheme for the source URL if we can't determine one
        default_slug = "bandhan-large-cap-growth--D207-GR"
        src_date = get_source_and_date(default_slug)
        if src_date:
            source_url, last_updated = src_date
        else:
            source_url = educational_link
            last_updated = datetime.now().strftime("%Y-%m-%d")
        
        return Answer(
            answer=refusal_message,
            source_url=educational_link,
            last_updated=last_updated,
            slug=None,
            field="advice_refusal",
            confidence=None,
        )
    
    resolved_slug = slug
    resolved_field = field

    if not resolved_slug or not resolved_field:
        # Try LLM intent parsing first if free-form q provided
        if q:
            logger.info(f"Attempting LLM intent parsing for query: {q}")
            parsed = parse_intent_with_gemini(q)
            if parsed:
                p_slug, p_field = parsed
                logger.info(f"LLM parsed: slug={p_slug}, field={p_field}")
                resolved_slug = resolved_slug or p_slug
                resolved_field = resolved_field or p_field
            else:
                logger.info("LLM parsing returned None, falling back to vector search")
        # Fallback to vector search to infer slug+field
        if (not resolved_slug or not resolved_field) and q:
            logger.info(f"Using vector search fallback for query: {q}")
            hits = index.query(q, k=1)
            if hits:
                hit = hits[0]
                logger.info(f"Vector search result: slug={hit.get('slug')}, field={hit.get('field')}, score={hit.get('score')}")
                resolved_slug = resolved_slug or hit.get("slug")
                resolved_field = resolved_field or hit.get("field")
    
    # Normalize field name
    if resolved_field:
        resolved_field = normalize_field_name(resolved_field, query=q)

    # Heuristic routing for ELSS questions: prefer ELSS scheme for lock-in queries
    if q:
        q_lower = q.lower()
        if "elss" in q_lower and (resolved_field is None or resolved_field in {"lock_in", "lock_in_period"}):
            resolved_field = "lock_in_period"
            # Known ELSS slug in our dataset
            resolved_slug = "bandhan-elss-tax-saver-growth--D223-GR"

    if not resolved_slug or not resolved_field:
        raise HTTPException(status_code=400, detail="Provide slug and field, or a question 'q' I can interpret.")

    # Pass query to extract_field for FAQ matching
    value = extract_field(resolved_slug, resolved_field, query=q)
    
    # If field value is None, try to find it in FAQs first
    if value is None and resolved_field != "faq":
        logger.info(f"Field '{resolved_field}' not found, trying FAQ search")
        faq_value = extract_field(resolved_slug, "faq", query=q)
        if faq_value:
            value = faq_value
            resolved_field = "faq"
    
    # If still None, generate a polite response using LLM
    if value is None:
        logger.info(f"Field '{resolved_field}' not available for slug '{resolved_slug}', generating LLM response")
        from .llm_google import _ensure_client
        model = _ensure_client()
        if model and q:
            try:
                scheme_name = resolved_slug.replace("--", " ").replace("-", " ").title() if resolved_slug else "the requested scheme"
                prompt = f"""The user asked: "{q}"
                
The expense ratio (TER) data for {scheme_name} is not currently available in our database. 

Provide a brief, factual response (2-3 sentences max) that:
1. Acknowledges the question
2. States that the expense ratio data is not available in our current database
3. Suggests checking the official scheme page or factsheet for this information
4. Does NOT make up any numbers or facts

Be polite and helpful. Do not apologize excessively."""
                resp = model.generate_content(prompt)
                text = resp.text.strip() if resp.text else f"The expense ratio data for {scheme_name} is not currently available in our database. Please check the official scheme page or factsheet for this information."
            except Exception as e:
                logger.error(f"LLM error generating response: {e}")
                scheme_name = resolved_slug.replace("--", " ").replace("-", " ").title() if resolved_slug else "the requested scheme"
                text = f"The expense ratio data for {scheme_name} is not currently available in our database. Please check the official scheme page or factsheet for this information."
        else:
            scheme_name = resolved_slug.replace("--", " ").replace("-", " ").title() if resolved_slug else "the requested scheme"
            text = f"The expense ratio data for {scheme_name} is not currently available in our database. Please check the official scheme page or factsheet for this information."
        
        # Get source URL for the response
        src_date = get_source_and_date(resolved_slug)
        if not src_date:
            raise HTTPException(status_code=404, detail=f"Slug '{resolved_slug}' not found.")
        source_url, last_updated = src_date
        
        return Answer(
            answer=text,
            source_url=source_url,
            last_updated=last_updated,
            slug=resolved_slug,
            field=resolved_field,
            confidence=None,
        )

    src_date = get_source_and_date(resolved_slug)
    if not src_date:
        raise HTTPException(status_code=404, detail=f"Slug '{resolved_slug}' not found.")
    source_url, last_updated = src_date

    # Format answer more naturally
    if resolved_field == "faq":
        # For FAQs, the answer is already complete
        text = value
    else:
        # For other fields, format as natural sentence
        field_label = resolved_field.replace('_', ' ').title()
        text = f"{field_label}: {value}."

    return Answer(
        answer=text,
        source_url=source_url,
        last_updated=last_updated,
        slug=resolved_slug,
        field=resolved_field,
        confidence=None,
    )


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)


