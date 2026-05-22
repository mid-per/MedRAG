import os
import re
import json
import pickle
import numpy as np
import faiss
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

BOOKS_DIR = "app_meta/Books"
INDEX_DIR = "app_meta/index"
BATCH_SIZE = 64


# ── 1. Load one book ────────────────────────────────────────────────────────

def load_book(book_dir):
    """Return (book_name, chunks_text, structure) from a Book folder."""

    numbered_file = None
    structure_file = None

    for fname in os.listdir(book_dir):
        if fname.endswith("_numbered.txt"):
            numbered_file = os.path.join(book_dir, fname)
            book_name = fname.replace("_numbered.txt", "")
        elif fname.endswith("_structure.json"):
            structure_file = os.path.join(book_dir, fname)

    if not numbered_file or not structure_file:
        print(f"  [SKIP] Missing files in {book_dir}")
        return None, None, None

    # Parse numbered chunks  [0]\ntext\n\n[1]\ntext ...
    with open(numbered_file, "r", encoding="utf-8") as f:
        raw = f.read()

    chunks_text = {}
    for match in re.finditer(r'\[(\d+)\]\r?\n(.*?)(?=\r?\n\r?\n\[\d+\]|\Z)', raw, re.DOTALL):
        chunk_id = int(match.group(1))
        text = match.group(2).strip()
        chunks_text[chunk_id] = text

    with open(structure_file, "r", encoding="utf-8") as f:
        structure = json.load(f)

    return book_name, chunks_text, structure


# ── 2. Build chunk-to-hierarchy map ─────────────────────────────────────────

def build_hierarchy_map(structure):
    """
    For each node in the structure, record the chunk range it covers.
    Returns a list of (start_chunk, end_chunk, hierarchy_labels) sorted by start_chunk.
    hierarchy_labels = {level_0, level_1, level_2, level_3, ...} — whatever depth exists.
    """

    # Sort nodes by start_chunk so we can compute end_chunk
    nodes = sorted(structure, key=lambda n: n["start_chunk"])

    # end_chunk = next node's start_chunk - 1  (last node goes to infinity)
    ranges = []
    for i, node in enumerate(nodes):
        start = node["start_chunk"]
        end = nodes[i + 1]["start_chunk"] - 1 if i + 1 < len(nodes) else float("inf")
        ranges.append((start, end, node))

    return ranges


def get_metadata_for_chunk(chunk_id, hierarchy_ranges, book_name):
    """
    Walk the hierarchy ranges and collect all ancestor labels for this chunk_id.
    Returns a flat metadata dict.
    """

    meta = {"book": book_name}

    # Collect all nodes whose range covers this chunk_id
    # A node covers chunk_id if start <= chunk_id <= end
    # Multiple nodes can cover the same chunk (parent + child ranges overlap)
    # We want the deepest match at each level

    level_titles = {}

    for start, end, node in hierarchy_ranges:
        if start <= chunk_id <= end:
            level = node["level"]
            # Keep the deepest (highest start_chunk) node at each level
            if level not in level_titles or start > level_titles[level][0]:
                level_titles[level] = (start, node["title"])

    for level, (_, title) in sorted(level_titles.items()):
        meta[f"level_{level}"] = title

    return meta


# ── 3. Build all chunks with metadata ───────────────────────────────────────

def build_all_chunks(books_dir):

    all_chunks = []

    book_folders = sorted(
        [d for d in os.listdir(books_dir)
         if os.path.isdir(os.path.join(books_dir, d)) and d.startswith("Book")]
    )

    for folder in book_folders:
        book_dir = os.path.join(books_dir, folder)
        print(f"\nLoading {folder}...")

        book_name, chunks_text, structure = load_book(book_dir)
        if book_name is None:
            continue

        hierarchy_ranges = build_hierarchy_map(structure)

        for chunk_id, text in sorted(chunks_text.items()):
            if not text.strip():
                continue

            meta = get_metadata_for_chunk(chunk_id, hierarchy_ranges, book_name)
            meta["chunk_id"] = chunk_id
            meta["folder"] = folder

            all_chunks.append({
                "text": text,
                "metadata": meta
            })

        print(f"  -> {len(chunks_text)} chunks loaded")

    return all_chunks


# ── 4. Embed + build FAISS ───────────────────────────────────────────────────

def build_index(all_chunks):

    model = SentenceTransformer("BAAI/bge-large-en-v1.5", device="cuda")

    texts = [chunk["text"] for chunk in all_chunks]

    print(f"\nEmbedding {len(texts)} chunks...")

    embeddings = []
    for i in tqdm(range(0, len(texts), BATCH_SIZE)):
        batch = texts[i:i + BATCH_SIZE]
        batch_emb = model.encode(
            batch,
            normalize_embeddings=True,
            show_progress_bar=False
        )
        embeddings.append(batch_emb)

    embeddings = np.vstack(embeddings).astype("float32")
    print(f"Embedding shape: {embeddings.shape}")

    dimension = embeddings.shape[1]
    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings)
    print(f"FAISS index size: {index.ntotal}")

    return index, embeddings


# ── 5. Save ──────────────────────────────────────────────────────────────────

def save(index, all_chunks):
    os.makedirs(INDEX_DIR, exist_ok=True)

    faiss.write_index(index, os.path.join(INDEX_DIR, "medqa_meta.faiss"))

    with open(os.path.join(INDEX_DIR, "medqa_meta_chunks.pkl"), "wb") as f:
        pickle.dump(all_chunks, f)

    print(f"\nSaved to {INDEX_DIR}/")

    # Quick sanity check — print metadata of first 3 chunks
    print("\nSample metadata:")
    for chunk in all_chunks[:3]:
        print(" ", chunk["metadata"])


# ── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":

    print("Building meta index...")
    print(f"Books dir: {BOOKS_DIR}")

    all_chunks = build_all_chunks(BOOKS_DIR)
    print(f"\nTotal chunks across all books: {len(all_chunks)}")

    index, _ = build_index(all_chunks)
    save(index, all_chunks)