from functools import lru_cache
import re
import chromadb
from rank_bm25 import BM25Okapi

from app.config import CHROMA_COLLECTION, CHROMA_DIR
from app.schemas import Citation


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9.\-]+", text.lower())


class HybridRAGEngine:
    def __init__(self):
        self.client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        self.collection = self.client.get_collection(CHROMA_COLLECTION)

        stored = self.collection.get(include=["documents", "metadatas"])
        self.ids = stored["ids"]
        self.docs = stored["documents"]
        self.metas = stored["metadatas"]
        self.bm25 = BM25Okapi([_tokenize(doc) for doc in self.docs])
        self._cached_search = lru_cache(maxsize=128)(self._search_uncached)

    def search(self, query: str, top_k: int = 6, alpha: float = 0.75) -> list[Citation]:
        """Weighted hybrid retrieval (LRU-cached per engine instance): alpha * semantic + (1 - alpha) * BM25."""
        norm_query = " ".join(query.strip().lower().split())
        return list(self._cached_search(norm_query, top_k, alpha))

    def _search_uncached(self, query: str, top_k: int = 6, alpha: float = 0.75) -> tuple[Citation, ...]:
        if not self.ids:
            return ()

        # 1. Semantic scores from ChromaDB (cosine distance -> similarity)
        sem_res = self.collection.query(query_texts=[query], n_results=min(len(self.ids), 50))
        sem_scores: dict[str, float] = {}
        for doc_id, dist in zip(sem_res["ids"][0], sem_res["distances"][0]):
            sem_scores[doc_id] = max(0.0, 1.0 - float(dist))

        # 2. Normalized BM25 lexical scores
        raw_bm25 = self.bm25.get_scores(_tokenize(query))
        max_bm25 = float(max(raw_bm25)) if len(raw_bm25) and max(raw_bm25) > 0 else 1.0
        bm25_scores = {doc_id: float(s) / max_bm25 for doc_id, s in zip(self.ids, raw_bm25)}

        # 3. Fuse and rank
        ranked = []
        for idx, doc_id in enumerate(self.ids):
            score = alpha * sem_scores.get(doc_id, 0.0) + (1.0 - alpha) * bm25_scores.get(doc_id, 0.0)
            ranked.append((score, idx))

        ranked.sort(key=lambda x: x[0], reverse=True)

        return tuple(
            Citation(
                doc_name=self.metas[idx]["doc_name"],
                clause_id=self.metas[idx]["clause_id"],
                page_num=int(self.metas[idx]["page_num"]),
                excerpt=self.docs[idx],
                score=round(score, 3),
            )
            for score, idx in ranked[:top_k]
        )