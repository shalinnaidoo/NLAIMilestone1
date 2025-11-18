"""
Streamlit app for Mutual Fund FAQ Assistant
Deploy this to Streamlit Cloud for public access.
"""
import streamlit as st
import sys
import os

# Add app directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.json_loader import extract_field, get_source_and_date
from app.vector_search import LocalVectorIndex
from app.llm_google import parse_intent_with_gemini, llm_available
from app.main import is_advice_question, normalize_field_name

# Page config
st.set_page_config(
    page_title="Facts-Only MF FAQ Assistant",
    page_icon="📊",
    layout="centered",
    initial_sidebar_state="collapsed"
)

# Initialize vector index
@st.cache_resource
def get_index():
    return LocalVectorIndex()

index = get_index()

# Custom CSS
st.markdown("""
<style>
    .main {
        max-width: 800px;
        padding: 2rem;
    }
    .stButton>button {
        width: 100%;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        color: white;
        font-weight: 600;
        border: none;
        border-radius: 8px;
        padding: 0.75rem 1.5rem;
    }
    .stButton>button:hover {
        background: linear-gradient(90deg, #764ba2 0%, #667eea 100%);
    }
    .warning-box {
        background-color: #fff3cd;
        border: 1px solid #ffc107;
        border-radius: 8px;
        padding: 1rem;
        margin: 1rem 0;
    }
    .answer-box {
        background-color: #f8f9fa;
        border-left: 4px solid #667eea;
        border-radius: 4px;
        padding: 1.5rem;
        margin: 1rem 0;
    }
    .error-box {
        background-color: #f8d7da;
        border-left: 4px solid #dc3545;
        border-radius: 4px;
        padding: 1.5rem;
        margin: 1rem 0;
    }
</style>
""", unsafe_allow_html=True)

# Header
st.title("📊 Facts-Only MF FAQ Assistant")
st.markdown("Ask factual questions about mutual fund schemes")

# Warning notice
st.markdown("""
<div class="warning-box">
    <strong>⚠️ Facts-only. No investment advice.</strong><br>
    This assistant provides factual information from verified AMC, SEBI, and AMFI sources. 
    It does not provide investment advice or recommendations.
</div>
""", unsafe_allow_html=True)

# Example questions
st.markdown("### Example Questions:")
example_questions = [
    "What is the minimum SIP amount for Bandhan Flexi Cap Growth Direct Plan?",
    "What is the lock-in period for ELSS schemes?",
    "What is the exit load for Bandhan Large Cap Growth Direct Plan?",
]

cols = st.columns(len(example_questions))
for i, question in enumerate(example_questions):
    with cols[i]:
        if st.button(question, key=f"example_{i}", use_container_width=True):
            st.session_state['query'] = question
            st.rerun()

# Query input
st.markdown("---")
query = st.text_input(
    "Ask a factual question about mutual funds",
    value=st.session_state.get('query', ''),
    placeholder="e.g., What is the exit load for Bandhan Large Cap?",
    key="query_input"
)

# Process query
if query:
    with st.spinner("Processing your question..."):
        # Check if it's an advice question
        if is_advice_question(query):
            st.markdown("""
            <div class="error-box">
                <strong>I provide only factual information about mutual fund schemes, not investment advice.</strong><br><br>
                For investment decisions, please consult a registered investment advisor or financial planner.<br>
                You can learn more about mutual fund investing from <a href="https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=1&ssid=1&smid=1" target="_blank">SEBI's investor education resources</a>.
            </div>
            """, unsafe_allow_html=True)
        else:
            # Parse intent
            resolved_slug = None
            resolved_field = None
            
            # Try LLM intent parsing
            parsed = parse_intent_with_gemini(query)
            if parsed:
                p_slug, p_field = parsed
                resolved_slug = p_slug
                resolved_field = p_field
            
            # Fallback to vector search
            if not resolved_slug or not resolved_field:
                hits = index.query(query, k=1)
                if hits:
                    hit = hits[0]
                    resolved_slug = resolved_slug or hit.get("slug")
                    resolved_field = resolved_field or hit.get("field")
            
            # Normalize field name
            if resolved_field:
                resolved_field = normalize_field_name(resolved_field, query=query)
            
            # Heuristic routing for ELSS questions
            if query.lower() and "elss" in query.lower() and (resolved_field is None or resolved_field in {"lock_in", "lock_in_period"}):
                resolved_field = "lock_in_period"
                resolved_slug = "bandhan-elss-tax-saver-growth--D223-GR"
            
            if resolved_slug and resolved_field:
                # Extract field value
                value = extract_field(resolved_slug, resolved_field, query=query)
                
                # Try FAQ search if field not found
                if value is None and resolved_field != "faq":
                    faq_value = extract_field(resolved_slug, "faq", query=query)
                    if faq_value:
                        value = faq_value
                        resolved_field = "faq"
                
                if value:
                    # Get source URL
                    src_date = get_source_and_date(resolved_slug)
                    if src_date:
                        source_url, last_updated = src_date
                        
                        # Format answer
                        if resolved_field == "faq":
                            text = value
                        else:
                            field_label = resolved_field.replace('_', ' ').title()
                            text = f"{field_label}: {value}."
                        
                        # Display answer
                        st.markdown(f"""
                        <div class="answer-box">
                            <p>{text}</p>
                            <hr style="margin: 1rem 0;">
                            <p style="font-size: 0.9rem; color: #666;">
                                <a href="{source_url}" target="_blank" style="color: #667eea; text-decoration: none;">📎 Source</a>
                                <span style="margin: 0 0.5rem;">•</span>
                                <span>Last updated from sources: {last_updated}</span>
                            </p>
                        </div>
                        """, unsafe_allow_html=True)
                    else:
                        st.error(f"Source information not found for scheme '{resolved_slug}'.")
                else:
                    st.warning(f"Information not found for '{resolved_field}' in scheme '{resolved_slug}'. Please try rephrasing your question.")
            else:
                st.warning("I couldn't understand your question. Please try asking about specific facts like expense ratio, exit load, minimum SIP, lock-in period, etc.")

# Sidebar info
with st.sidebar:
    st.header("ℹ️ About")
    st.markdown("""
    This assistant provides factual information about mutual fund schemes from Bandhan Mutual Fund.
    
    **Available Schemes:**
    - Bandhan Large Cap Growth Direct Plan
    - Bandhan Flexi Cap Growth Direct Plan
    - Bandhan ELSS Tax Saver Growth Direct Plan
    
    **What you can ask:**
    - Expense ratio / TER
    - Exit load / redemption charges
    - Minimum SIP / lumpsum amounts
    - Lock-in period
    - Risk level / riskometer
    - Benchmark index
    - Fund objective
    - Top holdings
    - And more factual queries
    """)
    
    # System status
    st.markdown("---")
    st.markdown("### System Status")
    index_status = "✅ Available" if index.available() else "❌ Not Available"
    llm_status = "✅ Available" if llm_available() else "❌ Not Available"
    st.markdown(f"**Vector Index:** {index_status}")
    st.markdown(f"**LLM:** {llm_status}")

# Footer
st.markdown("---")
st.markdown(
    "<div style='text-align: center; color: #666; font-size: 0.9rem;'>"
    "Facts-only. No investment advice. | "
    "Data sourced from official Kuvera pages"
    "</div>",
    unsafe_allow_html=True
)

