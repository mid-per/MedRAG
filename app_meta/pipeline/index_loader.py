from pathlib import Path
import faiss
import pickle

BASE_DIR = Path(__file__).resolve().parent.parent

def load_index(
    index_path="index/medqa_meta.faiss",
    chunks_path="index/medqa_meta_chunks.pkl"
):
    index = faiss.read_index(str(BASE_DIR / index_path))
    with open(BASE_DIR / chunks_path, "rb") as f:
        chunks = pickle.load(f)
    return index, chunks
