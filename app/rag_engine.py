import os
import re
from functools import lru_cache

import chromadb
from rank_bm25 import BM25Okapi

from app.config import CHROMA_COLLECTION, CHROMA_DIR
from app.schemas import Citation

_RERANKER = None
_RERANKER_NAME = os.getenv("RERANKER_MODEL", "BAAI/bge-reranker-base")


def _get_reranker():
    """Module-level singleton so PDF uploads (reset_rag) never reload PyTorch weights."""
    global _RERANKER
    if _RERANKER is None:
        import torch
        from sentence_transformers import CrossEncoder

        _RERANKER = CrossEncoder(_RERANKER_NAME, activation_fn=torch.nn.Sigmoid())
    return _RERANKER


class HybridRAGEngine:
    """Two-stage retrieval: Dense (ChromaDB) + BM25 via RRF (k=60) -> Cross-Encoder Rerank."""

    def __init__(self, use_reranker: bool | None = None):
        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        self.collection = client.get_collection(name=CHROMA_COLLECTION)

        data = self.collection.get(include=["documents", "metadatas"])
        self.ids: list[str] = data["ids"]
        self.documents: list[str] = data["documents"]
        self.metadatas: list[dict] = data["metadatas"]

        self.doc_by_id = dict(zip(self.ids, self.documents))
        self.meta_by_id = dict(zip(self.ids, self.metadatas))

        tokenized = [re.findall(r"[a-z0-9.\-]+", doc.lower()) for doc in self.documents]
        self.bm25 = BM25Okapi(tokenized)

        if use_reranker is None:
            self.use_reranker = os.getenv("ENABLE_RERANKER", "true").lower() == "true"
        else:
            self.use_reranker = use_reranker

        self._cached_search = lru_cache(maxsize=128)(self._search_uncached)

    def search(self, query: str, top_k: int = 6) -> list[Citation]:
        clean_query = " ".join(query.strip().split())
        return list(self._cached_search(clean_query, top_k))

    def _search_uncached(self, query: str, top_k: int = 6) -> tuple[Citation, ...]:
        if not self.ids:
            return ()

        pool_k = min(len(self.ids), max(top_k * 3, 15))

        # 1. Dense vector retrieval
        sem_res = self.collection.query(query_texts=[query], n_results=pool_k)
        dense_ids = sem_res["ids"][0]

        # 2. Sparse BM25 retrieval (only rank docs with actual keyword overlap)
        tokens = re.findall(r"[a-z0-9.\-]+", query.lower())
        bm25_raw = self.bm25.get_scores(tokens)
        bm25_ids = [
            doc_id
            for doc_id, score in sorted(
                zip(self.ids, bm25_raw), key=lambda x: x[1], reverse=True
            )
            if score > 0
        ][:pool_k]

        # 3. Reciprocal Rank Fusion (k=60)
        rrf_scores: dict[str, float] = {}
        for rank, doc_id in enumerate(dense_ids, start=1):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (60 + rank)
        for rank, doc_id in enumerate(bm25_ids, start=1):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (60 + rank)

        fused = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

        # 4. Cross-Encoder reranking over the top-12 RRF candidates
        if self.use_reranker:
            cand_ids = [doc_id for doc_id, _ in fused[: max(top_k * 2, 12)]]
            pairs = [(query, self.doc_by_id[doc_id]) for doc_id in cand_ids]
            ce_scores = _get_reranker().predict(pairs)
            ranked = sorted(
                zip((float(s) for s in ce_scores), cand_ids),
                key=lambda x: x[0],
                reverse=True,
            )[:top_k]
        else:
            ranked = [(score, doc_id) for doc_id, score in fused[:top_k]]

        return tuple(
            Citation(
                doc_name=self.meta_by_id[doc_id]["doc_name"],
                clause_id=self.meta_by_id[doc_id]["clause_id"],
                page_num=int(self.meta_by_id[doc_id]["page_num"]),
                excerpt=self.doc_by_id[doc_id],
                score=round(score, 4),
            )
            for score, doc_id in ranked
        )