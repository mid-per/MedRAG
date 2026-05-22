import json
import pickle
import numpy as np
import faiss
from pathlib import Path
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

BASE_DIR = Path(__file__).resolve().parent
CACHE_PATH = BASE_DIR / "index" / "parent_summary_cache.json"
OUTPUT_FAISS = BASE_DIR / "index" / "parent_summary.faiss"
OUTPUT_META = BASE_DIR / "index" / "parent_summary_meta.pkl"

def main():
    print("Loading parent summary cache...")
    with open(CACHE_PATH, "r", encoding="utf-8") as f:
        cache = json.load(f)
    print(f"Loaded {len(cache)} parent summaries")

    model = SentenceTransformer("BAAI/bge-large-en-v1.5", device="cuda")

    BGE_PREFIX = "Represent this sentence for searching relevant passages: "

    parent_ids = list(cache.keys())
    texts = [BGE_PREFIX + cache[pid]["summary"] for pid in parent_ids]
    meta = [{"node_id": pid, "book": cache[pid]["book"], "summary": cache[pid]["summary"]} 
            for pid in parent_ids]

    print(f"Embedding {len(texts)} parent summaries...")
    embeddings = model.encode(
        texts,
        normalize_embeddings=True,
        batch_size=64,
        show_progress_bar=True
    ).astype("float32")

    print(f"Embedding shape: {embeddings.shape}")

    dimension = embeddings.shape[1]
    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings)
    print(f"Parent FAISS index size: {index.ntotal}")

    faiss.write_index(index, str(OUTPUT_FAISS))
    with open(OUTPUT_META, "wb") as f:
        pickle.dump(meta, f)

    print(f"Saved to {OUTPUT_FAISS}")
    print(f"Saved to {OUTPUT_META}")

    print("\nSample entries:")
    for i in range(3):
        print(f"  {meta[i]['node_id']} — {meta[i]['book']}: {meta[i]['summary'][:80]}")

if __name__ == "__main__":
    main()