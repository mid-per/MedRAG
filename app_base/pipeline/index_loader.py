from pathlib import Path
import faiss
import pickle

# Resolve paths relative to project root
BASE_DIR = Path(__file__).resolve().parent.parent  # goes up from app/ to rag/

def load_index(index_path="index/medqa.faiss", chunks_path="index/medqa_chunks.pkl"):
    index_full_path = BASE_DIR / index_path
    chunks_full_path = BASE_DIR / chunks_path

    index = faiss.read_index(str(index_full_path))
    with open(chunks_full_path, "rb") as f:
        chunks = pickle.load(f)
    return index, chunks
