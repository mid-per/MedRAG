import json
import pickle
from pathlib import Path
from collections import defaultdict

BASE_DIR = Path("app_meta")
CACHE_PATH = BASE_DIR / "index" / "parent_summary_cache.json"
META_PATH = BASE_DIR / "index" / "parent_summary_meta.pkl"
BOOKS_DIR = BASE_DIR / "Books"

# Load cache
with open(CACHE_PATH, "r", encoding="utf-8") as f:
    cache = json.load(f)

print(f"Loaded {len(cache)} parent summaries")

# Build node_id -> title mapping from all structure files
title_map = {}  # "book_number.node_id" -> title

for book_dir in sorted(BOOKS_DIR.iterdir()):
    if not book_dir.is_dir():
        continue
    # Find structure file
    struct_files = list(book_dir.glob("*_structure.json"))
    if not struct_files:
        continue
    
    # Get book number from folder name (Book1, Book2, etc.)
    book_num = book_dir.name.replace("Book", "")
    
    with open(struct_files[0], "r", encoding="utf-8") as f:
        structure = json.load(f)
    
    for node in structure:
        raw_id = node.get("node_id", "")
        title = node.get("title", "")
        # Global node_id format is "book_number.raw_node_id"
        global_id = f"{book_num}.{raw_id}"
        title_map[global_id] = title

print(f"Built title map with {len(title_map)} entries")

# Add titles to cache
matched = 0
for parent_id, entry in cache.items():
    if parent_id in title_map:
        entry["title"] = title_map[parent_id]
        matched += 1
    else:
        entry["title"] = entry.get("title", "")

print(f"Matched {matched}/{len(cache)} parent nodes with titles")

# Save updated cache
with open(CACHE_PATH, "w", encoding="utf-8") as f:
    json.dump(cache, f, ensure_ascii=False, indent=2)

print("Cache updated")

# Update parent_summary_meta.pkl too
with open(META_PATH, "rb") as f:
    meta = pickle.load(f)

for entry in meta:
    nid = entry.get("node_id", "")
    if nid in title_map:
        entry["title"] = title_map[nid]
    elif nid in cache:
        entry["title"] = cache[nid].get("title", "")

with open(META_PATH, "wb") as f:
    pickle.dump(meta, f)

print(f"Meta pkl updated ({len(meta)} entries)")