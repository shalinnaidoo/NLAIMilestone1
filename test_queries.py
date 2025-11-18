"""Test script to verify LLM usage and query handling"""
import requests
import json
import time
import sys
import io

# Fix encoding for Windows console
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

BASE_URL = "http://127.0.0.1:8001"

# Test questions covering different scenarios
test_queries = [
    # Questions with explicit scheme names
    "What is the TER for the Flexi Cap scheme?",
    "Can you tell me the redemption charges for Bandhan Large Cap?",
    "What is the fund size of the ELSS tax saver?",
    
    # Questions with different phrasings
    "How long do I need to hold ELSS units?",
    "What are the top companies in the Large Cap fund portfolio?",
    "Explain the investment objective of Bandhan Flexi Cap Growth Direct Plan",
    
    # Questions requiring intent parsing
    "What's the minimum monthly investment for Flexi Cap?",
    "Tell me about the riskometer for Large Cap Growth",
    "What is the benchmark index for ELSS?",
    
    # Questions without explicit scheme names (should use context)
    "What is the minimum SIP amount?",
    "What is the exit load?",
    "What is the lock-in period?",
]

def test_query(query):
    """Test a single query and return results"""
    try:
        url = f"{BASE_URL}/answer?q={requests.utils.quote(query)}"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            return {
                "query": query,
                "status": "success",
                "answer": data.get("answer", "")[:100] + "..." if len(data.get("answer", "")) > 100 else data.get("answer", ""),
                "slug": data.get("slug"),
                "field": data.get("field"),
                "source_url": data.get("source_url"),
            }
        else:
            return {
                "query": query,
                "status": "error",
                "error": response.text[:200],
            }
    except Exception as e:
        return {
            "query": query,
            "status": "exception",
            "error": str(e)[:200],
        }

def main():
    print("=" * 80)
    print("Testing Backend Query Handling")
    print("=" * 80)
    
    # Check health first
    try:
        health = requests.get(f"{BASE_URL}/health", timeout=5).json()
        print(f"\nBackend Health: {json.dumps(health, indent=2)}")
        print(f"LLM Available: {health.get('llm', False)}")
        print(f"Vector Index Available: {health.get('index', False)}")
    except Exception as e:
        print(f"ERROR: Cannot connect to backend: {e}")
        return
    
    print("\n" + "=" * 80)
    print("Testing Queries")
    print("=" * 80)
    
    results = []
    for i, query in enumerate(test_queries, 1):
        print(f"\n[{i}/{len(test_queries)}] Testing: {query}")
        result = test_query(query)
        results.append(result)
        
        if result["status"] == "success":
            print(f"  [OK] Success")
            print(f"    Field: {result['field']}")
            print(f"    Slug: {result['slug']}")
            print(f"    Answer preview: {result['answer']}")
        else:
            print(f"  [FAIL] {result['status']}: {result.get('error', 'Unknown error')}")
        
        time.sleep(0.5)  # Small delay between requests
    
    # Summary
    print("\n" + "=" * 80)
    print("Summary")
    print("=" * 80)
    success_count = sum(1 for r in results if r["status"] == "success")
    error_count = sum(1 for r in results if r["status"] == "error")
    exception_count = sum(1 for r in results if r["status"] == "exception")
    
    print(f"Total queries: {len(test_queries)}")
    print(f"Successful: {success_count}")
    print(f"Errors: {error_count}")
    print(f"Exceptions: {exception_count}")
    
    # Field distribution
    if success_count > 0:
        fields = {}
        for r in results:
            if r["status"] == "success" and r.get("field"):
                field = r["field"]
                fields[field] = fields.get(field, 0) + 1
        
        print(f"\nField Distribution:")
        for field, count in sorted(fields.items(), key=lambda x: -x[1]):
            print(f"  {field}: {count}")

if __name__ == "__main__":
    main()

