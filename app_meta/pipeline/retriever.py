from sentence_transformers import SentenceTransformer
from collections import defaultdict
import numpy as np
import faiss
import pickle
from pathlib import Path

BLACKLIST_NODES = {
    "8.1.1.4.10",
    "17.5.7",
    "10.3.6.4",
}

class Retriever:
    def __init__(
        self,
        index,
        chunks,
        model_name="BAAI/bge-large-en-v1.5",
        device="cpu",
        candidate_k=80,
        final_k=5,
        cluster_alpha=0.1,
        mmr_lambda=0.7,
        parent_index_path=None,
        parent_meta_path=None,
        parent_top_k=30
    ):
        self.index = index
        self.chunks = chunks
        self.model = SentenceTransformer(model_name, device=device)
        self.candidate_k = candidate_k
        self.final_k = final_k
        self.cluster_alpha = cluster_alpha
        self.mmr_lambda = mmr_lambda
        self.parent_top_k = parent_top_k

        # Build parent_id lookup from chunks
        self.parent_to_chunk_indices = defaultdict(list)
        for idx, chunk in enumerate(chunks):
            pid = chunk["metadata"].get("parent_id")
            if pid:
                self.parent_to_chunk_indices[pid].append(idx)

        # Load parent index if provided
        self.parent_index = None
        self.parent_meta = None
        if parent_index_path and parent_meta_path:
            if Path(parent_index_path).exists() and Path(parent_meta_path).exists():
                self.parent_index = faiss.read_index(str(parent_index_path))
                with open(parent_meta_path, "rb") as f:
                    self.parent_meta = pickle.load(f)
                print(f"Parent index loaded: {self.parent_index.ntotal} entries")
            else:
                print("Parent index files not found — falling back to flat retrieval")

    # ── Encode ────────────────────────────────────────────────────────────────

    def _encode(self, text: str) -> np.ndarray:
        return self.model.encode(
            [text],
            normalize_embeddings=True
        ).astype("float32")

    # ── Parent search ─────────────────────────────────────────────────────────

    def _get_relevant_parent_ids(self, query_embedding: np.ndarray) -> set:
        """Search parent index to find top-K relevant parent nodes."""
        scores, indices = self.parent_index.search(query_embedding, self.parent_top_k)
        parent_ids = set()
        for score, idx in zip(scores[0], indices[0]):
            if idx >= 0:
                parent_ids.add(self.parent_meta[idx]["node_id"])
        return parent_ids

    # ── Filtered chunk search ─────────────────────────────────────────────────

    def _faiss_search_filtered(self, query_embedding: np.ndarray, k: int,
                                allowed_parent_ids: set) -> list:
        """
        Search chunk FAISS but only return chunks whose parent_id
        is in allowed_parent_ids.
        Search more candidates to compensate for filtering.
        """
        search_k = min(k * 5, self.index.ntotal)
        scores, indices = self.index.search(query_embedding, search_k)
        candidates = []
        for score, idx in zip(scores[0], indices[0]):
            chunk = self.chunks[idx]
            meta = chunk["metadata"]
            nid = meta.get("node_id", "")
            pid = meta.get("parent_id", "")

            if nid in BLACKLIST_NODES:
                continue
            if pid not in allowed_parent_ids:
                continue

            candidates.append({
                "score": float(score),
                "text": chunk["text"],
                "metadata": meta,
                "embedding_idx": int(idx)
            })

            if len(candidates) >= k:
                break

        return candidates

    # ── Flat chunk search (fallback) ──────────────────────────────────────────

    def _faiss_search(self, query_embedding: np.ndarray, k: int) -> list:
        scores, indices = self.index.search(query_embedding, k)
        candidates = []
        for score, idx in zip(scores[0], indices[0]):
            chunk = self.chunks[idx]
            nid = chunk["metadata"].get("node_id", "")
            if nid in BLACKLIST_NODES:
                continue
            candidates.append({
                "score": float(score),
                "text": chunk["text"],
                "metadata": chunk["metadata"],
                "embedding_idx": int(idx)
            })
        return candidates

    # ── Diversity bonus ───────────────────────────────────────────────────────

    def _apply_diversity_bonus(self, candidates: list) -> list:
        book_counts = defaultdict(int)
        for c in candidates:
            book_counts[c["metadata"].get("book")] += 1

        total = len(candidates)
        boosted = []
        for c in candidates:
            book = c["metadata"].get("book")
            book_freq = book_counts[book] / total
            diversity_bonus = 1.0 - book_freq
            final_score = c["score"] + self.cluster_alpha * diversity_bonus
            boosted.append({**c, "score": final_score})

        boosted.sort(key=lambda x: x["score"], reverse=True)
        return boosted

    # ── Deduplication ─────────────────────────────────────────────────────────

    def _deduplicate_by_node(self, candidates: list) -> list:
        seen = set()
        deduped = []
        for c in candidates:
            nid = c["metadata"].get("node_id")
            if nid not in seen:
                seen.add(nid)
                deduped.append(c)
        return deduped

    # ── MMR ───────────────────────────────────────────────────────────────────

    def _mmr_select(self, candidates: list, query_embedding: np.ndarray) -> list:
        if not candidates:
            return []

        candidate_embeddings = np.array([
            self.index.reconstruct(c["embedding_idx"])
            for c in candidates
        ], dtype="float32")

        selected = []
        selected_embeddings = []
        remaining = list(range(len(candidates)))

        while len(selected) < self.final_k and remaining:
            best_idx = None
            best_mmr = -float("inf")

            for i in remaining:
                relevance = candidates[i]["score"]
                if selected_embeddings:
                    sims = candidate_embeddings[i] @ np.array(selected_embeddings).T
                    max_redundancy = float(np.max(sims))
                else:
                    max_redundancy = 0.0

                mmr_score = (
                    self.mmr_lambda * relevance
                    - (1 - self.mmr_lambda) * max_redundancy
                )

                if mmr_score > best_mmr:
                    best_mmr = mmr_score
                    best_idx = i

            selected.append(candidates[best_idx])
            selected_embeddings.append(candidate_embeddings[best_idx])
            remaining.remove(best_idx)

        return selected

    # ── Merge ─────────────────────────────────────────────────────────────────

    def _merge_candidates(self, list_a: list, list_b: list) -> list:
        merged = {}
        for c in list_a + list_b:
            nid = c["metadata"].get("node_id")
            if nid not in merged or c["score"] > merged[nid]["score"]:
                merged[nid] = c
        return list(merged.values())

    # ── Public retrieve ───────────────────────────────────────────────────────

    def retrieve(self, question_query: str, choices_query: str = None) -> list:

        q_embedding = self._encode(question_query)

        if self.parent_index is not None:
            # Parent-first: find relevant sections, then search within them
            allowed_parents = self._get_relevant_parent_ids(q_embedding)
            print(f"  Parent filter: {len(allowed_parents)} parents allowed: {list(allowed_parents)[:5]}")

            if choices_query:
                c_embedding = self._encode(choices_query)
                choice_parents = self._get_relevant_parent_ids(c_embedding)
                allowed_parents = allowed_parents | choice_parents  # union

            # Search chunks filtered by relevant parents
            candidates = self._faiss_search_filtered(
                q_embedding, self.candidate_k, allowed_parents
            )

            if choices_query:
                choice_candidates = self._faiss_search_filtered(
                    c_embedding, self.candidate_k // 2, allowed_parents
                )
                candidates = self._merge_candidates(candidates, choice_candidates)
                print(f"  Filtered candidates: {len(candidates)}")

            # Fallback if filtered search returns too few
            if len(candidates) < self.final_k:
                print(f"Parent filter too restrictive ({len(candidates)} candidates), falling back to flat search")
                candidates = self._faiss_search(q_embedding, self.candidate_k)
                if choices_query:
                    choice_candidates = self._faiss_search(c_embedding, self.candidate_k // 2)
                    candidates = self._merge_candidates(candidates, choice_candidates)

        else:
            # Flat search fallback (no parent index)
            candidates = self._faiss_search(q_embedding, self.candidate_k)
            if choices_query:
                c_embedding = self._encode(choices_query)
                choice_candidates = self._faiss_search(c_embedding, self.candidate_k // 2)
                candidates = self._merge_candidates(candidates, choice_candidates)

        candidates = self._apply_diversity_bonus(candidates)
        candidates = self._deduplicate_by_node(candidates)
        final = self._mmr_select(candidates, q_embedding)

        return final