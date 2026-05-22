import json
import pickle
import os
from openai import OpenAI
from pathlib import Path
from collections import defaultdict
from tqdm import tqdm
import time

CACHE_PATH = Path(__file__).resolve().parent.parent / "index" / "parent_summary_cache.json"
CHUNKS_PATH = Path(__file__).resolve().parent.parent / "index" / "medqa_meta_chunks.pkl"

client = OpenAI()  # reads OPENAI_API_KEY from environment


def summarize(text: str, book: str, retries: int = 3) -> str:
    for attempt in range(retries):
        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                max_tokens=400,
                messages=[
                    {
                        "role": "user",
                        "content": f"""Summarize this medical textbook section for use in medical reasoning.
Be specific and factual. Cover the key medical concepts, mechanisms, and clinical relevance.
Write 4-6 sentences that would help a non-medical person understand the topic.

Section from {book}:
{text[:4000]}

Summary:"""
                    }
                ],
                timeout=30
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            print(f"Attempt {attempt+1} failed: {e}")
            time.sleep(5 * (attempt + 1))
    return ""


def main():
    print("Loading chunks...")
    with open(CHUNKS_PATH, "rb") as f:
        chunks = pickle.load(f)
    print(f"Loaded {len(chunks)} chunks")

    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            cache = json.load(f)
        print(f"Existing cache: {len(cache)} entries")
    else:
        cache = {}

    parent_to_chunks = defaultdict(list)
    for chunk in chunks:
        meta = chunk["metadata"]
        parent_id = meta.get("parent_id")
        if parent_id:
            parent_to_chunks[parent_id].append(chunk)

    print(f"Total parent nodes: {len(parent_to_chunks)}")

    to_process = {
        pid: clist for pid, clist in parent_to_chunks.items()
        if pid not in cache
    }
    print(f"Nodes to summarize: {len(to_process)}")

    errors = 0
    for parent_id, chunk_list in tqdm(to_process.items()):
        try:
            book = chunk_list[0]["metadata"].get("book", "Unknown")
            combined = "\n\n".join([c["text"][:300] for c in chunk_list[:5]])
            summary = summarize(combined, book)
            if summary:
                cache[parent_id] = {"summary": summary, "book": book}
            time.sleep(0.5)  # add this — small delay between requests

            if len(cache) % 50 == 0:
                with open(CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
                print(f"Saved cache ({len(cache)} entries)")

        except Exception as e:
            print(f"Error on {parent_id}: {e}")
            errors += 1
            continue

    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)

    print(f"\nDone. {len(cache)} summaries cached. {errors} errors.")


if __name__ == "__main__":
    main()