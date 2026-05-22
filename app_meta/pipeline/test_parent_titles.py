import json
import pickle
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_PATH = BASE_DIR / "index" / "parent_summary_cache.json"
META_PATH = BASE_DIR / "index" / "parent_summary_meta.pkl"

# Check cache
with open(CACHE_PATH, "r", encoding="utf-8") as f:
    cache = json.load(f)

print("=== CACHE SAMPLE ===")
for i, (pid, entry) in enumerate(cache.items()):
    print(f"  {pid}: book={entry['book']} | title={entry.get('title','MISSING')} | summary={entry['summary'][:60]}...")
    if i >= 4:
        break

# Check meta pkl
with open(META_PATH, "rb") as f:
    meta = pickle.load(f)

print("\n=== META PKL SAMPLE ===")
for entry in meta[:5]:
    print(f"  {entry['node_id']}: book={entry['book']} | title={entry.get('title','MISSING')}")

# Check parent expander
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from parent_expander import ParentExpander

expander = ParentExpander()
sample = list(cache.keys())[:3]

print("\n=== PARENT EXPANDER TEST ===")
# Simulate retrieved chunks
fake_retrieved = []
for pid in sample:
    fake_retrieved.append({
        "score": 0.90,
        "metadata": {"parent_id": pid, "book": cache[pid]["book"]},
        "text": "test"
    })

results = expander.expand(fake_retrieved, min_score=0.85)
for r in results:
    print(f"  node={r['node_id']} | book={r['book']} | title={r.get('title','MISSING')} | summary={r['summary'][:60]}...")