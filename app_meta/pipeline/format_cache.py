import json

INPUT = "app_meta/index/parent_summary_cache.json"
OUTPUT = "app_meta/index/parent_summary_cache.json"  # overwrite same file

with open(INPUT, "r", encoding="utf-8") as f:
    cache = json.load(f)

with open(OUTPUT, "w", encoding="utf-8") as f:
    json.dump(cache, f, ensure_ascii=False, indent=2)

print(f"Done. {len(cache)} entries formatted.")