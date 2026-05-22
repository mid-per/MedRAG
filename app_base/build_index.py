import os
from sentence_transformers import SentenceTransformer
from tqdm import tqdm
import numpy as np
import faiss
import pickle

TEXTBOOK_DIR = "../data/MedQA_data_clean/textbooks/en"


def load_textbooks(textbook_dir):
    books = {}
    for filename in os.listdir(textbook_dir):
        if filename.endswith(".txt"):
            book_name = filename.replace(".txt", "")
            path = os.path.join(textbook_dir, filename)

            with open(path, "r", encoding="utf-8") as f:
                books[book_name] = f.read()

    return books


def chunk_textbook(book_name, text):

    raw_blocks = text.split("\n\n")

    chunks = []
    chunk_id = 0

    for block in raw_blocks:
        block = block.strip()

        if not block:
            continue

        chunk = {
            "text": block,
            "metadata": {
                "book": book_name,
                "chunk_id": f"{book_name}_{chunk_id:06d}"
            }
        }

        chunks.append(chunk)
        chunk_id += 1

    return chunks


if __name__ == "__main__":

    print("Chunking using \\n\\n splitting")

    books = load_textbooks(TEXTBOOK_DIR)

    all_chunks = []

    for book_name, text in books.items():
        book_chunks = chunk_textbook(book_name, text)
        all_chunks.extend(book_chunks)

    print("Total chunks:", len(all_chunks))

    # ---- Embedding model ----
    model = SentenceTransformer(
        "BAAI/bge-large-en-v1.5",
        device="cuda"
    )

    texts = [chunk["text"] for chunk in all_chunks]

    BATCH_SIZE = 64

    embeddings = []

    for i in tqdm(range(0, len(texts), BATCH_SIZE)):
        batch = texts[i:i + BATCH_SIZE]

        batch_embeddings = model.encode(
            batch,
            normalize_embeddings=True,
            show_progress_bar=False
        )

        embeddings.append(batch_embeddings)

    embeddings = np.vstack(embeddings)

    print("Embedding shape:", embeddings.shape)

    # ---- Build FAISS index ----
    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(dimension)

    embeddings = embeddings.astype("float32")

    index.add(embeddings)

    print("FAISS index size:", index.ntotal)

    # ---- Save index ----
    os.makedirs("index", exist_ok=True)

    faiss.write_index(index, "index/medqa.faiss")

    with open("index/medqa_chunks.pkl", "wb") as f:
        pickle.dump(all_chunks, f)

    print("Index saved to index/")