from sentence_transformers import SentenceTransformer
import numpy as np

class Retriever:
    def __init__(self, index, chunks, model_name="BAAI/bge-large-en-v1.5", device="cpu"):
        self.index = index
        self.chunks = chunks
        self.model = SentenceTransformer(model_name, device=device)

    def retrieve(self, query, k=5):
        query_embedding = self.model.encode([query], normalize_embeddings=True).astype("float32")
        scores, indices = self.index.search(query_embedding, k)

        results = []
        for score, idx in zip(scores[0], indices[0]):
            chunk = self.chunks[idx]
            results.append({
                "score": float(score),
                "text": chunk["text"],
                "metadata": chunk["metadata"]
            })
        return results