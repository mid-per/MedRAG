import json
from pathlib import Path


class ParentExpander:
    def __init__(self, cache_path: str = None):
        if cache_path is None:
            cache_path = str(
                Path(__file__).resolve().parent.parent / "index" / "parent_summary_cache.json"
            )

        with open(cache_path, "r", encoding="utf-8") as f:
            self.cache = json.load(f)

        print(f"ParentExpander loaded {len(self.cache)} summaries")

    def expand(self, retrieved: list, min_score: float = 0.80) -> list:
        """
        For each retrieved chunk above min_score,
        look up its parent_id in the cache and return summaries.
        Returns list of dicts with summary, book, node_id.
        """
        parent_summaries = []
        seen_parents = set()

        for r in retrieved:
            if r["score"] < min_score:
                continue

            meta = r["metadata"]
            parent_id = meta.get("parent_id")

            if not parent_id or parent_id in seen_parents:
                continue

            seen_parents.add(parent_id)

            if parent_id in self.cache:
                cached = self.cache[parent_id]
                parent_summaries.append({
                    "node_id": parent_id,
                    "book": cached["book"],
                    "title": cached.get("title", ""),
                    "summary": cached["summary"]
                })

        return parent_summaries