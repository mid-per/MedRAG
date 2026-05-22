import os
import re
import json
import pickle
from collections import defaultdict

BOOKS_DIR = "app_meta/Books"
INDEX_DIR = "app_meta/index"


def load_book(book_dir):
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


def prefix_structure(structure, book_number):
    """Prefix all node_id and parent_id with book number for global uniqueness."""
    prefixed = []
    for node in structure:
        new_node = node.copy()
        new_node["node_id"] = f"{book_number}.{node['node_id']}"
        new_node["parent_id"] = f"{book_number}.{node['parent_id']}" if node["parent_id"] is not None else None
        prefixed.append(new_node)
    return prefixed


def build_node_lookup(structure):
    return {node["node_id"]: node for node in structure}


def find_deepest_node_for_chunk(chunk_id, structure):
    by_parent = defaultdict(list)
    for node in structure:
        by_parent[node["parent_id"]].append(node)

    for parent_id in by_parent:
        by_parent[parent_id].sort(key=lambda n: n["start_chunk"])

    node_ranges = {}
    for parent_id, siblings in by_parent.items():
        for i, node in enumerate(siblings):
            start = node["start_chunk"]
            end = siblings[i + 1]["start_chunk"] - 1 if i + 1 < len(siblings) else float("inf")
            node_ranges[node["node_id"]] = (start, end)

    candidates = []
    for node in structure:
        nid = node["node_id"]
        if nid in node_ranges:
            start, end = node_ranges[nid]
            if start <= chunk_id <= end:
                candidates.append(node)

    if not candidates:
        return None

    candidates.sort(key=lambda n: (n["level"], n["start_chunk"]), reverse=True)
    return candidates[0]


def get_metadata_for_chunk(chunk_id, structure, node_lookup, book_name):
    meta = {"book": book_name}

    deepest_node = find_deepest_node_for_chunk(chunk_id, structure)
    if deepest_node is None:
        return meta

    meta[f"level_{deepest_node['level']}"] = deepest_node["title"]
    meta["node_id"] = deepest_node["node_id"]
    meta["parent_id"] = deepest_node["parent_id"]  # None for root nodes

    return meta


def rebuild_chunks(books_dir):
    all_chunks = []

    book_folders = sorted(
        [d for d in os.listdir(books_dir)
         if os.path.isdir(os.path.join(books_dir, d)) and d.startswith("Book")],
        key=lambda x: int(x.replace("Book", ""))
    )

    for folder in book_folders:
        book_dir = os.path.join(books_dir, folder)
        book_number = int(folder.replace("Book", ""))
        print(f"Processing {folder} (book_number={book_number})...")

        book_name, chunks_text, structure = load_book(book_dir)
        if book_name is None:
            continue

        structure = prefix_structure(structure, book_number)
        node_lookup = build_node_lookup(structure)

        for chunk_id, text in sorted(chunks_text.items()):
            if not text.strip():
                continue

            meta = get_metadata_for_chunk(chunk_id, structure, node_lookup, book_name)
            meta["chunk_id"] = chunk_id
            meta["folder"] = folder

            all_chunks.append({
                "text": text,
                "metadata": meta
            })

        print(f"  -> {len(chunks_text)} chunks | sample: {all_chunks[-1]['metadata']}")

    return all_chunks


if __name__ == "__main__":
    print("Rebuilding chunk metadata (no re-embedding)...")

    all_chunks = rebuild_chunks(BOOKS_DIR)
    print(f"\nTotal chunks: {len(all_chunks)}")

    old_path = os.path.join(INDEX_DIR, "medqa_meta_chunks.pkl")
    with open(old_path, "rb") as f:
        old_chunks = pickle.load(f)
    print(f"Old chunk count: {len(old_chunks)}")

    if len(all_chunks) != len(old_chunks):
        print("WARNING: count mismatch — do not save, investigate first.")
    else:
        with open(old_path, "wb") as f:
            pickle.dump(all_chunks, f)
        print("Saved.")

        print("\nSample metadata (first 5 chunks):")
        for chunk in all_chunks[:5]:
            print(" ", chunk["metadata"])