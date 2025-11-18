# Mutual Fund FAQ Scraper (Kuvera) — Option 1: Precompute & Store

This prototype fetches a Kuvera mutual fund scheme page and extracts structured facts for a facts-only FAQ assistant. It stores a normalized JSON record with the source URL, fetch metadata, and a content hash. Raw HTML is also saved for auditing.

## Features
- Fetches HTML with polite headers and basic retries
- Extracts:
  - Fund name, NAV, AUM, TER (expense ratio), risk, benchmark (if present)
  - Minimum SIP, minimum lumpsum, additional lumpsum, portfolio turnover
  - Lock-in (if any), exit load terms
  - Fund objective
  - Fund manager names
  - Top holdings (name + weight %)
  - Top industry exposure (sector + weight %)
  - FAQs (Q/A pairs)
- Validation hooks for known expected values
- Saves:
  - `data/json/<slug>.json` — normalized JSON
  - `data/raw/<slug>.html` — raw HTML snapshot

## Install
```bash
python -m venv .venv
./.venv/Scripts/pip install -r requirements.txt
```

## Run
```bash
./.venv/Scripts/python scripts/scrape_kuvera.py https://kuvera.in/mutual-funds/fund/bandhan-large-cap-growth--D207-GR --slug bandhan-large-cap-growth--D207-GR
```

Optional validation (values may change over time; adjust as needed):
```bash
./.venv/Scripts/python scripts/scrape_kuvera.py https://kuvera.in/mutual-funds/fund/bandhan-large-cap-growth--D207-GR --slug bandhan-large-cap-growth--D207-GR ^
  --expect-name "Bandhan Large Cap Growth Direct Plan" ^
  --expect-nav "₹92.1580" ^
  --expect-aum "2,017 Cr" ^
  --expect-risk "Very High Risk"
```

Outputs will be written under `data/json/` and `data/raw/`.

## Notes
- This scraper targets the given Kuvera page layout. Minor changes to the page could require selector updates.
- Always respect site terms and robots.txt. This prototype fetches a single public page on demand.
- For a full pipeline, schedule precompute runs, deduplicate with `content_hash`, and re-parse only when content changes.

## Architecture (facts-only chatbot with precomputed data)

### Overview
Build a fast, reproducible Q&A assistant that answers factual questions about selected mutual fund schemes using only precomputed, public sources (Kuvera pages here). Each answer must include a single citation link and a “Last updated from sources:” timestamp. No advice.

### Components
- Data ingestion (precompute)
  - Source: Kuvera scheme pages (public, allowed per ToS/robots).
  - Scraper: `scripts/scrape_kuvera.py` fetches and parses required fields plus FAQs.
  - Storage:
    - Raw HTML snapshot: `data/raw/<slug>.html`
    - Normalized JSON: `data/json/<slug>.json`, includes:
      - `source_url`, `fetched_at`, `content_hash`
      - `scheme` facts (name, nav, aum, expense_ratio/TER, risk, benchmark)
      - `other_information` (min SIP/lumpsum, additional lumpsum, portfolio turnover, lock-in, exit load)
      - `fund_objective`, `fund_managers`, `top_holdings`, `top_industry_exposure`, `faqs`
- Indexing and lookup
  - For a minimal prototype, direct JSON lookup by scheme slug and field name is sufficient.
  - Optional: Build a small vector index (e.g., FAISS) over concise “fact chunks” to support fuzzy queries (“exit load?”, “lock-in?”). Store chunk metadata with `url`, `as_of`, `content_hash`.
- Answering service (API)
  - Intent parsing: extract scheme and fact type (expense ratio, exit load, min SIP, lock-in, riskometer, benchmark, statements/how-to, top holdings).
  - Retrieval:
    - Primary: direct field lookup from normalized JSON by slug and field.
    - Secondary: if free-form question, retrieve via embeddings and map back to the canonical field + its source URL.
  - Formatting:
    - ≤3 sentences, strictly factual, include exactly one clear source link (the stored `source_url`).
    - Add “Last updated from sources: <YYYY-MM-DD>” using `fetched_at` (date portion) or a per-field `as_of` if available.
  - Guardrails:
    - Refuse advice/portfolio questions (“Should I buy/sell?”) with a short, neutral message plus an educational link.
    - Reject PII requests. Do not accept/store PAN, Aadhaar, OTPs, account numbers, emails, phone numbers.
- Tiny UI
  - A simple page with: title, 2–3 sample questions, note “Facts-only. No investment advice.”
  - Answer card: concise text + single citation link + “Last updated …”.
  - Optional debug toggle (admin) to show `fetched_at`, `content_hash`.

### Data flow
1) Precompute (scheduled or on demand for each scheme):
   - Fetch page → Save raw HTML → Parse → Validate (optional expectations) → Save normalized JSON.
2) Index:
   - Build/update a lightweight lookup or embeddings index only if `content_hash` changed.
3) Serve:
   - Parse user query → Determine scheme + field → Load from JSON (or embeddings fallback) → Render template with single source link and timestamp.

### Suggested data model (per scheme JSON)
```json
{
  "source_url": "https://kuvera.in/mutual-funds/fund/<slug>",
  "fetched_at": "2025-11-16T10:00:00Z",
  "content_hash": "<sha256>",
  "scheme": {
    "name": "Bandhan Large Cap Growth Direct Plan",
    "nav": "₹92.1580",
    "aum": "2,017 Cr",
    "expense_ratio": "0.87%",
    "risk": "Very High Risk",
    "benchmark": "NIFTY 50 TRI"
  },
  "other_information": {
    "minimum_sip": "₹100",
    "minimum_lumpsum": "₹1,000",
    "additional_lumpsum": "₹1,000",
    "portfolio_turnover": "90%",
    "lock_in_period": "-",
    "exit_load": "• 0.5% for redemption within 30 days"
  },
  "fund_objective": "…",
  "fund_managers": ["…"],
  "top_holdings": [{"name":"…","weight":"…"}],
  "top_industry_exposure": [{"sector":"…","weight":"…"}],
  "faqs": [{"question":"…","answer":"…"}]
}
```

### APIs (prototype)
- GET `/answer?slug=<scheme-slug>&field=<expense_ratio|exit_load|min_sip|lock_in|risk|benchmark|top_holdings|…>`
  - Returns: `{ answer, source_url, last_updated }` built from JSON.
- GET `/search?q=<free-form>`
  - Optional: embedding-based retrieval to map to `(slug, field)` then use the canonical JSON field and source URL.

### Guardrails and compliance
- Sources: only public Kuvera pages for the selected schemes in this prototype.
- No screenshots or private app content; no third-party blogs as sources for facts.
- No PII acceptance or storage; pattern-filter input; refuse sensitive requests.
- No performance/returns claims beyond quoting official text; if asked, link to official factsheets.

### Deployment
- Minimal: run as a small FastAPI/Express service that reads JSON files from `data/json/`.
- Precompute job: a scheduled task (e.g., daily) to re-scrape each scheme and update JSON only when `content_hash` changes.
- Observability:
  - Log scrape successes/failures and changes in `content_hash`.
  - Alert when required fields are missing or extraction fails.

### Extending beyond Kuvera
- Add additional official sources (AMC, AMFI, SEBI). For each source:
  - Store source URL and per-field `as_of` dates; prefer AMC documents when conflicts arise.
  - Version facts by `content_hash` to audit changes over time.

## Vector database (optional now, recommended for future-proofing)
This repo includes a local vector index path using sentence-transformers + NumPy (saved to `data/index/`). Use it to enable fuzzy Q&A while still resolving answers from canonical JSON fields (to keep citations clean and deterministic).

### Install extras
```bash
./.venv/Scripts/pip install -r requirements.txt
```

### Build the index
```bash
./.venv/Scripts/python scripts/build_index.py
```
This will:
- Read all `data/json/*.json`
- Generate concise fact chunks (expense ratio, exit load, min SIP/lumpsum, lock-in, risk, benchmark, objective, top holdings, industry exposure, FAQs)
- Create a local index under `data/index/`:
  - `embeddings.npz` (vectors + ids) and `metadata.json` (texts + metadata)
  - Metadata includes: `slug`, `field`, `source_url`, `fetched_at`, `content_hash`

### Retrieval pattern (recommended)
- If the user asks a known field for a known scheme → direct JSON lookup.
- Else → query `mf_facts` → take top hit → map to `(slug, field)` → load canonical JSON and answer using the stored field value with the `source_url`.

### Switching to Pinecone
- Replace the local index write in `scripts/build_index.py` with Pinecone upserts.
- Keep the same chunking and metadata; use ids like `<slug>:<field>:<hash>`.
- Store only minimal text per chunk to avoid bloating the index; rely on JSON as source of truth for rendering answers.

### Quick query test
```bash
./.venv/Scripts/python scripts/query_index.py "What is the exit load for Bandhan Flexi Cap?"
```
Returns top matches with scores and metadata (`slug`, `field`).

## Backend API (FastAPI)

### Setup
```bash
./.venv/Scripts/pip install -r requirements.txt
set GOOGLE_API_KEY=your_google_ai_key_here   # Windows PowerShell: $env:GOOGLE_API_KEY="..."
```

### Run
```bash
./.venv/Scripts/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Endpoints
- `GET /health` → `{ "status": "ok", "index": true|false }`
- `GET /search?q=...&k=5` → vector search over fact chunks
- `GET /answer?slug=<scheme-slug>&field=<field>` → direct lookup
- `GET /answer?q=<free-form>` → uses Gemini 2.0 Flash to parse intent, then falls back to vector search if needed. Answers are rendered from the canonical JSON and include one citation and “Last updated …”

Notes:
- Fields supported: `expense_ratio, exit_load, minimum_sip, minimum_lumpsum, lock_in_period, risk, benchmark, nav, aum, fund_objective, top_holdings, industry_exposure`.
- If Gemini key is not set, intent parsing is skipped; vector search still works if you built the index.

## Frontend (minimal static UI)

### Files
- `frontend/index.html` (UI)
- `frontend/styles.css` (styles)
- `frontend/app.js` (calls backend `/answer`)

### Run (local)
1) Start backend:
```bash
./.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
2) Open `frontend/index.html` in a browser, or serve statically (recommended):
```bash
python -m http.server 5500 -d frontend
```
Visit `http://127.0.0.1:5500` and ask questions or use direct lookup.

The backend has CORS enabled for local development.

