import os
from typing import Optional

# Try to import streamlit for secrets (when running on Streamlit Cloud)
try:
    import streamlit as st
    _STREAMLIT_AVAILABLE = True
except ImportError:
    _STREAMLIT_AVAILABLE = False

# Try to load from .env for local development
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

def get_google_api_key() -> Optional[str]:
    """
    Get Google API key from:
    1. Streamlit secrets (if running on Streamlit Cloud)
    2. Environment variables (.env file or system env)
    """
    # Priority 1: Streamlit secrets (for deployment)
    if _STREAMLIT_AVAILABLE:
        try:
            if hasattr(st, 'secrets') and 'GOOGLE_API_KEY' in st.secrets:
                return st.secrets['GOOGLE_API_KEY']
        except Exception:
            pass  # Not running in Streamlit or secrets not configured
    
    # Priority 2: Environment variables (for local development)
    return os.getenv("GOOGLE_API_KEY") or os.getenv("GOOGLE_AI_API_KEY")

GOOGLE_API_KEY: Optional[str] = get_google_api_key()

DATA_JSON_DIR = os.path.join("data", "json")
INDEX_DIR = os.path.join("data", "index")


