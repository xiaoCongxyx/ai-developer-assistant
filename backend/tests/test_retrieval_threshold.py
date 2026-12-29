import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.services.retrieval import RetrievalService


class TestRetrievalScoreThreshold(unittest.IsolatedAsyncioTestCase):
    async def _vector_search_kwargs(self, **search_kwargs):
        chunk = SimpleNamespace(
            id=1,
            document_id=1,
            chunk_index=0,
            content="部署步骤",
            document=None,
        )
        embedding = MagicMock()
        embedding.embed_texts = AsyncMock(return_value=[[0.1, 0.2]])
        store = MagicMock()
        store.search = AsyncMock(return_value=[{"id": 1, "score": 0.55}])
        service = RetrievalService(embedding, store)

        with patch(
            "app.services.retrieval.get_document_chunks_by_ids",
            return_value=[chunk],
        ):
            await service.search(db=MagicMock(), query="问题", limit=5, **search_kwargs)

        return store.search.await_args.kwargs

    async def test_default_leaves_absolute_threshold_off(self):
        kwargs = await self._vector_search_kwargs()
        # 默认交给相对阈值处理，向量库不再用 0.6 先砍一刀
        self.assertIsNone(kwargs["score_threshold"])

    async def test_explicit_threshold_is_forwarded(self):
        kwargs = await self._vector_search_kwargs(score_threshold=0.6)
        self.assertEqual(kwargs["score_threshold"], 0.6)
